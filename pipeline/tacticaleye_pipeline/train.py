"""Train the round predictor and score it on later matches it has not seen.

    python -m tacticaleye_pipeline.train

Split by date: oldest 64% to fit, next 16% to decide when to stop, newest 20% to
report. The model is derived from licensed data and is not committed.
"""

import json
from pathlib import Path

import duckdb
import numpy as np
import xgboost as xgb
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

from .config import db_path, model_dir
from .model import FEATURES, training_rows

# Which way each feature may push the attack's chance: more attacking money can
# never lower it, more defending money can never raise it. 0 = no rule.
DIRECTION = {
    "atk_loadout": 1, "def_loadout": -1, "loadout_diff": 1, "atk_buy": 1, "def_buy": -1,
    "atk_operators": 1, "def_operators": -1, "atk_ult_points": 1, "def_ult_points": -1,
}


def _scores(actual: np.ndarray, predicted: np.ndarray) -> dict:
    return {"auc": float(roc_auc_score(actual, predicted)),
            "brier": float(brier_score_loss(actual, predicted))}


def train(db: duckdb.DuckDBPyConnection, out: Path) -> dict:
    rows = sorted(training_rows(db), key=lambda r: (r[0], r[1]))
    x = np.array([r[2] for r in rows], dtype=float)
    y = np.array([r[3] for r in rows], dtype=int)
    at = np.array([r[0] for r in rows])
    stop_from, test_from = at[int(len(y) * 0.64)], at[int(len(y) * 0.8)]
    fit, stop, test = at < stop_from, (at >= stop_from) & (at < test_from), at >= test_from

    model = xgb.XGBClassifier(
        n_estimators=2000, learning_rate=0.03, max_depth=4, min_child_weight=5,
        subsample=0.8, colsample_bytree=0.8, eval_metric="logloss",
        early_stopping_rounds=50, random_state=0, enable_categorical=True,
        feature_types=["c" if name == "map" else "q" for name in FEATURES],
        monotone_constraints=tuple(DIRECTION.get(name, 0) for name in FEATURES),
    )
    model.fit(x[fit], y[fit], eval_set=[(x[stop], y[stop])], verbose=False)
    predicted = model.predict_proba(x[test])[:, 1]

    diff = x[:, [FEATURES.index("loadout_diff")]] / 1000
    simple = LogisticRegression().fit(diff[fit], y[fit])

    bins = np.clip((predicted * 10).astype(int), 0, 9)
    importance = model.get_booster().get_score(importance_type="gain")
    total = sum(importance.values()) or 1
    report = {
        "rounds": {"fit": int(fit.sum()), "stop": int(stop.sum()), "test": int(test.sum())},
        "test_from": test_from.date().isoformat(),
        "model": _scores(y[test], predicted),
        "money_only": _scores(y[test], simple.predict_proba(diff[test])[:, 1]),
        "coin_flip_brier": float(brier_score_loss(y[test], np.full(test.sum(), y[fit].mean()))),
        "calibration": [
            {"predicted": float(predicted[bins == b].mean()),
             "actual": float(y[test][bins == b].mean()), "rounds": int((bins == b).sum())}
            for b in range(10) if (bins == b).any()
        ],
        "importance": sorted(
            ((FEATURES[int(k[1:])], v / total) for k, v in importance.items()),
            key=lambda item: -item[1]),
    }
    out.mkdir(parents=True, exist_ok=True)
    model.save_model(out / "round_model.json")
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    with duckdb.connect(str(db_path()), read_only=True) as con:
        print(json.dumps(train(con, model_dir()), indent=2))
