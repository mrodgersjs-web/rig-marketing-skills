---
name: ugc-studio
description: "When the user wants UGC video ads at scale, or asks for avatar or talking-head videos, many ad variations across scripts and avatars, or a HeyGen alternative. Deploys a hosted UGC Studio on Graphed: campaigns are grids of scripts × avatars rendered in parallel as vertical 1080x1920 clips, 65 built-in avatars share one cloned voice (or upload your own), 'Write from website' turns the buyers' Reddit pain points into 10 scripts, and every clip is checked word by word against the script and fixed without a re-render. About $3.60 per 30 seconds of video. By default ask for the website and write the first scripts from the terminal. Never render before the user approves the cost. For one video from one script, see ugc-video. Also /graphed:ugc-studio."
argument-hint: "[website, e.g. \"https://acme.com\" | a script to render]"
---

# UGC studio (`ugc-studio`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ugc-studio/SKILL.md](../../../skills/ugc-studio/SKILL.md)
- **Portability Tier**: Tier 2 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-ads`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product transformfit --skill ugc-studio --goal "Draft 3 Coach James talking-head scripts from fitness pain points before render approval"
```

Read `../../../skills/ugc-studio/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
