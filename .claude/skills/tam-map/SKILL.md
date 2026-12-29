---
name: tam-map
description: "When the user wants a TAM or a ranked account list, or asks which companies to target, which accounts show buying signals, or who to contact today: ICP scoring, intent and buying signals, account-based prospecting, a Monaco / Clay / Common Room-style account map. Deploys a hosted TAM Map on Graphed that turns the user's website into an ICP, builds the market from Apollo, Exa and customer lookalikes, enriches every company, watches signals (funding, hiring, news, tech change, headcount growth, champion job changes, warm paths), scores fit and heat with reasons, and writes a daily list with the best contact and a first email draft. Nothing sends. By default ask for the website and who they sell to, and get a yes on the cost before enriching. For a list of people over a CSV, see enrichment-tables. Also /graphed:tam-map."
argument-hint: "[company website, e.g. \"https://www.acme.com\"]"
---

# TAM map (`tam-map`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/tam-map/SKILL.md](../../../skills/tam-map/SKILL.md)
- **Portability Tier**: Tier 2 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-outbound`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-company-os --vertical electrical-contractors --skill tam-map --goal "Build ICP scoring and buying-signal draft Today list for electrical contractors"
```

Read `../../../skills/tam-map/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
