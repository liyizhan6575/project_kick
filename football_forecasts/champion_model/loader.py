"""StatsBomb open-data events -> normalised on-ball signals (the input the threat pipeline consumes).

One event file -> {"signals": [...], "home_id", "away_id"}. Coordinates are scaled to [0,1]
(StatsBomb pitch is 120x80). Carries are dropped here and re-inferred downstream (spadl.add_inferred_carries)
so the pipeline is feed-independent (Opta doesn't log carries either). Pass qualifiers mirror the Opta ids
the featurizer expects: 1=long/high, 2=cross, 4=through-ball.

home_id/away_id are inferred from the first two team-ids in event order (not the official home/away
designation); they feed only the `is_home` feature, derived identically at train and inference time.

DELIBERATE OMISSIONS — this adapter is capped by what Opta ALSO provides, so the model never learns a
signal it would lose in production:
  * `Pressure` is dropped because the Opta feed has no equivalent. `features.augment_context` therefore
    reconstructs a defender-pressure PROXY from on-ball defensive actions instead. Using StatsBomb's
    real Pressure events would train a model that cannot be deployed — the parity rule outranks it.
  * The gk_* actions are likewise unmapped (StatsBomb `Goal Keeper` events); the model is on-ball only.

FEED FACTS worth knowing before you plot or featurize:
  * Only Pass, Carry and Shot carry an end location; every other action is a POINT event whose end
    defaults to its start. Anything drawing actions as arrows must handle that or render nothing.
  * The set-piece qualifiers `spadl.DELIVERY_QUALS` keys on (5/6/107/124/279) are Opta-only and never
    set here, so `is_delivery` is always False and `phase_origin` always "open_play" on this feed.
  * Own goals arrive as a dedicated `Own Goal Against` event on the CONCEDING team (its location sits
    at that team's own goal, x ~ 0-20 in their attacking frame). We map it to a goal row with
    `is_own_goal=True` so `spadl.generate_labels` credits the k-action label to the opponent and the
    goal absorbs label windows like any other; the mirror `Own Goal For` is skipped (double-count).
"""
from __future__ import annotations

import json

# StatsBomb event-type name -> Opta-style type_id (only the on-ball actions the model uses)
_TYPE = {"Pass": 1, "Dribble": 3, "Ball Recovery": 49, "Interception": 8, "Clearance": 12,
         "Block": 74, "Miscontrol": 61, "Dispossessed": 50, "Foul Committed": 4}

# StatsBomb files tackles and aerials as `Duel` events with a sub-type, so they need unpacking rather
# than a flat name lookup. Opta exposes both, so including them keeps feed parity.
# The two sets are identical on purpose: both event types share StatsBomb's duel-outcome vocabulary.
# (Bare "Success" never occurs in the open data for either, but it is in StatsBomb's spec.)
_TACKLE_WON = {"Won", "Success", "Success In Play", "Success Out"}
_INTERCEPTION_WON = {"Won", "Success", "Success In Play", "Success Out"}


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
        elif tn == "Own Goal Against":
            # The conceding team's event, located at their own goal. Emitted as a goal row with
            # is_own_goal=True: generate_labels credits the goal to the OPPONENT and the window
            # absorbs at it. ("Own Goal For" is the benefiting team's mirror — skipped, or the
            # same goal would be counted twice.)
            sig["type_id"] = 16
            sig["signal_type"] = "GOAL_CONFIRMED"
            sig["is_own_goal"] = True
        elif tn == "Carry":
            continue                                             # carries re-inferred downstream (feed-independent)
        elif tn == "Dribble":
            sig["type_id"] = 3
            sig["outcome"] = 1 if (e["dribble"].get("outcome") or {}).get("name") == "Complete" else 0
        elif tn == "Duel":
            d = e.get("duel") or {}
            dtype = (d.get("type") or {}).get("name") or ""
            if dtype == "Tackle":
                sig["type_id"] = 7                                   # SPADL 'tackle'
                sig["outcome"] = int((d.get("outcome") or {}).get("name") in _TACKLE_WON)
            elif dtype.startswith("Aerial"):
                sig["type_id"] = 44                                  # SPADL 'aerial'
                sig["outcome"] = 0        # StatsBomb logs only the LOSER of an aerial ("Aerial Lost")
            else:
                continue          # future-proofing: the open data has only Tackle / Aerial Lost sub-types
        elif tn in _TYPE:
            sig["type_id"] = _TYPE[tn]
            # Success/failure where StatsBomb actually records it. Blanket outcome=1 was wrong for
            # interceptions (38% of the open data's are Lost In Play / Lost Out) and ball recoveries
            # (7.6% carry recovery_failure); miscontrol and dispossessed are failures by definition.
            if tn == "Interception":
                sig["outcome"] = int((e.get("interception") or {}).get("outcome", {}).get("name")
                                     in _INTERCEPTION_WON)
            elif tn == "Ball Recovery":
                sig["outcome"] = int(not (e.get("ball_recovery") or {}).get("recovery_failure", False))
            elif tn in ("Miscontrol", "Dispossessed"):
                sig["outcome"] = 0
            else:
                sig["outcome"] = 1
        else:
            continue
        sigs.append(sig)
    return {"signals": sigs, "home_id": home_id, "away_id": away_id}
