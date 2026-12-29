---
name: google-ads
description: "When the user wants a daily Google Ads review, budget moves, winning keywords, or search terms to stop paying for, or asks to set up Google Ads: follow AGENT.md in this skill and adapt files/ into the project. Nothing in the Ads account changes until writes are turned on. For static Meta ads, see static-ads."
---

# Google Ads (`google-ads`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/google-ads/SKILL.md](../../../skills/google-ads/SKILL.md)
- **Portability Tier**: Tier 2 (`kit`)
- **Default Specialist Bot**: `grokobot-ads`
- **Gate-D Risk Class**: `mutate` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-local-developers --skill google-ads --action draft --goal "Run validateOnly Testing-to-Winners review for Denver local developer search terms"
```

Read `../../../skills/google-ads/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
