"""Evidence-gated opponent tendencies (PRD 3.4 and F6).

Every tendency is "in `hits` of `trials` rounds". Trials are the rounds where the
behaviour could have happened.
"""

from collections import Counter
from typing import Literal

import duckdb
from pydantic import BaseModel

from .areas import site_of, sites
from .counters import IGNORED, utility_counter
from .heatmap import Filters, player_round_filter
from .maps import to_image
from .stats import wilson
from .utility import utility_clusters

MIN_TRIALS = 12  # PRD gate
MIN_SHARE = 0.45  # PRD gate
SHOW_LIMITED_FROM = 5  # below the gate, shown greyed
RECENT_MAPS = 5


class Tendency(BaseModel):
    kind: Literal["utility", "site", "operator", "pistol_loss", "opening"]
    side: Literal["ATK", "DEF"]
    title: str
    counter: str
    hits: int
    trials: int
    share: float
    low: float
    high: float
    confidence: Literal["high", "medium", "limited"]
    recent_hits: int
    recent_trials: int
    by_buy: dict[str, tuple[int, int]]  # buy type: (hits, trials)
    x: float | None = None
    y: float | None = None
    score: float


def confidence_of(trials: int, low: float, high: float) -> str:
    if trials < MIN_TRIALS:
        return "limited"
    return "high" if trials >= 30 and high - low <= 0.3 else "medium"


class _Rounds:
    """The team's rounds under the filters, and the sums every tendency needs."""

    def __init__(self, db: duckdb.DuckDBPyConnection, f: Filters):
        where, params = player_round_filter(f)
        rows = db.execute(f"""
            SELECT DISTINCT r.id, r.round_num, r.game_id, s.played_at, t.side, t.buy_type,
                   r.winner_team_id
            FROM player_rounds p
            JOIN rounds r ON r.id = p.round_id
            JOIN games g ON g.id = r.game_id
            JOIN series s ON s.id = r.series_id
            JOIN team_rounds t ON t.round_id = r.id AND t.team_id = p.team_id
            WHERE {" AND ".join(where)}
        """, params).fetchall()
        self.info = {r[0]: {"num": r[1], "game": r[2], "at": r[3], "side": r[4], "buy": r[5]}
                     for r in rows}
        games = sorted({(i["at"], i["game"]) for i in self.info.values()}, reverse=True)
        self.recent = {game for _, game in games[:RECENT_MAPS]}

    def side(self, side: str) -> set[str]:
        return {r for r, info in self.info.items() if info["side"] == side}

    def tendency(self, trials: set[str], hits: set[str], min_share: float = MIN_SHARE,
                 **fields) -> Tendency | None:
        hits = hits & trials
        n, k = len(trials), len(hits)
        if n < SHOW_LIMITED_FROM or k / n < min_share:
            return None
        low, high = wilson(k, n)
        recent = {r for r in trials if self.info[r]["game"] in self.recent}
        # Habits that have faded in the last few maps rank lower.
        fade = min((len(hits & recent) / len(recent)) / (k / n), 1) if recent else 1
        total = Counter(self.info[r]["buy"] for r in trials)
        hit = Counter(self.info[r]["buy"] for r in hits)
        return Tendency(
            hits=k, trials=n, share=k / n, low=low, high=high,
            confidence=confidence_of(n, low, high),
            recent_hits=len(hits & recent), recent_trials=len(recent),
            by_buy={buy: (hit[buy], total[buy]) for buy in total},
            score=low * (0.5 + 0.5 * fade), **fields,
        )


def _utility(db, f: Filters, rounds: _Rounds):
    agents = db.execute(
        "SELECT round_id, agent FROM player_rounds WHERE team_id = $team",
        {"team": f.team_id}).fetchall()
    for c in utility_clusters(db, f):
        if c.ability in IGNORED:
            continue
        trials = {r for r, agent in agents
                  if agent == c.agent and r in rounds.info and rounds.info[r]["side"] == c.side}
        ability = c.ability.replace("-", " ").title()
        yield rounds.tendency(
            trials, c.round_ids, kind="utility", side=c.side, x=c.x, y=c.y,
            title=f"{c.agent.title()} casts {ability} from {c.area}",
            counter=utility_counter(c.ability, c.side, c.area),
        )


