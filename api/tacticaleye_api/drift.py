"""Style drift: when a team's habits changed, match by match (PRD 3.6 and F10).

Each match gives one value per habit. At every point in the team's history the
next few matches are compared with the ones just before, habit by habit, with a
two-sample KS test. Several habits moving together marks a shift.

Agent picks depend heavily on the map, so they are tested against what all teams
pick on the maps played. A change in map pool alone does not count.
"""

from collections import defaultdict
from datetime import date
from statistics import mean

import duckdb
from pydantic import BaseModel

AFTER = 5  # matches after a possible shift
BEFORE = 15  # at most this many before it
MIN_BEFORE = 8
P_VALUE = 0.01  # the PRD has 0.05, which fired too often on shuffled matches
MIN_HABITS = 3  # that must move together
MIN_MOVE = 0.15  # for rates
MIN_MOVE_SECONDS = 8.0

SECONDS = ("First kill, attack", "First kill, defence", "Spike plant")


class Match(BaseModel):
    series_id: str
    date: date
    event: str | None
    opponent: str | None
    maps: list[str]
    patch: str | None
    players: list[str]
    joined: list[str]  # not in the previous match
    left: list[str]


class Move(BaseModel):
    habit: str
    unit: str  # "rate" or "seconds"
    before: float
    after: float
    p_value: float
    before_values: list[float]  # one per match
    after_values: list[float]


class Shift(BaseModel):
    index: int  # the first match after the shift
    date: date
    moves: list[Move]
    joined: list[str]
    left: list[str]
    new_patches: list[str]


class Drift(BaseModel):
    matches: list[Match]
    shifts: list[Shift]
    latest: date | None
    days_since: int | None
    enough: bool  # enough matches to look for a shift at all


def _load(db: duckdb.DuckDBPyConnection, team: str):
    """Matches in date order, and each one's value for every habit."""
    params = {"team": team}
    mine = """
        SELECT r.id AS round_id, r.round_num, r.game_id, r.series_id, r.winner_team_id,
               r.atk_team_id, r.def_team_id, g.map, g.patch, s.played_at, s.event,
               t.side, t.buy_type
        FROM team_rounds t
        JOIN rounds r ON r.id = t.round_id
        JOIN games g ON g.id = r.game_id
        JOIN series s ON s.id = r.series_id
        WHERE t.team_id = $team AND g.valid
    """
    rows = db.execute(f"""
        WITH mine AS ({mine}),
        held AS (
            SELECT round_id, bool_or(weapon = 'Operator') AS operator
            FROM player_rounds WHERE team_id = $team GROUP BY round_id
        ),
        timed AS (
            SELECT round_id,
                   min(timestamp_ms) FILTER (type = 'kill') / 1000.0 AS first_kill,
                   min(timestamp_ms) FILTER (type = 'plant') / 1000.0 AS plant
            FROM events WHERE round_id IN (SELECT round_id FROM mine) GROUP BY round_id
        )
        SELECT m.series_id, m.game_id, m.side, m.buy_type, m.round_num, held.operator,
               timed.first_kill, timed.plant, pistol.winner_team_id <> $team AS lost_pistol
        FROM mine m
        LEFT JOIN held USING (round_id)
        LEFT JOIN timed USING (round_id)
        LEFT JOIN rounds pistol ON pistol.game_id = m.game_id
             AND pistol.round_num = m.round_num - 1 AND m.round_num IN (2, 14)
    """, params).fetchall()

    values: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for series, _, side, buy, num, operator, first_kill, plant, lost_pistol in rows:
        of = values[series]
        attack = side == "ATK"
        half = "attack" if attack else "defence"
        if buy == "full":
            of[f"Operator on full buys, {half}"].append(float(bool(operator)))
        if lost_pistol:
            of["Buys up after a lost pistol"].append(float(buy != "eco"))
        if num not in (1, 2, 13, 14):
            of["Force buys"].append(float(buy == "force"))
        if first_kill is not None:
            of[f"First kill, {half}"].append(first_kill)
        if attack and plant is not None:
            of["Spike plant"].append(plant)

    matches: dict[str, dict] = {}
    for series, at, event, map_name, patch, game, opponent in db.execute(f"""
        WITH mine AS ({mine})
        SELECT DISTINCT m.series_id, m.played_at, m.event, m.map, m.patch, m.game_id,
               o.name
        FROM mine m
        LEFT JOIN teams o ON o.id =
             CASE WHEN m.atk_team_id = $team THEN m.def_team_id ELSE m.atk_team_id END
        ORDER BY m.played_at, m.series_id, m.game_id
    """, params).fetchall():
        match = matches.setdefault(series, {
            "series_id": series, "date": at.date(), "event": event, "opponent": opponent,
            "maps": [], "patch": patch, "players": set(), "agents": defaultdict(set)})
        match["maps"].append(map_name.title())

    for series, game, name, agent in db.execute(f"""
        WITH mine AS ({mine})
        SELECT DISTINCT m.series_id, m.game_id, l.name, p.agent
        FROM mine m
        JOIN player_rounds p ON p.round_id = m.round_id AND p.team_id = $team
        JOIN players l ON l.id = p.player_id
    """, params).fetchall():
        matches[series]["players"].add(name)
        if agent:
            matches[series]["agents"][agent].add(game)

    # How often any team picks each agent on each map.
    field = {(m.title(), agent): rate for m, agent, rate in db.execute("""
        WITH picks AS (
            SELECT DISTINCT g.map, g.id AS game_id, p.team_id, p.agent
            FROM player_rounds p
            JOIN rounds r ON r.id = p.round_id JOIN games g ON g.id = r.game_id
            WHERE g.valid AND p.agent IS NOT NULL
        ),
        played AS (
            SELECT map, count(DISTINCT (game_id, team_id)) AS n FROM picks GROUP BY map
        )
        SELECT map, agent, count(*) / any_value(n) FROM picks JOIN played USING (map)
        GROUP BY map, agent
    """).fetchall()}

    habits, expected = [], []
    agents = {a for m in matches.values() for a in m["agents"]}
    for series, match in matches.items():
        of = {habit: mean(v) for habit, v in values[series].items()}
        for agent in agents:
            of[f"Picks {agent.title()}"] = len(match["agents"].get(agent, ())) / len(match["maps"])
        habits.append(of)
        expected.append({
            f"Picks {agent.title()}": mean(field.get((m, agent), 0.0) for m in match["maps"])
            for agent in agents})
    return list(matches.values()), habits, expected


