# System Architecture — RIG Grokobot Marketing Skills (`rig-marketing-skills`)

## Document Control

- **Project:** `rig-marketing-skills` (RIG Grokobot Marketing Skills)
- **BMAD Phase:** Phase 3 — Solutioning (BMAD Estate v6.0)
- **Organization:** Rodgers Intelligence Group LLC
- **Gate-D Policy:** `strict` (`drafts-only`, `send_executed: false`)

---

## 1. System Topology & Exclusive Ownership Boundaries

`rig-marketing-skills` extends the MIT upstream `graphed-inc/marketing-skills` (`5923de4242eae788e0da068e6917368080247cae`) into a modular, deterministic architecture split across disjoint milestone ownership domains so parallel waves never collide:

| Subsystem | Exclusive Paths | Milestone |
|---|---|---|
| Upstream Fork, Portability & RIG Pack | `LICENSE`, `NOTICE.md`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `pack.json`, `scripts/validate_registry.py`, `skills/static-ads/generate.sh`, `skills/ai-ad-manager/app/bin/stage-launch.js`, `tests/test_registry.py` | M1 (`EPIC-01`) |
| 14-Product / 16-Vertical Catalog Engine | `products/**`, `scripts/validate_products.py`, `tests/test_products.py` | M2 (`EPIC-02`) |
| Grokobot Runtime, 6-Primitive Adapter & Gate-D | `grokobot/**`, `bin/grokobot-marketing`, `skills/grokobot-marketing/**`, `index.json`, `catalog-copy.json`, `tests/test_grokobot.py` | M3 (`EPIC-03`) |
| BMAD Estate & Ralph Loop Pro Governance | `_bmad/**`, `_bmad-output/**`, `ralph/**`, `PATH_CONTRACT.json`, `scripts/verify_bmad.py`, `scripts/verify_order.py`, `scripts/ralph_loop.py`, `tests/test_bmad_ralph.py` | M4 (`EPIC-04`) |
| Multi-Harness Packaging & Unified Installer | `.antigravity-plugin/**`, `.claude-plugin/**`, `.codex-plugin/**`, `.agents/**`, `.claude/**`, `adapters/**`, `bin/install-harnesses.sh`, `scripts/install_harnesses.py`, `bin/publish-github-fork.sh`, `docs/**`, `README.md`, `tests/test_harnesses.py` | M5 (`EPIC-05`) |
| Opaque-Box E2E (Tiers 1–4) & Adversarial Tier-5 | `/home/antigravity/e2e-tests/**`, `TEST_INFRA.md`, `TEST_READY.md` | E2E + M6 (`EPIC-06`) |

---

## 2. Core Subsystem Architectures

### 2.1 Upstream Fork, Portability & RIG Pack Layer (`FR-01`, `FR-02`, `FR-03`, `FR-04`, `NFR-04`, `NFR-05`, `NFR-07`)
- Preserves the full git lineage of `graphed-inc/marketing-skills` (`5923de4242eae788e0da068e6917368080247cae`), all 24 upstream skills, `scaffold/` (`base@0.2.0`), and `plugins/`.
- Dual-copyright MIT `LICENSE` (`Graphed Inc.` + `Rodgers Intelligence Group LLC`) and `NOTICE.md` establish legal provenance; `origin` targets `mrodgersjs-web/rig-marketing-skills` (hard collision guard against `mrodgersjs-web/marketing-skills`).
- Replaces macOS-only `sips` calls with Linux-safe `ffprobe`/`ffmpeg`/Python `PIL` fallbacks (`FR-03`).
- `scripts/validate_registry.py` enforces registry parity across `index.json`, `catalog-copy.json`, and `skills/`, validates `SKILL.md` frontmatter via pure stdlib, enforces `AGENTS.md < 60` lines and 1-line `CLAUDE.md`/`GEMINI.md` aliases, and validates `pack.json` (`rig.pack.v1`).

