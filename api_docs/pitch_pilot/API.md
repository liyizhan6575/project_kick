# Pitch Pilot Data API — v1

> **This document is the normative contract in English.** `API.zh.md` is a translation for human
> readers; where the two differ, this one and the OpenAPI document govern.

Read-only JSON over the FIFA World Cup 2026 match archive — 104 matches, processed into one
consistent model.

- **Base URL** `https://api.projkick.com/v1`
- **Methods** `GET` only
- **Machine contract** `GET /v1/openapi.json` (OpenAPI 3.1) · docs at `/v1/docs`
- **Server-to-server only.** See §2.2.

---

## 1. Releases and immutability

Every data URL is addressed **through a release**:

```
/v1/releases/{release_id}/matches/M104/stats
/v1/latest/matches/M104/stats        → 302 to the current release
```

A `release_id` such as `wc26-1-xg1-xt1` pins **the data, the derivation rules, and every model
version together**. That is what makes a response genuinely immutable: retraining a model or
correcting a match produces a *new release*, never different bytes at an existing URL.

```
Cache-Control: private, max-age=31536000, immutable      # /v1/releases/…
Cache-Control: private, max-age=300                      # /v1/latest/…  — never immutable
```

`GET /v1/releases` lists releases with their data, derivation and model versions.

**Pin a release in production.** `/v1/latest/` is for exploration; it moves without notice.

---

## 2. Conventions

### 2.1 Versioning

| Version | Where | Changes when |
|---|---|---|
| API contract | `/v1` in the path | breaking shape change → `/v2`, `/v1` still served |
| Release | `/releases/{release_id}` | data corrected, rules changed, or a model retrained |

**Adding an enum member is a breaking change**, not an additive one — it breaks exhaustive generated
decoders, and generated clients are our primary consumer. New members require a new API version. New
*endpoints* are additive and safe. Deprecations carry the OpenAPI `deprecated` flag plus
`Deprecation` and `Sunset` headers, with at least 12 months of overlap.

### 2.2 Authentication — server-to-server only

```
Authorization: Bearer <your key>
```

> **Never place this key in client-side code.** Not in browser JavaScript, not in a mobile bundle,
> not in generated frontend source. The key identifies a licensee and grants access to licensed
> data; a leaked key is a licensing incident.
>
> **Browser CORS is denied by design.** The API returns no `Access-Control-Allow-Origin` header, so
> direct browser calls will fail. Call it from your backend and serve your own frontend from there.

`401` missing or malformed · `403` valid key, resource not in your plan.

### 2.3 Identity

Four distinct concepts. Conflating them is the most common integration error:

| Field | Scope | Guarantee |
|---|---|---|
| `event_id` | archive | **Shared by every representation of one source event.** A moment and a map point describing the same shot carry the same `event_id`. This is the join key across resources. |
| `action_id` | archive | Opaque, stable across releases. Identifies one row in one action collection. **Not derived from sequence.** |
| `row_id` | archive | Where one event produces several rows (both halves of a duel), each row is distinct. |
| `event_sequence` | match + release | Ordering **within a release**. Not promised stable across releases, and **not gap-free in a filtered response**. |

All ids are strings — no client hits a JavaScript safe-integer limit.

**Arrays are always returned in ascending `event_sequence`.** Sort by it; join by `event_id`.

### 2.4 Time

| Field | Type | Use for |
|---|---|---|
| `period` | int `1`–`4` | 1 = first half · 2 = second half · 3 = ET1 · 4 = ET2 |
| `period_sec` | int | seconds since **this period's** kick-off |
| `display_clock` | string | **display only** |

> **Neither `display_clock` nor `period_sec` is unique within a match.** The first half runs past
> 45:00 into stoppage while the second half restarts its label at 45:00, so both halves carry labels
> between 45:00 and 50:00 — and separately, a match simply records several events in the same second.
> Measured: **17.7% of events share a `(period, display_clock)` pair, and the same 17.7% share a
> `(period, period_sec)` pair.**
>
> **`event_sequence` is the only ordering key, and `event_id` the only join key.** Use `period_sec`
> for time filtering and video sync, never for ordering or joining. `display_clock` is for display.

**Video sync.** Record the video second at each period's kick-off:

```
video_sec = period_kickoff_video_sec[period] + period_sec
```

Because `period_sec` restarts each period, one offset per period is sufficient. We cannot supply the
offsets — they belong to your recording.

