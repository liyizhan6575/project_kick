"""Fit + bundle the threat GBM (threat_gbm.pkl) — LEAVE-TOURNAMENT-OUT: all six held-out tournaments
(the four backtests plus Copa 2024 / AFCON 2023) are strictly out-of-sample (no leakage). Label =
scores_next_k (did the possessing team score within the next k=10 on-ball actions). This is the
"GBM > xT" model; the notebook reproduces the held-out validation below.

  python train_threat_gbm.py     → threat_gbm.pkl
"""
import json
import os
import time
from pathlib import Path

import joblib
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import log_loss, roc_auc_score

import spadl
import features as F
from loader import load_statsbomb

SB = Path(os.environ.get("SB_ROOT", "/path/to/statsbomb_open_data/data"))   # or export SB_ROOT
K = 10

# Corpus = EVERY non-holdout match (the GBM itself fits on the 80% train split of it; the other 20%
# of matches produce the printed held-out AUC). A learning curve on a fixed held-out set (630
# matches) showed the score still climbing at the full corpus and never flattening:
#     400 matches 0.8071 · 800 0.8122 · 1600 0.8135 · 2520 0.8159 AUC
# (measured on the 26-feature model, before `outcome` was added — the LEVELS have since moved, the
# corpus-size argument is the shape). The old 500-match cap was leaving ~0.009 AUC unused. The
# hyperparameters below were probed, not guessed: 400 trees looked like a binding cap, but with
# max_iter=1000 the fit ran to 504 trees and scored no better — convergence, not starvation; lr=0.10
# was worse.
N_TRAIN = None                      # None = all of them; set an int to subsample for a quick run
NAMES = {("43", "3"): "WC2018", ("43", "106"): "WC2022", ("55", "43"): "Euro2020",
         ("55", "282"): "Euro2024", ("223", "282"): "Copa2024", ("1267", "107"): "AFCON2023"}
HOLDOUT = list(NAMES)               # all six held-out tournaments (4 backtests + Copa24 + AFCON23)


def main():
    exclude = {m["match_id"] for comp, s in HOLDOUT for m in json.load(open(SB / "matches" / comp / f"{s}.json"))}
    print(f"· holding out {len(exclude)} matches ({len(HOLDOUT)} held-out tournaments)")
    ids = [m for m in sorted(int(p.stem) for p in (SB / "events").glob("*.json")) if m not in exclude]
    if N_TRAIN:
        ids = ids[:N_TRAIN]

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

    n_train = int(sum(not fm["is_test"].iat[0] for fm in frames))    # matches the fit actually saw
    joblib.dump({"model": gbm, "FEATURES": F.FEATURES, "NUM_FEATURES": F.NUM_FEATURES,
                 "CAT_FEATURES": F.CAT_FEATURES, "k": K,
                 "trained_excluding": [NAMES[cs] for cs in HOLDOUT],
                 "n_corpus_matches": ok, "n_train_matches": n_train},
                Path(__file__).resolve().parent / "threat_gbm.pkl")
    print(f"· wrote threat_gbm.pkl  (fit on {n_train} of {ok} corpus matches; the rest are the test split)")


if __name__ == "__main__":
    main()
