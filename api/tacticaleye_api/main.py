from collections.abc import Iterator

import duckdb
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from tacticaleye_pipeline.config import db_path

MAPS = [
    "Ascent", "Bind", "Haven", "Split", "Icebox", "Breeze", "Fracture",
    "Pearl", "Lotus", "Sunset", "Abyss", "Summit", "Corrode",
]

app = FastAPI(title="C9 TacticalEye API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["GET"],
)


class Health(BaseModel):
    status: str
    database: bool


class Team(BaseModel):
    id: str
    name: str


class Player(BaseModel):
    id: str
    name: str
    team_id: str | None


def get_db() -> Iterator[duckdb.DuckDBPyConnection]:
    path = db_path()
    if not path.exists():
        raise HTTPException(503, "Database not initialised. Run the pipeline first.")
    # Opened per request so the pipeline can take the write lock between requests.
    con = duckdb.connect(str(path), read_only=True)
    try:
        yield con
    finally:
        con.close()


@app.get("/health")
def health() -> Health:
    return Health(status="ok", database=db_path().exists())


@app.get("/maps")
def maps() -> list[str]:
    return MAPS


@app.get("/teams")
def teams(db: duckdb.DuckDBPyConnection = Depends(get_db)) -> list[Team]:
    rows = db.execute("SELECT id, name FROM teams ORDER BY name").fetchall()
    return [Team(id=r[0], name=r[1]) for r in rows]


@app.get("/players")
def players(
    team_id: str | None = None,
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> list[Player]:
    rows = db.execute(
        "SELECT id, name, team_id FROM players "
        "WHERE $team IS NULL OR team_id = $team ORDER BY name",
        {"team": team_id},
    ).fetchall()
    return [Player(id=r[0], name=r[1], team_id=r[2]) for r in rows]
