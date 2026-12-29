---
description: Deterministically route a RIG product and marketing goal to ranked skills and the best specialist Grokobot.
argument-hint: "<product-slug> \"<goal>\" [--vertical <vertical-slug>]"
---

# `/rig-route` — Grokobot Skill & Specialist Router

Rank the 25 marketing skills and 7 specialist Grokobots for any of the 14 RIG products (and 16 `rig-company-os` verticals).

## Command

```bash
bin/grokobot-marketing route \
  --product "$1" \
  --goal "$2" \
  --top-k 5 \
  --json
```

Add `--vertical <slug>` when `--product rig-company-os` (e.g., `cpa-firms`, `construction`, `software`, `law-firms`).

## Guardrails

- `feedback` is disallowed across all 14 RIG commercial products.
- `google-ads` and any third-party ad pixels/retargeting trackers are hard-blocked on `transformfit` (zero third-party ad pixel privacy lock).
- Reject all 31 excluded slugs in `products/exclusions.json`.
- Routing is read-only (`gate_d.send_executed: false`).