### 2.2 14-Product / 16-Vertical Catalog & Compliance Layer (`FR-05`, `FR-06`, `FR-07`, `FR-08`, `FR-09`, `FR-10`, `NFR-06`)
- Hierarchical, machine-checkable product data model rooted at `products/catalog.json` + `products/schema/product.schema.json` + `products/exclusions.json`.
- Each of the 14 canonical product directories (`products/<slug>/`) provides `product.json` (structured offer, audience, pricing, compliance locks), `BRIEF.md` (human/LLM narrative context), and `playbooks.json` (skill/channel recommendations).
- `products/rig-company-os/verticals.json` models all 16 verticals × 3 tiers (Personal, Firm, Partner) = 48 proposed USD packages with written exclusions.
- `scripts/validate_products.py --json` deterministically enforces schema validity, 14/16/48 cardinalities, product-specific compliance locks (`transformfit` zero trackers, `recruittrek` `checkoutEnabled: false` + COPPA/non-NCAA/no-guarantee, `rungaroo` Loehr Impact Ventures attribution), and zero prohibited exclusions or fabricated testimonials.

### 2.3 Grokobot Runtime & 6-Primitive Dual-Mode Adapter (`FR-11`, `FR-13`, `FR-14`, `NFR-02`)
- **Dual-Mode 6-Primitive Adapter (`grokobot/adapters/`):** Implements both `backend=grokobot` (default native/local/MCP deterministic adapter) and `backend=graphed` (upstream `graphed` CLI/SDK passthrough) across all 6 Graphed primitives:

| Primitive | `backend=grokobot` (Default) | `backend=graphed` (Passthrough) | Unconfigured Behavior (`NFR-02`) |
|---|---|---|---|
| `tools` | Native local/MCP tool dispatcher | `graphed tools run` wrapper | Honest `UNAVAILABLE` / `SKIP` |
| `llm` | Grokobot prompt hydration & local template synthesis | Graphed LLM endpoint passthrough | Honest `UNAVAILABLE` / `SKIP` |
| `connections` | Local secret/connection preflight inspector | `graphed secrets` / connector check | Honest `UNAVAILABLE` / `SKIP` |
| `warehouse` | Local JSON/SQLite read-only analytics adapter | Graphed warehouse query wrapper | Honest `UNAVAILABLE` / `SKIP` |
| `storage` | Local draft artifact & proof packet store | Graphed object storage passthrough | Honest `UNAVAILABLE` / `SKIP` |
| `runtime` | Deterministic Gate-D governed Python runtime | Graphed runtime environment wrapper | Honest `UNAVAILABLE` / `SKIP` |

- **Skill Map, Router, Context Injector & CLI:** `grokobot/skill_map.json` classifies all 25 skills (24 upstream + `grokobot-marketing`) by portability tier, required primitives, Gate-D risk class, and compatible products. `router.py` ranks skills and specialist bots for any `(product, vertical, goal)` tuple; `context.py` injects product + compliance briefs; `bin/grokobot-marketing` exposes `list-products`, `list-skills`, `list-bots`, `route`, `run`, and `approve`; `skills/grokobot-marketing/run.py` exposes the `rig.pack.v1` JSON skill contract.
- **7 Specialist Marketing Grokobots (`grokobot/bots/`):** `grokobot-seo`, `grokobot-ads`, `grokobot-outbound`, `grokobot-content`, `grokobot-social`, `grokobot-analytics`, and `grokobot-cro`.

### 2.4 Hard Gate-D Policy & Approval Engine (`FR-12`, `NFR-01`)
- Implemented in `grokobot/gate_d.py` as a strict 6-stage state machine:
  `Classify -> Dormant -> Request -> Approve -> Execute -> Proof`
- **Default Invariant:** `send_executed: false` and `status: "DRAFT_ONLY_AWAITING_APPROVAL"` on every read/draft run (exit `0`).
- **Outward Action Hold:** Any outward/mutating action (`send`, `publish`, `spend`, `mutate`) without an exact verified approval holds with exit `2`, `send_executed: false`, `status: "HELD_REQUIRES_APPROVAL"`, writing `classify.json`, `dormant.json`, `request.md`, and SHA-256 `proof.json`.
- **Approval Verification:** Requires exact, case-sensitive `phrase == f"APPROVE {run_id}"` (no whitespace leniency, zero `--yes`, `--force`, or `GATE_D_BYPASS` overrides). Even after exact approval, missing vendor credentials return honest `UNAVAILABLE` — never faking a live send.

