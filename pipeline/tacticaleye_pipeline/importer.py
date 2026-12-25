"""Add one match feed to an existing database.

The file is the same event feed ingest.py reads (JSON lines, optionally zstd).
Team and player names come from the feed itself, so no index files are needed.

    python -m tacticaleye_pipeline.importer path/to/events.jsonl.zst
"""

import argparse
import io
import itertools
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import BinaryIO

import duckdb
import orjson
import zstandard

from .config import db_path
from .feed import parse_series
from .ingest import insert

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
MAX_BYTES = 2 * 1024**3  # decompressed
MAX_NAME = 40


class BadMatchFile(ValueError):
    pass


class DuplicateMatch(ValueError):
    pass


def read_feed(source: BinaryIO, max_bytes: int) -> Iterator[dict]:
    """Yield envelopes, refusing files that unpack to more than max_bytes."""
    head = source.read(4)
    source.seek(0)
    stream = zstandard.ZstdDecompressor().stream_reader(source) if head == ZSTD_MAGIC else source
    size, rest = 0, b""
    while chunk := stream.read(1 << 20):
        size += len(chunk)
        if size > max_bytes:
            raise BadMatchFile("The file is too large once unpacked.")
        *lines, rest = (rest + chunk).split(b"\n")
        for line in lines:
            if line.strip():
                yield orjson.loads(line)
    if rest.strip():
        yield orjson.loads(rest)


def _clean(value: object) -> str:
    return "".join(c for c in str(value) if c.isprintable())[:MAX_NAME]


def _note_names(envelope: dict, teams: dict, players: dict) -> None:
    for event in envelope["events"]:
        for game in (event.get("seriesState") or {}).get("games", [])[-1:]:
            for team in game.get("teams", []):
                teams.setdefault(str(team["id"]), _clean(team.get("name") or team["id"]))
                for player in team.get("players", []):
                    players.setdefault(str(player["id"]),
                                       (_clean(player.get("name") or player["id"]), str(team["id"])))


def parse_match(source: BinaryIO, max_bytes: int = MAX_BYTES):
    """Return (series row, team names, players, table rows) for one feed."""
    teams: dict[str, str] = {}
    players: dict[str, tuple[str, str]] = {}
    try:
        envelopes = read_feed(source, max_bytes)
        first = next(envelopes)
        series_id = _clean(first["seriesId"])
        played_at = datetime.fromisoformat(first["occurredAt"].replace("Z", "+00:00"))

        def noted():
            for envelope in itertools.chain([first], envelopes):
                _note_names(envelope, teams, players)
                yield envelope

        rows = parse_series(series_id, noted(), {})
    except BadMatchFile:
        raise
    except Exception as error:
        raise BadMatchFile("This is not a readable match feed.") from error
    if not rows["rounds"]:
        raise BadMatchFile("The file has no finished rounds.")
    series = {"id": series_id, "event": "Uploaded", "stage": None,
              "played_at": played_at.replace(tzinfo=None)}
    return series, teams, players, rows


def import_match(con: duckdb.DuckDBPyConnection, source: BinaryIO, *,
                 max_bytes: int = MAX_BYTES, event: str = "Uploaded") -> dict:
    """Load one match in a single transaction and say what was added."""
    from tacticaleye_api.maps import MAPS  # only maps the app can draw

    series, teams, players, rows = parse_match(source, max_bytes)
    known = {m.lower() for m in MAPS}
    if unknown := {g["map"] for g in rows["games"] if g["map"].lower() not in known}:
        raise BadMatchFile(f"Unknown map: {_clean(sorted(unknown)[0])}")
    if con.execute("SELECT 1 FROM series WHERE id = ?", [series["id"]]).fetchone():
        raise DuplicateMatch("This match is already loaded.")
    series["event"] = event
    for game in rows["games"]:
        game["valid"] = True

    con.execute("BEGIN")
    try:
        insert(con, "series", [series])
        for team_id, name in teams.items():
            con.execute("INSERT OR IGNORE INTO teams VALUES (?, ?)", [team_id, name])
        for player_id, (name, team_id) in players.items():
            con.execute("INSERT OR IGNORE INTO players VALUES (?, ?, ?)",
                        [player_id, name, team_id])
        for table, batch in rows.items():
            insert(con, table, batch)
        con.execute("COMMIT")
    except duckdb.Error as error:
        con.execute("ROLLBACK")
        raise BadMatchFile("The match data is inconsistent or overlaps another match.") from error

    return {
        "series_id": series["id"],
        "date": series["played_at"].date().isoformat(),
        "teams": sorted(teams.values()),
        "maps": [g["map"].title() for g in rows["games"]],
        "rounds": len(rows["rounds"]),
    }


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("files", nargs="+", type=Path)
    with duckdb.connect(str(db_path())) as con:
        for path in args.parse_args().files:
            with io.BytesIO(path.read_bytes()) as source:
                try:
                    added = import_match(con, source)
                except (BadMatchFile, DuplicateMatch) as error:
                    raise SystemExit(f"{path.name}: {error}")
            print(f"{path.name}: added {added['rounds']} rounds on {', '.join(added['maps'])}")


if __name__ == "__main__":
    main()
