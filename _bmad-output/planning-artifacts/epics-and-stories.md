# Epics & Stories — RIG Grokobot Marketing Skills (`rig-marketing-skills`)

## Document Control

- **Project:** `rig-marketing-skills` (RIG Grokobot Marketing Skills)
- **BMAD Phase:** Phase 3 — Solutioning (BMAD Estate v6.0)
- **Organization:** Rodgers Intelligence Group LLC
- **Gate-D Policy:** `strict` (`drafts-only`, `send_executed: false`)

---

## Epics & Stories Breakdown (`EPIC-01` – `EPIC-06`)

### `EPIC-01` — Upstream Fork, Portability Fixes & RIG Foundation (Milestone M1)
- **Traces:** `FR-01`, `FR-02`, `FR-03`, `FR-04`, `NFR-04`, `NFR-05`, `NFR-07`
- **`STORY-01.1`**: Clone `graphed-inc/marketing-skills` @ `5923de4242eae788e0da068e6917368080247cae`, preserve all 24 upstream skills / `scaffold/` / `plugins/`, author dual MIT `LICENSE` + `NOTICE.md`, and configure `upstream` and `origin` (`mrodgersjs-web/rig-marketing-skills`) remotes (`FR-01`, `FR-02`, `NFR-07`).
- **`STORY-01.2`**: Patch macOS-only `sips` calls in `skills/static-ads/generate.sh` and `skills/ai-ad-manager/app/bin/stage-launch.js` with Linux fallbacks (`ffprobe`/`ffmpeg`/Python `PIL`) and verify README skill parity (`FR-03`).
- **`STORY-01.3`**: Author root `AGENTS.md` (<60 lines), 1-line `CLAUDE.md`/`GEMINI.md` aliases, `rig.pack.v1` `pack.json`, deterministic `scripts/validate_registry.py`, and `tests/test_registry.py` (`FR-04`, `NFR-04`, `NFR-05`).

### `EPIC-02` — RIG 14-Product Catalog & 16-Industry Vertical Engine (Milestone M2)
- **Traces:** `FR-05`, `FR-06`, `FR-07`, `FR-08`, `FR-09`, `FR-10`, `NFR-04`, `NFR-06`
- **`STORY-02.1`**: Author `products/schema/product.schema.json`, master `products/catalog.json`, and `products/exclusions.json` blocking `craft-anything`, `bench-rig`, internal repos, and minor-athlete/family repos (`FR-05`).
- **`STORY-02.2`**: Author the 4 flagship B2B platform product packs (`rig-company-os` including all 16 verticals and 48 exact proposed USD packages in `verticals.json`, `rig-bots`, `rig-factories`, `rig-studios`) (`FR-06`, `NFR-06`).
- **`STORY-02.3`**: Author the 5 RIG services & local funnel product packs (`strategy-with-mike`, `rig-web-design`, `rig-career-services`, `rig-local-developers`, `denver-ai-class`) (`FR-07`, `NFR-06`).
- **`STORY-02.4`**: Author the 3 standalone consumer/vertical product packs (`transformfit`, `recruittrek`, `rungaroo`) and 2 companion/OSS packs (`rig-studios-chrome-extension`, `rig-oss-suite`) with machine-checkable compliance locks (`FR-08`, `FR-09`, `NFR-06`).
- **`STORY-02.5`**: Implement pure-stdlib `scripts/validate_products.py` and `tests/test_products.py` verifying 14 products, 16 verticals, 48 packages, compliance guardrails, and zero prohibited exclusions/fabricated testimonials (`FR-10`, `NFR-04`).

### `EPIC-03` — Grokobot Marketing Runtime, Dual-Mode Adapter & Gate-D Engine (Milestone M3)
- **Traces:** `FR-11`, `FR-12`, `FR-13`, `FR-14`, `NFR-01`, `NFR-02`, `NFR-04`
- **`STORY-03.1`**: Implement dual-mode 6-primitive Grokobot adapter (`grokobot/adapters/`: `tools`, `llm`, `connections`, `warehouse`, `storage`, `runtime`) supporting `backend=grokobot` default and `backend=graphed` passthrough with honest `UNAVAILABLE`/`SKIP` (`FR-11`, `NFR-02`).
- **`STORY-03.2`**: Implement hard 6-stage Gate-D policy & approval engine (`grokobot/gate_d.py`) enforcing `send_executed: false` default, exit `2` hold on outward actions, exact case-sensitive `APPROVE <run_id>`, zero bypass flags/env vars, product compliance enforcement, and SHA-256 `proof.json` receipts (`FR-12`, `NFR-01`).
- **`STORY-03.3`**: Implement `grokobot/skill_map.json`, `router.py`, `context.py`, `runner.py`, `bin/grokobot-marketing`, and `skills/grokobot-marketing/{SKILL.md,run.py}`, registering the 25th skill cleanly in `index.json` and `catalog-copy.json` (`FR-13`).
- **`STORY-03.4`**: Author 7 specialist marketing Grokobots (`grokobot-seo`, `grokobot-ads`, `grokobot-outbound`, `grokobot-content`, `grokobot-social`, `grokobot-analytics`, `grokobot-cro`) under `grokobot/bots/` and implement `tests/test_grokobot.py` (`FR-14`).

