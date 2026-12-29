---
name: tam-database
description: "When the user's sales team already has a list of target accounts (a TAM sheet, a CSV or XLSX export, HubSpot) and wants one shared account database for people and agents: one row per company with the source and date of every value, HubSpot lifecycle and owner on each account so customers and open deals stay hidden, plays and a ranked list of accounts to work now, briefs and opening lines, and a read-only API their agents query before they research anything. Deploys a hosted TAM Database on Graphed: import the list, sync HubSpot from the warehouse, enrich only missing fields through Graphed Tools after a dry run and an approved cap (paid enrichment starts off). By default ask for the list, the company facts and the HubSpot connector, fill the config, deploy, import, and give the team API keys. To build a TAM from scratch from a website with buying signals, see tam-map. Also /graphed:tam-database."
argument-hint: "[path to the TAM file, e.g. \"~/Downloads/tam.csv\"]"
---

# TAM Database (`tam-database`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/tam-database/SKILL.md](../../../skills/tam-database/SKILL.md)
- **Portability Tier**: Tier 2 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-outbound`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-company-os --vertical law-firms --skill tam-database --goal "Plan approved-claim TAM schema and dry-run enrichment cap for mid-market law firms"
```

Read `../../../skills/tam-database/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
