# Pitch Pilot Data API

Read-only JSON over the FIFA World Cup 2026 match archive — all 104 matches, processed into one
consistent model.

- **[`API.md`](API.md)** — full reference (English, normative)
- **[`API.zh.md`](API.zh.md)** — 中文版(翻译,仅供阅读)

## What it serves

| Group | Answers | Contents |
|---|---|---|
| **Catalogue** | what matches exist, who played | match directory, identity, lineups |
| **Metrics** | how much, how many | team box scores, per-player statistics, time series |
| **Maps** | where | 18 point maps, 3 density grids |
| **Moments** | when, and what happened | goals, cards, chances, and — on Elite — duels, saves, patterns |
| **Profiles** | how did they perform overall | player and team tournament records |
| **Actions** *(Elite)* | which actions | every pass, reception, carry, shot, duel and defensive action, with expected threat |

## Two plans

**Standard** carries what appears in a public match report. **Elite** adds the granular action data
that does not — roughly 900 passes and 150 duels per team per match — plus every modelled value
(expected goals, expected threat).

## Before you integrate

Three things in the reference save the most time, and are the most common sources of confusion:

1. **§2.4 Time** — `display_clock` is not unique within a match and must never be used as a sort or
   join key. Use `event_sequence` to order and `event_id` to join.
2. **§2.7 Coordinates** — attack-relative for both teams, and a *rotation* rather than a mirror.
   Flipping only `x` when comparing teams puts players on the wrong wing.
3. **§11 Data notes** — several counts differ from other providers by definition, not by error.
   Each difference is stated with its measured size.

## Source

Opta / Stats Perform event data, licensed for the 2026 FIFA World Cup. Redistribution of API output
is governed by your agreement.
