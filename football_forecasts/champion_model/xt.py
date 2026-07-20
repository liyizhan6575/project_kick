"""Traditional Markov expected threat (xT) — the location-only baseline the GBM is measured against.

Karun Singh's formulation, fitted on the SAME SPADL action stream `threat.py`'s GBM consumes, so the
two are directly comparable. Over a coarse pitch grid, a team in possession of zone z either shoots
(immediate reward P(shot|z)·P(goal|shot,z)) or moves the ball on, inheriting the value of wherever it
ends up:

    xT(z) = P(shot|z)·P(goal|shot,z)  +  P(move|z)·Σ_z' T(z→z')·xT(z')

solved by value iteration. `T` is normalised by ALL move attempts from z (not just completions), so
the missing probability mass is a turnover penalty — matching the repo's football_metrics xT.

IMPORTANT — xT and the GBM answer DIFFERENT questions. xT is the expected goal value of possession at
a location; the GBM estimates P(the team scores within the next k on-ball actions). Their values are
not on a common scale, so the surfaces compare only qualitatively. The fair quantitative comparison is
to score BOTH against the same held-out label, which is what the notebook does.
"""
from __future__ import annotations

import numpy as np

__all__ = ["GRID_ROWS", "GRID_COLS", "MOVE_ACTIONS", "fit_xt", "xt_value"]

# Same resolution as the repo's football_metrics xT surface (rows = y / width, cols = x / length).
GRID_ROWS, GRID_COLS = 12, 16

MOVE_ACTIONS = ("pass", "carry", "take_on")


def _cells(xs, ys, rows=GRID_ROWS, cols=GRID_COLS):
    """Flat zone index for normalised [0,1] coordinates (row-major: y * cols + x)."""
    xs = np.clip(np.asarray(xs, dtype=float), 0.0, 1.0 - 1e-9)
    ys = np.clip(np.asarray(ys, dtype=float), 0.0, 1.0 - 1e-9)
    return (ys * rows).astype(int) * cols + (xs * cols).astype(int)


def fit_xt(rows, grid=(GRID_ROWS, GRID_COLS), eps=1e-5, max_iter=100):
    """Fit xT from SPADL action rows (as produced by `spadl.build_labeled`).

    Returns a dict with the converged `surface` (rows x cols) plus the components it was built from
    (`p_shot`, `p_goal`, `p_move`, `T`) so the notebook can show the pieces, not just the answer.
    """
    n_rows, n_cols = grid
    n = n_rows * n_cols

    sx, sy, ex, ey, act, goal, ok = [], [], [], [], [], [], []
    for r in rows:
        if r["start_x"] is None or r["start_y"] is None:
            continue
        if r.get("is_own_goal"):
            continue        # an own-goal row is a goal AGAINST the acting team, not a shot attempt —
            #                 counting it would inflate P(goal|shot) in the conceder's defensive zones
        a = r["action"]
        if a != "shot" and a not in MOVE_ACTIONS:
            continue
        sx.append(r["start_x"]); sy.append(r["start_y"])
        ex.append(r["end_x"] if r["end_x"] is not None else r["start_x"])
        ey.append(r["end_y"] if r["end_y"] is not None else r["start_y"])
        act.append(a); goal.append(bool(r["is_goal"])); ok.append(r.get("outcome") == 1)

    act = np.asarray(act); goal = np.asarray(goal); ok = np.asarray(ok)
    start = _cells(sx, sy, n_rows, n_cols)
    end = _cells(ex, ey, n_rows, n_cols)

    is_shot = act == "shot"
    is_move = ~is_shot
    total = np.bincount(start, minlength=n).astype(float)          # shots + moves attempted per zone
    safe = np.where(total == 0, 1.0, total)

    shots = np.bincount(start[is_shot], minlength=n).astype(float)
    goals = np.bincount(start[is_shot & goal], minlength=n).astype(float)
    moves = np.bincount(start[is_move], minlength=n).astype(float)

    p_shot = shots / safe
    p_move = moves / safe
    p_goal = np.divide(goals, shots, out=np.zeros(n), where=shots > 0)

    # T[i,j] = P(a move from i completes into j), normalised by ALL attempts from i (`moves`) so the
    # shortfall (failed moves) acts as a turnover penalty rather than being renormalised away.
    T = np.zeros((n, n))
    done = is_move & ok
    np.add.at(T, (start[done], end[done]), 1.0)
    T /= np.where(moves == 0, 1.0, moves)[:, None]

    reward = p_shot * p_goal
    xt = np.zeros(n)
    for it in range(1, max_iter + 1):
        nxt = reward + p_move * (T @ xt)
        diff = np.max(np.abs(nxt - xt))
        xt = nxt
        if diff < eps:
            break                       # `it` = iterations actually run, converged or not

    return {"surface": xt.reshape(n_rows, n_cols), "p_shot": p_shot.reshape(n_rows, n_cols),
            "p_goal": p_goal.reshape(n_rows, n_cols), "p_move": p_move.reshape(n_rows, n_cols),
            "T": T, "iterations": it, "residual": float(diff), "n_actions": int(total.sum())}


def xt_value(surface, xs, ys):
    """Look up xT for normalised [0,1] coordinates — the location-only score for a set of actions."""
    n_rows, n_cols = surface.shape
    return surface.ravel()[_cells(xs, ys, n_rows, n_cols)]
