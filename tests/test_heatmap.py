import duckdb
import pytest
from fastapi.testclient import TestClient

from tacticaleye_api.main import app
from tacticaleye_pipeline.db import init_db


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    init_db()
    with duckdb.connect(str(path)) as con:
        con.execute("INSERT INTO series VALUES ('s', 'e', 'st', '2026-03-05 18:00')")
        con.execute("INSERT INTO games (id, series_id, map, valid) VALUES "
                    "('g', 's', 'ascent', true), ('bad', 's', 'ascent', false)")
        for game in ("g", "bad"):
            r = f"{game}-1"
            con.execute("INSERT INTO rounds (id, game_id, series_id, map, round_num) "
                        "VALUES (?, ?, 's', 'ascent', 1)", [r, game])
            con.execute("INSERT INTO team_rounds VALUES (?, 'A', 'ATK', 0, 'eco'), "
                        "(?, 'D', 'DEF', 0, 'full')", [r, r])
            con.execute("INSERT INTO player_rounds (round_id, player_id, team_id, agent, "
                        "first_kill) VALUES (?, 'a', 'A', 'jett', true), "
                        "(?, 'd', 'D', 'sage', false)", [r, r])
            con.execute("INSERT INTO events (id, round_id, type, player_id, victim_id, x, y, "
                        "victim_x, victim_y) VALUES (?, ?, 'kill', 'a', 'd', 100, -5000, "
                        "900, -5000)", [f"{game}-k", r])
    return TestClient(app)


def get(client, **params):
    return client.get("/heatmap", params={"map": "Ascent", **params}).json()


def test_invalid_maps_are_excluded(client):
    result = get(client)
    assert (result["events"], result["rounds"], result["maps"]) == (1, 1, 1)
    assert result["cells"][0][2] == 1


def test_deaths_belong_to_the_victim(client):
    assert get(client, layer="deaths", team_id="D", side="DEF", agent="sage")["events"] == 1
    assert get(client, layer="deaths", team_id="A")["events"] == 0
    assert get(client, layer="deaths")["cells"] != get(client)["cells"]


def test_filters(client):
    assert get(client, buy_type="eco", since="2026-03-05", until="2026-03-05")["events"] == 1
    assert get(client, buy_type="full")["events"] == 0
    assert get(client, since="2026-03-06")["events"] == 0
    assert get(client, layer="first_kills", player_id="a")["events"] == 1


def test_bad_input(client):
    assert client.get("/heatmap", params={"map": "Nowhere"}).status_code == 404
    assert client.get("/heatmap", params={"map": "Ascent", "layer": "x"}).status_code == 422
