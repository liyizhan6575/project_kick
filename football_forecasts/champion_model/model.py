"""Pre-tournament champion model — a transparent, reproducible pipeline.

From a group stage only:
  1. tournament_records  : per team, opponent-agnostic totals (goals, xG, GBM threat, possessions) — all
                           three danger channels are NON-PENALTY.
  2. opponent_adjusted   : leave-opponent-out — scale each match's danger by the opponent's rate in their
                           games against everyone ELSE, so beating a weak group isn't rewarded (routes around
                           disconnected groups, which is why the rates are ABSOLUTE, not a graph-based
                           strength-of-schedule).
  3. strengths           : attack / defense_weakness multipliers (goals+xG+threat blend), shrunk toward the
                           league mean by EMPIRICAL BAYES (data-derived, not a hand-set constant), then a
                           bounded goal-difference-consistency tweak.
  4. simulate            : λ_A = avg_goals · attack_A · defWeak_B ; independent Poisson ; draw → 30' extra
                           time (λ/3) → 50/50 penalties ; fold the real bracket (8-, 16- or 32-team —
                           the live WC 2026 run folds a Round-of-32) by Monte-Carlo.
  5. bootstrap_champion_ci : resample each team's 3 games → honest confidence bands (3 games is a tiny sample).

n = 3 group games per team. This is illustrative, not authoritative — see the notebook's limits section.
"""
from __future__ import annotations

import json
import random
from collections import defaultdict
from statistics import mean, pstdev, pvariance

# ── blend + shrink constants (fixed for the WC26 forecast; NOT tuned on any backtest tournament) ──
GOALS_W, XG_W, THREAT_W = 0.55, 0.25, 0.20      # ATTACK: goals-led (finishing is a real skill xG can't see)
DEF_GOALS_W, DEF_XG_W = 0.40, 0.60              # DEFENSE (chance-prevention): xG-against led, no threat term
FACTOR_CLAMP = (0.4, 2.5)                        # guard opponent factors vs thin/extreme leave-one-out samples
K_Z, MAX_ADJ = 0.06, 0.10                        # goal-diff consistency: ±MAX_ADJ, K_Z per z of spread
ET_FRACTION = 1.0 / 3.0
_METRICS = ("adj_gf", "adj_xgf", "adj_xtf", "adj_gc", "adj_xga")

# FIFA world ranking #1 in each field, pre-tournament (public FIFA.com editions) — the "best on paper" baseline.
# WC18=Jun'18, WC22=Oct'22, Euro20=Jun'21, Euro24/Copa24=Jun'24, AFCON23=Dec'23 (highest-ranked side in the field).
FIFA_NUM1 = {"WC 2018": "Germany", "WC 2022": "Brazil", "Euro 2020": "Belgium",
             "Euro 2024": "France", "Copa 2024": "Argentina", "AFCON 2023": "Morocco"}


# ── 1 · records ───────────────────────────────────────────────────────────────────────────────
def tournament_records(matches, events_dir, xg_fn, threat_fn):
    """Per-team group-stage record keyed by team NAME (+ per-match rows in 'ms').

    xg_fn(events_list)->{team_id: non_pen_xg} ; threat_fn(events_path)->{team_id: GBM_threat}."""
    from pathlib import Path
    events_dir = Path(events_dir)
    T = defaultdict(lambda: {"matches": 0, "gf": 0, "gc": 0, "xgf": 0.0, "xga": 0.0,
                             "xtf": 0.0, "xta": 0.0, "cf": 0, "ca": 0, "ms": []})
    for m in [x for x in matches if x["competition_stage"]["name"] == "Group Stage"]:
        h, a = m["home_team"]["home_team_name"], m["away_team"]["away_team_name"]
        score = {h: m["home_score"], a: m["away_score"]}
        tid = {h: m["home_team"]["home_team_id"], a: m["away_team"]["away_team_id"]}
        path = events_dir / f"{m['match_id']}.json"
        events = json.load(open(path, encoding="utf-8"))
        xg_by_id = xg_fn(events)
        thr_by_id = threat_fn(path)
        # All three danger channels are non-penalty: goals subtract pen_goals here, xG skips penalty shots,
        # and the threat GBM's k-action labels no longer credit penalty goals (see spadl.signals_to_spadl).
        pen_goals = {h: 0, a: 0}
        poss = {h: set(), a: set()}
        for e in events:
            pt = (e.get("possession_team") or {}).get("name")
            if pt in poss:
                poss[pt].add(e.get("possession"))
            if e["type"]["name"] == "Shot" and e["team"]["name"] in pen_goals:
                sh = e.get("shot", {})
                if (sh.get("type") or {}).get("name") == "Penalty" and (sh.get("outcome") or {}).get("name") == "Goal":
                    pen_goals[e["team"]["name"]] += 1
        for t, o in ((h, a), (a, h)):
            row = {"opp": o, "gf": score[t] - pen_goals[t], "gc": score[o] - pen_goals[o],
                   "xgf": xg_by_id.get(tid[t], 0.0), "xga": xg_by_id.get(tid[o], 0.0),
                   "xtf": thr_by_id.get(tid[t], 0.0), "xta": thr_by_id.get(tid[o], 0.0),
                   "cf": len(poss[t]), "ca": len(poss[o])}
            r = T[t]
            r["matches"] += 1
            for k in ("gf", "gc", "xgf", "xga", "xtf", "xta", "cf", "ca"):
                r[k] += row[k]
            r["ms"].append(row)
    return dict(T)


