# Ralph Loop Pro Guardrails — `rig-marketing-skills`

Every agent, Grokobot, and human operator running a Ralph Loop Pro iteration MUST obey all rules below without exception:

1. One task per iteration.
2. Never rewrite PRD.md.
3. Append-only updates to ralph/progress.txt only (never truncate or rewrite prior entries).
4. Enforce Gate-D: keep send_executed=false until explicit human APPROVE <run_id> / SEAL_APPROVE.
5. Run python3 -m unittest discover -s tests -v before marking a task complete.
6. Verify python3 scripts/verify_bmad.py --json and python3 scripts/verify_order.py --json exit 0.
7. Keep AGENTS.md strictly under 60 lines and maintain 1-line CLAUDE.md and GEMINI.md aliases.
8. Skip != Pass: unconfigured external tools/credentials must return UNAVAILABLE or SKIP, never fake PASS.