Penalty shootouts are **never** served as events. Shootout results appear only in `score.shootout`.

### 2.5 `span`

`full` (default) · `1H` `2H` `ET1` `ET2` · `P{n}:MM:SS-MM:SS`

Custom windows must name a period — `P2:10:00-25:00`. A bare `MM:SS-MM:SS` cannot identify one and
returns `400 bad_request`. Requesting `ET1` on a match without extra time returns
`400 period_not_played`.

**All intervals are half-open `[start, end)`.** An event exactly on a boundary belongs to the later
window.

### 2.6 `bucket`

`/stats` accepts `?bucket=1m|5m|15m`:

```jsonc
"items": [
  { "side": "home",
    "bucket": { "period": 1, "start_sec": 0, "end_sec": 300, "duration_sec": 300 },
    "shots": 2, "possession_pct": 58.1 }
]
```

Buckets align to each period's kick-off and never cross a period boundary; a period's final bucket
is short and reports its true `duration_sec`. **Counts sum across buckets; percentages and averages
do not.** Each field states its aggregation rule in the OpenAPI description.

### 2.7 Coordinates

Coordinates are **`[0, 100]` on both axes, attack-relative for both teams**, exactly as supplied by
the data provider:

- **`x = 0`** is the team's own goal line, **`x = 100`** the goal they are attacking. True for both
  teams in both halves.
- **`y = 0`** is the **right-hand touchline** from that attacking perspective (the side nearest the
  broadcast camera); **`y = 100`** is the left.

> **This is a rotation, not a mirror.** The entire frame is attack-relative — both axes, not just
> `x`. Do not flip `x` alone when comparing teams; that puts players on the wrong wing.

Metre conversions assume a nominal 105 × 68 m pitch. Real venue dimensions vary and are not modelled.

**`goal_y` / `goal_z` are a different coordinate system** — where a shot crossed the goal line, from
the shooter's perspective, on their own `0–100` scale. The goal occupies only a narrow band of it:
observed `goal_y ∈ [45.5, 54.7]`, `goal_z ∈ [0.6, 36.1]`. Rendering them on a full 0–100 axis draws
a goal eleven times too wide. Never mix them with `x`/`y`.

### 2.8 Nulls and resolution status

A field is `null` only where "not applicable" is unambiguous. Where a value could be *missing*
rather than *inapplicable*, a companion field says which:

```jsonc
{ "receiver_id": null, "receiver_resolution": "not_applicable" }  // the pass was incomplete
{ "receiver_id": null, "receiver_resolution": "unresolved" }      // completed, receiver unknown
```

Every resolvable identity (`receiver_id`, `opponent_player_id`, `set_up_by_player_id`) carries a
`*_resolution` companion. A field withheld by your plan is **absent from that plan's schema**, never
`null`.

### 2.9 Errors

```jsonc
{ "error": { "code": "period_not_played",
             "message": "M001 had no extra time; span 'ET1' is not available",
             "parameter": "span", "retryable": false, "request_id": "req_01J8…" } }
```

| Status | `code` |
|---|---|
| `400` | `bad_request` · `conflicting_parameters` · `period_not_played` |
| `401` | `unauthorized` |
| `403` | `forbidden` · `plan_required` |
| `404` | `not_found` · `player_not_in_match` |
| `429` | `rate_limited` |
| `5xx` | `internal` |

### 2.10 Query semantics

`type` and `family` are repeatable (`?type=goal&type=own_goal`). Combining them is **AND**. Passing
both `side` and a `player_id` from the other side returns `400 conflicting_parameters`.

---

## 3. Plans

| | Standard | Elite |
|---|:--:|:--:|
| Catalogue · Metrics · Maps · Grids · Profiles | ✅ | ✅ |
| Moments — `goal` `chance` `discipline` `structure` | ✅ | ✅ |
| Moments — `duel` `save` `mistake` `pattern` | — | ✅ |
| Moment importance | — | ✅ |
| Per-player action collections | — | ✅ |
| Pass network (player-identified positions) | — | ✅ |
| `xg` · `xt` | — | ✅ |

### The boundary, stated plainly

> **Standard carries what appears in a public match report. Elite carries the granular action data
> that does not.**

