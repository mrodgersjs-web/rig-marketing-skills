---
name: post-to-video
description: "When the user pastes an X or LinkedIn post and wants a motion graphic or a video for it: an editable Tesseract motion-graphic video, 1080x1350 MP4, timed to a music beat grid. The visual concept comes from mining a shell-generated random string for hidden patterns (never shown on screen). For motion graphics from scratch, see tesseract-motion. Also /graphed:post-to-video."
argument-hint: "<post text> [design reference url/screenshot] [screenshot of real data]"
---

# Post to video (`post-to-video`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/post-to-video/SKILL.md](../../../skills/post-to-video/SKILL.md)
- **Portability Tier**: Tier 1 (`local-pipeline`)
- **Default Specialist Bot**: `grokobot-social`
- **Gate-D Risk Class**: `draft` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-studios-chrome-extension --skill post-to-video --goal "Turn Aside MV3 companion launch post into a local 1080x1350 Tesseract motion video"
```

Read `../../../skills/post-to-video/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
