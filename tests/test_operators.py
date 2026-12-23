import duckdb
import pytest
from fastapi.testclient import TestClient

from tacticaleye_api.main import app
from tacticaleye_api.operators import percentile, style_of
from tacticaleye_pipeline.db import init_db


def test_percentile_and_style():
    assert percentile([1, 2, 3, 4], 1) == 12.5
    assert percentile([5, 5], 5) == 50
    assert [style_of(s) for s in (33, 34, 67)] == [
        "Passive anchor", "Hybrid", "Aggressive peeker"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    init_db()
    with duckdb.connect(str(path)) as con:
        con.execute("INSERT INTO players VALUES ('early','early','A'), ('late','late','A'), "
                    "('rare','rare','A')")
        con.execute("INSERT INTO series VALUES ('s', 'e', 'st', '2026-03-05')")
        con.execute("INSERT INTO games (id, series_id, map, valid) VALUES ('g','s','ascent',true)")
        # early: 5 s kills that open the round. late: 60 s kills. rare: 3 rounds only.
        for player, count, ms, opening in (("early", 14, 5000, True), ("late", 14, 60000, False),
                                           ("rare", 3, 5000, True)):
            for n in range(count):
                r = f"{player}-{n}"
                con.execute("INSERT INTO rounds (id, game_id, series_id, map, round_num) "
                            "VALUES (?, 'g', 's', 'ascent', ?)", [r, n])
                con.execute("INSERT INTO team_rounds VALUES (?, 'A', 'DEF', 0, 'full')", [r])
                con.execute("INSERT INTO player_rounds (round_id, player_id, team_id, weapon, "
                            "first_kill) VALUES (?, ?, 'A', 'Operator', ?)", [r, player, opening])
                con.execute("INSERT INTO events (id, round_id, type, player_id, x, y, "
                            "timestamp_ms, weapon) VALUES (?, ?, 'kill', ?, 1000, -5000, ?, "
                            "'operator')", [f"k-{r}", r, player, ms])
    return TestClient(app)


def test_earlier_first_kills_rank_as_more_aggressive(client):
    found = {o["player_id"]: o for o in client.get("/operators", params={"map": "Ascent"}).json()}
    assert found["early"]["aggression"] > found["late"]["aggression"]
    assert not found["rare"]["enough_data"] and found["rare"]["aggression"] is None


def test_profile(client):
    p = client.get("/operator-profile", params={"map": "Ascent", "player_id": "early"}).json()
    assert (p["rounds"], p["kills"], p["first_kill_rate"]) == (14, 14, 1.0)
    assert p["timing_histogram"][0] == 14 and p["median_kill_seconds"] == 5.0
    assert p["spots"][0]["kills"] == 14 and p["spots"][0]["first_kills"] == 14
    assert p["buy_rounds"]["full"] == [14, 14]
    assert p["scores"]["repositioning"] is None  # never two kills in one round


def test_unknown_player(client):
    response = client.get("/operator-profile", params={"map": "Ascent", "player_id": "no"})
    assert response.status_code == 404
