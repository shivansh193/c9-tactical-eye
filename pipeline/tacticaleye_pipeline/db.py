from pathlib import Path

import duckdb

from .config import db_path

SCHEMA = Path(__file__).with_name("schema.sql")


def init_db(path: Path | None = None) -> Path:
    path = path or db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(path)) as con:
        con.execute(SCHEMA.read_text())
    return path


if __name__ == "__main__":
    print(f"Schema ready at {init_db()}")