Goals, cards, substitutions and shots are published freely by FIFA and every major outlet — Standard
includes them, with player identity, because withholding them protects nothing. Passes, duels,
receptions and defensive actions are not published anywhere free. That volume, roughly 900 passes
and 150 duels per team per match, is what Elite sells.

We make no claim that Standard prevents linking a player to a location: a goal in `/moments` and a
shot in `/maps/shots` share an `event_id`, deliberately, so you can join them. The boundary is
*which events* Standard describes, not whether they can be joined.

### Provenance

Every field carries `x-pitchpilot-provenance` in the OpenAPI document, duplicated into its
description (many generators discard extensions):

| Value | Meaning | Plan |
|---|---|---|
| `observed` | recorded in the source feed | Standard |
| `provider_qualified` | a flag the provider attached | Standard |
| `deterministically_derived` | computed by a published rule | Standard |
| `inferred` | reconstructed where the feed has no event | Standard, always marked |
| `modelled` | a model output | **Elite only** |

`GET /v1/field-definitions` returns the same catalogue programmatically. **Do not assume a Standard
field is a direct observation** — carries, progressive classification, pass-flow and pattern moments
are derived or inferred.

---

## 4. Catalogue

### `GET /matches`

```jsonc
{
  "schema_version": "1.0", "release_id": "wc26-1-xg1-xt1", "count": 104,
  "items": [
    {
      "match_id": "M088",
      "stage": "round-of-32", "group": null, "status": "finished",
      "kickoff_utc": "2026-07-03T18:00:00Z",
      "kickoff_local": "2026-07-03T13:00:00-05:00",
      "venue_timezone": "America/Chicago",
      "home": { "team_id": "bl4fd8cxe6kjvjx8br82gkhnq", "name": "Australia", "name_zh": "澳大利亚" },
      "away": { "team_id": "3669sbeijslw88073qlw1cbcp", "name": "Egypt",     "name_zh": "埃及" },
      "score": {
        "after_regulation":         { "home": 1, "away": 1 },
        "after_extra_time":         { "home": 1, "away": 1 },
        "shootout":                 { "home": 2, "away": 4 },
        "final_excluding_shootout": { "home": 1, "away": 1 }
      },
      "statistical_result": "draw",
      "tie_winner_side": "away",
      "decided_by": "shootout",
      "venue": { "stadium": "AT&T Stadium", "city": "Arlington", "region": "Texas",
                 "country": "United States" }
    }
  ]
}
```

> **Answering "who won?"** — use `tie_winner_side ?? statistical_result`. A shootout is officially a
> **draw**: M088 above is recorded 1–1, and Egypt won the shootout 4–2. `statistical_result` is the
> official football result; `tie_winner_side` is `null` unless a shootout decided it.
>
> There is no `advancing_side` — it is meaningless in a final, where the winner advances nowhere.

`after_regulation` is the score at the end of normal time and differs from `after_extra_time` on
matches settled in extra time. The 2026 final finished 1–0 but was **0–0 after 90 minutes**.

### `GET /teams` · `GET /players` · `GET /releases` · `GET /field-definitions`

Flat indexes, so entities are discoverable without crawling matches.

### `GET /matches/{match_id}`

```jsonc
{
  "match_id": "M088",
  "duration": {
    "period_elapsed_sec":   { "1": 3000, "2": 3000, "3": 900, "4": 1020 },
    "total_elapsed_sec": 7920,
    "final_display_clock": "122:00"
  },
  "teams": { "home": { "team_id": "bl4fd8…", "name": "Australia",
                       "kit": { "primary": "#FFD700", "secondary": "#006A4E" } }, "away": {} },
  "lineups": {
    "home": {
      "formation": "4-2-3-1",
      "starting": [],
      "substitutes": [
        { "player_id": "p4471", "name": "M. Ryan", "shirt": 1, "position": "GK",
          "representing_team": "Australia", "started": false,
          "on_period": 4, "on_period_sec": 780, "off_period": null, "off_period_sec": null,
          "minutes_played": 1, "elapsed_on_pitch_sec": 199, "captain": false }
      ]
    }
  }
}
```

