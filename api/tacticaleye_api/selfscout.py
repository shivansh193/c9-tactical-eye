"""Self-scouting: how readable a team's own habits are (PRD 3.5 and F9).

Each habit is a repeated choice with a few options, such as which site to plant.
Its concentration is the chance that two of the team's rounds made the same
choice, estimated without the small-sample bias of a plain top share. The score
ranks that concentration against other teams on the map.

The PRD's isolation forest is left out: a team has too few matches per map to
fit one. Changes are flagged by comparing the last maps with the ones before.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from math import log, sqrt
from statistics import NormalDist

import duckdb
from pydantic import BaseModel

from .areas import area_of, site_of
from .counters import IGNORED
from .heatmap import Filters
from .operators import percentile

MIN_TRIALS = 12  # the evidence gate, as in anti-strat
MIN_TEAMS = 8  # fewer than this and a percentile means little
MIN_CHOICES = 3  # for an overall score
RECENT_MAPS = 5
MIN_KL = 0.10  # nats
FALSE_ALARM = 0.05  # across all the tests made for one team and map
SPOT_SHARE = 0.45
SPOT_EXCESS = 0.15  # over other teams, or the ability is simply cast from there

Key = tuple[str, ...]  # (kind, side) or ("utility", side, agent, ability)


@dataclass(frozen=True)
class Seen:
    """One choice a team made in one round."""

    team: str
    key: Key
    option: str
    round_id: str
    game_id: str
    at: datetime
    won: bool


class Option(BaseModel):
    name: str
    hits: int
    share: float
    wins: int
    field_share: float | None  # None where other teams have no comparable option


class Choice(BaseModel):
    kind: str
    side: str | None
    title: str
    trials: int
    percentile: int | None  # more concentrated than this share of teams
    teams: int  # teams ranked, including this one
    options: list[Option]


class Spot(BaseModel):
    side: str
    agent: str
    ability: str
    area: str
    hits: int
    trials: int
    share: float
    wins: int
    field_share: float | None
    alternatives: list[tuple[str, float]]  # other areas teams use, with share


class Change(BaseModel):
    title: str
    side: str
    option: str
    before_hits: int
    before_trials: int
    recent_hits: int
    recent_trials: int
    kl: float


class SelfScout(BaseModel):
    score: int | None  # 0 to 100, higher is easier to read
    maps: int
    rounds: int
    choices: list[Choice]  # most predictable first
    spots: list[Spot]
    changes: list[Change]


def concentration(counts: Counter) -> float:
    """Chance that two different rounds made the same choice."""
    n = sum(counts.values())
    return sum(c * (c - 1) for c in counts.values()) / (n * (n - 1))


def kl(p: float, q: float) -> float:
    """KL divergence in nats between two yes/no rates."""
    return p * log(p / q) + (1 - p) * log((1 - p) / (1 - q))


def shifted(before: tuple[int, int], recent: tuple[int, int],
            min_z: float = 1.96) -> float | None:
    """The divergence if the rate moved by more than noise would explain."""
    (a, n), (b, m) = before, recent
    if n < MIN_TRIALS or m < MIN_TRIALS:
        return None
    pooled = (a + b) / (n + m)
    if pooled in (0, 1):
        return None
    z = (b / m - a / n) / sqrt(pooled * (1 - pooled) * (1 / n + 1 / m))
    divergence = kl((b + 0.5) / (m + 1), (a + 0.5) / (n + 1))
    return divergence if abs(z) >= min_z and divergence >= MIN_KL else None


def _where(f: Filters) -> tuple[str, dict]:
    where = ["g.valid", "lower(g.map) = lower($map)"]
    params: dict = {"map": f.map}
    if f.since:
        where.append("s.played_at >= $since")
        params["since"] = f.since
    if f.until:
        where.append("s.played_at < $until + INTERVAL 1 DAY")
        params["until"] = f.until
    return " AND ".join(where), params


def observations(db: duckdb.DuckDBPyConnection, f: Filters) -> list[Seen]:
    """Every team's choices on the map."""
    where, params = _where(f)
    scope = f"""
        SELECT r.id AS round_id, r.game_id, r.round_num, r.winner_team_id, s.played_at
        FROM rounds r JOIN games g ON g.id = r.game_id JOIN series s ON s.id = r.series_id
        WHERE {where}
    """
    map_name = f.map.title()
    found: list[Seen] = []

    def add(team, key, option, round_id, game_id, at, winner):
        if not f.side or key[1] == f.side:
            found.append(Seen(team, key, option, round_id, game_id, at, winner == team))

    for team, x, y, *round_ in db.execute(f"""
        SELECT t.team_id, e.x, e.y, m.round_id, m.game_id, m.played_at, m.winner_team_id
        FROM ({scope}) m
        JOIN events e ON e.round_id = m.round_id AND e.type = 'plant'
        JOIN team_rounds t ON t.round_id = m.round_id AND t.side = 'ATK'
        WHERE e.x IS NOT NULL
    """, params).fetchall():
        add(team, ("site", "ATK"), site_of(map_name, x, y), *round_)

    for team, side, name, *round_ in db.execute(f"""
        SELECT p.team_id, t.side, l.name, m.round_id, m.game_id, m.played_at, m.winner_team_id
        FROM ({scope}) m
        JOIN player_rounds p ON p.round_id = m.round_id AND (p.first_kill OR p.first_death)
        JOIN team_rounds t ON t.round_id = m.round_id AND t.team_id = p.team_id
        JOIN players l ON l.id = p.player_id
    """, params).fetchall():
        add(team, ("opening", side), name, *round_)

    for team, side, held, *round_ in db.execute(f"""
        SELECT t.team_id, t.side, bool_or(p.weapon = 'Operator'),
               m.round_id, m.game_id, m.played_at, m.winner_team_id
        FROM ({scope}) m
        JOIN team_rounds t ON t.round_id = m.round_id AND t.buy_type = 'full'
        JOIN player_rounds p ON p.round_id = m.round_id AND p.team_id = t.team_id
        GROUP BY ALL
    """, params).fetchall():
        add(team, ("operator", side), "Operator" if held else "No Operator", *round_)

    # Round 2 or 14, for the team that lost the pistol before it.
    for team, side, buy, *round_ in db.execute(f"""
        SELECT t.team_id, t.side, t.buy_type,
               m.round_id, m.game_id, m.played_at, m.winner_team_id
        FROM ({scope}) m
        JOIN team_rounds t ON t.round_id = m.round_id
        JOIN rounds pistol ON pistol.game_id = m.game_id AND pistol.round_num = m.round_num - 1
        WHERE m.round_num IN (2, 14) AND pistol.winner_team_id <> t.team_id
    """, params).fetchall():
        add(team, ("pistol", side), "Save" if buy == "eco" else "Buy up", *round_)

    # One per round, ability and area, however many times it was cast there.
    for team, side, agent, ability, x, y, *round_ in db.execute(f"""
        SELECT p.team_id, t.side, p.agent, a.ability, a.cast_x, a.cast_y,
               m.round_id, m.game_id, m.played_at, m.winner_team_id
        FROM ({scope}) m
        JOIN events e ON e.round_id = m.round_id AND e.type = 'ability_cast'
        JOIN abilities a ON a.event_id = e.id
        JOIN player_rounds p ON p.round_id = m.round_id AND p.player_id = e.player_id
        JOIN team_rounds t ON t.round_id = m.round_id AND t.team_id = p.team_id
        WHERE a.cast_x IS NOT NULL AND p.agent IS NOT NULL
    """, params).fetchall():
        if ability not in IGNORED:
            add(team, ("utility", side, agent, ability), area_of(map_name, x, y), *round_)

    return list(dict.fromkeys(found))


