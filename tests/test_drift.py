import duckdb
from fastapi.testclient import TestClient

from tacticaleye_api.drift import change_points
from tacticaleye_api.main import app
from tacticaleye_pipeline.db import init_db


def history(before: int, after: int, habits=("a", "b", "c")):
    return ([{h: 0.0 for h in habits}] * before) + ([{h: 1.0 for h in habits}] * after)


def test_finds_the_match_where_habits_changed():
    [(index, moves)] = change_points(history(12, 8))
    assert index == 12 and len(moves) == 3


def test_needs_several_habits_and_enough_matches():
    assert change_points(history(12, 8, habits=("a", "b"))) == []
    assert change_points(history(6, 6)) == []


def test_changes_explained_by_the_maps_do_not_count():
    matches = history(12, 8)
    assert change_points(matches, expected=matches) == []


def test_drift_endpoint(tmp_path, monkeypatch):
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    init_db()
    with duckdb.connect(str(path)) as con:
        con.execute("INSERT INTO players (id, name) VALUES ('p', 'old'), ('q', 'new')")
        for m in range(14):
            game, r = f"g{m}", f"g{m}-3"
            late = m >= 9
            con.execute("INSERT INTO series VALUES (?, 'e', 'st', ?)",
                        [game, f"2026-03-{m + 1:02d}"])
            con.execute("INSERT INTO games (id, series_id, map, patch, valid) "
                        "VALUES (?, ?, 'ascent', ?, true)",
                        [game, game, "11.0" if late else "10.9"])
            con.execute("INSERT INTO rounds (id, game_id, series_id, map, round_num) "
                        "VALUES (?, ?, ?, 'ascent', 3)", [r, game, game])
            con.execute("INSERT INTO team_rounds VALUES (?, 'A', 'ATK', 0, ?)",
                        [r, "force" if late else "full"])
            con.execute("INSERT INTO player_rounds (round_id, player_id, team_id, agent, weapon) "
                        "VALUES (?, ?, 'A', 'jett', 'Vandal')", [r, "q" if late else "p"])
            con.execute("INSERT INTO events (id, round_id, type, player_id, timestamp_ms) "
                        "VALUES (?, ?, 'kill', 'p', ?)", [f"k{m}", r, 60_000 if late else 20_000])
            con.execute("INSERT INTO events (id, round_id, type, player_id, timestamp_ms) "
                        "VALUES (?, ?, 'plant', 'p', ?)", [f"s{m}", r, 80_000 if late else 40_000])
    found = TestClient(app).get("/drift", params={"team_id": "A"}).json()
    assert found["enough"] and len(found["matches"]) == 14 and found["latest"] == "2026-03-14"
    [shift] = found["shifts"]
    assert shift["index"] == 9
    assert {m["habit"] for m in shift["moves"]} == {"Force buys", "First kill, attack", "Spike plant"}
    assert shift["joined"] == ["new"] and shift["left"] == ["old"]
    assert shift["new_patches"] == ["11.0"]