def moves_at(habits: list[dict[str, float]], i: int,
             expected: list[dict[str, float]] | None = None) -> list[Move]:
    """Habits that differ between the matches from i on and those just before."""
    from scipy.stats import ks_2samp  # slow to load, so only when needed
    before, after = habits[max(0, i - BEFORE):i], habits[i:i + AFTER]
    offsets = expected or [{}] * len(habits)
    base_before, base_after = offsets[max(0, i - BEFORE):i], offsets[i:i + AFTER]
    found = []
    for habit in sorted({h for match in before + after for h in match}):
        a = [m[habit] for m in before if habit in m]
        b = [m[habit] for m in after if habit in m]
        if len(a) < MIN_BEFORE or len(b) < AFTER - 1:
            continue
        unit = "seconds" if habit in SECONDS else "rate"
        limit = MIN_MOVE_SECONDS if unit == "seconds" else MIN_MOVE
        # The same values less what the maps alone would predict.
        adj_a = [m[habit] - e.get(habit, 0) for m, e in zip(before, base_before) if habit in m]
        adj_b = [m[habit] - e.get(habit, 0) for m, e in zip(after, base_after) if habit in m]
        raw, adjusted = mean(b) - mean(a), mean(adj_b) - mean(adj_a)
        if min(abs(raw), abs(adjusted)) < limit or raw * adjusted < 0:
            continue
        p = float(ks_2samp(adj_a, adj_b).pvalue)
        if p < P_VALUE:
            found.append(Move(habit=habit, unit=unit, before=mean(a), after=mean(b),
                              p_value=p, before_values=a, after_values=b))
    return sorted(found, key=lambda m: m.p_value)


def change_points(habits: list[dict[str, float]],
                  expected: list[dict[str, float]] | None = None
                  ) -> list[tuple[int, list[Move]]]:
    """The clearest shifts, at least AFTER matches apart."""
    found = []
    for i in range(MIN_BEFORE, len(habits) - AFTER + 1):
        moves = moves_at(habits, i, expected)
        if len(moves) >= MIN_HABITS:
            found.append((i, moves))
    found.sort(key=lambda s: (len(s[1]), -sum(m.p_value for m in s[1])), reverse=True)
    chosen: list[tuple[int, list[Move]]] = []
    for i, moves in found:
        if all(abs(i - j) >= AFTER for j, _ in chosen):
            chosen.append((i, moves))
    return sorted(chosen, key=lambda s: s[0])


def drift(db: duckdb.DuckDBPyConnection, team: str, today: date | None = None) -> Drift:
    matches, habits, expected = _load(db, team)
    previous: set[str] = set()
    for match in matches:
        match["joined"] = sorted(match["players"] - previous) if previous else []
        match["left"] = sorted(previous - match["players"]) if previous else []
        previous = match["players"]
        match["players"] = sorted(match["players"])

    shifts = []
    for i, moves in change_points(habits, expected):
        earlier = matches[max(0, i - BEFORE):i]
        later = matches[i:i + AFTER]
        # A player counts as new or gone only if absent from the whole other side.
        old = {p for m in earlier for p in m["players"]}
        new = {p for m in later for p in m["players"]}
        # Small patches land every few weeks, so only a new major version is noted.
        majors = {m["patch"].split(".")[0] for m in earlier if m["patch"]}
        patches = {m["patch"] for m in later
                   if m["patch"] and m["patch"].split(".")[0] not in majors}
        shifts.append(Shift(
            index=i, date=matches[i]["date"], moves=moves,
            joined=sorted(new - old),
            left=sorted({p for m in earlier[-AFTER:] for p in m["players"]} - new),
            new_patches=sorted(patches),
        ))

    latest = matches[-1]["date"] if matches else None
    return Drift(
        matches=[Match(**{k: v for k, v in m.items() if k != "agents"}) for m in matches],
        shifts=shifts, latest=latest,
        days_since=None if latest is None else ((today or date.today()) - latest).days,
        enough=len(matches) >= MIN_BEFORE + AFTER,
    )
