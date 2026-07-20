"""Per-action THREAT = our GBM's estimate of P(the team scores within the next k on-ball actions),
credited as the positive value-add of each action: threat_i = max(0, V_i - V_{i-1}) for consecutive
same-team, same-period non-shot actions. This is the deployed "GBM > xT" model (held-out AUC printed
by train_threat_gbm.py); the bundled .pkl was trained with all six held-out tournaments excluded —
the four backtests plus Copa 2024 and AFCON 2023 (no leakage).
"""
from pathlib import Path

import joblib
import numpy as np

import spadl
import features as F
from loader import load_statsbomb

_ART_PATH = Path(__file__).resolve().parent / "threat_gbm.pkl"
_ART = None


def _art():
    """Lazy-load the bundled GBM artifact (mirrors xg._load_student): importing this module
    shouldn't force the pickle, and a version mismatch then surfaces at call time, not import time."""
    global _ART
    if _ART is None:
        _ART = joblib.load(_ART_PATH)
    return _ART


def __getattr__(name):
    """PEP 562: keep threat.GBM / .FEAT / .K / .EXCLUDED as module attributes, but resolve them
    (and trigger the lazy load) only on first access rather than at import time."""
    art = _art()
    if name == "GBM":
        return art["model"]
    if name == "FEAT":
        return art["FEATURES"]
    if name == "K":
        return art["k"]
    if name == "EXCLUDED":
        return art.get("trained_excluding", [])
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def action_values(feed: dict):
    """On-ball actions of one match with GBM value V and per-action positive-ΔV threat."""
    art = _art()
    gbm, feat, k = art["model"], art["FEATURES"], art["k"]
    df = F.featurize_match(spadl.build_labeled(feed, k=k, with_carries=True))
    df = df[df["sx"].notna() & df["sy"].notna()].reset_index(drop=True)
    if df.empty:
        return df
    df["V"] = gbm.predict_proba(df[feat])[:, 1]
    # ΔV only between consecutive same-team actions IN THE SAME PERIOD — label generation stops at
    # period boundaries (spadl.generate_labels), so crediting a half-time V jump would invent threat.
    same = df["team"].eq(df["team"].shift(1)) & df["period"].eq(df["period"].shift(1))
    dv = (df["V"] - df["V"].shift(1)).where(same, 0.0).clip(lower=0.0)
    df["threat"] = np.where(df["action"].eq("shot"), 0.0, dv.fillna(0.0))
    return df


def match_threat(events_path) -> dict:
    """{team_id: total ΔV threat} for one StatsBomb match."""
    df = action_values(load_statsbomb(events_path))
    if df.empty:
        return {}
    return {int(k): float(v) for k, v in df.groupby("team")["threat"].sum().items()}
