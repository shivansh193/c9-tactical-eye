import duckdb
import numpy as np
import pytest
from fastapi.testclient import TestClient

from tacticaleye_api import dtw
from tacticaleye_api.callouts import CALLOUTS
from tacticaleye_api.main import app
from tacticaleye_pipeline.db import init_db


def test_dtw_forgives_speed_but_not_place():
    a = np.array([[0, 0, 5, 0], [1000, 0, 10, 0], [2000, 0, 15, 1]], float)
    slower = a + [0, 0, 3, 0]
    elsewhere = a + [9000, 0, 0, 0]
    assert dtw.distance(a, a) == 0
    assert dtw.distance(a, slower) < dtw.distance(a, elsewhere)
    assert dtw.distance(a, elsewhere) == dtw.distance(elsewhere, a)


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    init_db()
    site = {a: (x, y) for a, p, x, y in CALLOUTS["Ascent"] if p == "Site"}
    with duckdb.connect(str(path)) as con:
        con.execute("INSERT INTO players VALUES ('p', 'one', 'A')")
        con.execute("INSERT INTO series VALUES ('s', 'e', 'st', '2026-03-05')")
        con.execute("INSERT INTO games (id, series_id, game_number, map, valid) "
                    "VALUES ('g', 's', 1, 'ascent', true)")
        # Eight attack rounds to each site, with slightly different timing.
        for n in range(16):
            r, (x, y) = f"g-{n}", site["A" if n < 8 else "B"]
            con.execute("INSERT INTO rounds (id, game_id, series_id, map, round_num, "
                        "atk_team_id, winner_team_id) VALUES (?, 'g', 's', 'ascent', ?, 'A', 'A')",
                        [r, n])
            con.execute("INSERT INTO team_rounds VALUES (?, 'A', 'ATK', 0, 'full')", [r])
            con.execute("INSERT INTO player_rounds (round_id, player_id, team_id, agent) "
                        "VALUES (?, 'p', 'A', 'sova')", [r])
            for i in range(4):
                e = f"{r}-{i}"
                at = 10000 + i * 1000 + (n % 8) * 100
                con.execute("INSERT INTO events (id, round_id, type, player_id, timestamp_ms) "
                            "VALUES (?, ?, 'ability_cast', 'p', ?)", [e, r, at])
                con.execute("INSERT INTO abilities (event_id, ability, cast_x, cast_y) "
                            "VALUES (?, 'recon-bolt', ?, ?)", [e, x + i * 100 + n % 8 * 20, y])
            con.execute("INSERT INTO events (id, round_id, type, player_id, x, y, timestamp_ms) "
                        "VALUES (?, ?, 'plant', 'p', ?, ?, 20000)", [f"{r}-pl", r, x, y])
    return TestClient(app)


def test_separates_the_two_sites(client):
    library = client.get("/executes", params={"map": "Ascent", "team_id": "A"}).json()
    assert (library["attack_rounds"], library["analysed"], library["assigned"]) == (16, 16, 16)
    assert sorted(e["site"] for e in library["executes"]) == ["A", "B"]
    first = library["executes"][0]
    assert first["rounds"] == 8 and first["wins"] == 8 and first["site_agreement"] == 1
    assert first["name"].startswith("Fast") and first["name"].endswith("execute")
    assert first["utility"] == [["sova", "recon-bolt", 8]]
    assert len(first["steps"]) == 4 and len(first["examples"]) == 3


def test_too_few_rounds(client):
    params = {"map": "Ascent", "team_id": "A", "since": "2027-01-01"}
    assert client.get("/executes", params=params).json()["executes"] == []
