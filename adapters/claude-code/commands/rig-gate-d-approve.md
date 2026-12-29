---
description: Review a held Gate-D packet and record exact typed human approval (APPROVE <run_id>) with SHA-256 tamper checks.
argument-hint: "<run-dir> \"APPROVE <run_id>\" \"<approver-name>\""
---

# `/rig-gate-d-approve` — Gate-D Approval & Proof Verification

Use this command only AFTER a human has reviewed `<run-dir>/request.md`, `classify.json`, `dormant.json`, `adapter_preflight.json`, and `proof.json`.

## Steps

1. Inspect the held packet:
   - Confirm `gate_d.status` is `"HELD_REQUIRES_APPROVAL"` and `gate_d.send_executed` is `false`.
   - Confirm zero compliance violations and review estimated external vendor costs.
2. Submit exact typed approval (case-sensitive, zero whitespace leniency):
   ```bash
   bin/grokobot-marketing approve \
     --run-dir "$1" \
     --phrase "$2" \
     --approver "${3:-Human Approver}" \
     --json
   ```
3. Check the resulting `approval.json` and `execute.json`:
   - If external vendor credentials are not configured, the adapter honestly reports `UNAVAILABLE` (`Skip != Pass`, `send_executed: false`).
   - NEVER pass `--yes`, `--force`, or `GATE_D_BYPASS=1`.
