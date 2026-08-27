# API documentation

Developer documentation for Project KICK's data APIs — what each one serves, how to call it, and
what the numbers mean.

**This folder is customer-facing.** It contains reference documentation for people integrating
against our APIs. It does **not** contain design rationale, internal validation, or defect tracking;
those live in the private repository for each product.

| API | What it serves | Docs |
|---|---|---|
| **Pitch Pilot Data API** | FIFA World Cup 2026 — 104 matches of processed event data: box scores, spatial maps, moments, player and team profiles, and per-player action collections | [`pitch_pilot/`](pitch_pilot/) |

## How to read these documents

Each product folder contains:

- **`API.md`** — the full reference. This is the **normative** document: where it and any
  translation disagree, the English governs, alongside the machine-readable OpenAPI document the
  API itself serves.
- **`API.zh.md`** — a Chinese translation for human readers. Field names, enum values and paths are
  deliberately left in English, because they are the contract; translating them would produce code
  that does not compile.

Start with §1–§3 of any reference — envelopes, conventions and plans. Almost every integration
question is answered there, and the conventions sections carry the caveats that otherwise become
support tickets.

## Getting access

API keys are issued per licensee. Contact us for access, plan details and bulk delivery options.
