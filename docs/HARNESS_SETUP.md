# Multi-Harness Setup Guide (Antigravity, Aside, Cloud Room & Codex)

`rig-marketing-skills` packages all **25 marketing skills**, **14 Rodgers Intelligence Group products**, **16 Company OS verticals / 48 Proposed USD packages**, and **7 specialist marketing Grokobots** natively for all 4 target harnesses via a single pure-stdlib installer (`bin/install-harnesses.sh` → `scripts/install_harnesses.py`).

---

## 1. Target Harness Matrix

| Harness | CLI `--target` | Repo Manifests / Adapters | Global Install Destinations (`--home <dir>`) | Key Invariant |
|---|---|---|---|---|
| **Antigravity** | `antigravity` | `.antigravity-plugin/plugin.json`, `.agents/skills/` (25 pointers), `GEMINI.md`, `adapters/antigravity/` | `<home>/.gemini/config/skills/` (+ `<home>/.gemini/antigravity/skills/` if parent exists) | **NO root `plugin.json`** (zero Claude Code collision) |
| **Aside** | `aside` | `adapters/aside/manifest.json`, `adapters/aside/ROUTINE.md` | `$ASIDE_SKILLS_DIR` or `<home>/.aside/u/*/skills` (or `skills/user`) or `<home>/.aside/u/default/skills` | **STRICT hard-copy only; ZERO symlinks** anywhere in tree (`--verify` exits `1` on any symlink) |
| **Cloud Room** (`claude-code` + `agentsroom`) | `cloud-room` (or individually `claude-code`, `agentsroom`) | `.claude-plugin/{plugin.json,marketplace.json}`, `.claude/skills/` (25 pointers), `CLAUDE.md`, `adapters/claude-code/commands/*.md` (8 commands), `adapters/agentsroom/{agentsroom-library.json,README.md}` | `<home>/.claude/skills/`, `<home>/.claude/commands/`, `<home>/.agentsroom/libraries/rig-marketing-skills.json` | Cleanly namespaced `rig-marketing-skills` (zero upstream `graphed` collision); `cloud-room` syncs BOTH |
| **Codex** | `codex` | `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `adapters/codex/agents/*.toml` (7 specialist Grokobots) | `<home>/.codex/skills/`, `<home>/.agents/skills/`, `<home>/.codex/agents/`, `<home>/.codex/commands/`, managed block in `<home>/.codex/AGENTS.md` | Valid `tomllib` TOMLs + idempotent non-clobbering `<!-- RIG-MARKETING-SKILLS:START --> ... <!-- RIG-MARKETING-SKILLS:END -->` block |

---

## 2. Unified Installer CLI (`bin/install-harnesses.sh`)

```bash
bin/install-harnesses.sh \
  [--target antigravity|aside|claude-code|agentsroom|cloud-room|codex|all] \
  [--mode slim|full] \
  [--dry-run | --apply | --verify | --uninstall] \
  [--home <dir>] \
  [--json]
```

### Install Modes (`--mode slim` vs `--mode full`)

- **`--mode slim` (default for `--dry-run` / `--apply`)**:
  - Installs lightweight `SKILL.md` files for all **25 skills** + `grokobot-marketing/run.py` + generated `grokobot-marketing/routing-metadata.json` indexing all **25 skills**, **14 products**, **16 verticals / 48 packages**, and **7 specialist bots** — plus all harness-native adapter assets (Aside `ROUTINE.md` + `aside-manifest.json`, Claude Code/Codex 8 slash commands, AgentsRoom library JSON, Codex 7 `.toml` subagents + `AGENTS.md` managed block).
- **`--mode full`**:
  - Hard-copies complete skill trees for all **25 skills** (`skills/<slug>/**` including bundled apps, scripts, and thumbnails + `routing-metadata.json`) with `symlinks=False`, plus all harness-native adapter assets.
- **`--verify` mode detection**:
  - When `--mode` is omitted on `--verify`, the verifier reads `mode` from `.rig-marketing-skills-ledger.json` and validates against that mode.
  - When `--mode` IS passed on `--verify` and disagrees with the ledger, verification fails closed (exit `1`).

### Safe Defaults & SHA-256 Ledger

- Running without an action flag defaults to `--dry-run` (makes **ZERO** filesystem modifications under `--home`).
- `--apply` writes a `.rig-marketing-skills-ledger.json` SHA-256 checksum ledger in each target install root with `gate_d.send_executed: false`.
- `--verify` checks ledger presence/validity, every `files` and `extra_files` SHA-256 digest (detecting deletion or tampering), every installed `SKILL.md` YAML frontmatter (`name == slug`, `1 <= len(description) <= 1024`), and harness-specific invariants.
- `--uninstall` removes ONLY files, directories, and managed blocks owned by `rig-marketing-skills`, preserves unrelated user skills/files/content, and is idempotent on repeat runs.

---

## 3. Per-Harness Walkthroughs

### Antigravity

```bash
bin/install-harnesses.sh --target antigravity --mode full --dry-run --json
bin/install-harnesses.sh --target antigravity --mode full --apply --json
bin/install-harnesses.sh --target antigravity --verify --json
```

- Installs to `~/.gemini/config/skills/`.
- If `~/.gemini/antigravity` already exists on your machine, it also mirrors to `~/.gemini/antigravity/skills/` with its own ledger (it will NOT create `~/.gemini/antigravity` if absent).

### Aside (Strict Zero-Symlink Hard Copy)

```bash
# Default auto-discovery of ~/.aside/u/*/skills (or skills/user), fallback ~/.aside/u/default/skills
bin/install-harnesses.sh --target aside --mode full --apply --json
bin/install-harnesses.sh --target aside --verify --json