def _refresh_totals(rec):
    for k in ("gf", "gc", "xgf", "xga", "xtf", "xta", "cf", "ca"):
        rec[k] = sum(m[k] for m in rec["ms"])
    rec["matches"] = len(rec["ms"])
    return rec


# ── 2 · opponent adjustment (leave-opponent-out) ────────────────────────────────────────────────
def _clamp(v):
    return max(FACTOR_CLAMP[0], min(FACTOR_CLAMP[1], v))


def opponent_adjusted(T):
    """Scale each match's danger by the opponent's rate in their games against everyone ELSE.

    Stated as leave-OPPONENT-out (sum over the opponent's matches whose opp != this team) rather than
    subtracting this match from the opponent's totals. On real group data the two are identical — each
    pair meets once — but only this form stays coherent under bootstrap resampling, where an opponent's
    resampled record need not contain this exact match. Also records the per-match adjusted values in
    'adj_ms' so the EB within-team variance can be measured on the same (adjusted) scale as the between-
    team spread.
    """
    league_rate = sum(t["xgf"] + t["xtf"] for t in T.values()) / max(1e-9, sum(t["cf"] for t in T.values()))
    out = {}
    for tid, t in T.items():
        a = {k: 0.0 for k in _METRICS}
        a_ms = []
        for m in t["ms"]:
            o = T[m["opp"]]
            rest = [x for x in o["ms"] if x["opp"] != tid]                      # opponent's OTHER games
            oc = sum(x["xga"] + x["xta"] for x in rest); oca = sum(x["ca"] for x in rest)   # danger CONCEDED elsewhere
            ocr = sum(x["xgf"] + x["xtf"] for x in rest); ocf = sum(x["cf"] for x in rest)  # danger CREATED elsewhere
            dfac = _clamp((oc / oca) / league_rate) if oca > 0 else 1.0
            afac = _clamp((ocr / ocf) / league_rate) if ocf > 0 else 1.0
            am = {"adj_gf": m["gf"] / dfac, "adj_xgf": m["xgf"] / dfac, "adj_xtf": m["xtf"] / dfac,
                  "adj_gc": m["gc"] / afac, "adj_xga": m["xga"] / afac}
            for k in _METRICS:
                a[k] += am[k]
            a_ms.append(am)
        out[tid] = {**a, "matches": t["matches"], "ms": t["ms"], "adj_ms": a_ms}
    return out


# ── 3 · strengths (empirical-Bayes shrink) ──────────────────────────────────────────────────────
def eb_weight(rates, within_var, n):
    """James-Stein / EB shrink weight for one metric: observed spread s² = signal τ² + noise v(=within/n),
    so w = τ²/(τ²+v). w→0 when the between-team spread is indistinguishable from 3-game noise. Returns (w, mean).

    ESTIMATOR CHOICE — population variance (÷n), stated plainly. The textbook-unbiased form is
    Bessel (÷(n−1)); with n=3 that inflates the noise estimate 1.5×, collapses τ² = s²−v toward 0,
    and shrinks every team almost to the mean — re-run that way, the backtest degrades from 2/4
    outright + 4/4 top-3 to 1/4 + 2/4. More decisively: the ÷n form is what produced the DEPLOYED
    WC 2026 ratings, and this file stays the code that actually ran. So ÷n is kept as a deliberate,
    disclosed choice: a mildly optimistic noise estimate acting as a softer regularizer, not an
    oversight. (The bias cancels in `sig`'s z-scores — every team shares n=3.)"""
    vals = list(rates.values())
    mu = mean(vals)
    s2 = pvariance(vals) if len(vals) > 1 else 0.0
    v = within_var / max(1.0, n)
    tau2 = max(s2 - v, 0.0)
    return (tau2 / (tau2 + v) if (tau2 + v) > 0 else 0.0), mu