def _sites(db, f: Filters, rounds: _Rounds):
    attack = rounds.side("ATK")
    plants = db.execute("SELECT round_id, x, y FROM events WHERE type = 'plant'").fetchall()
    name = f.map.title()
    planted = {r: site_of(name, x, y) for r, x, y in plants if r in attack}
    centres = sites(name)
    # An even split is 50% on two sites, so a preference must clearly beat it.
    gate = max(MIN_SHARE, 1 / len(centres) + 0.1)
    for site, centre in centres.items():
        u, v = to_image(name, *centre)
        yield rounds.tendency(
            set(planted), {r for r, s in planted.items() if s == site}, gate,
            kind="site", side="ATK", x=round(u, 4), y=round(v, 4),
            title=f"Plants on {site} when they plant",
            counter=f"Weight the defence towards {site}; keep {site} retake utility.",
        )


def _operator(db, f: Filters, rounds: _Rounds):
    held = db.execute(
        "SELECT DISTINCT round_id FROM player_rounds WHERE team_id = $team "
        "AND weapon = 'Operator'", {"team": f.team_id}).fetchall()
    held = {r for (r,) in held}
    for side, counter in (
        ("DEF", "Smoke or flash their long angles; do not dry peek first."),
        ("ATK", "Vary your early angles and use utility before holding a long sightline."),
    ):
        full = {r for r in rounds.side(side) if rounds.info[r]["buy"] == "full"}
        yield rounds.tendency(
            full, held, kind="operator", side=side,
            title="Run an Operator on full buys", counter=counter,
        )


def _pistol_loss(db, f: Filters, rounds: _Rounds):
    """What they buy in round 2 or 14 after losing the pistol."""
    lost = db.execute(
        "SELECT game_id || '-' || (round_num + 1) FROM rounds "
        "WHERE round_num IN (1, 13) AND winner_team_id <> $team", {"team": f.team_id}).fetchall()
    lost = {r for (r,) in lost}
    for side in ("ATK", "DEF"):
        trials = rounds.side(side) & lost
        for buys, title, counter in (
            (("force", "full"), "Buy up after losing the pistol",
             "Do not take round 2 lightly: play for trades and hold distance."),
            (("eco",), "Save after losing the pistol",
             "Keep range and trade in pairs; do not give up a rifle to a rush."),
        ):
            yield rounds.tendency(
                trials, {r for r in trials if rounds.info[r]["buy"] in buys},
                kind="pistol_loss", side=side, title=title, counter=counter,
            )


def _opening(db, f: Filters, rounds: _Rounds):
    """A player who takes part in most of the team's opening duels."""
    duels = db.execute(
        "SELECT p.round_id, p.player_id, l.name FROM player_rounds p "
        "JOIN players l ON l.id = p.player_id "
        "WHERE p.team_id = $team AND (p.first_kill OR p.first_death)",
        {"team": f.team_id}).fetchall()
    for side in ("ATK", "DEF"):
        mine = [d for d in duels if d[0] in rounds.info and rounds.info[d[0]]["side"] == side]
        trials = {d[0] for d in mine}
        for player, name in {(d[1], d[2]) for d in mine}:
            yield rounds.tendency(
                trials, {d[0] for d in mine if d[1] == player},
                kind="opening", side=side,
                title=f"{name} is in their opening duel",
                counter=f"Expect {name} first; set a trade or a crossfire for that duel.",
            )


def anti_strat(db: duckdb.DuckDBPyConnection, f: Filters) -> list[Tendency]:
    # Player, agent and buy filters would change what the shares mean.
    f = Filters(map=f.map, team_id=f.team_id, side=f.side, since=f.since, until=f.until)
    rounds = _Rounds(db, f)
    found = [t for source in (_utility, _sites, _operator, _pistol_loss, _opening)
             for t in source(db, f, rounds) if t]
    return sorted(found, key=lambda t: (t.confidence != "limited", t.score), reverse=True)
