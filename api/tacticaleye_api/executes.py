"""Recurring attack patterns for one team on one map (PRD 3.1 and F7).

Each attack round becomes the team's casts, kills and deaths up to the plant.
Rounds are compared with DTW and grouped with HDBSCAN. Plants are left out of
the comparison so that "same site" stays an independent check on the groups.
"""

from collections import Counter, defaultdict

import duckdb
import numpy as np
from pydantic import BaseModel

from . import dtw
from .areas import area_of, site_of
from .heatmap import Filters
from .maps import to_image

MIN_EVENTS = 3
MAX_EVENTS = 20  # the last ones before the plant, where the execute happens
MIN_CLUSTER = 4
MIN_SAMPLES = 2
CAST, KILL, DEATH = 0, 1, 2


class Step(BaseModel):
    x: float
    y: float
    seconds: float
    kind: str
    player: str
    agent: str | None
    ability: str | None
    area: str


class Example(BaseModel):
    series_id: str
    game_number: int
    round_num: int
    date: str
    won: bool


class Execute(BaseModel):
    name: str
    site: str | None  # None when the plants are split between sites
    rounds: int
    share: float  # of the team's analysed attack rounds
    wins: int
    planted: int
    site_agreement: float | None  # share of plants at the commonest site
    median_plant_seconds: float | None
    by_buy: dict[str, int]
    last_run: str
    areas: list[tuple[str, float]]  # where its events happen, commonest first
    utility: list[tuple[str, str, int]]  # agent, ability, rounds that used it
    steps: list[Step]  # the most typical round
    examples: list[Example]


class Library(BaseModel):
    executes: list[Execute]
    attack_rounds: int
    analysed: int  # rounds with enough events to compare
    assigned: int  # rounds that fell into a pattern


def _load(db, f: Filters):
    where = ["g.valid", "lower(g.map) = lower($map)", "r.atk_team_id = $team"]
    params: dict = {"map": f.map, "team": f.team_id}
    if f.since:
        where.append("s.played_at >= $since")
        params["since"] = f.since
    if f.until:
        where.append("s.played_at < $until + INTERVAL 1 DAY")
        params["until"] = f.until
    scope = f"""
        SELECT r.id, r.round_num, r.series_id, g.game_number, s.played_at,
               r.winner_team_id = $team AS won, t.buy_type
        FROM rounds r JOIN games g ON g.id = r.game_id JOIN series s ON s.id = r.series_id
        JOIN team_rounds t ON t.round_id = r.id AND t.team_id = $team
        WHERE {" AND ".join(where)}
    """
    rounds = {
        r[0]: {"num": r[1], "series": r[2], "game": r[3], "at": r[4], "won": r[5], "buy": r[6]}
        for r in db.execute(scope + " ORDER BY s.played_at, r.id", params).fetchall()
    }
    plants = {
        r[0]: (r[1] / 1000, r[2], r[3])
        for r in db.execute(
            f"SELECT round_id, timestamp_ms, x, y FROM events WHERE type = 'plant' "
            f"AND round_id IN (SELECT id FROM ({scope}))", params).fetchall()
    }
    # Our casts and kills, plus our deaths (enemy kills, at the victim).
    rows = db.execute(f"""
        SELECT e.round_id, e.type, p.team_id = $team AS ours, e.player_id, e.victim_id,
               e.timestamp_ms / 1000.0, e.x, e.y, e.victim_x, e.victim_y,
               a.cast_x, a.cast_y, a.ability
        FROM events e
        LEFT JOIN abilities a ON a.event_id = e.id
        JOIN player_rounds p ON p.round_id = e.round_id AND p.player_id = e.player_id
        WHERE e.round_id IN (SELECT id FROM ({scope})) AND e.timestamp_ms >= 0
          AND (p.team_id = $team AND e.type IN ('ability_cast', 'kill')
               OR p.team_id <> $team AND e.type = 'kill')
        ORDER BY e.round_id, e.timestamp_ms, e.id
    """, params).fetchall()

    events = defaultdict(list)
    for (round_id, kind, ours, actor, victim, at, x, y, vx, vy, cx, cy, ability) in rows:
        if round_id in plants and at > plants[round_id][0]:
            continue
        if kind == "ability_cast":
            event = (cx, cy, at, CAST, actor, ability)
        elif ours:
            event = (x, y, at, KILL, actor, None)
        else:
            event = (vx, vy, at, DEATH, victim, None)
        if event[0] is not None:
            events[round_id].append(event)
    return rounds, plants, events


