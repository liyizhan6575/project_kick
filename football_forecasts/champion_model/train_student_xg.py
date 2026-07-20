"""Fit + bundle the STUDENT xG model (xg_student.pkl) — the Opta-deployable fallback.

StatsBomb's own xG uses freeze-frame geometry (defenders, keeper) that a live Opta feed can't see. The
student is a plain logistic model on the features Opta CAN see (distance, angle, body part, assisted,
free-kick), fit on StatsBomb non-penalty shots (free kicks included — free_kick is a feature) labelled
by goal, and validated against StatsBomb's xG as the reference floor. All six held-out tournaments
(the four backtests plus Copa 2024 / AFCON 2023) are excluded from the fit for cleanliness.

  python train_student_xg.py     → xg_student.pkl  (+ prints student-vs-StatsBomb-xG log-loss/AUC)
"""
import json
import os
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score

from xg import shot_features, STUDENT_FEATURES

SB = Path(os.environ.get("SB_ROOT", "/path/to/statsbomb_open_data/data"))   # or export SB_ROOT
HOLDOUT = [("43", "3"), ("43", "106"), ("55", "43"), ("55", "282"), ("223", "282"), ("1267", "107")]
N_MATCHES = 900


def main():
    exclude = set()
    for comp, s in HOLDOUT:
        for m in json.load(open(SB / "matches" / comp / f"{s}.json")):
            exclude.add(m["match_id"])
    ids = [mid for mid in sorted(int(p.stem) for p in (SB / "events").glob("*.json")) if mid not in exclude][:N_MATCHES]

    X, y, sbxg, grp = [], [], [], []
    for gi, mid in enumerate(ids):
        try:
            events = json.load(open(SB / "events" / f"{mid}.json", encoding="utf-8"))
        except Exception:
            continue
        for e in events:
            if e.get("type", {}).get("name") != "Shot":
                continue
            sh = e.get("shot", {})
            if (sh.get("type") or {}).get("name") == "Penalty" or not e.get("location"):
                continue
            f = shot_features(e)
            X.append([f[k] for k in STUDENT_FEATURES])
            y.append(int((sh.get("outcome") or {}).get("name") == "Goal"))
            sbxg.append(sh.get("statsbomb_xg") if sh.get("statsbomb_xg") is not None else np.nan)
            grp.append(gi)
    X, y, sbxg, grp = np.array(X), np.array(y), np.array(sbxg), np.array(grp)
    print(f"· {len(X)} non-penalty shots from {len(set(grp))} matches · {100*y.mean():.1f}% goals")

    test = grp % 5 == 0                                       # 20% held-out MATCHES (no shot leaks between train/test)
    model = LogisticRegression(max_iter=2000, C=1.0).fit(X[~test], y[~test])
    p = model.predict_proba(X[test])[:, 1]
    yt = y[test]
    ok = ~np.isnan(sbxg[test])                                # shots where StatsBomb also provides xG (the reference)
    print(f"· STUDENT   log-loss {log_loss(yt, p, labels=[0,1]):.4f}  AUC {roc_auc_score(yt, p):.3f}")
    print(f"· StatsBomb log-loss {log_loss(yt[ok], np.clip(sbxg[test][ok],1e-6,1-1e-6), labels=[0,1]):.4f}"
          f"  AUC {roc_auc_score(yt[ok], sbxg[test][ok]):.3f}   (the freeze-frame-aware reference floor)")

    model_full = LogisticRegression(max_iter=2000, C=1.0).fit(X, y)   # ship a model fit on ALL non-backtest shots
    out = Path(__file__).resolve().parent / "xg_student.pkl"
    joblib.dump({"model": model_full, "features": STUDENT_FEATURES,
                 "trained_excluding": ["WC2018", "WC2022", "Euro2020", "Euro2024", "Copa2024", "AFCON2023"]}, out)
    print(f"· wrote {out}")


if __name__ == "__main__":
    main()
