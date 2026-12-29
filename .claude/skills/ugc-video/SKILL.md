---
name: ugc-video
description: "When the user gives a script and wants a UGC video, a talking-head ad, an avatar video or a testimonial-style clip: render a finished vertical 1080x1920 MP4 (no captions). The bundled avatar's cloned voice reads the script (fal MiniMax TTS), Seedance 2.5 renders her speaking it (ByteDance, 480p), local whisper checks every word, and ffmpeg fixes mistakes without a re-render, then upscales with a no-AI resize + grain. About $3.60 of Graphed credits per 30 seconds. For many videos at once, see ugc-studio. Also /ugc-video."
argument-hint: "<script text or .txt> [--avatar <name>] [--caps Brand1,Brand2]"
---

# UGC video (`ugc-video`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ugc-video/SKILL.md](../../../skills/ugc-video/SKILL.md)
- **Portability Tier**: Tier 2 (`local-pipeline`)
- **Default Specialist Bot**: `grokobot-social`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product recruittrek --skill ugc-video --goal "Dry-run a 30s parent-targeted RecruitTrek explainer script with non-NCAA disclaimers"
```

Read `../../../skills/ugc-video/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
