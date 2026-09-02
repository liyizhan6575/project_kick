![Banner](repo_media/repo_banner.png)

# README

`Project KICK` is an open repository focused on **football (soccer) analytics and applied science**, with an emphasis on clear methodology and reproducible analysis.

The goal of this project is to explore how ideas from **data science, computer science, mathematics, and physics** can be used to better understand football.

The repository uses reproducible, project-local [uv](https://docs.astral.sh/uv/)
environments. Install the notebook and plotting stack from the repository root:

```bash
/usr/bin/uv sync --locked
```

Manim is isolated because its NumPy requirement conflicts with the validated
analysis/model stack. Install or run it through the animation subproject shown
in [`football_visuals/README.md`](./football_visuals/README.md).

## 1. Repository Structure

### 1.1 football_metrics

This module contains implementations and experiments around football analytics metrics that aim to quantify tactical structure, player contribution, and contextual game value. Each metric is a self-contained notebook; shared code lives in [`data_loaders/`](./football_metrics/data_loaders) (Opta / Hawk-Eye event & tracking processors) and [`model_utils/`](./football_metrics/model_utils) (reusable trained weights). The house plotting style comes from [`football_visuals/`](./football_visuals).

| Name | File Link | Data Input | Status |
| :--- | :--- | :--- | :--- | 
| Pitch Control | [`pitch_control.ipynb`](./football_metrics/pitch_control.ipynb) | Tracking | 🟢 Demo Available |
| Expected Goals (xG) | [`xG.ipynb`](./football_metrics/xG.ipynb) | Event | 🟢 Demo Available |
| Expected Assists (xA) | [`xA.ipynb`](./football_metrics/xA.ipynb) | Event | 🟢 Demo Available |
| Expected Threat (xT) | [`xT.ipynb`](./football_metrics/xT.ipynb) | Event | 🟢 Demo Available |
| Passing Network | [`passing_network.ipynb`](./football_metrics/passing_network.ipynb) | Event | 🟢 Demo Available |
| Physical Analysis | [`physical_analysis.ipynb`](./football_metrics/physical_analysis.ipynb) | Tracking | 🟢 Demo Available |
| Passes per Defensive Action (PPDA) | [`ppda.ipynb`](./football_metrics/ppda.ipynb) | Event | 🟢 Demo Available |
| Set-Piece Analysis | N/A | Event | 🔴 Developing... | 
| Visual Occupancy | N/A | Tracking | 🔴 Developing... |
| Expected Possession Value (EPV) | N/A | Event + Tracking | 🔴 Developing... |
| On-Ball Value (OBV) | N/A | Event + Tracking | 🔴 Developing... |


### 1.2 pitch_deck — applied showcase

Where the notebooks above *measure* the game, this is where KICK's applied work *operates* on it — a showcase place for the interactive tools built on it. As with [`football_forecasts`](./football_forecasts) below, the **demos are shown but the implementations stay private (closed source) for now**; the field guides — Markdown manuals with real screenshots — live in [`pitch_deck/`](./pitch_deck).

Leading it:

- **Pitch Prism** — a desktop **football telestrator**. Freeze a moment or mark a passage of play, then draw markers, arrows, spotlights, zones and motion trails that sit on the real grass — perspective-correct, because the app knows where the pitch is. The field guide is a full interface tour.
- **Pitch Pilot** — a **broadcast service** that turns a live match into fun facts, insights and tactical flows, so the audience understands the game as it unfolds rather than just waiting for the goals. The field guide previews one segment — the *tactical replay* — which renders a match's key moments as a broadcast-grade tactical film from the live data feed alone.
- **Tracking Pipeline** — the **vision engine**: an ordinary broadcast clip goes in; a calibrated pitch, a recovered 3D camera, identified players and a bird's-eye tactical board come out — no tracking chips, no extra cameras, no manual setup. The field guide walks a World Cup 2022 clip through calibration, 3D camera recovery, player detection + team-ID, and the broadcast→2D board.

| Name | Showcase | Status |
| :--- | :--- | :--- |
| Pitch Prism — telestrator | [Field guide](./pitch_deck/pitch_prism.md) | 🟡 Preview (closed source) |
| Pitch Pilot — broadcast service | [Field guide — tactical replay](./pitch_deck/pitch_pilot.md) | 🟡 Preview (tactical replay) |
| Tracking Pipeline — broadcast → 2D | [Field guide](./pitch_deck/tracking_pipeline.md) | 🟡 Preview (closed source) |
| Pitch Reel | N/A | 🔴 Developing... |

### 1.3 football_visuals

This module owns the project's **shared visual language**, in both still and moving form.

[`kick_style.py`](./football_visuals/kick_style.py) is the house matplotlib design system — palette, type scale, pitch treatment and layout helpers — imported by every metric notebook so no figure drifts from the standard; [`style_guide.ipynb`](./football_visuals/style_guide.ipynb) renders one example of each chart family.

[`animations/`](./football_visuals/animations) holds the [Manim](https://www.manim.community/) work: a pitch-drawing primitive ([`pitch.py`](./football_visuals/animations/pitch.py)), Voronoi pitch-control helpers ([`voronoi.py`](./football_visuals/animations/voronoi.py)), a 3D metric surface ([`metric_surface.py`](./football_visuals/animations/metric_surface.py)), and a minimal runnable scene ([`example_scene.py`](./football_visuals/animations/example_scene.py)). The tessellation maths lives in [`geometry.py`](./football_visuals/animations/geometry.py), which imports no Manim — so pitch-control geometry can be computed and tested without a rendering stack.

| **Metric Surface** | **Voronoi Pitch Control** |
| :---: | :---: |
| ![Metric Surface Animation](repo_media/metric_surface_example.gif) | ![Voronoi Animation](repo_media/voronoi_example.gif) |

### 1.4 football_simulations

| Name | Approach | Status |
| :--- | :--- | :--- |
| Football RL Environment | JAX | 🔴 Developing... |

This module will contain simulation and control: reinforcement learning (RL) environments that allow agents to learn football behaviors from reward signals and environment dynamics. An earlier Unity (ML-Agents) prototype has been retired; the environment is being rebuilt in **JAX** and will be published here when ready.

### 1.5 football_forecasts

This module contains **predictive** models. Where [`football_metrics`](./football_metrics) measures *what happened*, these forecast *what will happen*. Demos are published as **fully-baked notebooks** — every figure and number is the output of a real end-to-end run — while the underlying pipelines and trained weights power a live production deployment and stay private.

The first demo is a pre-tournament **champion model**: from a group stage only, it builds opponent-adjusted attack/defence strengths (goals + xG + a learned threat model) and Monte-Carlos the real knockout bracket. It is validated on every World Cup + Euro in StatsBomb open data (the eventual champion landed in its top 3 every time) and was deployed as a live forecast on **World Cup 2026**, where its #1 pick won. The notebook is deliberately explicit about what a three-game sample can and cannot support.

| Name | File Link | Data Input | Status |
| :--- | :--- | :--- | :--- |
| Tournament Champion (group stage → winner) | [`champion_prediction.ipynb`](./football_forecasts/champion_model/champion_prediction.ipynb) | Event | 🟢 Demo Available |
| Final-Score Prediction | N/A | Event | 🔴 Developing... |
| Next-Goal Momentum | N/A | Event | 🔴 Developing... |

## 2. Sources and attribution

This project builds on a combination of **open datasets** and, in some cases, **data accessed under non-disclosure agreements (NDA)**. Only analyses and results that are permitted for public release are included in this repository.

The methodologies used throughout the project vary in origin. Some components are based on established academic papers or prior work in the football analytics community, others are original contributions, and many are the result of combining existing ideas with new modeling or implementation choices.

Attribution is treated as an ongoing process. As the project evolves, references and credits will be continuously updated to acknowledge the original sources and contributors that inform this work.

### 2.1 Data Sources

| Source Name | Data Type | Access Level | Attribution / Link |
| :--- | :--- | :--- | :--- |
| Statsbomb Open Data | Event | Public | [Github](https://github.com/statsbomb/open-data) |
| SONY Hawkeye Data | Tracking | NDA | [Official Website](https://www.hawkeyeinnovations.com/data) |
| Opta Data Feed | Event | NDA | [Documentation](https://documentation.statsperform.com/) | 


### 2.2 Academic Foundations

| Metric / Model | Original Paper / Author | Link / Citation |
| :--- | :--- | :--- | 
| Expected Threat (xT) | Karun Singh | [Introducing Expected Threat (xT)](https://karun.in/blog/expected-threat.html) |
| Expected Threat (xT) — implementation basis | Tom Decroos et al., `socceraction` library | [Github](https://github.com/ML-KULeuven/socceraction) |
| Pitch Control | Javier Fernandez & Luke Bornn | [Wide Open Spaces: A statistical technique for measuring space creation in professional soccer](https://www.lukebornn.com/papers/fernandez_ssac_2018.pdf) |
| Tactical Run | Sam Gregory | [Ready Player Run: Off-ball run identification and classification](https://static.capabiliaserver.com/frontend/clients/barca/wp_prod/wp-content/uploads/2020/01/ed15d067-ready-player-run-barcelona-paper-sam-gregory.pdf) | 

## 3. Acknowledgments
Special thanks to the following organizations for their support through data access and technical guidance:
- **Baidu AI Cloud** 
- **Bilibili** 
- **Statsperform Opta**
