# Instructions for AI agents

Read [CONTRIBUTING.md](CONTRIBUTING.md) completely before editing anything, then check repository state:

- Windows (PowerShell 5.1): `py -3 scripts/agents.py status`
- Linux / macOS: `python3 scripts/agents.py status`

Key rules (details in [CONTRIBUTING.md](CONTRIBUTING.md)):

- **Target platform:** Minecraft **26.4**, NeoForge **26.4.0.32-beta**, Java **25** (`port/mods-src/` active, Gradle 9.4.1; `modsrc/` is legacy 1.21.1, Java 21 / Gradle 8.14.3).
- **Branching:** Use standard feature branches (`fix/<slug>`, `feat/<slug>`, `docs/<slug>`, `port/<slug>`) for parallel or cross-block work. `agent/<block>` via `scripts/agents.py claim <block>` is optional for single-block lock coordination.
- **Pull requests:** Open **ready-for-review** PRs by default once local checks/tests pass and the task is complete. Use `--draft` only for WIP, incomplete, or `blocked` tasks. You may mark your **own** PR ready (`gh pr ready` or `scripts/agents.py ready`) once checks pass.
- **Hard limits:** Never merge to `main`, never force-push `main`, never delete another contributor's branch, never relax CI checks, and never commit secrets, internal hostnames/IPs, or third-party jars.
- **Commits & patches:** Sign off every commit with `git commit -s` (DCO). Register every added or changed `port/tools/patch_*.py` in `port/jar-patches.json` and run `port/tools/jar_patches.py check`. Keep files UTF-8 (no BOM in TOML), LF for `*.sh`/`gradlew`, CRLF for `*.bat`/`*.cmd`.
