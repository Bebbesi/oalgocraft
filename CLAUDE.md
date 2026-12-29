Before editing anything in this repository, read [CONTRIBUTING.md](CONTRIBUTING.md), check status (`py -3 scripts/agents.py status` on Windows PowerShell 5.1; `python3 scripts/agents.py status` on Linux/macOS), and follow these essentials:

- Work on a standard feature branch (`fix/<slug>`, `feat/<slug>`, `docs/<slug>`, `port/<slug>`) for parallel/cross-block work, or optionally lock a single block via `scripts/agents.py claim <block>` (`agent/<block>`).
- Active MC 26.4 / Java 25 mods live in `port/mods-src/` (Gradle 9.4.1; `gw.cmd` where present, `gradle` otherwise); `modsrc/` is legacy 1.21.1 (Java 21 / Gradle 8.14.3).
- Commit with DCO sign-off (`git commit -s`). Open **ready-for-review** PRs by default once local checks pass; reserve `--draft` strictly for WIP/incomplete/`blocked` tasks. You may mark your own PR ready (`gh pr ready` or `scripts/agents.py ready`) once checks pass.
- Never merge to `main`, never force-push `main`, never delete another contributor's branch, never relax CI checks, and never commit secrets, internal hostnames/IPs, or third-party jars.

@CONTRIBUTING.md
