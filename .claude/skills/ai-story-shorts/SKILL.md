---
name: ai-story-shorts
description: "When the user wants a short animated story video, or asks to turn a true story, a legend or a 'crazy facts about…' topic into a 30–60 second vertical cartoon: faceless story shorts, animated history, this hand-inked cel style. Fact-checks the story, writes a fast narrated script, designs an original cast, makes one GPT Image 2.5 still per shot, animates each with Seedance 2.5, and edits it with a narrator voice, word-timed captions, whip transitions, music and a few sound effects. Every vendor call goes through Graphed Tools. For talking-head ads, see ugc-video. Also /graphed:ai-story-shorts."
argument-hint: "<story, person or topic> [length] [reference video]"
---

# AI story shorts (`ai-story-shorts`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ai-story-shorts/SKILL.md](../../../skills/ai-story-shorts/SKILL.md)
- **Portability Tier**: Tier 2 (`local-pipeline`)
- **Default Specialist Bot**: `grokobot-content`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rungaroo --skill ai-story-shorts --goal "Draft a 35s animated word-puzzle origin short for Rungaroo with Loehr attribution"
```

Read `../../../skills/ai-story-shorts/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).