> **Two durations are published, and they measure different things.**
>
> | field | meaning | use it for |
> |---|---|---|
> | `minutes_played` | **conventional** football minutes — nominal period lengths, stoppage not counted | rates, and comparison with other providers |
> | `elapsed_on_pitch_sec` | **real** seconds on the pitch, stoppage included | anything needing true duration |
>
> They differ by more than you might expect. A full extra-time match is **120 conventional minutes**
> but contains about **140 minutes of actual play** — the 2026 final ran 49′ + 53′ + 18′ + 20′.
> `per_90` uses `minutes_played`, so our rates line up with published tables rather than sitting
> ~14% below them.
>
> A substitute introduced in stoppage time is credited **1 minute**, matching published convention,
> even where the arithmetic gives zero. `final_display_clock` is a broadcast label and is not a
> duration at all — never derive a rate from it.

`representing_team` is the team a player appears for. The API makes no separate nationality claim.

---

## 5. Metrics

### `GET /matches/{match_id}/stats`
`?span=` · `?bucket=` · `?side=`

Returns **both sides** unless `side` is given.

```jsonc
{ "match_id": "M104", "span": "full", "count": 2,
  "items": [
    { "side": "home", "team_id": "eh7yt…",
      "possession_pct": 64.6,
      "passes": 905, "passes_completed": 792, "pass_accuracy_pct": 87.5,
      "shots": 20, "shots_on_target": 12, "shots_blocked": 3, "goals": 1,
      "fouls_committed": 21, "yellow_cards": 0, "red_cards": 0 }
  ] }
```

Three fields that are routinely misread, named apart on purpose:

| Field | Means |
|---|---|
| `shots_blocked` | **this team's** shots that an opponent blocked |
| `shots_blocked_by_team` | shots **this team's players** blocked — a different number |
| `tackles_possession_won` | tackles after which this team kept the ball. Fewer than the provider's "successful tackle" flag, which also counts the ball going out of play. `tackles_attempted` is its denominator. |

### `GET /matches/{match_id}/player-stats`
`?span=` · `?side=` · `?player_id=`

Statistics, not a roster — the roster is `lineups` on the match resource. `passes_completed` is a
count; `pass_accuracy_pct` is the percentage. No field mixes the two.

> **Our pass figures use a different recording threshold to FIFA's official reports.** Attempted
> passes run **~5% higher** and completed passes **~1.7% higher**, so `pass_accuracy_pct` reads about
> **2.8 pp lower** than the published figure — 83.33% against 86.17% across the tournament. A
> definitional difference, not an error in either source. See §11 for the measurements.

---

## 6. Moments

### `GET /matches/{match_id}/moments`
`?type=` · `?family=`

```jsonc
{ "items": [
  { "moment_id": "mom_M088_0041", "event_id": "evt_M088_000412", "event_sequence": 412,
    "type": "goal", "family": "goal",
    "period": 1, "period_sec": 744, "display_clock": "12:24",
    "clip_start_period_sec": 736, "clip_end_period_sec": 749,
    "team_id": "3669sbeijslw88073qlw1cbcp", "side": "away",
    "participants": [ { "role": "scorer", "player_id": "p481449" } ],
    "detail": { "body_part": "head", "big_chance": false } } ] }
```

`participants` names each role explicitly (`scorer`, `assister`, `fouled`, `carded`,
`substituted_on`, `substituted_off`, …), so meaning never depends on field position.

`clip_*` are **suggested** windows in match time, padded around the event. They are not video
offsets — see §2.4.

| Family | Types | Plan |
|---|---|---|
| `goal` | `goal` · `own_goal` · `penalty_scored` | Standard |
| `chance` | `big_chance` · `shot_on_target` · `shot_off_target` · `woodwork` · `penalty_missed` | Standard |
| `discipline` | `yellow_card` · `second_yellow` · `red_card` · `penalty_awarded` | Standard |
| `structure` | `kickoff` · `half_time` · `full_time` · `et_half_time` · `et_full_time` · `substitution` | Standard |
| `duel` | `aerial_win` · `tackle_win` · `take_on_win` · `interception` · `block` · `offside_won` | **Elite** |
| `save` | `save` · `big_save` · `penalty_saved` · `claim` · `punch` · `smother` | **Elite** |
| `mistake` | `error` · `error_leading_to_shot` · `error_leading_to_goal` | **Elite** |
| `pattern` | `counter_attack` · `press_win` · `sustained_attack` · `set_piece_chance` | **Elite** |

Types are mutually exclusive — a goal appears once, as `goal` **or** `penalty_scored`, never both.
Standard returns roughly 57 moments per match; Elite roughly 222.

### `GET /matches/{match_id}/moment-importance` — Elite

