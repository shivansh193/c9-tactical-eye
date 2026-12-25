import io
import uuid
from datetime import datetime
from pathlib import Path

import duckdb
import pytest
import zstandard
from fastapi.testclient import TestClient

from tacticaleye_api import uploads
from tacticaleye_api.main import app
from tacticaleye_pipeline import sample
from tacticaleye_pipeline.db import init_db
from tacticaleye_pipeline.importer import (BadMatchFile, DuplicateMatch, import_match,
                                           parse_match)


def feed(series_id: str = "sample-t1") -> bytes:
    return sample.sample_feed(series_id, "Northwind", "Nightjar", "Ascent",
                              datetime(2026, 3, 1, 15), seed=series_id)


@pytest.fixture
def base(tmp_path, monkeypatch):
    path = init_db(tmp_path / "base.duckdb")
    with duckdb.connect(str(path)) as con:
        import_match(con, io.BytesIO(feed()), event=sample.EVENT)
    monkeypatch.setenv("TACTICALEYE_DB", str(path))
    monkeypatch.setenv("TACTICALEYE_SANDBOXES", str(tmp_path / "sandboxes"))
    return path


def test_feed_parses_into_complete_rounds():
    series, teams, players, rows = parse_match(io.BytesIO(feed()))
    assert series["id"] == "sample-t1"
    assert sorted(teams.values()) == ["Nightjar", "Northwind"]
    assert len(players) == 10
    assert len(rows["rounds"]) >= 13
    assert len(rows["player_rounds"]) == 10 * len(rows["rounds"])
    assert all(r["winner_team_id"] for r in rows["rounds"])
    kills = sum(r["kills"] for r in rows["player_rounds"])
    assert kills == sum(e["type"] == "kill" for e in rows["events"])


def test_import_refuses_duplicates_and_oversized_files(base):
    with duckdb.connect(str(base)) as con:
        with pytest.raises(DuplicateMatch):
            import_match(con, io.BytesIO(feed()))
        with pytest.raises(BadMatchFile):
            import_match(con, io.BytesIO(feed("sample-t2")), max_bytes=1000)
        with pytest.raises(BadMatchFile):
            import_match(con, io.BytesIO(zstandard.compress(b'{"nonsense": 1}')))
        assert con.execute("SELECT count(*) FROM series").fetchone()[0] == 1


def test_uploads_are_off_unless_enabled(base, monkeypatch):
    monkeypatch.delenv("TACTICALEYE_UPLOADS", raising=False)
    client = TestClient(app)
    response = client.post("/matches", content=feed("sample-t2"),
                           headers={"X-Sandbox": str(uuid.uuid4())})
    assert response.status_code == 403


def test_a_visitor_only_changes_their_own_copy(base, monkeypatch):
    monkeypatch.setenv("TACTICALEYE_UPLOADS", "sandbox")
    client = TestClient(app)
    mine = {"X-Sandbox": str(uuid.uuid4())}
    other = {"X-Sandbox": str(uuid.uuid4())}
    added = client.post("/matches", content=feed("sample-t2"), headers=mine)
    assert added.status_code == 200 and added.json()["maps"] == ["Ascent"]
    assert client.get("/uploads", headers=mine).json()["added"] == 1
    assert client.get("/uploads", headers=other).json()["matches"] == 1
    assert client.delete("/sandbox", headers=mine).json()["matches"] == 1


def test_uploads_need_a_well_formed_header(base, monkeypatch):
    monkeypatch.setenv("TACTICALEYE_UPLOADS", "local")
    client = TestClient(app)
    assert client.post("/matches", content=feed("sample-t2")).status_code == 422
    bad = {"X-Sandbox": "../../etc/passwd"}
    assert client.post("/matches", content=feed("sample-t2"), headers=bad).status_code == 422
    good = {"X-Sandbox": str(uuid.uuid4())}
    assert client.post("/matches", content=feed("sample-t2"), headers=good).status_code == 200
    assert client.get("/uploads").json()["matches"] == 2


class FakeS3:
    """The four calls uploads.py makes, kept in a dictionary."""

    def __init__(self):
        self.objects = {}

    def head_object(self, Bucket, Key):
        from botocore.exceptions import ClientError

        if Key not in self.objects:
            raise ClientError({"ResponseMetadata": {"HTTPStatusCode": 404}}, "HeadObject")
        return {"ETag": str(hash(self.objects[Key]))}

    def upload_file(self, path, bucket, key):
        self.objects[key] = Path(path).read_bytes()

    def download_file(self, bucket, key, path):
        Path(path).write_bytes(self.objects[key])

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)


def test_copies_in_s3_follow_the_visitor_between_instances(base, tmp_path, monkeypatch):
    pytest.importorskip("botocore")
    s3 = FakeS3()
    monkeypatch.setattr(uploads, "_s3", lambda: s3)
    monkeypatch.setenv("TACTICALEYE_BUCKET", "test")
    monkeypatch.setenv("TACTICALEYE_UPLOADS", "sandbox")
    client = TestClient(app)
    mine = {"X-Sandbox": str(uuid.uuid4())}
    for number, series_id in enumerate(["sample-t2", "sample-t3"], 2):
        # A different instance has its own empty disk.
        monkeypatch.setenv("TACTICALEYE_SANDBOXES", str(tmp_path / series_id))
        assert client.post("/matches", content=feed(series_id), headers=mine).status_code == 200
        assert client.get("/uploads", headers=mine).json()["matches"] == number
    assert client.delete("/sandbox", headers=mine).json()["matches"] == 1
    monkeypatch.setenv("TACTICALEYE_SANDBOXES", str(tmp_path / "sample-t2"))
    assert client.get("/uploads", headers=mine).json()["matches"] == 1
