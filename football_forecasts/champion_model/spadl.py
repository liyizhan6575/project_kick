"""SPADL extractor + k-action value-label generator for the threat model.

Operates on the normalised **signal dict** the loader produces (`loader.load_statsbomb`
for StatsBomb open data; the production Opta path shares this schema, but its adapter and
feed are proprietary and not shipped here) — one normalizer, identical semantics across feeds.

Two stages:
  1. `signals_to_spadl(signals, home_id, away_id)` -> canonical action rows.
  2. `generate_labels(rows, home_id, away_id, k=...)` -> adds `scores_next_k`
     / `concedes_next_k` to each row.

LABEL LOOKAHEAD IS OFFLINE-ONLY. The k-action window looks *forward* over the
action stream — that's fine because it builds **training labels**, not live
inference. At deploy time the model emits V(state) with no lookahead; only the
training target is constructed this way.
"""
from __future__ import annotations

# ── canonical action vocabulary (both feeds share Opta type_ids post-adaptation)
TYPE_ID_TO_ACTION = {
    1: "pass",        3: "take_on",     7: "tackle",        8: "interception",
    12: "clearance",  44: "aerial",     49: "ball_recovery", 50: "dispossessed",
    61: "ball_touch", 74: "block",      4: "foul",
    10: "gk_save",    11: "gk_claim",   41: "gk_punch",     52: "gk_pickup",
    54: "gk_sweeper", 59: "gk_sweeper",
}
SHOT_TYPE_IDS = {13, 14, 15, 16, 38, 39}
SHOT_SIGNALS  = {"GOAL_CONFIRMED", "SHOT_SAVED", "SHOT_POST", "SHOT_BLOCKED", "SHOT_MISSED"}
GOAL_OUTCOME  = "GOAL_CONFIRMED"

# set-piece DELIVERY qualifiers -> origin label (parity-safe: present in both feeds)
DELIVERY_QUALS = {6: "corner", 5: "free_kick", 107: "throw_in", 124: "goal_kick", 279: "kick_off"}

SKIP_SIGNALS      = {"CHAIN_END"}                                      # Opta-only boundary marker
LIFECYCLE_SIGNALS = {"SUBSTITUTION", "CARD_SHOWN", "PERIOD_END", "PERIOD_START"}


def signals_to_spadl(signals: list[dict], home_id, away_id) -> list[dict]:
    """Reduce a feed's signal stream to canonical SPADL action rows.

    Carries are folded out (SB emits them as `type_id=None` rows; Opta has none),
    keeping the k-action count feed-independent. Set-piece *deliveries* are flagged
    (not dropped); `phase_origin` is computed in-layer from delivery quals so it does
    NOT depend on Opta's native `play_pattern`.
    """
    rows, chain_origin = [], {}
    for sig in signals:
        st  = sig.get("signal_type")
        tid = sig.get("type_id")
        if (sig.get("period") or sig.get("period_id")) == 5:
            continue        # penalty shootout (period 5 on both feeds) — not open play; its "shots"
            #                 would enter training as forced-negative labels (pens can't set is_goal)
        if st in SKIP_SIGNALS:
            continue
        if tid is None and st == "CHAIN_UPDATE":           # carry -> fold out
            continue
        if st in LIFECYCLE_SIGNALS:
            continue

        if tid in SHOT_TYPE_IDS or st in SHOT_SIGNALS:
            action = "shot"
        else:
            action = TYPE_ID_TO_ACTION.get(tid)
        if action is None:
            continue

        is_pen = bool(sig.get("is_penalty"))
        quals = sig.get("quals") or {}
        origin = next((lbl for q, lbl in DELIVERY_QUALS.items() if q in quals), None)
        is_delivery = origin is not None
        cid = sig.get("chain_id")
        if is_delivery and cid is not None:
            chain_origin[cid] = origin
        phase_origin = chain_origin.get(cid, "open_play")

        rows.append({
            "event_id": sig.get("event_id"),                   # carried through for per-event mapping (None for carries)
            "minute": sig.get("minute"),
            "period": sig.get("period") or sig.get("period_id"),
            "team": sig.get("team"),
            "is_home": sig.get("team") == home_id,
            "player_id": sig.get("player_id"),
            "chain_id": cid,
            "action": action,
            "shot_outcome": st if action == "shot" else None,
            # Penalty goals are NOT goals for the threat value signal — the goals and xG channels are both
            # non-penalty, so the k-action labels stay consistent with them (a spot-kick isn't open play).
            "is_goal": action == "shot" and st == GOAL_OUTCOME and not is_pen,
            "is_penalty": is_pen,
            "is_own_goal": bool(sig.get("is_own_goal")),
            "start_x": sig.get("start_x"), "start_y": sig.get("start_y"),
            "end_x": sig.get("end_x"),     "end_y": sig.get("end_y"),
            "outcome": sig.get("outcome"),
            "is_delivery": is_delivery,
            "phase_origin": phase_origin,
            "is_cross": 2 in quals, "is_through": 4 in quals, "is_long": 1 in quals,
        })
    return rows


