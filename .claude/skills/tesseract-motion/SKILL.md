---
name: tesseract-motion
description: "When the user wants an editable motion graphic made locally in Tesseract: full-frame animated scenes, typography, diagrams, lower thirds, and overlays on supplied footage. Use for focused motion-design work; use tesseract-video for assembling or revising a complete footage edit."
---

# Tesseract motion (`tesseract-motion`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/tesseract-motion/SKILL.md](../../../skills/tesseract-motion/SKILL.md)
- **Portability Tier**: Tier 1 (`local-pipeline`)
- **Default Specialist Bot**: `grokobot-social`
- **Gate-D Risk Class**: `draft` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-bots --skill tesseract-motion --goal "Design local editable .tsrct diagram showing RIG Gate-D drafts-only workflow"
```

Read `../../../skills/tesseract-motion/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
