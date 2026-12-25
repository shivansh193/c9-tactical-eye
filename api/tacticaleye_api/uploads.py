"""Adding matches while the app is running.

TACTICALEYE_UPLOADS chooses who may:
  off      nobody (default)
  local    matches go into the database itself; for your own machine
  sandbox  each visitor gets a private copy, so a public site never changes
           what other people see
"""

import asyncio
import io
import os
import random
import shutil
import threading
import uuid
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Annotated

import duckdb
from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel

from tacticaleye_pipeline import sample
from tacticaleye_pipeline.config import db_path
from tacticaleye_pipeline.importer import BadMatchFile, DuplicateMatch, import_match

MODES = ("off", "local", "sandbox")
# (compressed upload, unpacked) limits
LIMITS = {"local": (200 * 1024**2, 2 * 1024**3), "sandbox": (3 * 1024**2, 40 * 1024**2)}
MAX_SANDBOXES = 40
MAX_ADDED = 25  # matches one visitor can add before resetting

router = APIRouter()
_writing = threading.Lock()

Sandbox = Annotated[str | None, Header(alias="X-Sandbox")]


def mode() -> str:
    value = os.environ.get("TACTICALEYE_UPLOADS", "off")
    return value if value in MODES else "off"


def _sandbox_dir() -> Path:
    return Path(os.environ.get("TACTICALEYE_SANDBOXES", db_path().parent / "sandboxes"))


def _sandbox_path(sandbox: str) -> Path:
    try:
        name = str(uuid.UUID(sandbox))  # never build a path from raw input
    except ValueError:
        raise HTTPException(422, "X-Sandbox must be a UUID") from None
    return _sandbox_dir() / f"{name}.duckdb"


# A serverless host runs many instances that share no disk, so with a bucket set
# the visitor's copy lives in S3 and the local file is only a cache of it.
def _bucket() -> str | None:
    return os.environ.get("TACTICALEYE_BUCKET")


def _s3():
    import boto3  # only needed when hosted

    return boto3.client("s3")


def _has_copy(own: Path) -> bool:
    """Whether this visitor has their own copy, fetched and current if remote."""
    if not _bucket():
        return own.exists()
    from botocore.exceptions import ClientError

    s3, key, marker = _s3(), f"sandboxes/{own.name}", own.with_suffix(".etag")
    try:
        etag = s3.head_object(Bucket=_bucket(), Key=key)["ETag"]
    except ClientError as error:
        if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
            raise
        own.unlink(missing_ok=True)  # reset elsewhere
        return False
    if not (own.exists() and marker.exists() and marker.read_text() == etag):
        own.parent.mkdir(parents=True, exist_ok=True)
        s3.download_file(_bucket(), key, str(own))
        marker.write_text(etag)
    return True


def _save_copy(own: Path) -> None:
    if _bucket():
        s3, key = _s3(), f"sandboxes/{own.name}"
        s3.upload_file(str(own), _bucket(), key)
        own.with_suffix(".etag").write_text(s3.head_object(Bucket=_bucket(), Key=key)["ETag"])


def _drop_copy(own: Path) -> None:
    if _bucket():
        _s3().delete_object(Bucket=_bucket(), Key=f"sandboxes/{own.name}")
    own.unlink(missing_ok=True)


def connect(sandbox: str | None) -> duckdb.DuckDBPyConnection:
    """The database this request should read."""
    if mode() == "sandbox" and sandbox:
        own = _sandbox_path(sandbox)
        if _has_copy(own):
            return duckdb.connect(str(own))
    path = db_path()
    if not path.exists():
        raise HTTPException(503, "Database not initialised. Run the pipeline first.")
    # DuckDB wants every open connection to a file configured alike, so local
    # mode, which writes, opens read-write throughout.
    return duckdb.connect(str(path), read_only=mode() != "local")


def _writable(sandbox: str | None) -> Path:
    """The database an import should write, created for a new visitor."""
    if mode() == "off":
        raise HTTPException(403, "Uploads are turned off on this server.")
    # Required in local mode too: a custom header stops other websites from
    # posting to a server on your machine without a CORS preflight.
    if not sandbox:
        raise HTTPException(422, "X-Sandbox header is required")
    own = _sandbox_path(sandbox)
    if mode() == "local":
        return db_path()
    if not _has_copy(own):
        own.parent.mkdir(parents=True, exist_ok=True)
        others = sorted(own.parent.glob("*.duckdb"), key=lambda p: p.stat().st_mtime)
        for old in others[: max(0, len(others) - MAX_SANDBOXES + 1)]:
            old.unlink(missing_ok=True)
        # Rename into place so that no request ever reads a half-copied file.
        copying = own.with_suffix(".copying")
        shutil.copyfile(db_path(), copying)
        copying.replace(own)
    return own


