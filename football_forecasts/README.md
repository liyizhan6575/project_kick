# football_forecasts

Predictive models for football — probabilistic forecasts, honestly backtested. Where
[`football_metrics`](../football_metrics) measures *what happened*, these forecast *what will happen*.

Each forecaster is a self-contained sub-project: bundled, leak-free weights, a reproducible backtest, and a
notebook that is candid about the limits of the sample it learns from.

| Sub-project | Forecasts | Notebook |
| :--- | :--- | :--- |
| [`champion_model/`](./champion_model) | Knockout-tournament champion, from the group stage only | [`champion_prediction.ipynb`](./champion_model/champion_prediction.ipynb) |

**Roadmap:** final-score prediction, next-goal momentum.
