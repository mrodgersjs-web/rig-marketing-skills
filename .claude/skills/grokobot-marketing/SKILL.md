---
name: grokobot-marketing
description: "Use when routing or running RIG marketing workflows across all 14 Rodgers Intelligence Group products, 16 industry verticals, and 25 marketing skills under hard Gate-D drafts-only governance."
argument-hint: "--product <slug> [--skill <slug>] [--vertical <vertical>] [--goal <text>] [--backend grokobot|graphed] [--action read|draft|send|publish|spend|mutate]"
---

# Grokobot Marketing (`grokobot-marketing`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/grokobot-marketing/SKILL.md](../../../skills/grokobot-marketing/SKILL.md)
- **Portability Tier**: Tier 1 (`meta`)
- **Default Specialist Bot**: `grokobot-cro`
- **Gate-D Risk Class**: `draft` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-company-os --vertical cpa-firms --skill grokobot-marketing --goal "Build a Gate-D drafts-only 30-day GTM launch plan for CPA & tax firms"
```

Read `../../../skills/grokobot-marketing/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
