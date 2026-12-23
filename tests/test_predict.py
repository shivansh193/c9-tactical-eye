import duckdb
import pytest
from fastapi.testclient import TestClient

from tacticaleye_api.main import app
from tacticaleye_pipeline.db import init_db
from tacticaleye_pipeline.model import FEATURES, training_rows
from tacticaleye_pipeline.train import train

STATE = {"map": "Ascent", "atk_score": 3, "def_score": 2}


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    monkeypatch.setenv("TACTICALEYE_MODEL", str(tmp_path / "model"))
    init_db()
    with duckdb.connect(str(path)) as con:
        # 100 one-day matches of 20 rounds; the richer side nearly always wins.
        con.execute("INSERT INTO series SELECT 's' || i, 'e', 'st', "
                    "TIMESTAMP '2026-01-01' + to_days(i::INTEGER) FROM range(100) t(i)")
        con.execute("INSERT INTO games (id, series_id, map, valid) "
                    "SELECT 'g' || i, 's' || i, 'ascent', true FROM range(100) t(i)")
        rounds, teams, players = [], [], []
        for i in range(100):
            score = {"A": 0, "D": 0}
            for n in range(1, 21):
                rich, poor = ("A", "D") if n % 2 else ("D", "A")
                winner = poor if (i + n) % 10 == 0 else rich
                score[winner] += 1  # stored scores include the round itself
                r = f"g{i}-{n}"
                rounds.append((r, f"g{i}", f"s{i}", "ascent", n, "A", "D", winner,
                               score["A"], score["D"]))
                for team, side in (("A", "ATK"), ("D", "DEF")):
                    money, buy = (4500, "full") if team == rich else (1500, "force")
                    teams.append((r, team, side, money * 5, buy))
                    players.append((r, f"{team}1", team, money, "Vandal", 3))
        con.executemany("INSERT INTO rounds (id, game_id, series_id, map, round_num, atk_team_id, "
                        "def_team_id, winner_team_id, score_atk, score_def) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?)", rounds)
        con.executemany("INSERT INTO team_rounds VALUES (?,?,?,?,?)", teams)
        con.executemany("INSERT INTO player_rounds (round_id, player_id, team_id, loadout_value, "
                        "weapon, ult_points) VALUES (?,?,?,?,?,?)", players)
    return path


def test_features_exclude_the_round_being_predicted(db):
    with duckdb.connect(str(db)) as con:
        rows = list(training_rows(con))
    first = next(r for r in rows)
    assert len(first[2]) == len(FEATURES)
    values = dict(zip(FEATURES, first[2]))
    assert (values["atk_score"], values["def_score"], values["atk_streak"]) == (0, 0, 0)


def test_needs_a_trained_model(db):
    client = TestClient(app)
    params = {**STATE, "atk_loadout": 4500, "def_loadout": 1500}
    assert client.get("/predict-round", params=params).status_code == 503


def test_money_moves_the_estimate(db, tmp_path):
    with duckdb.connect(str(db), read_only=True) as con:
        report = train(con, tmp_path / "model")
    assert report["model"]["auc"] > 0.8 and report["rounds"]["test"] > 0
    client = TestClient(app)
    rich = client.get("/predict-round",
                      params={**STATE, "atk_loadout": 4500, "def_loadout": 1500}).json()
    poor = client.get("/predict-round",
                      params={**STATE, "atk_loadout": 1500, "def_loadout": 4500}).json()
    assert rich["attack_win"] > 0.7 > 0.3 > poor["attack_win"]
    assert rich["atk_buy"] == "full" and rich["similar_rounds"] > 0


def test_plan_counts_the_next_buy(db):
    params = {"map": "Ascent", "team_id": "A", "side": "ATK", "buy_type": "full"}
    plan = TestClient(app).get("/round-plan", params=params).json()
    assert plan["rounds"] == 1000 and plan["wins"] == 900
    # Buys alternate, so the round after a full buy is a force buy (none after round 12).
    assert set(plan["next_buy_after_win"]) == {"force"}
