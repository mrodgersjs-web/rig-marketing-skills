# RIG Marketing Skills — Ralph Loop Pro PRD (Read-Only)

> **IMMUTABILITY & GATE-D BANNER**
> - This file is **READ-ONLY** and cryptographically locked by SHA-256 in `ralph/PRD.sha256` and `PATH_CONTRACT.json`.
> - NEVER edit `ralph/PRD.md` to record task completion; record completions strictly append-only in `ralph/progress.txt` using `[DONE:Txx]` tokens.
> - **Gate-D Invariant:** Every layer and workflow operates strictly drafts-only with `gate_d.send_executed = false` (`DRAFT_ONLY_AWAITING_APPROVAL`), exact typed `APPROVE <run_id>` / `SEAL_APPROVE`, zero `--yes`/`--force`/env bypasses, honest `UNAVAILABLE`/`SKIP` (`Skip != Pass`), and a hard GitHub fork collision guard forbidding `mrodgersjs-web/marketing-skills` (`kostja94/marketing-skills`).

---

## T01: Upstream Fork, Linux Portability & Registry Foundation
- **Milestone:** M1
- **Layer:** 00_foundation
- **Verify:** `python3 scripts/validate_registry.py --json && python3 -m unittest tests/test_registry.py -v`
- **Gate-D:** `send_executed=false` (`DRAFT_ONLY_AWAITING_APPROVAL`), dual MIT attribution (`Graphed Inc.` + `Rodgers Intelligence Group LLC`), `AGENTS.md < 60` lines, 1-line `CLAUDE.md`/`GEMINI.md` aliases.

## T02: RIG 14-Product Catalog & 16-Industry Vertical Engine
- **Milestone:** M2
- **Layer:** 00_foundation
- **Verify:** `python3 scripts/validate_products.py --json && python3 -m unittest tests/test_products.py -v`
- **Gate-D:** `send_executed=false`, compliance locks enforced across all 14 products and 16 verticals / 48 proposed USD packages, zero excluded slugs or fabricated testimonials.

## T03: BMAD Estate Module, Planning Artifacts & Verifier
- **Milestone:** M4
- **Layer:** 01_bmad_planning
- **Verify:** `python3 scripts/verify_bmad.py --json`
- **Gate-D:** `send_executed=false`, pure-stdlib YAML 1.2 subset parser, full `GOAL`/`FR`/`NFR`/`EPIC`/`STORY` traceability, strict `Verdict: READY`, honest `sprint-status.yaml`.

## T04: Ralph Loop Pro Queue & Cryptographic Hash-Chain Verifier
- **Milestone:** M4
- **Layer:** 02_ralph_governance
- **Verify:** `python3 scripts/verify_order.py --json && python3 scripts/ralph_loop.py --verify --json && python3 -m unittest tests/test_bmad_ralph.py -v`
- **Gate-D:** `send_executed=false` across every layer `output.json`, genuine SHA-256 recomputation from `"genesis"`, triple-matched `PRD.md` SHA-256, append-only `progress.txt`.

## T05: Grokobot Marketing Runtime, 6-Primitive Dual Adapter & Gate-D Engine
- **Milestone:** M3
- **Layer:** 03_grokobot_runtime
- **Verify:** `bin/grokobot-marketing list-products --json && bin/grokobot-marketing list-skills --json && python3 -m unittest tests/test_grokobot.py -v`
- **Gate-D:** `send_executed=false` default, exit `2` hold on outward actions without exact `APPROVE <run_id>`, zero bypass flags/env vars, honest `UNAVAILABLE`/`SKIP` on unconfigured backends.

## T06: Multi-Harness Packaging & Symlink-Free Installer (Antigravity, Aside, Cloud Room, Codex)
- **Milestone:** M5
- **Layer:** 04_multi_harness
- **Verify:** `bash bin/install-harnesses.sh --target all --dry-run --json && python3 -m unittest tests/test_harnesses.py -v`
- **Gate-D:** `send_executed=false`, zero root `plugin.json` collision, Aside hard-copy-only (`symlinks=False`, zero symlinks verified), SHA-256 install ledgers.

## T07: Gate-D Dormant GitHub Fork Runbook & Collision Guard
- **Milestone:** M5
- **Layer:** 04_multi_harness
- **Verify:** `bash bin/publish-github-fork.sh --dry-run`
- **Gate-D:** `send_executed=false` default, hard collision guard blocking `mrodgersjs-web/marketing-skills`, exit `2` hold on live push without exact `APPROVE <run_id>`.

## T08: Full Regression Suite, E2E Tiers 1-4 & Adversarial Tier-5 Gate
- **Milestone:** M6
- **Layer:** 05_release_gate_d
- **Verify:** `python3 -m unittest discover -s tests -v && python3 scripts/verify_bmad.py --json && python3 scripts/verify_order.py --json`
- **Gate-D:** `send_executed=false`, 100% E2E Tiers 1-4 pass followed by zero-gap Tier-5 white-box adversarial hardening.
