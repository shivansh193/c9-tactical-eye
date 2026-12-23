import duckdb
import pytest
from fastapi.testclient import TestClient

from tacticaleye_api.main import app
from tacticaleye_api.stats import wilson
from tacticaleye_pipeline.db import init_db


def test_wilson_matches_known_values():
    low, high = wilson(5, 10)
    assert (round(low, 3), round(high, 3)) == (0.237, 0.763)
    assert wilson(0, 0) == (0.0, 1.0)
    assert wilson(3, 3)[0] < 0.5  # three from three is weak evidence


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    init_db()
    with duckdb.connect(str(path)) as con:
        con.execute("INSERT INTO series VALUES ('s', 'e', 'st', '2026-03-05')")
        con.execute("INSERT INTO games (id, series_id, map, valid) VALUES ('g','s','ascent',true)")
        for n in range(20):
            r = f"g-{n}"
            con.execute("INSERT INTO rounds (id, game_id, series_id, map, round_num) "
                        "VALUES (?, 'g', 's', 'ascent', ?)", [r, n])
            con.execute("INSERT INTO team_rounds VALUES (?, 'A', 'DEF', 0, 'full')", [r])
            con.execute("INSERT INTO player_rounds (round_id, player_id, team_id, agent) "
                        "VALUES (?, 'a', 'A', 'sova')", [r])
            # 15 rounds from one spot (within 1 m); 5 scattered far apart.
            x = 1000 + n * 5 if n < 15 else 3000 + n * 2000
            con.execute("INSERT INTO events (id, round_id, type, player_id) "
                        "VALUES (?, ?, 'ability_cast', 'a')", [f"e{n}", r])
            con.execute("INSERT INTO abilities (event_id, agent, ability, cast_x, cast_y, "
                        "cast_timestamp_ms) VALUES (?, 'sova', 'recon-bolt', ?, -5000, 4000)",
                        [f"e{n}", x])
    return TestClient(app)


def test_finds_the_recurring_spot(client):
    result = client.get("/utility-clusters", params={"map": "Ascent", "team_id": "A"}).json()
    assert len(result) == 1
    spot = result[0]
    assert (spot["casts"], spot["rounds"], spot["agent_rounds"]) == (15, 15, 20)
    assert spot["low"] < spot["share"] == 0.75 < spot["high"]
    assert spot["enough_data"] and spot["median_seconds"] == 4.0
    assert spot["by_buy"] == {"full": 15}


def test_needs_a_team(client):
    assert client.get("/utility-clusters", params={"map": "Ascent"}).status_code == 422