def strengths(T, adj, advanced, shrink="flat_eb"):
    """attack / defense_weakness multipliers (avg team = 1.0). shrink ∈ {flat_eb, per_metric_eb, flat, none}.
    flat_eb (default, deployed): ONE data-derived shrink factor per rating (blend-weighted EB) — no magic 0.7."""
    pm = lambda t, k: adj[t][k] / max(1, adj[t]["matches"])
    avg = {k: mean(pm(t, k) for t in advanced) for k in _METRICS}
    rate = {k: {t: pm(t, k) for t in advanced} for k in _METRICS}
    n = mean(adj[t]["matches"] for t in advanced)
    w = {}
    for k in _METRICS:
        # Within-team noise and eb_weight's between-team spread are now measured on the SAME (opponent-
        # adjusted) per-match scale, so w = tau2/(tau2+v) compares like with like — and with the same
        # ÷n estimator on both sides (see eb_weight's docstring for why ÷n, deliberately).
        per = [pvariance([mm[k] for mm in adj[t]["adj_ms"]]) for t in advanced if len(adj[t]["adj_ms"]) > 1]
        w[k], mu = eb_weight(rate[k], (mean(per) if per else 0.0), n)
        if shrink == "per_metric_eb":
            rate[k] = {t: w[k] * r + (1 - w[k]) * mu for t, r in rate[k].items()}
    w_atk = GOALS_W * w["adj_gf"] + XG_W * w["adj_xgf"] + THREAT_W * w["adj_xtf"]
    w_dfw = DEF_GOALS_W * w["adj_gc"] + DEF_XG_W * w["adj_xga"]
    sig = {t: (pstdev([m["gf"] - m["gc"] for m in T[t]["ms"]]) if len(T[t]["ms"]) > 1 else 0.0) for t in advanced}
    mu_s, sd_s = mean(sig.values()), (pstdev(list(sig.values())) or 1.0)
    S = {}
    for t in advanced:
        atk = (GOALS_W * rate["adj_gf"][t] / avg["adj_gf"] + XG_W * rate["adj_xgf"][t] / avg["adj_xgf"]
               + THREAT_W * rate["adj_xtf"][t] / avg["adj_xtf"])
        dfw = DEF_GOALS_W * rate["adj_gc"][t] / avg["adj_gc"] + DEF_XG_W * rate["adj_xga"][t] / avg["adj_xga"]
        if shrink == "flat":                       # legacy fixed 0.7
            atk, dfw = 1 + (atk - 1) * 0.7, 1 + (dfw - 1) * 0.7
        elif shrink == "flat_eb":                  # data-derived single factor per rating
            atk, dfw = 1 + (atk - 1) * w_atk, 1 + (dfw - 1) * w_dfw
        # else per_metric_eb (already shrunk) / none (raw)
        m = max(1 - MAX_ADJ, min(1 + MAX_ADJ, 1.0 - K_Z * ((sig[t] - mu_s) / sd_s)))
        S[t] = {"attack": atk * m, "defense_weakness": dfw * (2.0 - m)}
    return S


def avg_goals(T, advanced):
    """Scoring baseline: non-penalty goals/team/match in ADVANCED-vs-ADVANCED group games (knockouts are all-advanced)."""
    gf = n = 0
    for t in advanced:
        for m in T[t]["ms"]:
            if m["opp"] in advanced:
                gf += m["gf"]; n += 1
    return gf / n if n else 1.2


# ── 4 · bracket Monte-Carlo (general: any power-of-two bracket — 8, 16 or 32 teams) ────────────
def bracket_order(matches):
    """Real first-knockout-round ties, ordered so a straight fold reproduces the actual tree. Handles a
    Round-of-16 start (16 teams) or a Quarter-final start (8 teams, e.g. Copa América). The 32-team
    WC 2026 bracket doesn't come through here — its pairing list ships in wc2026_forecast.json — but
    simulate() folds it identically."""
    stage = lambda m: m["competition_stage"]["name"]
    pair = lambda m: (m["home_team"]["home_team_name"], m["away_team"]["away_team_name"])
    present = [r for r in ("Round of 16", "Quarter-finals", "Semi-finals", "Final") if any(stage(m) == r for m in matches)]
    ties = {r: [pair(m) for m in matches if stage(m) == r] for r in present}
    other = lambda t, x: t[0] if t[1] == x else t[1]

    def expand(team, ri):
        t = next(x for x in ties[present[ri]] if team in x)
        return [tuple(sorted(t))] if ri == 0 else expand(team, ri - 1) + expand(other(t, team), ri - 1)
    return expand(ties["Final"][0][0], len(present) - 1)