def _name(site: str | None, members: list[list], map_name: str) -> str:
    """A short heuristic label. Coaches should rename these."""
    if site is None:
        return "Mixed-site opening"
    areas = Counter(area_of(map_name, e[0], e[1]).split()[0]
                    for events in members for e in events)
    total = sum(areas.values())
    if areas["Mid"] / total >= 0.25 and areas[site] / total >= 0.25:
        return f"{site} split through Mid"
    ends = [events[-1][2] for events in members]
    casts = [[e[2] for e in events if e[3] == CAST] for events in members]
    # Two casts within 3 s in most rounds: a coordinated hit.
    together = sum(any(b - a <= 3 for a, b in zip(c, c[1:])) for c in casts) / len(members)
    speed = "Fast" if np.median(ends) < 30 else "Late" if np.median(ends) > 60 else "Mid-round"
    return f"{speed} {site} {'execute' if together >= 0.6 else 'take'}"


def executes(db: duckdb.DuckDBPyConnection, f: Filters) -> Library:
    from sklearn.cluster import HDBSCAN  # slow to load, so only when needed
    rounds, plants, events = _load(db, f)
    ids = [r for r in rounds if len(events.get(r, ())) >= MIN_EVENTS]
    empty = Library(executes=[], attack_rounds=len(rounds), analysed=len(ids), assigned=0)
    if len(ids) < MIN_CLUSTER * 2:
        return empty

    sequences = [np.array([e[:4] for e in events[r][-MAX_EVENTS:]], dtype=float) for r in ids]
    distances = dtw.distance_matrix(sequences)
    labels = HDBSCAN(metric="precomputed", min_cluster_size=MIN_CLUSTER,
                     min_samples=MIN_SAMPLES, copy=True).fit_predict(distances)

    names = dict(db.execute("SELECT id, name FROM players").fetchall())
    agents = {(r, p): a for r, p, a in db.execute(
        "SELECT round_id, player_id, agent FROM player_rounds WHERE team_id = $team",
        {"team": f.team_id}).fetchall()}
    map_name = f.map.title()

    found = []
    for label in range(labels.max() + 1):
        index = np.flatnonzero(labels == label)
        members = [ids[i] for i in index]
        # The medoid: the round closest to all the others in its group.
        typical = ids[index[distances[np.ix_(index, index)].sum(axis=1).argmin()]]
        planted = Counter(site_of(map_name, *plants[r][1:]) for r in members if r in plants)
        site, agreement = None, None
        if planted:
            top, count = planted.most_common(1)[0]
            agreement = count / sum(planted.values())
            site = top if agreement >= 0.6 else None
        areas = Counter(area_of(map_name, e[0], e[1]) for r in members for e in events[r])
        utility = Counter()
        for r in members:
            utility.update({(agents.get((r, e[4])) or "", e[5])
                            for e in events[r] if e[3] == CAST})
        steps = []
        for x, y, at, kind, player, ability in events[typical][-MAX_EVENTS:]:
            u, v = to_image(map_name, x, y)
            steps.append(Step(
                x=round(u, 4), y=round(v, 4), seconds=round(at, 1),
                kind=("cast", "kill", "death")[kind], player=names.get(player, player),
                agent=agents.get((typical, player)), ability=ability,
                area=area_of(map_name, x, y)))
        newest = sorted(members, key=lambda r: rounds[r]["at"], reverse=True)
        found.append(Execute(
            name=_name(site, [events[r][-MAX_EVENTS:] for r in members], map_name), site=site,
            rounds=len(members), share=len(members) / len(ids),
            wins=sum(rounds[r]["won"] for r in members), planted=sum(planted.values()),
            site_agreement=agreement,
            median_plant_seconds=(round(float(np.median(
                [plants[r][0] for r in members if r in plants])), 1) if planted else None),
            by_buy=dict(Counter(rounds[r]["buy"] for r in members)),
            last_run=rounds[newest[0]]["at"].date().isoformat(),
            areas=[(a, n / sum(areas.values())) for a, n in areas.most_common(4)],
            utility=[(agent, ability, n) for (agent, ability), n in utility.most_common(6)],
            steps=steps,
            examples=[Example(series_id=rounds[r]["series"], game_number=rounds[r]["game"],
                              round_num=rounds[r]["num"],
                              date=rounds[r]["at"].date().isoformat(), won=rounds[r]["won"])
                      for r in [typical, *[m for m in newest if m != typical][:2]]],
        ))

    found.sort(key=lambda e: e.rounds, reverse=True)
    repeats = Counter(e.name for e in found)
    seen: Counter = Counter()
    for execute in found:
        if repeats[execute.name] > 1:
            seen[execute.name] += 1
            execute.name = f"{execute.name} {seen[execute.name]}"
    return Library(executes=found, attack_rounds=len(rounds), analysed=len(ids),
                   assigned=int((labels >= 0).sum()))
