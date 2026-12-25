"""Operator profiler (PRD 3.3 and F4).

A player "holds the Operator" in a round if it is their best weapon when buy time
ends. The feed has no shot events, so timing and positions come from Operator
kills. Each sub-score is a percentile among qualified Operator players on the map.
"""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from math import log
from statistics import median

import duckdb
import numpy as np
from pydantic import BaseModel

from .heatmap import Filters, player_round_filter
from .maps import to_image
from .stats import wilson

MIN_ROUNDS = 12  # PRD evidence gate
MIN_MULTI_KILL_ROUNDS = 5
CELL_CM = 500
ZONE_CM = 500
WEIGHTS = {"timing": 0.3, "diversity": 0.2, "repositioning": 0.3, "first_kill": 0.2}


class Scores(BaseModel):
    timing: float  # higher = gets the first Operator kill earlier
    diversity: float  # higher = kills from more different places
    repositioning: float | None  # None until enough multi-kill rounds
    first_kill: float


class Spot(BaseModel):
    x: float
    y: float
    kills: int
    share: float
    first_kills: int


class Operator(BaseModel):
    player_id: str
    name: str
    team_id: str
    rounds: int
    kills: int
    enough_data: bool
    aggression: int | None
    style: str | None
    threat: str | None


class Profile(Operator):
    scores: Scores | None
    first_kill_rate: float
    first_kill_low: float
    first_kill_high: float
    median_kill_seconds: float | None
    timing_histogram: list[int]  # 10-second bins, last bin is 100s and later
    spots: list[Spot]
    buy_rounds: dict[str, tuple[int, int]]  # buy type: (rounds with Operator, rounds)


def style_of(score: int) -> str:
    if score <= 33:
        return "Passive anchor"
    return "Hybrid" if score <= 66 else "Aggressive peeker"


def percentile(values: list[float], value: float) -> float:
    """Mid-rank percentile of value within sorted values, 0 to 100."""
    return 100 * (bisect_left(values, value) + bisect_right(values, value)) / (2 * len(values))


