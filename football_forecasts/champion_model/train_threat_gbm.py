"""Fit + bundle the threat GBM (threat_gbm.pkl) — LEAVE-TOURNAMENT-OUT, so every backtest tournament is
strictly out-of-sample (no leakage). Label = scores_next_k (did the possessing team score within the next
k=10 on-ball actions). This is the "GBM > xT" model; the notebook shows the held-out validation.

  python train_threat_gbm.py     → threat_gbm.pkl
"""
import json
import time
from pathlib import Path

import joblib
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import log_loss, roc_auc_score

import spadl
import features as F
from loader import load_statsbomb

SB = Path("/home/liyi/Documents/project_kick/kick_lab/data/statsbomb_open_data/data")   # edit to your StatsBomb path
K, N_TRAIN = 10, 500
NAMES = {("43", "3"): "WC2018", ("43", "106"): "WC2022", ("55", "43"): "Euro2020",
         ("55", "282"): "Euro2024", ("223", "282"): "Copa2024", ("1267", "107"): "AFCON2023"}
HOLDOUT = list(NAMES)                       # every backtest tournament excluded from training


def main():
    exclude = {m["match_id"] for comp, s in HOLDOUT for m in json.load(open(SB / "matches" / comp / f"{s}.json"))}
    print(f"· holding out {len(exclude)} matches ({len(HOLDOUT)} backtest tournaments)")
    ids = [m for m in sorted(int(p.stem) for p in (SB / "events").glob("*.json")) if m not in exclude][:N_TRAIN]

    frames, t, ok = [], time.time(), 0
    for idx, mid in enumerate(ids):
        try:
            fm = F.featurize_match(spadl.build_labeled(load_statsbomb(SB / "events" / f"{mid}.json"), k=K, with_carries=True))
        except Exception:
            continue
        if fm.empty:
            continue
        fm["is_test"] = (idx % 5 == 0)
        frames.append(fm)
        ok += 1
    df = F.featurize_matches(frames)
    df = df[df["sx"].notna() & df["sy"].notna()].reset_index(drop=True)
    print(f"· {ok} matches · {len(df)} on-ball actions · base rate {100*df['scores_next_k'].mean():.2f}%")

    tr, te = df[~df["is_test"]], df[df["is_test"]]
    gbm = HistGradientBoostingClassifier(categorical_features="from_dtype", learning_rate=0.05, max_iter=400,
                                         max_leaf_nodes=31, l2_regularization=1.0, early_stopping=True,
                                         validation_fraction=0.1, random_state=0)
    gbm.fit(tr[F.FEATURES], tr["scores_next_k"].astype(int))
    p = gbm.predict_proba(te[F.FEATURES])[:, 1]
    y = te["scores_next_k"].astype(int)
    print(f"· held-out AUC {roc_auc_score(y, p):.3f}  log-loss {log_loss(y, p, labels=[0,1]):.4f}")

    joblib.dump({"model": gbm, "FEATURES": F.FEATURES, "NUM_FEATURES": F.NUM_FEATURES,
                 "CAT_FEATURES": F.CAT_FEATURES, "k": K,
                 "trained_excluding": [NAMES[cs] for cs in HOLDOUT], "n_train_matches": ok},
                Path(__file__).resolve().parent / "threat_gbm.pkl")
    print("· wrote threat_gbm.pkl")


if __name__ == "__main__":
    main()
