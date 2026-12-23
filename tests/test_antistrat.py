import duckdb
import pytest
from fastapi.testclient import TestClient

from tacticaleye_api.antistrat import confidence_of
from tacticaleye_api.areas import area_of, site_of
from tacticaleye_api.callouts import CALLOUTS
from tacticaleye_api.counters import utility_counter
from tacticaleye_api.main import app
from tacticaleye_api.maps import MAPS
from tacticaleye_pipeline.db import init_db


def test_every_map_has_named_sites():
    for name in MAPS:
        x, y = next((c[2], c[3]) for c in CALLOUTS[name] if c[:2] == ("A", "Site"))
        assert site_of(name, x, y) == "A" and area_of(name, x, y) == "A Site"


def test_counter_depends_on_their_side_and_ability():
    assert "before entering" in utility_counter("trapwire", "DEF", "B Main")
    assert "flank" in utility_counter("trapwire", "ATK", "B Main")
    assert "B Main" in utility_counter("something-new", "DEF", "B Main")


def test_confidence():
    assert confidence_of(11, 0.9, 1.0) == "limited"
    assert confidence_of(40, 0.6, 0.8) == "high"
    assert confidence_of(20, 0.3, 0.8) == "medium"


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    init_db()
    site_a = next((c[2], c[3]) for c in CALLOUTS["Ascent"] if c[:2] == ("A", "Site"))
    with duckdb.connect(str(path)) as con:
        con.execute("INSERT INTO series VALUES ('s', 'e', 'st', '2026-03-05')")
        con.execute("INSERT INTO games (id, series_id, map, valid) VALUES ('g','s','ascent',true)")
        for n in range(20):
            r = f"g-{n + 2}"
            con.execute("INSERT INTO rounds (id, game_id, series_id, map, round_num) "
                        "VALUES (?, 'g', 's', 'ascent', ?)", [r, n + 2])
            con.execute("INSERT INTO team_rounds VALUES (?, 'A', 'ATK', 0, ?)",
                        [r, "full" if n < 16 else "eco"])
            con.execute("INSERT INTO player_rounds (round_id, player_id, team_id, agent, weapon) "
                        "VALUES (?, 'p', 'A', 'jett', ?)", [r, "Operator" if n < 12 else "Vandal"])
            if n < 15:  # 15 plants, all on A
                con.execute("INSERT INTO events (id, round_id, type, player_id, x, y) "
                            "VALUES (?, ?, 'plant', 'p', ?, ?)", [f"e{n}", r, *site_a])
    return TestClient(app)


def test_tendencies_pass_the_gates(client):
    found = client.get("/anti-strat", params={"map": "Ascent", "team_id": "A"}).json()
    by_kind = {t["kind"]: t for t in found}
    assert set(by_kind) == {"site", "operator"}
    assert (by_kind["site"]["hits"], by_kind["site"]["trials"]) == (15, 15)
    operator = by_kind["operator"]
    assert (operator["hits"], operator["trials"], operator["confidence"]) == (12, 16, "medium")
    assert operator["low"] < operator["share"] == 0.75 < operator["high"]
    assert operator["by_buy"] == {"full": [12, 16]}


def test_side_filter_and_team_required(client):
    assert client.get("/anti-strat",
                      params={"map": "Ascent", "team_id": "A", "side": "DEF"}).json() == []
    assert client.get("/anti-strat", params={"map": "Ascent"}).status_code == 422
