"""Recurring ability cast spots for one team (PRD F3)."""

from collections import Counter, defaultdict
from math import ceil

import duckdb
import numpy as np
from pydantic import BaseModel, Field

from .areas import area_of
from .heatmap import Filters, player_round_filter
from .maps import to_image
from .stats import wilson

# The PRD suggests 5 m, but that chains casts along walls into spots 30 m wide.
EPS_CM = 300
MIN_CASTS = 3
MIN_FRACTION = 0.04  # a spot also needs this share of the ability's casts
MIN_ROUNDS = 12  # PRD evidence gate


class Cluster(BaseModel):
    agent: str
    ability: str
    slot: str | None
    side: str
    x: float
    y: float
    casts: int
    rounds: int  # rounds with at least one cast from this spot
    agent_rounds: int  # rounds the team had this agent on this side
    share: float
    low: float
    high: float
    enough_data: bool
    median_seconds: float  # after buy time ends; negative means during it
    by_buy: dict[str, int]
    area: str
    round_ids: set[str] = Field(exclude=True)  # for the anti-strat engine


def utility_clusters(db: duckdb.DuckDBPyConnection, f: Filters) -> list[Cluster]:
    from sklearn.cluster import DBSCAN  # slow to load, so only when needed
    where, params = player_round_filter(f)
    joins = """
        JOIN games g ON g.id = r.game_id
        JOIN series s ON s.id = r.series_id
        JOIN team_rounds t ON t.round_id = r.id AND t.team_id = p.team_id
    """
    played = dict(((agent, side), count) for agent, side, count in db.execute(
        f"SELECT p.agent, t.side, count(DISTINCT r.id) FROM player_rounds p "
        f"JOIN rounds r ON r.id = p.round_id {joins} WHERE {' AND '.join(where)} "
        "GROUP BY p.agent, t.side", params).fetchall())
    rows = db.execute(
        f"SELECT p.agent, a.ability, t.side, a.ability_slot, a.cast_x, a.cast_y, r.id, "
        f"t.buy_type, a.cast_timestamp_ms "
        f"FROM events e JOIN abilities a ON a.event_id = e.id "
        f"JOIN rounds r ON r.id = e.round_id "
        f"JOIN player_rounds p ON p.round_id = r.id AND p.player_id = e.player_id {joins} "
        f"WHERE a.cast_x IS NOT NULL AND {' AND '.join(where)} ORDER BY e.id", params).fetchall()

    groups: dict[tuple, list] = defaultdict(list)
    for row in rows:
        groups[row[:3]].append(row[3:])

    clusters = []
    for (agent, ability, side), casts in groups.items():
        points = np.array([(c[1], c[2]) for c in casts])
        min_samples = max(MIN_CASTS, ceil(MIN_FRACTION * len(casts)))
        labels = DBSCAN(eps=EPS_CM, min_samples=min_samples).fit_predict(points)
        agent_rounds = played.get((agent, side), 0)
        for label in range(labels.max() + 1):
            members = [c for c, found in zip(casts, labels) if found == label]
            centre = points[labels == label].mean(axis=0)
            rounds = {c[3]: c[4] for c in members}
            u, v = to_image(f.map.title(), *centre)
            low, high = wilson(len(rounds), agent_rounds)
            clusters.append(Cluster(
                agent=agent, ability=ability, side=side,
                slot=next((c[0] for c in members if c[0]), None),
                x=round(float(u), 4), y=round(float(v), 4),
                casts=len(members), rounds=len(rounds), agent_rounds=agent_rounds,
                share=len(rounds) / agent_rounds, low=low, high=high,
                enough_data=agent_rounds >= MIN_ROUNDS,
                median_seconds=round(float(np.median([c[5] for c in members])) / 1000, 1),
                by_buy=dict(Counter(rounds.values())),
                area=area_of(f.map.title(), *centre), round_ids=set(rounds),
            ))
    # Lower confidence bound first: a habit seen often beats 3 out of 3.
    return sorted(clusters, key=lambda c: (c.enough_data, c.low), reverse=True)
