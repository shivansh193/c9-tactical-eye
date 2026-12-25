import os
from collections.abc import Iterator
from typing import Annotated

import duckdb
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from tacticaleye_pipeline.config import db_path

from . import reports, uploads
from .antistrat import Tendency, anti_strat
from .drift import Drift, drift
from .executes import Library, executes
from .heatmap import Filters, Heatmap, heatmap
from .maps import MAPS, image_url
from .predict import Plan, Prediction, RoundState, model_report, predict_round, round_plan
from .selfscout import SelfScout, self_scout
from .operators import Operator, Profile, operator_profile, operators
from .utility import Cluster, utility_clusters

app = FastAPI(title="C9 TacticalEye API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["X-Sandbox", "Content-Type"],
)
app.include_router(uploads.router)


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


def get_db(x_sandbox: uploads.Sandbox = None) -> Iterator[duckdb.DuckDBPyConnection]:
    # Opened per request so an import can take the write lock between requests.
    con = uploads.connect(x_sandbox)
    try:
        yield con
    finally:
        con.close()


@app.get("/health")
def health() -> Health:
    return Health(status="ok", database=db_path().exists())


class MapInfo(BaseModel):
    name: str
    image: str


@app.get("/maps")
def maps() -> list[MapInfo]:
    return [MapInfo(name=name, image=image_url(name)) for name in MAPS]


@app.get("/teams")
def teams(
    map: str | None = None,
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> list[Team]:
    """All teams, or only those with rounds on a map."""
    rows = db.execute(
        "SELECT id, name FROM teams t WHERE $map IS NULL OR EXISTS ("
        "  SELECT 1 FROM rounds r WHERE lower(r.map) = lower($map)"
        "  AND t.id IN (r.atk_team_id, r.def_team_id)) ORDER BY name",
        {"map": map},
    ).fetchall()
    return [Team(id=r[0], name=r[1]) for r in rows]


@app.get("/players")
def players(
    team_id: str | None = None,
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> list[Player]:
    """Everyone who has played a round for the team, including former players."""
    rows = db.execute(
        "SELECT id, name, team_id FROM players p WHERE $team IS NULL OR EXISTS ("
        "  SELECT 1 FROM player_rounds r WHERE r.player_id = p.id AND r.team_id = $team)"
        " ORDER BY name",
        {"team": team_id},
    ).fetchall()
    return [Player(id=r[0], name=r[1], team_id=r[2]) for r in rows]


@app.get("/agents")
def agents(db: duckdb.DuckDBPyConnection = Depends(get_db)) -> list[str]:
    rows = db.execute(
        "SELECT DISTINCT agent FROM player_rounds WHERE agent IS NOT NULL ORDER BY agent"
    ).fetchall()
    return [r[0] for r in rows]


@app.get("/heatmap")
def get_heatmap(
    filters: Annotated[Filters, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Heatmap:
    if filters.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {filters.map}")
    return heatmap(db, filters)


@app.get("/utility-clusters")
def get_utility_clusters(
    filters: Annotated[Filters, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> list[Cluster]:
    if filters.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {filters.map}")
    if not filters.team_id:
        raise HTTPException(422, "team_id is required")
    return utility_clusters(db, filters)


@app.get("/operators")
def get_operators(
    filters: Annotated[Filters, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> list[Operator]:
    if filters.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {filters.map}")
    return operators(db, filters)


@app.get("/operator-profile")
def get_operator_profile(
    filters: Annotated[Filters, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Profile:
    if filters.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {filters.map}")
    if not filters.player_id:
        raise HTTPException(422, "player_id is required")
    profile = operator_profile(db, filters)
    if profile is None:
        raise HTTPException(404, "No Operator rounds for these filters")
    return profile


@app.get("/anti-strat")
def get_anti_strat(
    filters: Annotated[Filters, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> list[Tendency]:
    if filters.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {filters.map}")
    if not filters.team_id:
        raise HTTPException(422, "team_id is required")
    return anti_strat(db, filters)


@app.get("/self-scout")
def get_self_scout(
    filters: Annotated[Filters, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> SelfScout:
    if filters.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {filters.map}")
    if not filters.team_id:
        raise HTTPException(422, "team_id is required")
    return self_scout(db, filters)


@app.get("/drift")
def get_drift(
    team_id: str,
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Drift:
    return drift(db, team_id)


@app.get("/executes")
def get_executes(
    filters: Annotated[Filters, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Library:
    if filters.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {filters.map}")
    if not filters.team_id:
        raise HTTPException(422, "team_id is required")
    return executes(db, filters)


@app.get("/model")
def get_model() -> dict:
    return model_report()


@app.get("/predict-round")
def get_prediction(
    state: Annotated[RoundState, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Prediction:
    if state.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {state.map}")
    return predict_round(db, state)


@app.get("/round-plan")
def get_round_plan(
    filters: Annotated[Filters, Query()],
    db: duckdb.DuckDBPyConnection = Depends(get_db),
) -> Plan:
    if filters.map.title() not in MAPS:
        raise HTTPException(404, f"Unknown map: {filters.map}")
    if not (filters.team_id and filters.side and filters.buy_type):
        raise HTTPException(422, "team_id, side and buy_type are required")
    return round_plan(db, filters)

app.include_router(reports.router(get_db))


# A hosted build serves the exported dashboard from the same origin. Mounted
# last so it never hides an API route.
if site := os.environ.get("TACTICALEYE_SITE"):
    app.mount("/", StaticFiles(directory=site, html=True), name="site")
