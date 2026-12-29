---
name: ai-ad-manager
description: "When the user wants one place to run their Meta and Google Ads, or asks for an ad manager, a paid ads dashboard tied to their CRM pipeline, a creative library with approvals before anything goes live, a job that pauses losing Meta ads, or a Google Ads agent that finds new search terms and adds negative keywords: deploys a hosted AI Ad Manager on Graphed. It reads spend and results from the user's warehouse, ties them to HubSpot deals, keeps every creative and launch in Postgres, and lists the pauses and negatives it would make. Writes to the ad accounts are OFF on install; the agent turns them on only when the user asks and supplies their own ad platform keys. By default ask which ad accounts and CRM they use, find their warehouse schemas, fill the config, deploy, and show the dashboard. For a Google Ads agent alone, see google-ads. For competitor ads, see ad-spy. Also /graphed:ai-ad-manager."
argument-hint: "[company website, e.g. \"https://www.acme.com\"]"
---

# AI Ad Manager (`ai-ad-manager`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ai-ad-manager/SKILL.md](../../../skills/ai-ad-manager/SKILL.md)
- **Portability Tier**: Tier 3 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-ads`
- **Gate-D Risk Class**: `mutate` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-web-design --skill ai-ad-manager --action draft --goal "Review Meta and Google Ads spend against pipeline and draft negative keywords"
```

Read `../../../skills/ai-ad-manager/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
