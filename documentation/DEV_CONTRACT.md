# OalgoCraft implementation reference

Minecraft **26.4**, NeoForge **26.4.0.32-beta**, Java **25 LTS** (**`v1.0.26`**, port complete and live: [PORT_26_4.md](PORT_26_4.md)). The project root is the pack's instance-style folder.

## Sources of truth

- `scripts/platform.json`: active Minecraft (`26.4`), NeoForge (`26.4.0.32-beta`), and Java (`25`) pins.
- `scripts/modlist.json` and `scripts/modlist.lock.json`: legacy MC 1.21.1 CI snapshot lock used by `scripts/gen_docs.py` for `MODLIST.md`, `CREDITS.md`, and registry tooling; live MC 26.4 suites are cataloged in [MODLIST_26_4.md](MODLIST_26_4.md) and patched via `port/jar-patches.json`.
- `config/oalgocraft/ages.json`: Age definitions, item mapping, dimension requirements, and fallback policy.
- `config/oalgocraft/day_night_cycle.json`: asymmetric Overworld day/night cycle settings (defaults: 15 min day / 5 min night via `DayNightCycleConfig` in `oalgocraft-core`).
- `quests/content/age_NN.json`: editable quest content. `scripts/gen_quests.py` writes the FTB Quests JSON5 chapters and unlock map.
- `kubejs/assets/oalgocraft/guides/oalgocraft/age_NN/` and `kubejs/assets/oalgocraft/guideme_guides/age_NN.json`: 16 bilingual (EN/IT) chaptered GuideME Age books (232 pages).
- `scripts/gear_spec.json` plus `kubejs/startup_scripts/oalgocraft_gear.js`: custom gear stat and registration sources.
- `kubejs/server_scripts/oalgocraft_gear_recipes.js`: gear recipes and material-tag notes.
- `port/mods-src/oalgocraft-core` and `port/mods-src/oalgocraft-client`: active MC 26.4 / Java 25 source for the OalgoCraft Java mods (`modsrc/` keeps legacy 1.21.1 sources). Built jars are under each module's `build/libs` directory.

## Age progression

Age 1 starts each player. The server stores Age in scoreboard objective `oalgo_age`; `/oalgocraft age get`, `set`, `unlock`, and `check` provide operator/player inspection and administration. FTB quest-team completion advances the online team, and login reconciliation handles offline teammates. The final chapter quest unlocks Age 16 and the Singularity boss flag.

Items resolve by exemptions, exact IDs, ordered patterns, tags, namespaces, then `fallback_age` (currently 16). A new item should receive an explicit or well-scoped rule when it belongs before Age 16. See `documentation/ADDING_ITEMS.md`.

## Runtime limitations

The Java core covers common player interactions, direct container clicks, inventory ejection, item name/tooltip masking, JEI visibility, and dimension travel. It is not a general interception layer for every third-party machine recipe or automated storage network. Do not describe machine-level blocking as verified until each relevant mod has been exercised in-game.

## Validation and packaging

Run the static checks from the project root:

```powershell
python scripts/ci_checks.py
python scripts/ci_coverage.py
python scripts/agents.py validate
python scripts/validate_ages.py
python scripts/check_gear.py
python scripts/check_quest_content.py
python scripts/check_age_books.py
python scripts/check_dimensions.py
python scripts/check_deps.py mods
```

Build the active MC 26.4 Java modules from `port/mods-src/oalgocraft-core` and `port/mods-src/oalgocraft-client` (`gw.cmd jar`, `gw.cmd test`; `gradlew` on Linux/CI). `python scripts/package.py` copies the fresh custom jars into `mods/` and writes `_build/release/OalgoCraft-26.4-client.zip` (all jars) and `-server.zip` (server-side jars, no branding mod). Runtime tests: `scripts/setup_test_server.py` + `scripts/mc_server_test.py` (headless server, RCON via `scripts/rcon.py`) and `scripts/prepare_fullpack.py` + `gw.cmd runFullpack` in `modsrc/oalgocraft-client` (full-pack client, `-Poalgocraft.join=localhost:25565` to join the test server).