def _is_sample(con: duckdb.DuckDBPyConnection) -> bool:
    return con.execute("SELECT 1 FROM series WHERE event = ? LIMIT 1",
                       [sample.EVENT]).fetchone() is not None


class Status(BaseModel):
    mode: str
    sample: bool  # the matches are invented
    matches: int
    added: int  # matches this visitor added (sandbox mode)
    max_bytes: int
    reports: bool  # written scouting reports are available
    maps: list[str]  # maps with at least one match


class Added(BaseModel):
    series_id: str
    date: str
    teams: list[str]
    maps: list[str]
    rounds: int


@router.get("/uploads")
def status(x_sandbox: Sandbox = None) -> Status:
    con = connect(x_sandbox)
    try:
        matches = con.execute("SELECT count(*) FROM series").fetchone()[0]
        added = 0
        if mode() == "sandbox" and x_sandbox and _has_copy(_sandbox_path(x_sandbox)):
            with duckdb.connect(str(db_path()), read_only=True) as base:
                added = matches - base.execute("SELECT count(*) FROM series").fetchone()[0]
        maps = [r[0].title() for r in con.execute("SELECT DISTINCT map FROM games").fetchall()]
        return Status(mode=mode(), sample=_is_sample(con), matches=matches, added=added,
                      max_bytes=LIMITS.get(mode(), (0, 0))[0],
                      reports=bool(os.environ.get("TACTICALEYE_REPORT_MODEL")), maps=sorted(maps))
    finally:
        con.close()


def _add(data: bytes, sandbox: str | None, event: str) -> Added:
    with _writing:
        # Counted before the copy is made: looking for a copy that has not been
        # saved to S3 yet would discard it.
        if mode() == "sandbox" and sandbox and status(sandbox).added >= MAX_ADDED:
            raise HTTPException(429, "Match limit reached. Reset to start again.")
        path = _writable(sandbox)
        with duckdb.connect(str(path)) as con:
            try:
                added = Added(**import_match(con, io.BytesIO(data),
                                             max_bytes=LIMITS[mode()][1], event=event))
            except DuplicateMatch as error:
                raise HTTPException(409, str(error)) from None
            except BadMatchFile as error:
                raise HTTPException(422, str(error)) from None
        if mode() == "sandbox":
            _save_copy(path)  # after closing, so the file is complete
        return added


@router.post("/matches")
async def upload_match(request: Request, x_sandbox: Sandbox = None) -> Added:
    """The request body is the feed file itself."""
    if mode() == "off":
        raise HTTPException(403, "Uploads are turned off on this server.")
    limit, data = LIMITS[mode()][0], bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise HTTPException(413, f"File is larger than {limit // 1024**2} MB.")
    return await asyncio.to_thread(_add, bytes(data), x_sandbox, "Uploaded")


def _new_sample_match(con: duckdb.DuckDBPyConnection, map_name: str | None) -> bytes:
    """A fresh invented match, dated after everything loaded so far.

    It is played on the map asked for, so the change shows on the view that asked.
    """
    if not _is_sample(con):
        raise HTTPException(409, "Invented matches are only offered on the sample data.")
    latest = con.execute("SELECT max(played_at) FROM series").fetchone()[0]
    day = datetime.combine(latest.date() + timedelta(days=1), time(15))
    series_id = f"sample-new-{uuid.uuid4().hex[:10]}"
    rng = random.Random(series_id)
    opponent = rng.choice([t for t in sample.TEAMS if t != sample.CHANGING_TEAM])
    return sample.sample_feed(series_id, sample.CHANGING_TEAM, opponent,
                              map_name if map_name in sample.MAPS else rng.choice(sample.MAPS), day, seed=series_id, changed=True)


@router.get("/matches/sample-file")
def sample_file(map: str | None = None, x_sandbox: Sandbox = None) -> Response:
    """An invented match to download and upload."""
    con = connect(x_sandbox)
    try:
        data = _new_sample_match(con, map)
    finally:
        con.close()
    return Response(data, media_type="application/zstd", headers={
        "Content-Disposition": 'attachment; filename="invented-match.jsonl.zst"'})


@router.post("/matches/sample")
def play_sample_match(map: str | None = None, x_sandbox: Sandbox = None) -> Added:
    con = connect(x_sandbox)
    try:
        data = _new_sample_match(con, map)
    finally:
        con.close()
    return _add(data, x_sandbox, sample.EVENT)


@router.delete("/sandbox")
def reset(x_sandbox: Sandbox = None) -> Status:
    """Throw away this visitor's added matches."""
    if mode() != "sandbox" or not x_sandbox:
        raise HTTPException(409, "There is nothing to reset.")
    with _writing:
        _drop_copy(_sandbox_path(x_sandbox))
    return status(x_sandbox)
