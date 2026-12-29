---
description: Invoke grokobot-ads for competitor ad-library teardowns, static/UGC ad drafts, and validate-only search structures under Gate-D double-lock.
argument-hint: "<product-slug> <ad-spy|static-ads|ai-ad-studio|google-ads|ai-ad-manager|ugc-video|ugc-studio> \"<goal>\""
---

# `/rig-ads` — `grokobot-ads` Specialist Workflow

Invoke the **Grokobot Paid Media & Ad Creative Specialist** (`grokobot/bots/grokobot-ads/SPEC.md`) under strict Gate-D double-lock (`writes.enabled=false`, `send_executed: false`).

## Commands

```bash
bin/grokobot-marketing run \
  --product "$1" \
  --skill "${2:-ad-spy}" \
  --action draft \
  --goal "${3:-Draft competitor ad teardown and creative concepts}" \
  --json
```

## Hard Product & Gate-D Locks

- **TransformFit Privacy Lock**: `google-ads` and any third-party ad pixels or retargeting trackers are HARD BLOCKED on `transformfit`; tracker-free creative/campaign drafts (`static-ads`, `ai-ad-studio`, `ad-spy`, `ai-ad-manager`) require mandatory zero-pixel and non-medical disclosures.
- **RecruitTrek Pre-Checkout Lock**: Hold direct-checkout "Buy Now" spend while `checkoutEnabled: false`; target 18+ adult parents/coaches only.
- **Double-Lock**: `ACTUATOR_LIVE` and `PAUSER_LIVE` are neutralized; all spend/mutate actions exit `2` (`HELD_REQUIRES_APPROVAL`) until verified with exact `APPROVE <run_id>`.
