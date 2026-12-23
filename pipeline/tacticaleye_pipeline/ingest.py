"""Load the VALORANT hackathon data into a fresh DuckDB file.

    python -m tacticaleye_pipeline.ingest [--limit N]

The database holds licensed data: keep it out of Git and off public hosts.
"""

import argparse
import csv
import io
import multiprocessing as mp
import os
import time
from pathlib import Path

import duckdb
import orjson
import pyarrow as pa
import zstandard

from .config import data_dir, db_path
from .db import init_db
from .feed import parse_series


def read_jsonl_zst(path: Path):
    with open(path, "rb") as raw:
        for line in io.BufferedReader(zstandard.ZstdDecompressor().stream_reader(raw), 1 << 20):
            yield orjson.loads(line)


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_series(row: dict) -> tuple[str, dict | str]:
    """Worker: parse one series. Returns the error text instead of rows on failure."""
    root, series_id = data_dir(), row["series_id"]
    try:
        casts = {}
        if row["ability_supplement"]:
            casts = {c["grid_event_id"]: c
                     for c in read_jsonl_zst(root / row["ability_supplement"]) if c["in_grid"]}
        return series_id, parse_series(series_id, read_jsonl_zst(root / row["file"]), casts)
    except Exception as error:  # report every bad file, not just the first
        return series_id, f"{type(error).__name__}: {error}"


def insert(con: duckdb.DuckDBPyConnection, table: str, rows: list[dict]) -> None:
    if not rows:
        return
    # Explicit columns: an all-null column in one batch must not change its type.
    columns = {name: [r[name] for r in rows] for name in rows[0]}
    con.register("batch", pa.table(columns))
    con.execute(f"INSERT INTO {table} BY NAME SELECT * FROM batch")
    con.unregister("batch")


def load_lookups(con, root: Path, index: list[dict]) -> dict[str, bool]:
    meta = root / "meta"
    val = lambda name: [r for r in read_csv(meta / name) if r["title"] == "val"]
    insert(con, "teams", [{"id": r["team_id"], "name": r["name"]} for r in val("teams.csv")])
    insert(con, "players", [{"id": r["player_id"], "name": r["name"],
                             "team_id": r["latest_team_id"] or None} for r in val("players.csv")])
    insert(con, "series", [{"id": r["series_id"], "event": r["event"], "stage": r["stage"],
                            "played_at": r["scheduled_start"].rstrip("Z")} for r in index])
    return {r["game_id"]: r["session_valid"] == "True" for r in val("games.csv")}


def main() -> None:
    args = argparse.ArgumentParser()
    args.add_argument("--limit", type=int, help="load only the first N series")
    args.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 4))
    options = args.parse_args()

    root = data_dir()
    if not (root / "val" / "series.csv").exists():
        raise SystemExit(f"No data at {root}. Clone the data repo or set STL_DATA_DIR.")
    index = read_csv(root / "val" / "series.csv")[: options.limit]

    target = db_path()
    building = target.with_name(target.stem + ".building.duckdb")
    building.unlink(missing_ok=True)
    init_db(building)

    started, failed = time.time(), []
    with duckdb.connect(str(building)) as con, mp.Pool(options.workers) as pool:
        valid = load_lookups(con, root, index)
        for done, (series_id, result) in enumerate(pool.imap_unordered(load_series, index), 1):
            if isinstance(result, str):
                failed.append(f"{series_id}: {result}")
                continue
            for game in result["games"]:
                game["valid"] = valid.get(game["id"], False)
            con.execute("BEGIN")
            for table, rows in result.items():
                insert(con, table, rows)
            con.execute("COMMIT")
            if done % 100 == 0:
                print(f"{done}/{len(index)} series", flush=True)

    if failed:
        print(f"{len(failed)} series failed; database left at {building}")
        raise SystemExit("\n".join(failed[:20]))
    building.replace(target)
    print(f"Loaded {len(index)} series into {target} in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