```jsonc
{ "recipe": { "formula": "0.5*goal + 0.25*min(xg/0.4,1) + 0.15*min(xt_delta/0.1,1) + 0.10*leverage",
              "leverage": "how close the scoreline was, weighted by how late it occurred: 1.0 at a one-goal margin in the final ten minutes, decaying to 0.0 at a four-goal margin or before the 20th minute",
              "range": [0, 1], "model": "importance-wc26@1.0" },
  "items": [ { "moment_id": "mom_M088_0041", "importance": 0.87,
               "signals": { "xg": 0.31, "xt_delta": 0.19, "leverage": 0.44 } } ] }
```

**The recipe is published so you can reproduce or ignore it.** Inputs, weights and range are stated,
and `signals` returns each component. We ship no player ratings, composite performance scores or
percentile framing.

A separate resource so `/moments` returns the same representation to every plan.

---

## 7. Maps and grids

Team-level spatial data, carrying no player identity.

### `GET /matches/{match_id}/maps/shots` (and one path per map)

Each map is its **own path** with its own schema and generated return type:

```
/maps/shots            /maps/chance-creation   /maps/crosses
/maps/box-entries      /maps/final-third-entries
/maps/progressive-passes  /maps/progressive-carries  /maps/take-ons
/maps/ball-wins        /maps/losses            /maps/tackles
/maps/duels            /maps/defensive-actions /maps/fouls   /maps/press
/maps/corners          /maps/free-kicks        /maps/throw-ins
/maps/average-positions
```

```jsonc
{ "map": "shots", "span": "full", "count": 2,
  "items": [
    { "side": "home", "team_id": "bl4fd8…",
      "points": [
        { "event_id": "evt_M088_000138", "event_sequence": 138,
          "period": 1, "period_sec": 251, "display_clock": "04:11",
          "x": 75.0, "y": 46.6, "end_x": null, "end_y": null,
          "outcome": "woodwork",
          "detail": { "on_target": false, "in_box": true, "body_part": "right_foot",
                      "big_chance": false, "goal_y": null, "goal_z": null,
                      "counts_toward_team_shots": true } } ] } ] }
```

> Use **`on_target`**, never the presence of `goal_y`/`goal_z`. Blocked shots never reach the goal
> frame and carry `null` for both — inferring "on target" from goalmouth coordinates overstates the
> count roughly twofold.

`counts_toward_team_shots` states, per row, whether this shot is included in `/stats.shots`. Own
goals appear here but are excluded there, following standard convention.

**Progressive** means the ball moved toward the opponent's goal by **≥ 10 m from the team's own
half, ≥ 5 m from the opponent's half**, or into the penalty area with any forward progress, in
metres. Other providers use different thresholds; totals are not comparable.

**Carries are `inferred`** — the source feed has no carry events. They are reconstructed from the gap
between one action ending and the same team's next beginning, and **only progressive carries are
reconstructed**, hence the path name.

### `GET /matches/{match_id}/grids/touches` (and one path per grid)

`/grids/touches` · `/grids/zone-control` · `/grids/pass-flow` · `/grids/xt-gain` (Elite)

```jsonc
{ "grid": "touches", "dimensions": { "x_bins": 12, "y_bins": 8 },
  "cell_type": "count", "unit": "touches", "null_means": "no events in cell",
  "count": 2,
  "items": [ { "side": "home", "total": 1834, "cells": [[12, 31, 44, 51, 60, 44, 30, 11]] } ] }
```

`cells[x_index][y_index]`, `x_index = 0` at the team's own goal line, uniform bin edges. Each grid
declares its `cell_type` and `unit`; a count grid and a share grid are not interchangeable.
`zone-control` cells are shares in `[0,1]` summing to 1 across both sides per cell; `xt-gain` cells
are signed.

### `GET /matches/{match_id}/pass-network` — Elite

```jsonc
{ "items": [ { "side": "home",
    "nodes": [ { "player_id": "p146941", "name": "L. Messi", "x": 40.5, "y": 68.4,
                 "completed_pass_involvements": 86 } ],
    "edges": [ { "from_player_id": "p146941", "to_player_id": "p593110", "passes": 22 } ],
    "network_hull_area_m2": 1204.0 } ] }
```

Elite, because nodes carry player-identified positions.
`completed_pass_involvements` counts completed passes made or received — **not** ball touches.

---

