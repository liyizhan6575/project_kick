"""xG for the attack/defense blend, with a documented conditional:

  • StatsBomb data present  -> use StatsBomb's own `statsbomb_xg` (freeze-frame-aware; the reference).
  • otherwise (e.g. Opta live) -> our STUDENT xG (xg_student.pkl): a logistic model on the features an
    Opta feed can also see (distance, angle, body part, assisted, free-kick), distilled to approximate
    StatsBomb xG. See train_student() / the notebook for how it is fit + validated.

Penalties are excluded from both (a spot-kick isn't open-play attacking quality).
"""
from collections import defaultdict
from pathlib import Path

import joblib
import numpy as np

_GOAL = (120.0, 40.0)          # StatsBomb goal centre; posts at y=36 and y=44
STUDENT_FEATURES = ["dist", "angle", "head", "left", "right", "assisted", "free_kick"]
_STUDENT_PATH = Path(__file__).resolve().parent / "xg_student.pkl"


def shot_features(e: dict):
    """Opta-deployable shot features from a StatsBomb Shot event."""
    x, y = (e.get("location") or [0.0, 0.0])[:2]
    dx = _GOAL[0] - x
    dist = (dx * dx + (_GOAL[1] - y) ** 2) ** 0.5
    angle = abs(np.arctan2(y - 36.0, dx) - np.arctan2(y - 44.0, dx))     # angle the goal subtends
    sh = e.get("shot", {})
    bp = (sh.get("body_part") or {}).get("name", "")
    return {"dist": dist, "angle": angle,
            "head": int(bp == "Head"), "left": int(bp == "Left Foot"), "right": int(bp == "Right Foot"),
            "assisted": int(bool(sh.get("key_pass_id"))),
            "free_kick": int((sh.get("type") or {}).get("name") == "Free Kick")}


def _open_play_shots(events):
    for e in events:
        if e.get("type", {}).get("name") == "Shot":
            sh = e.get("shot", {})
            if (sh.get("type") or {}).get("name") == "Penalty":
                continue
            yield e, sh


def statsbomb_match_xg(events) -> dict:
    """{team_id: summed non-penalty statsbomb_xg}."""
    out = defaultdict(float)
    for e, sh in _open_play_shots(events):
        out[e["team"]["id"]] += sh.get("statsbomb_xg") or 0.0
    return dict(out)


_student = None


def _load_student():
    global _student
    if _student is None and _STUDENT_PATH.exists():
        _student = joblib.load(_STUDENT_PATH)["model"]
    return _student


def student_match_xg(events) -> dict:
    """{team_id: summed non-penalty STUDENT xG} — the Opta-deployable fallback."""
    m = _load_student()
    if m is None:
        raise FileNotFoundError("xg_student.pkl not found — run train_student() first")
    out = defaultdict(float)
    for e, sh in _open_play_shots(events):
        f = shot_features(e)
        out[e["team"]["id"]] += float(m.predict_proba([[f[k] for k in STUDENT_FEATURES]])[0, 1])
    return dict(out)


def match_xg(events, prefer_student: bool = False) -> dict:
    """StatsBomb xG when available, else the student. `prefer_student=True` forces the fallback (for A/B)."""
    if prefer_student:
        return student_match_xg(events)
    sb = statsbomb_match_xg(events)
    return sb if sb else student_match_xg(events)