### 2.5 BMAD Estate & Ralph Loop Pro Governance Layer (`FR-15`, `FR-16`, `NFR-01`, `NFR-04`, `NFR-05`)
- **BMAD Estate (`_bmad/`, `_bmad-output/`, `scripts/verify_bmad.py`):**
  - Pure-stdlib recursive-descent YAML 1.2 subset parser (`parse_yaml_strict`) parses `_bmad/config.yaml`, `_bmad/workflows/marketing-skills-delivery.yaml`, and `_bmad-output/implementation-artifacts/sprint-status.yaml` with strict tab, duplicate-key, and bracket/quote rejection.
  - Verifies existence, non-emptiness, symlink-free paths, full `GOAL` -> `FR` -> `Architecture`/`Epics` -> `Sprint Status` traceability, Gate-D policy compliance across all 5 planning markdown artifacts, and strict `Verdict: READY` in `implementation-readiness-report.md`.
- **Ralph Loop Pro (`ralph/`, `PATH_CONTRACT.json`, `scripts/verify_order.py`, `scripts/ralph_loop.py`):**
  - `ralph/PRD.md` is read-only and triple-locked by SHA-256 across raw file bytes, `ralph/PRD.sha256`, and `PATH_CONTRACT.json["prd_sha256"]`.
  - `ralph/progress.txt` is strictly append-only (`[YYYY-MM-DD HH:MM] ...` lines tracking `[DONE:Txx]` tokens).
  - `ralph/prompt.md` encodes mandatory loop guardrails (`One task per iteration`, `Never rewrite PRD.md`, `send_executed=false`, `unittest`, `AGENTS.md < 60`, `Skip != Pass`).
  - `ralph/layers/<order>_<name>/` stores `CONTEXT.md`, `out/output.json` (canonical sorted compact JSON SHA-256 `payload_hash` chained via `prev_hash` from `"genesis"`, with `gate_d.send_executed: false`), and `out/check.md` (line 1 strictly matching `^pass(?:$|[\s:;\-—])`).
  - `scripts/verify_order.py` genuinely recomputes every layer's `payload_hash` (never trusting self-declared hashes), fails closed on missing `output.json` or tampered layers/PRD, and verifies `AGENTS.md < 60` lines and 1-line `CLAUDE.md`/`GEMINI.md` aliases.
  - `scripts/ralph_loop.py` exposes `--status`, `--next`, `--verify` (running BOTH `verify_order.verify()` and `verify_bmad.verify()` plus prompt guardrails), and `--record-step` (supporting isolated `--out-root`, failing closed with zero writes on tampered state or interior layer overwrites).