def generate_labels(rows: list[dict], home_id, away_id,
                    k: int = 10, max_gap_sec: float = 25.0) -> list[dict]:
    """Add symmetric k-action value labels to each action row, in place.

    For action `i` (team T), look forward over the next `k` actions (inclusive of `i`)
    and stop early at: the FIRST goal (absorbing), a period boundary, or a stoppage
    longer than `max_gap_sec`. Then:
        scores_next_k   = 1 if the first goal in the window is T's          else 0
        concedes_next_k = 1 if the first goal in the window is the opponent's else 0
    Own goals are credited to the opponent of the shot's team.
    """
    def _opp(team):
        return away_id if team == home_id else home_id

    n = len(rows)
    for r in rows:
        r["scores_next_k"] = 0
        r["concedes_next_k"] = 0

    for i in range(n):
        team_i   = rows[i]["team"]
        period_i = rows[i]["period"]
        last_min = rows[i]["minute"]
        for j in range(i, min(i + k, n)):
            rj = rows[j]
            if rj["period"] != period_i:                    # don't cross period boundary
                break
            mj = rj["minute"]
            if mj is not None and last_min is not None:
                if (mj - last_min) * 60.0 > max_gap_sec:    # long stoppage -> window dies
                    break
                last_min = mj
            if rj["is_goal"]:
                scorer = _opp(rj["team"]) if rj["is_own_goal"] else rj["team"]
                if scorer == team_i:
                    rows[i]["scores_next_k"] = 1
                else:
                    rows[i]["concedes_next_k"] = 1
                break                                        # absorbing at first goal
    return rows


# Pitch + "impactful carry" thresholds. We credit a carry only when the ball is carried a
# meaningful distance TOWARD GOAL (FBref/StatsBomb "progressive carry" convention) — a sideways
# or backward carry isn't impactful even if long. Measured in real metres (mixed-axis normalised
# distance is wrong: 0.05 in x ≈ 5.25m but 0.05 in y ≈ 3.4m).
PITCH_L, PITCH_W = 105.0, 68.0
CARRY_PROG_OWN_M = 10.0     # from own half:      ≥ 10m toward goal
CARRY_PROG_OPP_M = 5.0      # from opponent half: ≥  5m toward goal
_BOX_X = 1.0 - 16.5 / PITCH_L                      # penalty-box depth
_BOX_YLO = (PITCH_W - 40.3) / 2 / PITCH_W          # penalty-box width
_BOX_YHI = 1.0 - _BOX_YLO


def _goal_dist_m(x, y):
    return (((1.0 - x) * PITCH_L) ** 2 + ((0.5 - y) * PITCH_W) ** 2) ** 0.5


def _impactful_carry(pex, pey, csx, csy) -> bool:
    """Carry is credited iff it advances the ball enough TOWARD goal (location-scaled),
    or ends in the box with any forward progress (a short carry inside the box still counts)."""
    prog = _goal_dist_m(pex, pey) - _goal_dist_m(csx, csy)        # metres gained toward goal
    if prog >= (CARRY_PROG_OWN_M if pex < 0.5 else CARRY_PROG_OPP_M):
        return True
    return csx >= _BOX_X and _BOX_YLO <= csy <= _BOX_YHI and prog > 0.0


def add_inferred_carries(rows: list[dict]) -> list[dict]:
    """Insert inferred CARRY actions on the flat stream — computed identically on BOTH feeds.

    A carry connects the end of one action to the start of the next action by the SAME team in
    the SAME possession, attributed to the next action's player (they carried the ball to where
    they act). Opta emits no carry events and StatsBomb's observed carries don't exist on Opta —
    so we DROP observed carries and re-derive them here the same way on both feeds, preserving
    parity while restoring carry credit. Only IMPACTFUL (progressive) carries are inserted.
    """
    out = []
    for i, cur in enumerate(rows):
        if i > 0:
            prev = rows[i - 1]
            same = (prev["team"] == cur["team"] and prev["chain_id"] is not None
                    and prev["chain_id"] == cur["chain_id"])
            pex = prev["end_x"] if prev["end_x"] is not None else prev["start_x"]
            pey = prev["end_y"] if prev["end_y"] is not None else prev["start_y"]
            csx, csy = cur["start_x"], cur["start_y"]
            if same and None not in (pex, pey, csx, csy) and not cur["is_delivery"]:
                if _impactful_carry(pex, pey, csx, csy):
                    out.append({
                        "event_id": None,                 # inferred, not observed — no feed event to map to
                        "minute": cur["minute"], "period": cur["period"],
                        "team": cur["team"], "is_home": cur["is_home"],
                        "player_id": cur["player_id"], "chain_id": cur["chain_id"],
                        "action": "carry", "shot_outcome": None,
                        "is_goal": False, "is_penalty": False, "is_own_goal": False,
                        "start_x": pex, "start_y": pey, "end_x": csx, "end_y": csy,
                        "outcome": 1, "is_delivery": False,
                        "phase_origin": cur["phase_origin"],
                        "is_cross": False, "is_through": False, "is_long": False,
                    })
        out.append(cur)
    return out


def build_labeled(feed: dict, k: int = 10, max_gap_sec: float = 25.0,
                  with_carries: bool = False) -> list[dict]:
    """Convenience: a `{home_id, away_id, signals}` feed dict -> labelled SPADL rows.

    `with_carries=True` re-inserts inferred carries (shared algorithm, both feeds) so ball
    progression gets credited. Labels (`scores_next_k`, `concedes_next_k`) are then computed
    over the carry-augmented stream.
    """
    rows = signals_to_spadl(feed["signals"], feed["home_id"], feed["away_id"])
    if with_carries:
        rows = add_inferred_carries(rows)
    return generate_labels(rows, feed["home_id"], feed["away_id"], k=k, max_gap_sec=max_gap_sec)
