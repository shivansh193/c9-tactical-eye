"""Features shared by training and the API: what is known when buy time ends.

Everything is from the attacking side, so P(defence wins) = 1 - P(attack wins).
"""

import duckdb

MAPS = ["abyss", "ascent", "bind", "breeze", "corrode", "fracture", "haven",
        "icebox", "lotus", "pearl", "split", "summit", "sunset"]
BUYS = {"eco": 0, "force": 1, "bonus": 2, "full": 3}
FEATURES = [
    "atk_loadout", "def_loadout", "loadout_diff", "atk_buy", "def_buy",
    "atk_score", "def_score", "score_diff", "atk_streak", "atk_operators",
    "def_operators", "atk_ult_points", "def_ult_points", "pistol", "map",
]


def pistol(atk_score: int, def_score: int) -> bool:
    return atk_score + def_score in (0, 12)


def features(*, map_name: str, atk_loadout: float, def_loadout: float, atk_buy: str,
             def_buy: str, atk_score: int, def_score: int, atk_streak: int,
             atk_operators: int, def_operators: int, atk_ult_points: float,
             def_ult_points: float) -> list[float]:
    """One row in FEATURES order. Loadouts are the average per player."""
    return [
        atk_loadout, def_loadout, atk_loadout - def_loadout, BUYS[atk_buy], BUYS[def_buy],
        atk_score, def_score, atk_score - def_score, atk_streak, atk_operators,
        def_operators, atk_ult_points, def_ult_points, pistol(atk_score, def_score),
        MAPS.index(map_name.lower()),
    ]


def training_rows(db: duckdb.DuckDBPyConnection):
    """Yield (played_at, series_id, feature row, attacker won) for every valid round."""
    rows = db.execute("""
        WITH side AS (
            SELECT round_id, team_id, avg(loadout_value) AS loadout,
                   count(*) FILTER (weapon = 'Operator') AS operators,
                   sum(ult_points) AS ults
            FROM player_rounds GROUP BY round_id, team_id
        )
        SELECT s.played_at, r.series_id, r.game_id, r.round_num, r.map,
               r.winner_team_id = r.atk_team_id, r.atk_team_id, r.winner_team_id,
               r.score_atk, r.score_def, a.loadout, d.loadout, ta.buy_type, td.buy_type,
               a.operators, d.operators, a.ults, d.ults
        FROM rounds r
        JOIN games g ON g.id = r.game_id AND g.valid
        JOIN series s ON s.id = r.series_id
        JOIN side a ON a.round_id = r.id AND a.team_id = r.atk_team_id
        JOIN side d ON d.round_id = r.id AND d.team_id = r.def_team_id
        JOIN team_rounds ta ON ta.round_id = r.id AND ta.team_id = r.atk_team_id
        JOIN team_rounds td ON td.round_id = r.id AND td.team_id = r.def_team_id
        ORDER BY r.game_id, r.round_num
    """).fetchall()

    game, last_round, winners = None, 0, []
    for (at, series, game_id, number, map_name, won, attacker, winner, score_atk, score_def,
         atk_load, def_load, atk_buy, def_buy, atk_ops, def_ops, atk_ult, def_ult) in rows:
        if game_id != game or number != last_round + 1:
            winners = []  # a new map, or a gap in the feed
        streak = 0
        if winners:
            previous = winners[-1]
            run = next((i for i, w in enumerate(reversed(winners)) if w != previous), len(winners))
            streak = run if previous == attacker else -run
        game, last_round = game_id, number
        winners.append(winner)
        # Stored scores include this round's result; take it back off.
        yield at, series, features(
            map_name=map_name, atk_loadout=atk_load, def_loadout=def_load, atk_buy=atk_buy,
            def_buy=def_buy, atk_score=score_atk - won, def_score=score_def - (not won),
            atk_streak=streak, atk_operators=atk_ops, def_operators=def_ops,
            atk_ult_points=atk_ult, def_ult_points=def_ult), bool(won)