### 2.6 Multi-Harness Distribution & Gate-D Publish Layer (`FR-17`, `FR-18`, `FR-19`, `FR-20`, `FR-21`, `NFR-03`, `NFR-07`)
- **Antigravity (`FR-17`):** `.antigravity-plugin/plugin.json` (no colliding root `plugin.json`), `.agents/skills/`, `GEMINI.md`, `adapters/antigravity/`, global install to `~/.gemini/config/skills/` (and `~/.gemini/antigravity/skills/` if present).
- **Aside (`FR-18`, `NFR-03`):** `adapters/aside/{manifest.json,ROUTINE.md}`, hard-copy-only (`symlinks=False`) install to `$HOME/.aside/u/*/skills` (or `ASIDE_SKILLS_DIR`) with zero-symlink verification.
- **Cloud Room (`FR-19`):** `.claude-plugin/{plugin.json,marketplace.json}` namespaced `rig-marketing-skills`, `.claude/skills/`, `CLAUDE.md`, `adapters/claude-code/commands/*.md`, `adapters/agentsroom/{agentsroom-library.json,README.md}`, global sync to `~/.claude/` and `~/.agentsroom/libraries/`.
- **Codex (`FR-20`):** `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `adapters/codex/agents/*.toml`, global sync to `~/.codex/` and `~/.agents/skills/` plus idempotent `<!-- RIG-MARKETING-SKILLS:START/END -->` managed block in `~/.codex/AGENTS.md`.
- **Unified Installer & Publish Runbook (`FR-21`, `NFR-07`):** `bin/install-harnesses.sh` -> `scripts/install_harnesses.py` with SHA-256 `.rig-marketing-skills-ledger.json` (`--dry-run`, `--apply`, `--verify`, `--uninstall`, `--home`, `--json`); Gate-D dormant `bin/publish-github-fork.sh` refusing `mrodgersjs-web/marketing-skills` and holding without exact `APPROVE <run_id>`.

### 2.7 Independent E2E & Tier-5 Adversarial Verification Layer (`NFR-08`)
- Independent opaque-box E2E test suite in `/home/antigravity/e2e-tests/` (`TEST_INFRA.md`, `TEST_READY.md`) validates all 21 functional features sequentially across Tiers 1–4, followed by M6 Phase 2 white-box adversarial Tier-5 hardening.

---

## 3. Frozen Interface Contracts Summary

1. **Registry Contract:** `python3 scripts/validate_registry.py --json` -> `{"status", "skill_count", "skills", "errors", "root", "checks"}`.
2. **Product Catalog Contract:** `python3 scripts/validate_products.py --json` -> `{"status", "product_count": 14, "vertical_count": 16, "package_count": 48, "compliance_checks", "errors"}`.
3. **Grokobot CLI & Skill Contract:** `bin/grokobot-marketing {list-products,list-skills,list-bots,route,run,approve}` and `python3 skills/grokobot-marketing/run.py --input '<json>'`.
4. **BMAD & Ralph Governance Contract:** `scripts/verify_bmad.py --json`, `scripts/verify_order.py --json`, `scripts/ralph_loop.py {--status,--next,--verify,--record-step} --json`.
5. **Multi-Harness Installer & Publish Contract:** `bin/install-harnesses.sh` (`scripts/install_harnesses.py`) and `bin/publish-github-fork.sh`.

---

## 4. Complete FR & NFR Architecture Traceability Matrix

| ID | Owning Subsystem | Primary Files / Paths | Verification Command |
|---|---|---|---|
| `FR-01` | Upstream Fork & Provenance | `LICENSE`, `NOTICE.md`, git remotes | `python3 scripts/validate_registry.py --json` |
| `FR-02` | Upstream Skills & Scaffold | `skills/**`, `scaffold/`, `plugins/` | `python3 scripts/validate_registry.py --json` |
| `FR-03` | Linux Portability Fixes | `skills/static-ads/generate.sh`, `skills/ai-ad-manager/app/bin/stage-launch.js` | `python3 -m unittest tests/test_registry.py -v` |
| `FR-04` | Registry Validator & RIG Pack | `scripts/validate_registry.py`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `pack.json` | `python3 scripts/validate_registry.py --json` |
| `FR-05` | Product Schema & Exclusions | `products/schema/product.schema.json`, `products/catalog.json`, `products/exclusions.json` | `python3 scripts/validate_products.py --json` |
| `FR-06` | Flagship B2B Profiles (4) | `products/{rig-company-os,rig-bots,rig-factories,rig-studios}/` | `python3 scripts/validate_products.py --json` |
| `FR-07` | RIG Services & Funnels (5) | `products/{strategy-with-mike,rig-web-design,rig-career-services,rig-local-developers,denver-ai-class}/` | `python3 scripts/validate_products.py --json` |
| `FR-08` | Consumer & Vertical Profiles (3) | `products/{transformfit,recruittrek,rungaroo}/` | `python3 scripts/validate_products.py --json` |
| `FR-09` | Companion & OSS Profiles (2) | `products/{rig-studios-chrome-extension,rig-oss-suite}/` | `python3 scripts/validate_products.py --json` |
| `FR-10` | Product & Compliance Validator | `scripts/validate_products.py`, `tests/test_products.py` | `python3 scripts/validate_products.py --json` |
| `FR-11` | Dual-Mode 6-Primitive Adapter | `grokobot/adapters/` | `python3 -m unittest tests/test_grokobot.py -v` |
| `FR-12` | Hard Gate-D Policy Engine | `grokobot/gate_d.py` | `python3 -m unittest tests/test_grokobot.py -v` |
| `FR-13` | Skill Map, Router, Context & CLI | `grokobot/{skill_map.json,router.py,context.py,runner.py}`, `bin/grokobot-marketing`, `skills/grokobot-marketing/` | `bin/grokobot-marketing list-skills --json` |
| `FR-14` | Specialist Marketing Grokobots | `grokobot/bots/` | `bin/grokobot-marketing list-bots --json` |
| `FR-15` | BMAD Estate Governance | `_bmad/**`, `_bmad-output/**`, `scripts/verify_bmad.py` | `python3 scripts/verify_bmad.py --json` |
| `FR-16` | Ralph Loop Pro & Hash Chain | `ralph/**`, `PATH_CONTRACT.json`, `scripts/verify_order.py`, `scripts/ralph_loop.py` | `python3 scripts/verify_order.py --json && python3 scripts/ralph_loop.py --verify --json` |
| `FR-17` | Antigravity Packaging | `.antigravity-plugin/plugin.json`, `.agents/skills/`, `adapters/antigravity/` | `bash bin/install-harnesses.sh --target antigravity --dry-run --json` |
| `FR-18` | Aside Symlink-Free Packaging | `adapters/aside/{manifest.json,ROUTINE.md}` | `bash bin/install-harnesses.sh --target aside --dry-run --json` |
| `FR-19` | Cloud Room Packaging | `.claude-plugin/`, `.claude/`, `adapters/claude-code/`, `adapters/agentsroom/` | `bash bin/install-harnesses.sh --target cloud-room --dry-run --json` |
| `FR-20` | Codex Packaging | `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `adapters/codex/agents/` | `bash bin/install-harnesses.sh --target codex --dry-run --json` |
| `FR-21` | Unified Installer & Publish Runbook | `bin/install-harnesses.sh`, `scripts/install_harnesses.py`, `bin/publish-github-fork.sh`, `docs/` | `python3 -m unittest tests/test_harnesses.py -v` |
| `NFR-01` | Gate-D Drafts-Only Default | `grokobot/gate_d.py`, `scripts/verify_bmad.py`, `scripts/verify_order.py`, `bin/publish-github-fork.sh` | `python3 scripts/verify_order.py --json` |
| `NFR-02` | Honest Degraded Execution | `grokobot/adapters/`, `ralph/prompt.md` | `python3 -m unittest tests/test_grokobot.py -v` |
| `NFR-03` | Zero-Symlink & Path Safety | `scripts/install_harnesses.py`, `scripts/verify_*.py`, `scripts/validate_*.py` | `python3 -m unittest discover -s tests -v` |
| `NFR-04` | Pure Python 3.12 Stdlib Tooling | `scripts/*.py`, `tests/*.py` | `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v` |
| `NFR-05` | Root Agent Contract Hygiene | `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` | `python3 scripts/verify_order.py --json` |
| `NFR-06` | Brand & Product Compliance Locks | `products/**`, `scripts/validate_products.py`, `grokobot/gate_d.py` | `python3 scripts/validate_products.py --json` |
| `NFR-07` | Collision Guard & Private Boundary | `AGENTS.md`, `bin/publish-github-fork.sh`, `docs/GITHUB_FORK_GUIDE.md` | `bash bin/publish-github-fork.sh --dry-run` |
| `NFR-08` | Independent E2E & Tier-5 Gate | `/home/antigravity/e2e-tests/`, `TEST_INFRA.md`, `TEST_READY.md` | E2E runner in `TEST_READY.md` |
