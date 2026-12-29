# AgentsRoom & Cloud Room Adapter (`rig-marketing-skills`)

Cloud Room packaging for **AgentsRoom** + **Claude Code** (`25` skills, `7` specialist Grokobots, `14` RIG products, `16` Company OS verticals / `48` Proposed USD packages, `31` excluded repos) under strict Gate-D drafts-only governance.

## Option A — Unified Installer (Recommended: Installs BOTH Claude Code & AgentsRoom)

```bash
# Preview changes (zero filesystem writes)
bin/install-harnesses.sh --target cloud-room --mode full --dry-run --json

# Install Claude Code skills (~/.claude/skills/), slash commands (~/.claude/commands/),
# AND AgentsRoom library index (~/.agentsroom/libraries/rig-marketing-skills.json)
bin/install-harnesses.sh --target cloud-room --mode full --apply --json

# Verify checksums, SKILL.md frontmatter, and AgentsRoom JSON schema
bin/install-harnesses.sh --target cloud-room --verify --json
```

You can also target either component individually via `--target claude-code` or `--target agentsroom`.

## Option B — AgentsRoom Git-Linked Skills Library

1. In AgentsRoom → **Skills Library** → **Add Git Library**:
   - **Repository URL**: `https://github.com/mrodgersjs-web/rig-marketing-skills` *(never `mrodgersjs-web/marketing-skills`, which is an unrelated fork of `kostja94/marketing-skills`)*
   - **Skills Subfolder**: `skills`
   - **Library Manifest**: [`adapters/agentsroom/agentsroom-library.json`](agentsroom-library.json)
2. AgentsRoom also auto-discovers workspace pointers in [`.claude/skills/`](../../.claude/skills/README.md) and plugin manifests in [`.claude-plugin/plugin.json`](../../.claude-plugin/plugin.json) and [`.claude-plugin/marketplace.json`](../../.claude-plugin/marketplace.json).

## Gate-D Safety Guarantee

Every skill and bot entry in `agentsroom-library.json` enforces `gate_d.send_executed_default: false`, `allow_bypass: false`, and exact typed `APPROVE <run_id>` approval via `bin/grokobot-marketing approve`.
