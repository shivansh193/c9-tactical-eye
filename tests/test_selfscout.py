from collections import Counter

import duckdb
import pytest
from fastapi.testclient import TestClient

from tacticaleye_api.areas import sites
from tacticaleye_api.main import app
from tacticaleye_api.selfscout import concentration, shifted
from tacticaleye_pipeline.db import init_db


def test_concentration_is_the_chance_two_rounds_match():
    assert concentration(Counter(A=10)) == 1
    assert concentration(Counter(A=2, B=2)) == pytest.approx(4 / 12)


def test_change_needs_evidence_and_size():
    assert shifted((2, 40), (15, 30)) > 0.1
    assert shifted((2, 40), (5, 11)) is None  # too few recent rounds
    assert shifted((20, 40), (17, 30)) is None  # noise
    assert shifted((2, 40), (15, 30), min_z=10) is None


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Nine teams on Ascent. 'me' always plants A; the others split their plants."""
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    init_db()
    centres = sites("Ascent")
    teams = ["me", *(f"t{i}" for i in range(8))]
    with duckdb.connect(str(path)) as con:
        for t, team in enumerate(teams):
            for m in range(7):  # me: two older maps, then the last five
                game = f"{team}-{m}"
                con.execute("INSERT INTO series VALUES (?, 'e', 'st', ?)",
                            [game, f"2026-03-{m + 1:02d}"])
                con.execute("INSERT INTO games (id, series_id, map, valid) "
                            "VALUES (?, ?, 'ascent', true)", [game, game])
                for n in range(6):
                    r = f"{game}-{n + 3}"
                    con.execute(
                        "INSERT INTO rounds (id, game_id, series_id, map, round_num, "
                        "winner_team_id) VALUES (?, ?, ?, 'ascent', ?, ?)",
                        [r, game, game, n + 3, team if n < 3 else "other"])
                    con.execute("INSERT INTO team_rounds VALUES (?, ?, 'ATK', 0, 'full')",
                                [r, team])
                    con.execute("INSERT INTO player_rounds (round_id, player_id, team_id, weapon) "
                                "VALUES (?, ?, ?, 'Vandal')", [r, f"p{t}", team])
                    site = "A" if team == "me" or n % 2 else "B"
                    con.execute("INSERT INTO events (id, round_id, type, player_id, x, y) "
                                "VALUES (?, ?, 'plant', ?, ?, ?)",
                                [f"e{r}", r, f"p{t}", *centres[site]])
    return TestClient(app)


def test_the_predictable_team_stands_out(client):
    found = client.get("/self-scout", params={"map": "Ascent", "team_id": "me"}).json()
    site = next(c for c in found["choices"] if c["kind"] == "site")
    assert (site["percentile"], site["teams"], site["trials"]) == (94, 9, 42)
    assert site["options"] == [{"name": "A", "hits": 42, "share": 1.0, "wins": 21,
                                "field_share": 0.5}]
    assert found["maps"] == 7 and found["changes"] == []
    assert found["score"] is None or 0 <= found["score"] <= 100


def test_needs_a_team(client):
    assert client.get("/self-scout", params={"map": "Ascent"}).status_code == 422
