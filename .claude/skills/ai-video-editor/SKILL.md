---
name: ai-video-editor
description: "When the user wants to edit a podcast or multi-camera video with an agent, or asks to cut a long recording down, apply review notes, or share a review link: a Frame.io / Descript alternative. Deploys a hosted AI Video Editor on Graphed: upload cameras, mics and screen recordings, every file is transcribed word by word, the agent writes the edit (which camera, which takes, what to cut) and the cloud renders it in minutes; reviewers comment on frames, draw on the picture and delete words to cut them, and @agent comments become tasks the agent works. By default ask what the video is for and where the files are. Never upload before the user approves the transcription cost. Also /graphed:ai-video-editor."
argument-hint: "[what to edit, e.g. \"podcast with two cameras in ~/Downloads\" | a review note to apply]"
---

# AI video editor (`ai-video-editor`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ai-video-editor/SKILL.md](../../../skills/ai-video-editor/SKILL.md)
- **Portability Tier**: Tier 3 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-content`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product denver-ai-class --skill ai-video-editor --goal "Prepare multi-cam cut plan and review notes for Denver AI Class session recap"
```

Read `../../../skills/ai-video-editor/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
