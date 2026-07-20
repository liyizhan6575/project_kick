# Group-stage → champion: a transparent tournament forecaster

Forecast who wins a knockout tournament using **only the group stage** (three games per team), from StatsBomb
open data. Opponent-adjusted attack/defense strengths (goals + xG + a learned **threat** model) feed a Monte-Carlo
of the real bracket. Everything is reproducible; the two learned models are bundled and were trained with the
backtest tournaments held out.

**What it does well:** ranks the eventual champion into a shortlist — across every World Cup + Euro in the data
(WC 2018, WC 2022, Euro 2020, Euro 2024) the champion landed in its **top 3 every time**, beating both a naive
goal-difference rule and the pre-tournament FIFA #1. And on the tournament we actually deployed it on — **World
Cup 2026** — its #1 pick, **Spain, won**, with runner-up Argentina its #3. **What it can't do:** reliably *name*
the winner (2/4 outright across the backtests; and one correct live call proves nothing) — the teams it ranked #1
in 2018 and 2022 (Uruguay, England) both went out in the quarter-finals. The notebook's honesty section spells
this out; please read it. **Scope:** we validate on the World Cup + Euro family — the deployment domain, and the
football its xG/threat components are calibrated on — not on confederation championships (Copa América, AFCON).

## Quick start

```bash
pip install -r requirements.txt
# download StatsBomb open data:  git clone https://github.com/statsbomb/open-data
export SB_ROOT=/path/to/open-data/data      # the notebook and both train_*.py read this
jupyter notebook champion_prediction.ipynb
```

> The bundled weights were pickled with **scikit-learn 1.8 / numpy 2.4** (Python 3.13). If your environment
> can't load them (numpy 1.x can't unpickle them), regenerate with `train_threat_gbm.py` / `train_student_xg.py`.
>
> The notebook's figures render through the repo's house visual standard
> ([`football_visuals/kick_style.py`](../../football_visuals)), so run it from a clone of the whole
> repository rather than this folder alone. The model code itself has no such dependency.

The notebook is the readable spec — pipeline → validation → World Cup + Euro backtest + baselines → the live
**World Cup 2026** forecast → honest limits.

## Files

| file | what |
|---|---|
| `champion_prediction.ipynb` | the narrative: how it works, backtest, baselines, and what it can't do |
| `model.py` | records → opponent-adjust → **empirical-Bayes** strengths → bracket Monte-Carlo (8-, 16- or 32-team) → bootstrap CIs → baselines |
| `threat.py` + `threat_gbm.pkl` | GBM P(score within k actions); per-action ΔV = threat. 27 features, **leave-tournament-out**, fit on 2 520 of the 3 150 non-holdout matches (the other 630 are the validation split) — held-out AUC **0.831** vs a textbook xT's 0.770, and **0.826 vs 0.769** on the backtest tournaments themselves |
| `xt.py` | textbook Markov **xT** — the location-only baseline the GBM is measured against (same action stream, same held-out split) |
| `xg.py` + `xg_student.pkl` | StatsBomb xG when present, else the Opta-deployable **student** xG |
| `loader.py`, `spadl.py`, `features.py` | StatsBomb events → SPADL actions → features (the threat pipeline) |
| `train_threat_gbm.py`, `train_student_xg.py` | reproduce the two learned models (both hold out the backtest tournaments) |
| `wc2026_forecast.json` | the **live WC 2026 deployment**: the model's own group-stage ratings + real bracket (from the Opta production run — WC 2026 isn't in StatsBomb); the notebook re-folds them through the same `model.simulate` |

## Method (one paragraph)

Per team we accumulate non-penalty goals, xG, GBM threat and possessions over the group stage, then
**opponent-adjust** each match (leave-one-out: divide danger by the opponent's rate in their *other* games).
Absolute per-possession rates — not graph-based strength-of-schedule — let us compare teams from groups that
never meet. We form attack / defense-weakness multipliers from a goals-led blend, shrink them toward the league
mean by **empirical Bayes** (data-derived, so noisy 3-game metrics collapse and well-measured ones don't; no
hand-set shrink constant), and add a small bounded goal-difference-consistency tweak. Each match is two
independent Poisson draws (`λ = avg_goals · attack · opp_defWeak`), draws go to extra time (`λ/3`) then 50/50 penalties;
we fold the **real** bracket 20 000 times — the actual first-round ties and the actual tree, rebuilt from the
tournament's own fixtures, so the draw a team got is part of the forecast rather than an afterthought.
Confidence bands come from bootstrapping each team's three games.

## Honesty / scope

This is **illustrative, not authoritative**. Three group games is a tiny sample; between-group strength is not
statistically identified (teams only play within their group); and four backtests plus one live call is not a
validation set. The model is a lens on who had the strongest group stage — not a predictor that beats the sport's
chaos.

## Data & licence

Match data is [StatsBomb open data](https://github.com/statsbomb/open-data), used under their terms and **not
redistributed here** — download it yourself and attribute StatsBomb as they require.