## 8. Profiles

### `GET /players/{player_id}`

```jsonc
{ "player_id": "p146941", "name": "L. Messi",
  "team": { "team_id": "ak48…", "name": "Argentina", "name_zh": "阿根廷" },
  "representing_team": "Argentina", "shirt": 10, "position": "AM",
  "tournament": { "matches_played": 7, "matches_started": 7,
                  "elapsed_on_pitch_sec": 37800,
                  "goals": 4, "assists": 3, "shots": 22 },
  "per_90": { "denominator_sec": 37800, "goals": 0.57, "assists": 0.43, "shots": 3.14 },
  "matches": [] }
```

`per_90` carries its **own denominator** so every rate is auditable, and covers counting statistics
only — percentages appear in `tournament` and never here. When `elapsed_on_pitch_sec` is `0`, every
rate is `null`, never zero or infinity.

**We apply no minimum-minutes filter.** That is your editorial judgement, not ours. A substitute with
ten minutes who scores will read as 9.0 goals per 90 — check `denominator_sec` before ranking.

### `GET /teams/{team_id}`

Match rows use `goals_for` / `goals_against` and `statistical_result_for_team`, never an unoriented
score pair. `decided_by` ∈ `regulation` · `extra_time` · `shootout`; `tie_winner_side` names a
shootout winner.

---

## 9. Action collections — Elite

Eight paths, each a distinct operation with its own schema:

```
/matches/{match_id}/actions/passes                ?player_id= ?span= ?side=
/matches/{match_id}/actions/receptions
/matches/{match_id}/actions/progressive-carries
/matches/{match_id}/actions/take-ons
/matches/{match_id}/actions/shots
/matches/{match_id}/actions/duels
/matches/{match_id}/actions/defensive-actions
/matches/{match_id}/actions/goalkeeping-actions
```

`player_id` is optional — omit it for every player in the match; each row carries `player_id`
regardless. Every collection declares a `maxItems` in its schema; none currently requires pagination.

### Coverage — what these collections are *not*

They are **selected on-ball and defensive collections**, not a complete event feed:

| Source family | Status |
|---|---|
| passes, shots, tackles, interceptions, clearances, recoveries, blocks, aerials, take-ons, keeper actions | **included** |
| carries | **derived** — inferred, progressive only |
| receptions | **derived** — resolved from completed passes |
| fouls, cards, substitutions, offsides, errors | **not in these collections** — see `/moments` |
| non-progressive carries, pressures, off-ball runs | **unavailable** — not in the source feed |

### Shared fields

`action_id` · `row_id` · `event_id` · `event_sequence` · `player_id` · `team_id` · `side` ·
`period` · `period_sec` · `display_clock` · `x` · `y` · `end_x` · `end_y` · `outcome` ·
`possession_id`

xT applies **only to collections whose actions have both a start and an end** — `passes`,
`progressive-carries`, `take-ons`. It is absent from the schema for `shots`, `receptions`, `duels`,
`defensive-actions` and `goalkeeping-actions`:

| Field | Definition |
|---|---|
| `xt_start`, `xt_end` | grid value at each end |
| `raw_xt_delta` | **always** `xt_end − xt_start` |
| `credited_xt_delta` | `possession_retained ? raw_xt_delta : 0`. **May be negative.** |
| `possession_retained` | why the two differ |

> **Aggregate `credited_xt_delta`.** A long ball forward raises positional threat even when it is
> lost — summing `raw_xt_delta` ranks hopeful clearances above genuine progression. `raw_xt_delta`
> exists so the arithmetic is auditable.

### `passes`

```jsonc
{ "action_id": "act_M104_9f3c21", "row_id": "row_M104_9f3c21",
  "event_id": "evt_M104_001284", "event_sequence": 1284, "player_id": "p146941",
  "period": 2, "period_sec": 782, "display_clock": "58:02",
  "x": 41.2, "y": 63.8, "end_x": 58.9, "end_y": 71.4,
  "outcome": "complete",
  "xt_start": 0.0134, "xt_end": 0.0201,
  "raw_xt_delta": 0.0067, "credited_xt_delta": 0.0067, "possession_retained": true,
  "possession_id": "pos_M104_0184",
  "detail": { "length_m": 19.34, "angle_rad": 0.42,
              "receiver_id": "p224444", "receiver_resolution": "resolved",
              "set_piece": null, "shot_assist_kind": "none",
              "is_cross": false, "is_long_ball": false, "is_through_ball": false,
              "is_blocked": false, "is_progressive": true, "is_into_box": false,
              "is_offside_pass": false } }
```