### `EPIC-04` — BMAD Estate & Ralph Loop Pro Verification Layer (Milestone M4)
- **Traces:** `FR-15`, `FR-16`, `NFR-01`, `NFR-04`, `NFR-05`
- **`STORY-04.1`**: Author `_bmad/config.yaml`, `_bmad/workflows/marketing-skills-delivery.yaml`, all 5 `_bmad-output/planning-artifacts/*.md` documents, and honest `_bmad-output/implementation-artifacts/sprint-status.yaml` (`FR-15`, `NFR-01`).
- **`STORY-04.2`**: Implement pure-stdlib `scripts/verify_bmad.py` with recursive-descent YAML 1.2 subset parser, cross-artifact `GOAL`/`FR`/`NFR`/`EPIC`/`STORY` traceability, Gate-D checks, and strict `Verdict: READY` verification (`FR-15`, `NFR-04`).
- **`STORY-04.3`**: Author `ralph/{PRD.md,PRD.sha256,progress.txt,prompt.md,layers/*}` & `PATH_CONTRACT.json`, and implement `scripts/verify_order.py` and `scripts/ralph_loop.py` with genuine SHA-256 hash-chain recomputation and `PRD.md` immutability enforcement (`FR-16`, `NFR-01`, `NFR-04`, `NFR-05`).
- **`STORY-04.4`**: Implement live and planted-failure `tests/test_bmad_ralph.py` covering BMAD Estate and Ralph Loop Pro verification invariants (`FR-15`, `FR-16`, `NFR-04`).

### `EPIC-05` — Multi-Harness Packaging & Unified Installer (Milestone M5)
- **Traces:** `FR-17`, `FR-18`, `FR-19`, `FR-20`, `FR-21`, `NFR-01`, `NFR-03`, `NFR-07`
- **`STORY-05.1`**: Package Antigravity native plugin (`.antigravity-plugin/plugin.json` without root `plugin.json` collision, `.agents/skills/`, `adapters/antigravity/`) (`FR-17`).
- **`STORY-05.2`**: Package Aside symlink-free adapter (`adapters/aside/{manifest.json,ROUTINE.md}`) enforcing hard-copy (`symlinks=False`) install and zero-symlink verification (`FR-18`, `NFR-03`).
- **`STORY-05.3`**: Package Cloud Room (Claude Code `.claude-plugin/{plugin.json,marketplace.json}`, `.claude/skills/`, `adapters/claude-code/commands/*.md` + AgentsRoom `adapters/agentsroom/{agentsroom-library.json,README.md}`) (`FR-19`).
- **`STORY-05.4`**: Package Codex native plugin (`.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `adapters/codex/agents/*.toml`, managed `~/.codex/AGENTS.md` block) (`FR-20`).
- **`STORY-05.5`**: Implement unified `bin/install-harnesses.sh` + `scripts/install_harnesses.py` (SHA-256 ledger), Gate-D dormant `bin/publish-github-fork.sh` (hard collision block on `mrodgersjs-web/marketing-skills`), `docs/{GITHUB_FORK_GUIDE,HARNESS_SETUP,GROKOBOT_GUIDE}.md`, updated `README.md`, `tests/test_harnesses.py`, and final M5 Ralph/BMAD status refresh (`FR-21`, `NFR-01`, `NFR-03`, `NFR-07`).

### `EPIC-06` — E2E Tiers 1–4 Verification & Tier-5 Adversarial Hardening (Milestone M6)
- **Traces:** `NFR-08` (Feature #22) + full end-to-end validation of `FR-01` through `FR-21`
- **`STORY-06.1`**: Phase 1 — Execute independent opaque-box E2E test suite (`/home/antigravity/e2e-tests/`) sequentially across Tiers 1 -> 2 -> 3 -> 4 until 100% pass (`NFR-08`).
- **`STORY-06.2`**: Phase 2 — Execute Tier-5 white-box adversarial hardening and close every remaining security, Gate-D, symlink, hash-chain, or schema edge-case gap (`NFR-01`–`NFR-08`).

---

## Complete FR-01..FR-21 to Epic & Story Traceability Matrix

| Functional Requirement | Owning Epic | Owning Story |
|---|---|---|
| `FR-01` | `EPIC-01` | `STORY-01.1` |
| `FR-02` | `EPIC-01` | `STORY-01.1` |
| `FR-03` | `EPIC-01` | `STORY-01.2` |
| `FR-04` | `EPIC-01` | `STORY-01.3` |
| `FR-05` | `EPIC-02` | `STORY-02.1` |
| `FR-06` | `EPIC-02` | `STORY-02.2` |
| `FR-07` | `EPIC-02` | `STORY-02.3` |
| `FR-08` | `EPIC-02` | `STORY-02.4` |
| `FR-09` | `EPIC-02` | `STORY-02.4` |
| `FR-10` | `EPIC-02` | `STORY-02.5` |
| `FR-11` | `EPIC-03` | `STORY-03.1` |
| `FR-12` | `EPIC-03` | `STORY-03.2` |
| `FR-13` | `EPIC-03` | `STORY-03.3` |
| `FR-14` | `EPIC-03` | `STORY-03.4` |
| `FR-15` | `EPIC-04` | `STORY-04.1`, `STORY-04.2`, `STORY-04.4` |
| `FR-16` | `EPIC-04` | `STORY-04.3`, `STORY-04.4` |
| `FR-17` | `EPIC-05` | `STORY-05.1` |
| `FR-18` | `EPIC-05` | `STORY-05.2` |
| `FR-19` | `EPIC-05` | `STORY-05.3` |
| `FR-20` | `EPIC-05` | `STORY-05.4` |
| `FR-21` | `EPIC-05` | `STORY-05.5` |