def _raw(rounds: list[dict]) -> dict:
    """Unranked measures from one player's Operator rounds."""
    kills = [k for r in rounds for k in r["kills"]]
    first_times = [min(k[0] for k in r["kills"]) for r in rounds if r["kills"]]
    cells = Counter((int(k[1] // CELL_CM), int(k[2] // CELL_CM)) for k in kills)
    entropy = -sum(n / len(kills) * log(n / len(kills)) for n in cells.values()) if kills else 0.0
    multi = [r["kills"] for r in rounds if len(r["kills"]) > 1]
    moved = sum(
        any(np.hypot(a[1] - b[1], a[2] - b[2]) > ZONE_CM for a in ks for b in ks) for ks in multi
    )
    return {
        "median_time": median(first_times) if first_times else None,
        "diversity": entropy / log(len(kills)) if len(kills) > 1 else 0.0,
        "repositioning": moved / len(multi) if len(multi) >= MIN_MULTI_KILL_ROUNDS else None,
        "first_kill": sum(r["first_kill"] for r in rounds) / len(rounds),
        "kill_round_share": len(first_times) / len(rounds),
    }


def _operator_rounds(db, f: Filters) -> tuple[dict[str, list[dict]], dict[str, str]]:
    """Operator rounds per player on the map, with their Operator kills."""
    where, params = player_round_filter(f)
    rows = db.execute(f"""
        SELECT p.player_id, p.team_id, p.round_id, p.first_kill,
               e.timestamp_ms, e.x, e.y,
               e.id IS NOT NULL AND p.first_kill AND e.timestamp_ms = (
                   SELECT min(timestamp_ms) FROM events WHERE round_id = p.round_id
                   AND type = 'kill') AS opening
        FROM player_rounds p
        JOIN rounds r ON r.id = p.round_id
        JOIN games g ON g.id = r.game_id
        JOIN series s ON s.id = r.series_id
        JOIN team_rounds t ON t.round_id = r.id AND t.team_id = p.team_id
        LEFT JOIN events e ON e.round_id = p.round_id AND e.player_id = p.player_id
             AND e.type = 'kill' AND lower(e.weapon) = 'operator'
        WHERE p.weapon = 'Operator' AND {" AND ".join(where)}
        ORDER BY s.played_at, p.round_id, e.timestamp_ms
    """, params).fetchall()
    players: dict[str, dict[str, dict]] = defaultdict(dict)
    teams = {}
    for player, team, round_id, first_kill, at, x, y, opening in rows:
        entry = players[player].setdefault(round_id, {"first_kill": bool(first_kill), "kills": []})
        teams[player] = team  # latest wins: rows are in date order
        if at is not None:
            entry["kills"].append((at / 1000, x, y, opening))
    return {p: list(r.values()) for p, r in players.items()}, teams


def _cohort(players: dict[str, list[dict]]) -> dict[str, list[float]]:
    raws = [_raw(r) for r in players.values() if len(r) >= MIN_ROUNDS]
    keys = ("median_time", "diversity", "repositioning", "first_kill", "kill_round_share")
    return {k: sorted(r[k] for r in raws if r[k] is not None) for k in keys}


def _rank(raw: dict, cohort: dict) -> tuple[Scores, int, str]:
    def score(key):
        return percentile(cohort[key], raw[key]) if raw[key] is not None else None

    time = score("median_time")
    scores = Scores(
        timing=0 if time is None else 100 - time,
        diversity=score("diversity"),
        repositioning=score("repositioning"),
        first_kill=score("first_kill"),
    )
    parts = {k: v for k, v in scores.model_dump().items() if v is not None}
    aggression = round(sum(v * WEIGHTS[k] for k, v in parts.items())
                       / sum(WEIGHTS[k] for k in parts))
    danger = (scores.first_kill + aggression + score("kill_round_share")) / 3
    return scores, aggression, "High" if danger >= 67 else "Medium" if danger >= 34 else "Low"


def _summaries(db, f: Filters):
    """All Operator players on the map; team and side narrow who is listed."""
    everyone = Filters(map=f.map, side=f.side, since=f.since, until=f.until)
    players, teams = _operator_rounds(db, everyone)
    cohort = _cohort(players)
    if f.team_id:  # only rounds played for this team
        players, teams = _operator_rounds(db, everyone.model_copy(update={"team_id": f.team_id}))
    names = dict(db.execute("SELECT id, name FROM players").fetchall())
    return players, teams, cohort, names


def _summary(player, rounds, team, cohort, name) -> Operator:
    enough = len(rounds) >= MIN_ROUNDS
    _, aggression, threat = _rank(_raw(rounds), cohort) if enough else (None, None, None)
    return Operator(
        player_id=player, name=name, team_id=team, rounds=len(rounds),
        kills=sum(len(r["kills"]) for r in rounds), enough_data=enough,
        aggression=aggression, style=None if aggression is None else style_of(aggression),
        threat=threat,
    )


def operators(db: duckdb.DuckDBPyConnection, f: Filters) -> list[Operator]:
    players, teams, cohort, names = _summaries(db, f)
    found = [_summary(p, r, teams[p], cohort, names.get(p, p)) for p, r in players.items()]
    return sorted(found, key=lambda o: o.rounds, reverse=True)


def operator_profile(db: duckdb.DuckDBPyConnection, f: Filters) -> Profile | None:
    from sklearn.cluster import DBSCAN  # slow to load, so only when needed
    players, teams, cohort, names = _summaries(db, f)
    rounds = players.get(f.player_id)
    if not rounds:
        return None
    summary = _summary(f.player_id, rounds, teams[f.player_id], cohort, names.get(f.player_id))
    raw = _raw(rounds)
    kills = [k for r in rounds for k in r["kills"]]
    histogram = [0] * 11
    for k in kills:
        histogram[min(max(int(k[0] // 10), 0), 10)] += 1

    spots = []
    if kills:
        points = np.array([(k[1], k[2]) for k in kills])
        labels = DBSCAN(eps=ZONE_CM, min_samples=3).fit_predict(points)
        for label, count in Counter(int(x) for x in labels if x >= 0).most_common(5):
            u, v = to_image(f.map.title(), *points[labels == label].mean(axis=0))
            spots.append(Spot(
                x=round(float(u), 4), y=round(float(v), 4), kills=count,
                share=count / len(kills),
                first_kills=sum(bool(k[3]) for k, x in zip(kills, labels) if x == label),
            ))

    # How often each buy type includes this player on the Operator.
    where, params = player_round_filter(Filters(
        map=f.map, side=f.side, since=f.since, until=f.until,
        team_id=f.team_id, player_id=f.player_id))
    buys = db.execute(f"""
        SELECT t.buy_type, count(*) FILTER (p.weapon = 'Operator'), count(*)
        FROM player_rounds p
        JOIN rounds r ON r.id = p.round_id
        JOIN games g ON g.id = r.game_id
        JOIN series s ON s.id = r.series_id
        JOIN team_rounds t ON t.round_id = r.id AND t.team_id = p.team_id
        WHERE {" AND ".join(where)} GROUP BY t.buy_type
    """, params).fetchall()

    first_kills = sum(r["first_kill"] for r in rounds)
    low, high = wilson(first_kills, len(rounds))
    return Profile(
        **summary.model_dump(),
        scores=_rank(raw, cohort)[0] if summary.enough_data else None,
        first_kill_rate=raw["first_kill"], first_kill_low=low, first_kill_high=high,
        median_kill_seconds=None if raw["median_time"] is None else round(raw["median_time"], 1),
        timing_histogram=histogram, spots=spots,
        buy_rounds={buy: (held, total) for buy, held, total in buys},
    )
