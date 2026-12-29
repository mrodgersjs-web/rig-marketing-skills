# Antigravity Adapter (`rig-marketing-skills`)

Native Google Antigravity packaging for **RIG Grokobot Marketing Skills** (`25` skills, `14` RIG products, `16` Company OS verticals / `48` Proposed USD packages, `7` specialist Grokobots).

## Key Packaging Invariants

- **Plugin Manifest**: [`.antigravity-plugin/plugin.json`](../../.antigravity-plugin/plugin.json) (`name: "rig-marketing-skills"`, `skills: "./skills/"`, `rules: "./AGENTS.md"`, `entry_alias: "./GEMINI.md"`).
- **Zero Root Collision**: No root `plugin.json` exists in this repository, avoiding collisions with Claude Code plugin loaders.
- **Workspace Discovery**: [`.agents/skills/`](../../.agents/skills/README.md) provides 25 zero-symlink pointer `SKILL.md` files for instant repository-level discovery.
- **Global Install Paths**:
  - Primary: `~/.gemini/config/skills/`
  - Optional Legacy Mirror: `~/.gemini/antigravity/skills/` (synced automatically **only** if `~/.gemini/antigravity` already exists).

## Installation & Verification

```bash
# 1. Dry-run preview (makes zero filesystem changes)
bin/install-harnesses.sh --target antigravity --mode slim --dry-run --json

# 2. Apply install (default slim installs grokobot-marketing + routing-metadata.json; use --mode full for all 25 skills)
bin/install-harnesses.sh --target antigravity --mode full --apply --json

# 3. Verify SHA-256 ledger, SKILL.md frontmatter, and zero-symlink invariants
bin/install-harnesses.sh --target antigravity --verify --json

# 4. Clean uninstall (preserves unrelated user skills)
bin/install-harnesses.sh --target antigravity --uninstall --json
```

## Gate-D Governance

All marketing skills execute under strict Gate-D drafts-only governance (`send_executed: false`). Any outward send, publish, spend, or mutation requires exact typed approval (`APPROVE <run_id>`) via `bin/grokobot-marketing approve`. Never use `--yes`, `--force`, or bypass environment variables.
