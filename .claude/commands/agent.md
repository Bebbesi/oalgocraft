---
description: Work as the agent of one block using optional agent/<block> lock coordination (see CONTRIBUTING.md)
argument-hint: <block>
---
Read `CONTRIBUTING.md`, then run `py -3 scripts/agents.py brief $ARGUMENTS` (Windows PowerShell 5.1) or `python3 scripts/agents.py brief $ARGUMENTS` (Linux / macOS) and follow the brief it prints.

Notes:
- `agent/<block>` via `scripts/agents.py claim <block>` is optional for single-block lock coordination; for parallel or cross-block work, prefer a standard feature branch (`fix/<slug>`, `feat/<slug>`, `docs/<slug>`, `port/<slug>`).
- Commit with `git commit -s` (DCO). Open a **ready-for-review** PR by default once local checks pass (`scripts/agents.py pr`); use `--draft` only for WIP, incomplete, or `blocked` tasks. You may mark your own draft PR ready with `scripts/agents.py ready` or `gh pr ready`.
- Never merge to `main`, never force-push `main`, never delete another contributor's branch, and never relax CI checks.
