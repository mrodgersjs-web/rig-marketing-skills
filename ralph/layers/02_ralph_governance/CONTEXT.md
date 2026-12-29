# 02_ralph_governance — Ralph Loop Pro Queue & Cryptographic Hash-Chain Governance

## Job
Maintain read-only `ralph/PRD.md` (SHA-256 locked in `ralph/PRD.sha256` and `PATH_CONTRACT.json`), append-only `ralph/progress.txt`, strict `ralph/prompt.md`, and SHA-256 hash-chained layer outputs verified by `scripts/verify_order.py` and `scripts/ralph_loop.py`.

## Inputs
- `PATH_CONTRACT.json`
- `ralph/PRD.md`, `ralph/PRD.sha256`, `ralph/progress.txt`, `ralph/prompt.md`
- `ralph/layers/01_bmad_planning/out/output.json` (full canonical `chain_hash`)
- `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`

## Outputs
- `ralph/layers/02_ralph_governance/out/output.json` (chained from `01_bmad_planning` full canonical `chain_hash` with self-verifying `payload_hash`)
- `ralph/layers/02_ralph_governance/out/check.md` (line 1 strictly `pass`)

## Check
`PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_order.py --json && PYTHONDONTWRITEBYTECODE=1 python3 scripts/ralph_loop.py --verify --json`

## Human Gate
Gate-D drafts-only invariant (`gate_d.send_executed = false`, `DRAFT_ONLY_AWAITING_APPROVAL`). Any outward action requires exact typed `APPROVE <run_id>` / `SEAL_APPROVE`.
