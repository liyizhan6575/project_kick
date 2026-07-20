"""StatsBomb open-data events -> normalized on-ball signals (the input the threat pipeline consumes).

One event file -> {"signals": [...], "home_id", "away_id"}. Coordinates are scaled to [0,1]
(StatsBomb pitch is 120x80). Carries are dropped here and re-inferred downstream (spadl.add_inferred_carries)
so the pipeline is feed-independent (Opta doesn't log carries either). Pass qualifiers mirror the Opta ids
the featurizer expects: 1=long/high, 2=cross, 4=through-ball.

home_id/away_id are inferred from the first two team-ids in event order (not the official home/away
designation); they feed only the `is_home` feature, derived identically at train and inference time.
"""
from __future__ import annotations

import json

# StatsBomb event-type name -> Opta-style type_id (only the on-ball actions the model uses)
_TYPE = {"Pass": 1, "Dribble": 3, "Ball Recovery": 49, "Interception": 8, "Clearance": 12,
         "Block": 74, "Miscontrol": 61, "Dispossessed": 50, "Foul Committed": 4}


def load_statsbomb(path) -> dict:
    """Parse one StatsBomb event JSON into {'signals', 'home_id', 'away_id'}."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    teams = []
    for e in data:
        t = e.get("team", {}).get("id")
        if t and t not in teams:
            teams.append(t)
    if len(teams) < 2:
        raise ValueError("fewer than two teams in event file")
    home_id, away_id = teams[0], teams[1]
    sigs = []
    for e in data:
        tn = e.get("type", {}).get("name")
        loc = e.get("location")
        sx = loc[0] / 120.0 if loc and len(loc) >= 2 else None
        sy = loc[1] / 80.0 if loc and len(loc) >= 2 else None
        sig = {"signal_type": "", "type_id": None, "quals": {},
               "chain_id": e.get("possession"), "event_id": e.get("id"),
               "minute": e.get("minute", 0) + e.get("second", 0) / 60.0,
               "period": e.get("period"), "team": e.get("team", {}).get("id"),
               "player_id": (e.get("player") or {}).get("id"),
               "start_x": sx, "start_y": sy, "end_x": None, "end_y": None,
               "outcome": None, "is_own_goal": False, "is_penalty": False}
        if tn == "Pass":
            p = e["pass"]; el = p.get("end_location")
            sig["type_id"] = 1
            if el and len(el) >= 2:
                sig["end_x"] = el[0] / 120.0; sig["end_y"] = el[1] / 80.0
            sig["outcome"] = 0 if p.get("outcome") else 1        # StatsBomb logs an 'outcome' only on INCOMPLETE passes
            if p.get("cross"):
                sig["quals"][2] = True
            if (p.get("technique") or {}).get("name") == "Through Ball":
                sig["quals"][4] = True
            if (p.get("height") or {}).get("name") == "High Pass" or (p.get("length") or 0) > 32:
                sig["quals"][1] = True
        elif tn == "Shot":
            sh = e["shot"]; el = sh.get("end_location"); oc = (sh.get("outcome") or {}).get("name")
            is_goal = oc == "Goal"
            sig["type_id"] = 16 if is_goal else 15
            sig["signal_type"] = "GOAL_CONFIRMED" if is_goal else "SHOT_MISSED"
            sig["is_penalty"] = (sh.get("type") or {}).get("name") == "Penalty"
            if el and len(el) >= 2:
                sig["end_x"] = el[0] / 120.0; sig["end_y"] = el[1] / 80.0
        elif tn == "Carry":
            continue                                             # carries re-inferred downstream (feed-independent)
        elif tn == "Dribble":
            sig["type_id"] = 3
            sig["outcome"] = 1 if (e["dribble"].get("outcome") or {}).get("name") == "Complete" else 0
        elif tn in _TYPE:
            sig["type_id"] = _TYPE[tn]
            sig["outcome"] = 1
        else:
            continue
        sigs.append(sig)
    return {"signals": sigs, "home_id": home_id, "away_id": away_id}
