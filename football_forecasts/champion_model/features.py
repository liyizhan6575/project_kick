"""Hand-crafted features for the threat GBM.

Featurizes labeled SPADL rows into a model matrix. Richer than location-only xT:
adds action type, set-piece phase, mechanics flags, action displacement, and cheap
sequence/tempo lags. Featurize PER MATCH then concat (lags must not cross match boundaries).
"""
from __future__ import annotations
import numpy as np
import pandas as pd

NUM_FEATURES = [
    "sx", "sy", "ex", "ey", "dx", "dy", "dist", "to_goal", "angle_goal",
    "prev_sx", "prev_sy", "lag2_sx", "lag2_sy", "dt", "tempo",
    "minute", "period", "is_home",
    "is_cross", "is_through", "is_long", "is_delivery",
    "opp_def_recency", "opp_def_dist",          # event-only defender-pressure proxies
    # Did the action come off? Without it the model saw WHERE a pass ended but not whether anyone
    # received it. Adding it was worth +0.0158 AUC on a 970k-action held-out set — nearly twice what
    # going from 500 to 3150 training matches bought (+0.0088) — and it ranks 3rd of 27 by permutation
    # importance, behind only the two end-location features. NaN for shots (~1.7%); the GBM splits on
    # missing natively.
    "outcome",
]
CAT_FEATURES = ["action_cat", "phase_cat"]
FEATURES = NUM_FEATURES + CAT_FEATURES

# Opponent actions that mark a defensive engagement — our event-only "pressure" signal.
DEF_ACTIONS = {"tackle", "interception", "clearance", "block", "ball_recovery", "aerial", "foul"}


def augment_context(rows: list[dict]) -> list[dict]:
    """Streaming, causal: stamp each on-ball action with proxies for opponent defensive pressure.

    `opp_def_recency` = minutes since the opponent's last defensive action.
    `opp_def_dist`    = distance (in THIS team's attack frame) from the ball to that action's
                        location (opponent coords flipped 1-x / 1-y). Small recency + small dist
                        ⇒ a defender just engaged right here ⇒ pressure. Pure on-ball inference —
                        no tracking data. Only past events used (causal).
    """
    last_def = {True: None, False: None}        # keyed by is_home: (minute, x, y) in that side's own frame
    for r in rows:
        ih = bool(r["is_home"])
        opp = last_def[not ih]
        sx, sy = r["start_x"], r["start_y"]
        if opp is not None and sx is not None and sy is not None:
            om, ox, oy = opp
            r["opp_def_recency"] = max(0.0, r["minute"] - om)
            r["opp_def_dist"] = float(np.hypot(sx - (1.0 - ox), sy - (1.0 - oy)))
        else:
            r["opp_def_recency"] = None
            r["opp_def_dist"] = None
        if r["action"] in DEF_ACTIONS and sx is not None and sy is not None:
            last_def[ih] = (r["minute"], sx, sy)
    return rows


def featurize_match(rows: list[dict]) -> pd.DataFrame:
    """One match's labeled SPADL rows -> feature frame (lags + context stay within the match)."""
    augment_context(rows)
    df = pd.DataFrame(rows)
    if df.empty:
        return df

    df["sx"] = df["start_x"]; df["sy"] = df["start_y"]
    df["ex"] = df["end_x"].where(df["end_x"].notna(), df["sx"])
    df["ey"] = df["end_y"].where(df["end_y"].notna(), df["sy"])
    df["dx"] = df["ex"] - df["sx"]
    df["dy"] = df["ey"] - df["sy"]
    df["dist"] = np.hypot(df["dx"].fillna(0), df["dy"].fillna(0))
    df["to_goal"] = np.hypot(1.0 - df["sx"].fillna(0.5), 0.5 - df["sy"].fillna(0.5))
    df["angle_goal"] = np.arctan2(0.5 - df["sy"].fillna(0.5), (1.0 - df["sx"].fillna(0.5)).clip(lower=1e-3))

    df["prev_sx"] = df["sx"].shift(1); df["prev_sy"] = df["sy"].shift(1)
    df["lag2_sx"] = df["sx"].shift(2); df["lag2_sy"] = df["sy"].shift(2)
    df["dt"] = (df["minute"] - df["minute"].shift(1)).clip(lower=0)
    df["tempo"] = df["dist"] / (df["dt"] * 60.0 + 1e-3)

    df["is_home"] = df["is_home"].astype(int)
    df["outcome"] = pd.to_numeric(df["outcome"], errors="coerce")   # None (shots) -> NaN, not object
    for c in ["is_cross", "is_through", "is_long", "is_delivery"]:
        df[c] = df[c].astype(int)
    df["action_cat"] = df["action"].astype("category")
    df["phase_cat"] = df["phase_origin"].astype("category")
    return df


def featurize_matches(match_frames: list[pd.DataFrame]) -> pd.DataFrame:
    """Concat per-match feature frames; normalize categorical dtypes across the union."""
    df = pd.concat(match_frames, ignore_index=True)
    df["action_cat"] = df["action"].astype("category")
    df["phase_cat"] = df["phase_origin"].astype("category")
    return df
