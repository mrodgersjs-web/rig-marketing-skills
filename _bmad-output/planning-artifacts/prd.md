# Product Requirements Document (PRD) — RIG Grokobot Marketing Skills

## Document Control

- **Project:** `rig-marketing-skills` (RIG Grokobot Marketing Skills)
- **BMAD Phase:** Phase 2 — Planning (BMAD Estate v6.0)
- **Organization:** Rodgers Intelligence Group LLC
- **Gate-D Policy:** `strict` (`drafts-only`, `send_executed: false`)
- **Upstream Baseline:** `https://github.com/graphed-inc/marketing-skills` @ `5923de4242eae788e0da068e6917368080247cae` (MIT)

---

## Goal-to-Requirement Traceability Overview

This PRD translates every strategic objective from `_bmad-output/planning-artifacts/product-brief.md` (`GOAL-01`, `GOAL-02`, `GOAL-03`, `GOAL-04`, `GOAL-05`, `GOAL-06`, `GOAL-07`, `GOAL-08`) into verifiable functional requirements (`FR-01` through `FR-21`, mapped 1:1 to `PROJECT.md` Feature Inventory #1–#21) and non-functional requirements (`NFR-01` through `NFR-08`, including Feature #22 E2E Tiers 1–4 and Tier-5 adversarial hardening).

| Goal ID | Linked Functional Requirements | Linked Non-Functional Requirements |
|---|---|---|
| `GOAL-01` | `FR-01`, `FR-02` | `NFR-07` |
| `GOAL-02` | `FR-11`, `FR-13`, `FR-14` | `NFR-02` |
| `GOAL-03` | `FR-05`, `FR-06`, `FR-07`, `FR-08`, `FR-09`, `FR-10` | `NFR-06` |
| `GOAL-04` | `FR-12` | `NFR-01`, `NFR-02` |
| `GOAL-05` | `FR-15`, `FR-16` | `NFR-01`, `NFR-04`, `NFR-05` |
| `GOAL-06` | `FR-17`, `FR-18`, `FR-19`, `FR-20`, `FR-21` | `NFR-03`, `NFR-07` |
| `GOAL-07` | `FR-03`, `FR-04` | `NFR-03`, `NFR-04`, `NFR-05` |
| `GOAL-08` | End-to-end validation of `FR-01` through `FR-21` | `NFR-08` |

---

## Functional Requirements (`FR-01` – `FR-21`)

Each requirement maps strictly 1:1 to `PROJECT.md § Feature Inventory` items #1 through #21.

### `FR-01` — Upstream Git Fork & Provenance (Feature #1, M1, `GOAL-01`)
- **Requirement:** Maintain a genuine git clone of `https://github.com/graphed-inc/marketing-skills` pinned at commit `5923de4242eae788e0da068e6917368080247cae` inside `/home/antigravity/rig-marketing-skills`, preserving upstream MIT attribution (`Graphed Inc.`) alongside `Rodgers Intelligence Group LLC` in `LICENSE`, documenting provenance in `NOTICE.md`, and configuring `upstream` (`graphed-inc/marketing-skills`) and `origin` (`mrodgersjs-web/rig-marketing-skills`).
- **Acceptance Criteria:** `LICENSE` retains `Graphed Inc.` and MIT license text; `NOTICE.md` records upstream commit `5923de4242eae788e0da068e6917368080247cae`; `origin` never points to `mrodgersjs-web/marketing-skills`.

### `FR-02` — Preserve All 24 Upstream Skills, Scaffold & Plugins (Feature #2, M1, `GOAL-01`)
- **Requirement:** Preserve all 24 upstream skills under `skills/`, `scaffold/` (`base@0.2.0`), and `plugins/` (`graphed`, `graphed-chatgpt`) without breaking upstream structure or compatibility.
- **Acceptance Criteria:** All 24 upstream skill directories remain intact with valid `SKILL.md` YAML frontmatter; `scaffold/base` and `plugins/` remain intact.

### `FR-03` — Upstream Linux Portability & Defect Fixes (Feature #3, M1, `GOAL-07`)
- **Requirement:** Patch macOS-only `sips` invocations in `skills/static-ads/generate.sh` and `skills/ai-ad-manager/app/bin/stage-launch.js` with Linux-compatible fallbacks (`ffprobe`/`ffmpeg`/Python `PIL`), and maintain 24/25-skill README parity.
- **Acceptance Criteria:** Scripts execute cleanly on Linux without requiring macOS `sips` while preserving macOS behavior when `sips` is present.

### `FR-04` — Registry Validator & RIG Pack Foundation (Feature #4, M1, `GOAL-07`)
- **Requirement:** Provide deterministic pure-stdlib `scripts/validate_registry.py` (with `--json` and `--root`), root `AGENTS.md` (<60 lines), 1-line `CLAUDE.md` and `GEMINI.md` aliases referencing `AGENTS.md`, and a `rig.pack.v1` `pack.json` manifest with `done_tests`.
- **Acceptance Criteria:** `python3 scripts/validate_registry.py --json` exits `0` with `"status": "PASS"`, validates `index.json`, `catalog-copy.json`, `skills/` parity, `SKILL.md` frontmatter (`name == slug`, `len(description) <= 1024`), `AGENTS.md < 60` lines, 1-line aliases, `LICENSE`, and `pack.json`.

### `FR-05` — Product Pack Schema & Exclusions Guard (Feature #5, M2, `GOAL-03`)
- **Requirement:** Define `products/schema/product.schema.json`, master catalog `products/catalog.json` (`schema_version: "1.0.0"`, `organization: "Rodgers Intelligence Group LLC"`, 14 product summaries, `excluded_count`), and `products/exclusions.json` explicitly blocking `craft-anything`, `bench-rig`, internal repos, and minor-athlete/family repos.
- **Acceptance Criteria:** All 14 products conform to the schema; excluded slugs are documented and prevented from entering `products/catalog.json`.

### `FR-06` — Flagship RIG B2B Platform Profiles (4) (Feature #6, M2, `GOAL-03`)
- **Requirement:** Provide deep product packs (`product.json`, `BRIEF.md`, `playbooks.json`) for `rig-company-os` (including `products/rig-company-os/verticals.json` with all 16 vertical slugs and all 48 exact proposed USD packages across Personal, Firm, and Partner tiers + written exclusions), `rig-bots` (all 24 canonical bots), `rig-factories` (5-station Software Factory V2), and `rig-studios` (all 21 studios across 5 groups).
- **Acceptance Criteria:** All 4 flagship packs pass schema and compliance validation; `verticals.json` contains exactly 16 verticals and 48 priced packages with explicit proposed-USD labels.

### `FR-07` — RIG Services & Local Funnel Profiles (5) (Feature #7, M2, `GOAL-03`)
- **Requirement:** Provide deep product packs (`product.json`, `BRIEF.md`, `playbooks.json`) for `strategy-with-mike`, `rig-web-design` (Website Inquiries + Web Design / Site Transform), `rig-career-services`, `rig-local-developers`, and `denver-ai-class` (4 Jan 2027 sessions with Loehr Impact Ventures).
- **Acceptance Criteria:** All 5 service/funnel packs validate against `product.schema.json` with accurate positioning, offers, and compliance rules.

### `FR-08` — Standalone Consumer & Vertical Product Profiles (3) (Feature #8, M2, `GOAL-03`)
- **Requirement:** Provide deep product packs (`product.json`, `BRIEF.md`, `playbooks.json`) for `transformfit` (Coach James, 4 voices, 20 programs, strict zero third-party ad trackers lock), `recruittrek` (8 sports + Flag Football + bundles + Camp Finder, `checkoutEnabled: false`, COPPA/non-NCAA/no-guarantee compliance), and `rungaroo` (free word-ladder PWA with Loehr Impact Ventures LLC trademark attribution).
- **Acceptance Criteria:** Product-specific compliance constraints are machine-checkable in `product.json` and reflected in `BRIEF.md` and `playbooks.json`.

### `FR-09` — Companion Extension & MIT OSS Authority Profiles (2) (Feature #9, M2, `GOAL-03`)
- **Requirement:** Provide deep product packs (`product.json`, `BRIEF.md`, `playbooks.json`) for `rig-studios-chrome-extension` (Aside MV3 pre-launch companion) and `rig-oss-suite` (`rigforge`, `proof-studio`, `proof-gate-action`, `rig-os-agency`, `rig-capabilities`, `rig-marketplace`, `rig-free-agent-kit`, plus private `doneseal` teaser).
- **Acceptance Criteria:** Both packs validate cleanly with accurate open-source/pre-launch status and non-fabricated claims.

### `FR-10` — Product & Compliance Validator (Feature #10, M2, `GOAL-03`)
- **Requirement:** Implement deterministic pure-stdlib `scripts/validate_products.py` (`--json`, `--root`) verifying schema validity, all 14 canonical products, all 16 verticals / 48 packages, compliance guardrails, and zero prohibited exclusions or fabricated testimonials.
- **Acceptance Criteria:** `python3 scripts/validate_products.py --json` exits `0` on `PASS` (`product_count: 14`, `vertical_count: 16`, `package_count: 48`, `compliance_checks`, `errors: []`) and `1` on any violation.

### `FR-11` — Dual-Mode 6-Primitive Grokobot Adapter (Feature #11, M3, `GOAL-02`)
- **Requirement:** Implement `grokobot/adapters/` providing `backend=grokobot` (default native/local/MCP execution with honest `UNAVAILABLE`/`SKIP` when external credentials/CLIs are unconfigured) and `backend=graphed` (upstream CLI/SDK passthrough) across all 6 Graphed primitives: `tools`, `llm`, `connections`, `warehouse`, `storage`, and `runtime`.
- **Acceptance Criteria:** All 6 primitives are implemented under both backends; unconfigured external services return honest `UNAVAILABLE` or `SKIP`, never fabricated `PASS`.

### `FR-12` — Hard Gate-D Policy & Approval Engine (Feature #12, M3, `GOAL-04`)
- **Requirement:** Implement `grokobot/gate_d.py` enforcing the 6-stage Gate-D lifecycle (`Classify -> Dormant -> Request -> Approve -> Execute -> Proof`), default `send_executed: false` (`DRAFT_ONLY_AWAITING_APPROVAL`), exit `2` hold (`HELD_REQUIRES_APPROVAL`) for outward actions (`send`, `publish`, `spend`, `mutate`) without valid approval, exact case-sensitive `APPROVE <run_id>` verification, zero `--yes`/`--force`/env bypasses, product compliance enforcement, and SHA-256 `proof.json` receipts.
- **Acceptance Criteria:** Draft/read runs exit `0` with `send_executed: false`; outward actions without approval exit `2` with `classify.json`, `dormant.json`, `request.md`, `proof.json`; mismatched/padded approval phrases fail with exit `1`.

### `FR-13` — Grokobot Skill Map, Router, Context Injector & CLI (Feature #13, M3, `GOAL-02`)
- **Requirement:** Implement `grokobot/skill_map.json` (all 24 upstream skills + `grokobot-marketing` with portability tier, primitives, Gate-D risk, product bindings), `grokobot/router.py`, `grokobot/context.py`, `grokobot/runner.py`, executable `bin/grokobot-marketing` (`list-products`, `list-skills`, `list-bots`, `route`, `run`, `approve`), and `skills/grokobot-marketing/{SKILL.md,run.py}` registered in `index.json` & `catalog-copy.json` (total 25 skills).
- **Acceptance Criteria:** CLI subcommands return contract-compliant JSON; `skills/grokobot-marketing/run.py --input '<json>'` outputs `"status": "PASS"|"FAIL"` and `"gate_d": {"send_executed": false, ...}`, failing closed (exit `1`) on invalid inputs.

### `FR-14` — Grokobot Marketing Specialist Roster (Feature #14, M3, `GOAL-02`)
- **Requirement:** Define 7 specialist marketing Grokobots under `grokobot/bots/` (`grokobot-seo`, `grokobot-ads`, `grokobot-outbound`, `grokobot-content`, `grokobot-social`, `grokobot-analytics`, `grokobot-cro`), each bound to exact skills, products, and Gate-D guardrails.
- **Acceptance Criteria:** `bin/grokobot-marketing list-bots --json` returns all 7 bots with valid skill and product bindings; `route` recommends appropriate specialist bots for product goals.

### `FR-15` — BMAD Estate Module & Artifacts (Feature #15, M4, `GOAL-05`)
- **Requirement:** Author `_bmad/config.yaml`, `_bmad/workflows/marketing-skills-delivery.yaml`, `_bmad-output/planning-artifacts/{product-brief,prd,architecture,epics-and-stories,implementation-readiness-report}.md`, `_bmad-output/implementation-artifacts/sprint-status.yaml`, and deterministic pure-stdlib `scripts/verify_bmad.py`.
- **Acceptance Criteria:** `python3 scripts/verify_bmad.py --json` exits `0` with `{"status": "PASS", "artifacts_checked": [...], "traceability_ok": true, "errors": []}`, verifies full `GOAL`/`FR`/`NFR`/`EPIC`/`STORY` traceability, Gate-D policy, and strict `Verdict: READY`.

### `FR-16` — Ralph Loop Pro Queue & Hash-Chained Verifier (Feature #16, M4, `GOAL-05`)
- **Requirement:** Author `ralph/{PRD.md,PRD.sha256,progress.txt,prompt.md,layers/*}`, `PATH_CONTRACT.json`, `scripts/verify_order.py`, and `scripts/ralph_loop.py` (`--status`, `--next`, `--verify`, `--record-step`) enforcing strict layer ordering, genuine SHA-256 `prev_hash` chaining from `"genesis"`, `check.md` first-line `pass`, `gate_d.send_executed == false`, `PRD.md` SHA-256 immutability, `AGENTS.md < 60` lines, and 1-line `CLAUDE.md`/`GEMINI.md` aliases.
- **Acceptance Criteria:** `verify_order.py --json` and `ralph_loop.py --status/--next/--verify --json` exit `0` with `PASS`; any single-byte tamper to `PRD.md` or any layer `output.json` fails closed with exit `1`.

### `FR-17` — Antigravity Native Packaging (Feature #17, M5, `GOAL-06`)
- **Requirement:** Package native Antigravity plugin `.antigravity-plugin/plugin.json` (`name: "rig-marketing-skills"`, zero colliding root `plugin.json`), `.agents/skills/` pointers, `GEMINI.md`, `adapters/antigravity/`, and installer support targeting `~/.gemini/config/skills/` (and `~/.gemini/antigravity/skills/` when present).
- **Acceptance Criteria:** Valid `.antigravity-plugin/plugin.json` exists, no root `plugin.json` exists, and `--target antigravity` installs and verifies cleanly.

### `FR-18` — Aside Symlink-Free Adapter & Installer (Feature #18, M5, `GOAL-06`)
- **Requirement:** Package `adapters/aside/{manifest.json,ROUTINE.md}` with frontmatter validation and hard-copy-only (`symlinks=False`, zero symlinks anywhere in target tree) installation to `$HOME/.aside/u/*/skills` (or `ASIDE_SKILLS_DIR`).
- **Acceptance Criteria:** `--target aside --apply` creates zero symlinks; `--target aside --verify` exits `1` if any symlink is planted in the Aside install tree.

### `FR-19` — Cloud Room (Claude Code + AgentsRoom) Packaging (Feature #19, M5, `GOAL-06`)
- **Requirement:** Package cleanly namespaced `.claude-plugin/{plugin.json,marketplace.json}` (`rig-marketing-skills`), `.claude/skills/`, `CLAUDE.md`, `adapters/claude-code/commands/*.md`, and `adapters/agentsroom/{agentsroom-library.json,README.md}`, syncing globally to `~/.claude/skills/`, `~/.claude/commands/`, and `~/.agentsroom/libraries/rig-marketing-skills.json`.
- **Acceptance Criteria:** `--target cloud-room` installs and verifies BOTH `claude-code` and `agentsroom`.

### `FR-20` — Codex Native Packaging (Feature #20, M5, `GOAL-06`)
- **Requirement:** Package cleanly namespaced `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, and valid TOML subagent configs in `adapters/codex/agents/*.toml`, syncing globally to `~/.codex/skills/`, `~/.agents/skills/`, `~/.codex/agents/`, `~/.codex/commands/`, and an idempotent managed block in `~/.codex/AGENTS.md`.
- **Acceptance Criteria:** All TOML files parse cleanly with `tomllib`; managed block updates in `~/.codex/AGENTS.md` are idempotent and preserve unrelated user content.

### `FR-21` — Unified Harness Installer & Gate-D GitHub Fork Runbook (Feature #21, M5, `GOAL-06`)
- **Requirement:** Implement `bin/install-harnesses.sh` + `scripts/install_harnesses.py` (`--target`, `--mode slim|full`, `--dry-run`, `--apply`, `--verify`, `--uninstall`, `--home`, `--json`, SHA-256 `.rig-marketing-skills-ledger.json`), Gate-D dormant `bin/publish-github-fork.sh` (hard-blocking `mrodgersjs-web/marketing-skills`, requiring exact `APPROVE <run_id>` for live push), and documentation `docs/{GITHUB_FORK_GUIDE,HARNESS_SETUP,GROKOBOT_GUIDE}.md` + updated `README.md`.
- **Acceptance Criteria:** Installer lifecycle passes end-to-end in isolated `--home`; `publish-github-fork.sh` rejects `mrodgersjs-web/marketing-skills` and holds without exact approval (`exit 2`, `send_executed: false`).

---

## Non-Functional Requirements (`NFR-01` – `NFR-08`)

- **`NFR-01` (`GOAL-04`) — Hard Gate-D Drafts-Only Default:** `send_executed: false` (`DRAFT_ONLY_AWAITING_APPROVAL`) is mandatory by default across all code paths, BMAD workflows, Ralph layers, and publish scripts; exact typed `APPROVE <run_id>` is required for approval; zero `--yes`/`--force`/env bypasses.
- **`NFR-02` (`GOAL-02`, `GOAL-04`) — Honest Degraded Execution (`Skip != Pass`):** Unconfigured external API keys, vendor CLIs, or unreachable endpoints must return honest `UNAVAILABLE` or `SKIP`, never simulated or fabricated `PASS`.
- **`NFR-03` (`GOAL-06`, `GOAL-07`) — Zero-Symlink & Path-Escape Safety:** Aside installations use strictly hard copies (`symlinks=False`, zero symlinks). All validators reject symlink components, embedded NUL bytes, absolute path overrides, and `..` traversal escaping the repository root.
- **`NFR-04` (`GOAL-07`) — Pure Python 3.12 Stdlib Tooling:** All scripts, validators, and unit tests must run using Python 3.12 stdlib only (no `PyYAML`, no `pytest`, zero third-party packages), run cleanly with `PYTHONDONTWRITEBYTECODE=1`, emit clean JSON with empty `stderr` under `--json`, and remain offline-safe for `rig.pack.v1` `done_tests`.
- **`NFR-05` (`GOAL-05`) — Concise Root Agent Contracts:** `AGENTS.md` remains strictly under 60 lines (`max(len(lines), text.count("\n")) < 60`); `CLAUDE.md` and `GEMINI.md` remain strictly 1-line aliases referencing `AGENTS.md`.
- **`NFR-06` (`GOAL-03`) — Brand Honesty & Product Compliance Locks:** Zero fabricated testimonials or client results; `rig-company-os` packages labeled proposed USD with written exclusions; `transformfit` enforces zero third-party ad trackers; `recruittrek` enforces `checkoutEnabled: false` + COPPA/non-NCAA/no-guarantee; `rungaroo` enforces Loehr Impact Ventures LLC trademark attribution.
- **`NFR-07` (`GOAL-01`) — GitHub Collision Guard & Private Repo Boundary:** Hard block on `mrodgersjs-web/marketing-skills` (`kostja94/marketing-skills` collision). Respect the remote sandbox HTTP 403 boundary on unattached private `mrodgersjs-web` repos without bypassing access controls.
- **`NFR-08` (`GOAL-08`, Feature #22) — Independent E2E & Tier-5 Adversarial Verification:** Feature #22 (opaque-box E2E test suite across Tiers 1–4 in `/home/antigravity/e2e-tests/` publishing `TEST_INFRA.md` and `TEST_READY.md`, followed by M6 Phase 1 100% pass and Phase 2 Tier-5 white-box adversarial hardening) is tracked via `EPIC-06` while keeping `FR-01`–`FR-21` in strict 1:1 alignment with `PROJECT.md` Feature Inventory #1–#21.