TITLES = {
    "site": "Plant site",
    "opening": "Who is in the opening duel",
    "operator": "Operator on full buys",
    "pistol": "Buy after losing the pistol",
    "utility": "Where utility is cast from",
}


def _title(key: Key) -> str:
    if key[0] == "utility" and len(key) == 4:
        return f"{key[2].title()} {key[3].replace('-', ' ').title()}"
    return TITLES[key[0]]


def self_scout(db: duckdb.DuckDBPyConnection, f: Filters) -> SelfScout:
    seen = observations(db, f)
    mine = [s for s in seen if s.team == f.team_id]

    counts: dict[Key, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    for s in seen:
        counts[s.key][s.team][s.option] += 1

    def field_counts(key: Key) -> Counter:
        total: Counter = Counter()
        for team, options in counts[key].items():
            if team != f.team_id:
                total += options
        return total

    def measure(key: Key) -> dict[str, float]:
        return {team: concentration(options) for team, options in counts[key].items()
                if sum(options.values()) >= MIN_TRIALS}

    def rank(values: dict[str, float]) -> tuple[int | None, int]:
        if f.team_id not in values or len(values) < MIN_TEAMS:
            return None, len(values)
        return round(percentile(sorted(values.values()), values[f.team_id])), len(values)

    choices = []
    for key in sorted(k for k in counts if k[0] != "utility"):
        options = counts[key].get(f.team_id)
        if not options or sum(options.values()) < MIN_TRIALS:
            continue
        n = sum(options.values())
        field = field_counts(key)
        total = sum(field.values())
        wins = Counter(s.option for s in mine if s.key == key and s.won)
        rank_, teams = rank(measure(key))
        choices.append(Choice(
            kind=key[0], side=key[1], title=_title(key), trials=n,
            percentile=rank_, teams=teams,
            options=[Option(
                name=name, hits=hits, share=hits / n, wins=wins[name],
                # Player names are the team's own; there is no field to compare.
                field_share=None if key[0] == "opening" or not total else field[name] / total,
            ) for name, hits in options.most_common()],
        ))

    # Utility: one choice per team, the weighted mean over its abilities.
    sums: dict[str, list[float]] = defaultdict(lambda: [0.0, 0])
    for key in (k for k in counts if k[0] == "utility"):
        for team, value in measure(key).items():
            weight = sum(counts[key][team].values())
            sums[team][0] += value * weight
            sums[team][1] += weight
    if f.team_id in sums:
        rank_, teams = rank({team: total / weight for team, (total, weight) in sums.items()})
        choices.append(Choice(
            kind="utility", side=f.side, title=TITLES["utility"],
            trials=sums[f.team_id][1], percentile=rank_, teams=teams, options=[],
        ))

    ranked = [c.percentile for c in choices if c.percentile is not None]
    choices.sort(key=lambda c: -1 if c.percentile is None else c.percentile, reverse=True)

    rounds_with = defaultdict(set)  # ability key -> rounds it was cast
    field_rounds = defaultdict(set)  # the same for other teams
    for s in seen:
        if s.key[0] == "utility":
            if s.team == f.team_id:
                rounds_with[s.key].add(s.round_id)
            else:
                field_rounds[s.key].add((s.team, s.round_id))

    spots = []
    for key, rounds in rounds_with.items():
        if len(rounds) < MIN_TRIALS:
            continue
        area, hits = counts[key][f.team_id].most_common(1)[0]
        # Share of the rounds with a cast, not of the casting spots.
        share = hits / len(rounds)
        if share < SPOT_SHARE:
            continue
        field = field_counts(key)
        total = len(field_rounds[key])  # same unit as ours: rounds with a cast
        if total and share - field[area] / total < SPOT_EXCESS:
            continue
        spots.append(Spot(
            side=key[1], agent=key[2], ability=key[3], area=area,
            hits=hits, trials=len(rounds), share=share,
            wins=sum(s.won for s in mine if s.key == key and s.option == area),
            field_share=field[area] / total if total else None,
            alternatives=[(a, c / total) for a, c in field.most_common(4) if a != area][:3],
        ))
    spots.sort(key=lambda s: (s.share - (s.field_share or 0), s.trials), reverse=True)

    games = sorted({(s.at, s.game_id) for s in mine}, reverse=True)
    recent = {game for _, game in games[:RECENT_MAPS]}
    splits = []
    for key in counts:
        here = [s for s in mine if s.key == key]
        before = Counter(s.option for s in here if s.game_id not in recent)
        after = Counter(s.option for s in here if s.game_id in recent)
        # Rounds, not observations: one round can cast an ability from two areas.
        n = len({s.round_id for s in here if s.game_id not in recent})
        m = len({s.round_id for s in here if s.game_id in recent})
        if n >= MIN_TRIALS and m >= MIN_TRIALS:
            splits.append((key, before, after, n, m))
    # Hundreds of options get tested, so each one has to clear a higher bar.
    tests = sum(len(after) for _, _, after, _, _ in splits)
    min_z = NormalDist().inv_cdf(1 - FALSE_ALARM / (2 * max(tests, 1)))

    changes = []
    for key, before, after, n, m in splits:
        risen = []
        for option in after:
            divergence = shifted((before[option], n), (after[option], m), min_z)
            if divergence is not None and after[option] / m > before[option] / n:
                risen.append((divergence, option))
        if risen:  # the biggest rise; the others are its mirror
            divergence, option = max(risen)
            changes.append(Change(
                title=_title(key), side=key[1], option=option,
                before_hits=before[option], before_trials=n,
                recent_hits=after[option], recent_trials=m, kl=round(divergence, 3),
            ))
    changes.sort(key=lambda c: c.kl, reverse=True)

    return SelfScout(
        score=round(sum(ranked) / len(ranked)) if len(ranked) >= MIN_CHOICES else None,
        maps=len(games), rounds=len({s.round_id for s in mine}),
        choices=choices, spots=spots[:8], changes=changes[:5],
    )