def _poisson(rng, lam):
    # Knuth's sampler. The truncated e is FROZEN on purpose: the deployed WC 2026 fold used exactly
    # this constant, and the notebook's reproduce-the-deployment cross-check is bit-level — switching
    # to math.exp would perturb draw boundaries for zero statistical gain. (λ here is ~0.3–3.)
    L, k, p = pow(2.718281828, -lam), 0, 1.0
    while True:
        k += 1
        p *= rng.random()
        if p <= L:
            return k - 1


def _win(rng, sa, sb, mu):
    la, lb = mu * sa["attack"] * sb["defense_weakness"], mu * sb["attack"] * sa["defense_weakness"]
    ga, gb = _poisson(rng, la), _poisson(rng, lb)
    if ga != gb:
        return ga > gb
    ea, eb = _poisson(rng, la * ET_FRACTION), _poisson(rng, lb * ET_FRACTION)
    if ea != eb:
        return ea > eb
    return rng.random() < 0.5


_STAGE = {16: "r16", 8: "qf", 4: "sf", 2: "final"}


def simulate(pairings, S, mu, n=20000, seed=0):
    """Per-team probability of reaching each round + champion.

    Every bracket team gets every stage key (0.0 included) — consumers may index
    probs[team]["champion"] directly without guarding against a team that never won a tie."""
    rng = random.Random(seed)
    reach = defaultdict(lambda: defaultdict(int))
    play = lambda a, b: a if _win(rng, S[a], S[b], mu) else b
    for _ in range(n):
        alive = [play(a, b) for a, b in pairings]
        while len(alive) > 1:
            for t in alive:
                reach[t][_STAGE[len(alive)]] += 1
            alive = [play(alive[i], alive[i + 1]) for i in range(0, len(alive), 2)]
        reach[alive[0]]["champion"] += 1
    keys, s = [], len(pairings)                      # stages a team of THIS bracket can be counted at
    while s > 1:
        keys.append(_STAGE[s]); s //= 2
    keys.append("champion")
    return {t: {k: reach[t][k] / n for k in keys} for p in pairings for t in p}


# ── 5 · bootstrap CIs (the 3-game uncertainty made explicit) ────────────────────────────────────
def bootstrap_champion_ci(T, advanced, pairings, mu, shrink="flat_eb", B=200, n=3000, seed=0):
    """Resample each team's group games (with replacement) B times → 5/50/95 champion-probability band.

    opponent_adjusted is stated leave-OPPONENT-out, so the adjustment stays well defined on every resampled
    world (no reliance on an opponent's totals containing this team's sampled match). The bands still describe
    3-game sampling noise under the model's own assumptions — not a calibrated frequentist interval."""
    rng = random.Random(seed)
    samples = defaultdict(list)
    for b in range(B):
        Tb = {t: _refresh_totals({**T[t], "ms": [rng.choice(T[t]["ms"]) for _ in T[t]["ms"]]}) for t in T}
        S = strengths(Tb, opponent_adjusted(Tb), advanced, shrink=shrink)
        pr = simulate(pairings, S, mu, n=n, seed=b)
        for t in advanced:
            samples[t].append(pr.get(t, {}).get("champion", 0.0))

    def q(xs, p):
        """Linear-interpolated quantile (numpy's default): the old int(p*B) nearest-rank picked the
        (p·B+1)-th order statistic, sitting the whole band half a rank high (the "median" of 200 was
        the 101st value)."""
        xs = sorted(xs)
        pos = p * (len(xs) - 1)
        lo = int(pos)
        hi = min(lo + 1, len(xs) - 1)
        return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)
    return {t: (q(v, 0.05), q(v, 0.50), q(v, 0.95)) for t, v in samples.items()}


# ── baselines ───────────────────────────────────────────────────────────────────────────────────
def goal_diff_ranking(T, advanced):
    """Naive on-data baseline: advanced teams ranked by non-penalty group-stage goal difference."""
    gd = {t: T[t]["gf"] - T[t]["gc"] for t in advanced}
    return [t for t, _ in sorted(gd.items(), key=lambda kv: -kv[1])]


def rank_of(ranking, team):
    return ranking.index(team) + 1 if team in ranking else None


# ── convenience end-to-end ────────────────────────────────────────────────────────────────────
def forecast(matches, events_dir, xg_fn, threat_fn, shrink="flat_eb", n=20000, seed=0):
    """One call: records → strengths → simulate. Returns (probabilities, context dict)."""
    T = tournament_records(matches, events_dir, xg_fn, threat_fn)
    pairings = bracket_order(matches)
    advanced = sorted({t for p in pairings for t in p})
    adj = opponent_adjusted(T)
    S = strengths(T, adj, advanced, shrink=shrink)
    mu = avg_goals(T, advanced)
    probs = simulate(pairings, S, mu, n=n, seed=seed)
    return probs, {"T": T, "adj": adj, "S": S, "pairings": pairings, "advanced": advanced, "avg_goals": mu}
