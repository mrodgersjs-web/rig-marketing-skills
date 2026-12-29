---
description: Generate a multi-skill, compliance-checked drafts-only campaign packet for a RIG product or Company OS vertical.
argument-hint: "<product-slug> [--vertical <vertical-slug>] \"<campaign-objective>\""
---

# `/rig-campaign` — Product & Vertical Campaign Packet Builder

Build a complete drafts-only campaign packet across SEO, creative, outbound, and analytics skills while enforcing M2 product compliance locks (`gate_d.send_executed: false`).

## Workflow

1. Route the campaign objective:
   ```bash
   bin/grokobot-marketing route --product "$1" --goal "$2" --top-k 5 --json
   ```
2. Run each recommended skill with `--action draft` (or `--action read` for `analytics-dashboard`):
   ```bash
   bin/grokobot-marketing run --product "$1" --skill "<recommended-skill>" --action draft --goal "$2" --json
   ```
3. Verify product-specific compliance rules in `draft_artifact.md` before presenting to the human approver:
   - `rig-company-os`: exact vertical `written_exclusion`, `Proposed USD`, `"Guarantee: No receipt, no invoice."`, 60-day Firm-to-Partner credit, `"Demonstration, not a client result"`.
   - `transformfit`: zero third-party ad pixels, non-medical disclaimer, 4 authentic Coach James voices (`Spark`, `Iron`, `Pulse`, `Edge`), Pro `checkoutEnabled: false`.
   - `recruittrek`: 18+ adult parents/coaches COPPA targeting, non-NCAA/NAIA/NJCAA disclaimer, zero scholarship/roster guarantee, `checkoutEnabled: false`.
   - `rungaroo`: `"Rungaroo™ is a trademark of Loehr Impact Ventures LLC."`, `$0` free PWA.
   - `denver-ai-class`: `$0` free ("nothing to buy"), Jan 2027 `America/Denver` schedule, RIG + Loehr Impact Ventures LLC co-hosts.
   - `rig-studios-chrome-extension`: `chrome_web_store_listed: false`, disambiguate from external `aside.com`.
   - `rig-oss-suite`: MIT OSS repos, `doneseal` `"Not yet published"`, patent families status-teaser only.
