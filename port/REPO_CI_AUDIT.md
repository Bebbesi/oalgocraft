# Repository & CI Audit

Date: 2026-12-23
Repository: `Bebbesi/oalgocraft` (`origin/main` @ `34bdf97`)
Release Audited: **OalgoCraft `v1.0.22`** (Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java 25 LTS)

## 1. Release Snapshot (`v1.0.22`)

| Dimension | Current State |
| --- | --- |
| Release | `v1.0.22` (42 PRs `#341`–`#389` merged on `main`) |
| Platform | Minecraft `26.4` · NeoForge `26.4.0.32-beta` · Java 25 LTS · Vulkan renderer |
| Fused Modpack Footprint | `130` fused client JARs (`539` mod IDs) · `120` fused server JARs (client-only rendering/UI JARs stripped) |
| Shaders | `OalgoCraft-Bliss` bundled for Iris, **disabled by default** for maximum FPS |
| Creative Menu | `38` mod families (`213` tabs) unified with side-tabs |
| Survival & Mapping | Tough As Nails removed; Serene Seasons, Nourished, GraveStone, Waystones, JourneyMap (`Alt+J` / `Ctrl+N`), and Antique Atlas active |
| Zero-Warn & Optimization | Zero-Warn campaign complete (Tracks 2/3/5/8, 23 MC 26.4 TOML config schemas synced, DH/SeedGen/Supplementaries/JEI fixes); VRAM/atlas cap (`SpriteLoaderMixin` + `StitcherMixin`), GC, Fusion bake cache deadlock fix, and Creative tab rebuild optimizations landed |

## 2. GitHub Actions CI Architecture (`.github/workflows/ci.yml`)

Workflow triggers on `push` to `main` and all `pull_request` events (`permissions: contents: read`), running **6 required jobs**:

| Job ID | Display Name | Runner | Key Checks |
| --- | --- | --- | --- |
| `agents` | Agent registry and scope | `ubuntu-latest` | `test_agents.py`, `test_ci.py`, `agents.py validate`, and `check-scope` against `origin/$BASE_REF` |
| `checks` | Pack file checks | `ubuntu-latest` | `ci_checks.py`, `ci_coverage.py --list`, `node --check` (Node 24) on all `*.js`, `bash -n` on `*.sh` and `*/gradlew` |
| `content` | Content validators (registry snapshot) | `ubuntu-latest` | `ci_registry.py check/unpack`, `validate_ages.py`, `check_quest_content.py`, `check_recipe_ages.py`, `structure_ages.py`, `check_gear.py`, `gen_unify.py --check`, `check_dimensions.py`, `ci_generated.py` |
| `jars` | Checks on the mod jars | `ubuntu-latest` | `ci_compile_jars.py --all` (cached by `scripts/modlist.lock.json`), `ci_registry.py unpack`, `ci_jar_checks.py` |
| `mods` | Build oalgocraft-core and oalgocraft-client | `ubuntu-latest` | Gradle `8.14.3` + Temurin JDK 21 building `modsrc/oalgocraft-core` and `modsrc/oalgocraft-client` (note: MC `26.4` sources live under `port/mods-src/` and build locally with Gradle `9.4.1` + JDK 25) |
| `launchers` | Build the launchers | `windows-latest` | PowerShell parser check on all `*.ps1`, `dotnet build` + `dotnet test` (`OalgoCraft.Launcher.Tests`), and `NeoForgeServerManager.csproj` build in `Release` |

### Notable CI / Repo Observations
- `scripts/ci_generated.py` guards `gen_ages`, `gen_unify`, `gen_docs`, `gen_ui_theme`, `gen_classes`, and `gen_gear_textures`; `Website/assets/js/data.js` is validated for JavaScript syntax by `node --check` in the `checks` job and tracked in `ci_coverage.py`.
- `scripts/__pycache__` tracking issue (`testing-untrack-pycache`) is resolved; `ci_coverage.py --list` covers 100% of tracked files (`6570 / 6570`, `0 problem(s)`).
- Legacy `modsrc/` remains on Gradle `8.14.3` / JDK 21 for CI `mods` compatibility, while active `v1.0.22` MC `26.4` mod builds live under `port/mods-src/` (Gradle `9.4.1` / JDK 25).

## 3. Agent Registry & Task Audit (`agents/tasks/`)

- Registry structure: `14` blocks, `27` tasks (`19` `done`, `8` `todo`), every tracked file has a single owner.
- Open `todo` tasks audited:
  - `client-unit-tests` (`client`)
  - `launcher-unit-tests` (`launcher`)
  - `mods-check-deps-exit-code` (`mods`)
  - `port-26-ceramics` (`port-26`) — **audited and intentionally kept `todo`**: while `ceramics 1.9.0-oalgo.1` exists in fused Tinkers builds, the task deliverables (`port/patches/ceramics` source patch + README, `port/modlist.26.4.lock.json` entry, and refreshed `ci/registry/item_ages.tsv.xz` snapshot — currently `0` `ceramics:` items) are not yet committed to the repository.
  - `quests-generated-snbt-check` (`quests`)
  - `quests-validators-clean-checkout` (`quests`)
  - `server-launcher-unit-tests` (`server-launcher`)
  - `website-codex-generators-in-ci` (`website`)

## 4. Local Validation Results

Executed on branch `docs/update-website-and-repo-audit` (based on `origin/main` @ `34bdf97`):

| Command | Exit | Result |
| --- | --- | --- |
| `python scripts/ci_checks.py` | 0 | `0 problem(s)` |
| `python scripts/ci_coverage.py --list` | 0 | `6570 files, 6570 checked, 0 problem(s)` |
| `python scripts/agents.py validate` | 0 | `ok: 14 blocks, 27 tasks, every tracked file has one owner` |
| `python -m unittest discover -s scripts -p test_agents.py -v` | 0 | `Ran 7 tests in 8.039s — OK` |
| `Website/assets/js/data.js` JSON round-trip & JS syntax | 0 | Valid JSON payload (`window.OALGO=...;`), full `node --check` verified by GitHub Actions `checks` job (Node 24) |