# Or override target directory explicitly
ASIDE_SKILLS_DIR="/path/to/aside/skills" bin/install-harnesses.sh --target aside --apply --json
```

- Installs `ROUTINE.md` (with 4 Gate-D templates) and `aside-manifest.json` alongside the skills.
- Refuses any symlink in source, target path components under `~/.aside`, or anywhere inside the Aside install tree (top-level, nested, directory, file, or dangling).

### Cloud Room (Claude Code + AgentsRoom)

```bash
# Installs BOTH Claude Code (~/.claude/skills, ~/.claude/commands) AND AgentsRoom (~/.agentsroom/libraries/rig-marketing-skills.json)
bin/install-harnesses.sh --target cloud-room --mode full --apply --json
bin/install-harnesses.sh --target cloud-room --verify --json
```

Installed slash commands (`/rig-marketing`, `/rig-route`, `/rig-campaign`, `/rig-seo`, `/rig-ads`, `/rig-outbound`, `/rig-gate-d-approve`, `/rig-verify`) all invoke `bin/grokobot-marketing` with Gate-D drafts-only defaults.

### Codex

```bash
bin/install-harnesses.sh --target codex --mode full --apply --json
bin/install-harnesses.sh --target codex --verify --json
```

- Syncs skills to BOTH `~/.codex/skills/` and `~/.agents/skills/`.
- Copies all 7 verified specialist agent TOMLs (`grokobot-seo.toml`, `grokobot-ads.toml`, `grokobot-outbound.toml`, `grokobot-content.toml`, `grokobot-social.toml`, `grokobot-analytics.toml`, `grokobot-cro.toml`) to `~/.codex/agents/`.
- Copies all 8 slash commands to `~/.codex/commands/`.
- Idempotently manages the `<!-- RIG-MARKETING-SKILLS:START --> ... <!-- RIG-MARKETING-SKILLS:END -->` block inside `~/.codex/AGENTS.md` without modifying surrounding user instructions.

---

## 4. Clean Uninstall

```bash
# Uninstall all harnesses cleanly (preserves unrelated user skills and ~/.codex/AGENTS.md user content)
bin/install-harnesses.sh --target all --uninstall --json
```