**`shot_assist_kind`** (`none` · `non_goal` · `goal`) replaces the two disjoint booleans that
previously invited double-counting. A pass leading to a shot is `non_goal`; one leading to a goal is
`goal`. Shot assists are both.

### The other seven

`receptions` — resolved from **completed passes only**. A floor, not a touch count.
`progressive-carries` · `take-ons` — split apart, because one `carries` collection would contain
only progressive carries under a name promising all of them. Each carry states `carry_credited_by`
(`distance` or `box_entry`).
`shots` — adds `on_target`, `in_box`, `body_part`, `big_chance`, `phase`, `goal_y`/`goal_z`,
`assist_type`, `set_up_by_player_id` (+ `_resolution`), `xg`, and **`xg_method`** (`model` or
`fixed_penalty` — penalties take a constant and do not inherit the model's provenance).
`duels` — rows are **involvements**. Both halves of one contest share a `duel_id` and carry mirrored
`x`. Do not sum both sides.
`defensive-actions` — `action_kind` names which.
`goalkeeping-actions` — keepers only; outfielders who block shots appear in `defensive-actions`.

`opponent_player_id` always means **the opposing player on the other side of this action** — the
carrier on a tackle, the other jumper on an aerial, the shooter on a save — and carries
`opponent_resolution`.

---

## 10. Rate limits

```
X-PitchPilot-RateLimit-Requests: limit=300, remaining=284, reset=41
X-PitchPilot-RateLimit-Matches:  limit=20,  remaining=17,  reset=52140
```

Vendor-prefixed rather than a partially-adopted standard draft, so no client mistakes them for
`RateLimit-*` semantics.

| Plan | Requests/min | Distinct matches/day (UTC) |
|---|---:|---:|
| Standard | 600 | unlimited |
| Elite | 300 | 20 |

The match quota is consumed on the first **`2xx`** response for a Elite action collection,
Elite moment family, or pass network for that match in a UTC day. `304`, `4xx` and `5xx` consume the
request quota but never the match quota. Catalogue, Metrics, Maps, Grids and Profiles never consume
it. A `429` body names the exhausted policy.

Contact us for bulk delivery of the archive.

---

## 11. Data notes

**Source.** Opta / Stats Perform event data, licensed for the 2026 World Cup. Redistribution of this
API's output is governed by your agreement.

**Models.** `xg`, `xt` and `importance` are model outputs, not observations. Each carries a model id
and version in the release. Penalty `xg` is a fixed constant, flagged by `xg_method`.

**Coverage.** All 104 matches. Receiver resolution succeeds on ~99.7% of completed passes; the
remainder carry `receiver_resolution: "unresolved"`.

**Pass counts differ from FIFA's official reports, by definition.** Measured against all 104 Post-Match
Summary Reports:

| | ours | FIFA | difference |
|---|---:|---:|---|
| attempted | 106,490 | 101,220 | **+5.06% mean per match** (median +4.78%, sd 1.98 pp) |
| completed | 88,735 | 87,218 | +1.71% |
| accuracy | 83.33% | 86.17% | **−2.84 pp** |

The difference is one-directional (0 of 104 matches negative), flat across possession share
(low-possession sides +5.23%, high-possession +5.05%), and concentrated in *unsuccessful* passes.
We investigated whether a rule change could reconcile the two: no definitional exclusion closes it,
and any rule that does breaks the one team-side that already agrees exactly. The cause is a
per-event recording judgement upstream — whether a contested touch is logged as an attempted pass
at all — not a counting rule either side could adopt.

**Neither figure is wrong.** Ours is internally consistent and independently reconciled: pass totals
agree with our per-player ledger on 942 of 942 player-match lines. We do not scale our counts to
match an external target, because that would fabricate a number and break that reconciliation.

If your product compares against FIFA's published figures, expect this offset and treat it as a
property of the data rather than a defect.

**Counts that deliberately differ.** Collection lengths are not headline totals — own goals, duel
involvements and reception floors each differ for documented reasons. Every such case carries a
structural flag (`counts_toward_team_shots`, `duel_id`, `receiver_resolution`) rather than relying on
you to read this paragraph.
