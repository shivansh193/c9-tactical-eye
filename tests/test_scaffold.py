import duckdb
import httpx
import pytest
from fastapi.testclient import TestClient

from tacticaleye_api.main import app
from tacticaleye_pipeline.db import init_db
from tacticaleye_pipeline.grid import CENTRAL_DATA, GridClient, GridError


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "test.duckdb"
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    return path


def test_schema_is_rerunnable(db):
    init_db()
    init_db()
    with duckdb.connect(str(db)) as con:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    assert {"series", "rounds", "player_rounds", "events", "abilities"} <= tables


def test_missing_database_returns_503(db):
    client = TestClient(app)
    assert client.get("/health").json() == {"status": "ok", "database": False}
    assert client.get("/teams").status_code == 503


def test_teams_and_player_filter(db):
    init_db()
    with duckdb.connect(str(db)) as con:
        con.execute("INSERT INTO teams VALUES ('t1', 'Alpha'), ('t2', 'Bravo')")
        con.execute("INSERT INTO players VALUES ('p1', 'one', 't1'), ('p2', 'two', 't2')")
        con.execute("INSERT INTO player_rounds (round_id, player_id, team_id) "
                    "VALUES ('r1', 'p1', 't1'), ('r1', 'p2', 't2')")
    client = TestClient(app)
    assert [t["name"] for t in client.get("/teams").json()] == ["Alpha", "Bravo"]
    assert [p["id"] for p in client.get("/players", params={"team_id": "t2"}).json()] == ["p2"]
    assert len(client.get("/players").json()) == 2


def test_grid_errors_raise_despite_http_200():
    def handler(request):
        assert request.headers["x-api-key"] == "test-key"
        return httpx.Response(200, json={"errors": [{"message": "unauthorized"}], "data": None})

    client = GridClient("test-key", transport=httpx.MockTransport(handler))
    with pytest.raises(GridError, match="unauthorized"):
        client.query(CENTRAL_DATA, "{__typename}")
