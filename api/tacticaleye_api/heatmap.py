"""Binned positions for heatmaps. Only aggregates leave the API (data licence)."""

from datetime import date
from typing import Literal

import duckdb
from pydantic import BaseModel

from .maps import to_image

Layer = Literal["kills", "deaths", "first_kills", "plants", "abilities"]
CELL = 200  # centimetres

# Per layer: rows, the acting player, and the position to plot.
_SOURCES: dict[str, tuple[str, str, str, str]] = {
    "kills": ("events e", "e.player_id", "e.x", "e.y"),
    "deaths": ("events e", "e.victim_id", "e.victim_x", "e.victim_y"),
    "first_kills": ("events e", "e.player_id", "e.x", "e.y"),
    "plants": ("events e", "e.player_id", "e.x", "e.y"),
    "abilities": ("events e JOIN abilities a ON a.event_id = e.id",
                  "e.player_id", "a.cast_x", "a.cast_y"),
}
_WHERE = {
    "kills": "e.type = 'kill'",
    "deaths": "e.type = 'kill'",
    "first_kills": "e.type = 'kill' AND p.first_kill",
    "plants": "e.type = 'plant'",
    "abilities": "e.type = 'ability_cast'",
}


class Filters(BaseModel):
    map: str
    layer: Layer = "kills"
    team_id: str | None = None
    player_id: str | None = None
    agent: str | None = None
    side: Literal["ATK", "DEF"] | None = None
    buy_type: Literal["full", "force", "eco", "bonus"] | None = None
    since: date | None = None
    until: date | None = None


class Heatmap(BaseModel):
    cells: list[tuple[float, float, int]]  # image x, image y (0 to 1), count
    events: int
    rounds: int
    maps: int


def player_round_filter(f: Filters) -> tuple[list[str], dict]:
    """WHERE clauses over rounds r, games g, series s, player_rounds p, team_rounds t."""
    where = ["g.valid", "lower(g.map) = lower($map)"]
    params: dict = {"map": f.map}
    for value, column, name in (
        (f.team_id, "p.team_id", "team"), (f.player_id, "p.player_id", "player"),
        (f.agent, "p.agent", "agent"), (f.side, "t.side", "side"),
        (f.buy_type, "t.buy_type", "buy"),
    ):
        if value:
            where.append(f"{column} = ${name}")
            params[name] = value
    if f.since:
        where.append("s.played_at >= $since")
        params["since"] = f.since
    if f.until:
        where.append("s.played_at < $until + INTERVAL 1 DAY")
        params["until"] = f.until
    return where, params


def heatmap(db: duckdb.DuckDBPyConnection, f: Filters) -> Heatmap:
    source, actor, x, y = _SOURCES[f.layer]
    clauses, params = player_round_filter(f)
    where = [_WHERE[f.layer], f"{x} IS NOT NULL", *clauses]

    matching = f"""
        SELECT {x} AS x, {y} AS y, r.id AS round_id, r.game_id
        FROM {source}
        JOIN rounds r ON r.id = e.round_id
        JOIN games g ON g.id = r.game_id
        JOIN series s ON s.id = r.series_id
        JOIN player_rounds p ON p.round_id = r.id AND p.player_id = {actor}
        JOIN team_rounds t ON t.round_id = r.id AND t.team_id = p.team_id
        WHERE {" AND ".join(where)}
    """
    events, rounds, maps = db.execute(
        f"SELECT count(*), count(DISTINCT round_id), count(DISTINCT game_id) FROM ({matching})",
        params).fetchone()
    cells = db.execute(
        f"SELECT floor(x / {CELL}) AS cx, floor(y / {CELL}) AS cy, count(*) "
        f"FROM ({matching}) GROUP BY cx, cy ORDER BY cx, cy", params).fetchall()
    points = []
    for cx, cy, count in cells:
        u, v = to_image(f.map.title(), (cx + 0.5) * CELL, (cy + 0.5) * CELL)
        if 0 <= u <= 1 and 0 <= v <= 1:
            points.append((round(u, 4), round(v, 4), count))
    return Heatmap(cells=points, events=events, rounds=rounds, maps=maps)
