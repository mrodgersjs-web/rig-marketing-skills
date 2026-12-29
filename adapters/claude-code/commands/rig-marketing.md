---
description: Run any of the 25 RIG Grokobot marketing skills for any of the 14 RIG products and 16 Company OS verticals under strict Gate-D drafts-only governance.
argument-hint: "<product-slug> <skill-slug> [--vertical <v>] [--goal \"...\"]"
---

# `/rig-marketing` — RIG Grokobot Marketing Orchestrator

Use `bin/grokobot-marketing` to inspect products, route goals, and generate sealed drafts-only marketing packets (`gate_d.send_executed: false`).

## Steps

1. Inspect available products, skills, and specialist bots if needed:
   ```bash
   bin/grokobot-marketing list-products --verticals --json
   bin/grokobot-marketing list-skills --json
   bin/grokobot-marketing list-bots --json
   ```
2. Route or execute in drafts-only mode (default `--backend grokobot`; optional `--backend graphed` passthrough):
   ```bash
   bin/grokobot-marketing run \
     --product "$1" \
     --skill "$2" \
     --action draft \
     --goal "${3:-Draft compliant marketing brief}" \
     --json
   ```
3. Inspect the sealed output directory (`classify.json`, `dormant.json`, `hydrated_prompt.md`, `draft_artifact.md`, `adapter_preflight.json`, `request.md`, `proof.json`).

## Hard Gate-D Rules

- NEVER pass `--yes`, `-y`, `--force`, `-f`, `--bypass-gate-d`, or bypass environment variables (`GATE_D_BYPASS`, `ACTUATOR_LIVE`, `PAUSER_LIVE`, `RIG_GATE_D=off`).
- Outward actions (`send`, `publish`, `spend`, `mutate`, `deploy`, `push`) hold with exit code `2` until verified via `/rig-gate-d-approve`.
- Never market any of the 31 excluded repos in `products/exclusions.json`.
