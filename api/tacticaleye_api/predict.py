"""Round outcome estimate and what a team tends to do next (PRD 3.2 and F8)."""

import json
from functools import lru_cache
from pathlib import Path

import duckdb
import numpy as np
import xgboost as xgb
from fastapi import HTTPException
from pydantic import BaseModel, Field

from tacticaleye_pipeline.config import model_dir
from tacticaleye_pipeline.feed import buy_type
from tacticaleye_pipeline.model import features, pistol

from .areas import site_of
from .executes import executes
from .heatmap import Filters
from .stats import wilson


class RoundState(BaseModel):
    map: str
    atk_loadout: float = Field(ge=0, le=8000)  # average per player
    def_loadout: float = Field(ge=0, le=8000)
    atk_score: int = Field(0, ge=0, le=30)
    def_score: int = Field(0, ge=0, le=30)
    atk_streak: int = Field(0, ge=-30, le=30)  # wins (+) or losses (-) in a row
    atk_operators: int = Field(0, ge=0, le=5)
    def_operators: int = Field(0, ge=0, le=5)
    atk_ult_points: float = Field(20, ge=0, le=45)
    def_ult_points: float = Field(20, ge=0, le=45)


class Prediction(BaseModel):
    attack_win: float
    atk_buy: str
    def_buy: str
    pistol: bool
    # Real rounds on this map with the same two buy types, as a sanity check.
    similar_rounds: int
    similar_attack_win: float | None
    similar_low: float
    similar_high: float


class Plan(BaseModel):
    rounds: int  # their rounds on this map and side with this buy
    wins: int
    sites: dict[str, int]  # plants per site, attack only
    patterns: list[tuple[str, int]]  # execute name, rounds with this buy
    operator_rounds: int
    next_buy_after_win: dict[str, int]
    next_buy_after_loss: dict[str, int]


@lru_cache(maxsize=1)
def _load(directory: Path, modified: float) -> xgb.XGBClassifier:
    model = xgb.XGBClassifier()
    model.load_model(directory / "round_model.json")
    return model


def _model() -> xgb.XGBClassifier:
    path = model_dir() / "round_model.json"
    if not path.exists():
        raise HTTPException(503, "No model. Run: python -m tacticaleye_pipeline.train")
    return _load(path.parent, path.stat().st_mtime)


def model_report() -> dict:
    path = model_dir() / "report.json"
    if not path.exists():
        raise HTTPException(503, "No model. Run: python -m tacticaleye_pipeline.train")
    return json.loads(path.read_text())


def predict_round(db: duckdb.DuckDBPyConnection, s: RoundState) -> Prediction:
    if pistol(s.atk_score, s.def_score):
        atk_buy = def_buy = "eco"  # how pistol rounds are labelled in the data
    else:
        atk_buy = buy_type(s.atk_loadout, s.atk_streak > 0)
        def_buy = buy_type(s.def_loadout, s.atk_streak < 0)
    row = features(
        map_name=s.map, atk_buy=atk_buy, def_buy=def_buy,
        **s.model_dump(exclude={"map"}))
    attack_win = float(_model().predict_proba(np.array([row], dtype=float))[0, 1])

    total, won = db.execute("""
        SELECT count(*), count(*) FILTER (r.winner_team_id = r.atk_team_id)
        FROM rounds r
        JOIN games g ON g.id = r.game_id AND g.valid
        JOIN team_rounds a ON a.round_id = r.id AND a.team_id = r.atk_team_id
        JOIN team_rounds d ON d.round_id = r.id AND d.team_id = r.def_team_id
        WHERE lower(r.map) = lower($map) AND a.buy_type = $atk AND d.buy_type = $def
          AND (r.round_num IN (1, 13)) = $pistol
    """, {"map": s.map, "atk": atk_buy, "def": def_buy,
          "pistol": pistol(s.atk_score, s.def_score)}).fetchone()
    low, high = wilson(won, total)
    return Prediction(
        attack_win=attack_win, atk_buy=atk_buy, def_buy=def_buy,
        pistol=pistol(s.atk_score, s.def_score), similar_rounds=total,
        similar_attack_win=won / total if total else None, similar_low=low, similar_high=high)


def round_plan(db: duckdb.DuckDBPyConnection, f: Filters) -> Plan:
    params = {"team": f.team_id, "map": f.map, "side": f.side, "buy": f.buy_type}
    # `after` is the same team's next round, unless sides or money reset first.
    rows = db.execute("""
        SELECT r.id, r.winner_team_id = $team AS won, n.buy_type AS next_buy,
               EXISTS (SELECT 1 FROM player_rounds p WHERE p.round_id = r.id
                       AND p.team_id = $team AND p.weapon = 'Operator') AS operator
        FROM rounds r
        JOIN games g ON g.id = r.game_id AND g.valid
        JOIN team_rounds t ON t.round_id = r.id AND t.team_id = $team
        LEFT JOIN rounds after ON after.game_id = r.game_id
             AND after.round_num = r.round_num + 1
             AND r.round_num <> 12 AND r.round_num < 24
        LEFT JOIN team_rounds n ON n.round_id = after.id AND n.team_id = $team
        WHERE lower(r.map) = lower($map) AND t.side = $side AND t.buy_type = $buy
    """, params).fetchall()
    ids = {r[0] for r in rows}

    sites: dict[str, int] = {}
    patterns: list[tuple[str, int]] = []
    if f.side == "ATK":
        for round_id, x, y in db.execute(
                "SELECT round_id, x, y FROM events WHERE type = 'plant'").fetchall():
            if round_id in ids:
                site = site_of(f.map.title(), x, y)
                sites[site] = sites.get(site, 0) + 1
        library = executes(db, Filters(map=f.map, team_id=f.team_id))
        patterns = sorted(((e.name, e.by_buy[f.buy_type]) for e in library.executes
                           if f.buy_type in e.by_buy), key=lambda p: -p[1])[:3]

    def next_buys(won: bool) -> dict[str, int]:
        found: dict[str, int] = {}
        for _, result, buy, _ in rows:
            if result == won and buy:
                found[buy] = found.get(buy, 0) + 1
        return found

    return Plan(
        rounds=len(rows), wins=sum(r[1] for r in rows), sites=sites, patterns=patterns,
        operator_rounds=sum(r[3] for r in rows),
        next_buy_after_win=next_buys(True), next_buy_after_loss=next_buys(False))
