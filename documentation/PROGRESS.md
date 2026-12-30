# OalgoCraft build status

## Current release — v1.0.73 (2026-12-30)

- **Platform:** Minecraft **26.4** / **NeoForge 26.4.0.32-beta** / **Java 25 LTS** — native Vulkan rendering (`Iris 1.12.5` + `OalgoCraft-Bliss-Vulkan`, toggled via `F8`).
- **Live distribution:** **`159` client JARs** in Cloudflare R2 (`664` top-level / `757+` total mod IDs) and **`142` live dedicated server JARs** (`621` top-level mod IDs, incl. `FastWorkbench`, `create-aeronautics-bundled-26.4-1.3.2.jar`, `sable-neoforge-26.4-2.0.7.jar`, `latexcraft-1.0.0.jar`, `nuclearcraftneohaul-26.4.jar`, `celestech-26.4.jar`, `xenoflux`, `create-low-heated`, `create-control`, `fbxskins-1.3.0.jar`, `12` dual performance JARs, and server-only `gpucraft-2.0.6.jar`; all `18` client-only JAR prefixes stripped).
- **Source & patching:** `10` active MC 26.4 / Java 25 source modules in `port/mods-src/` and **`996` active bytecode/JSON patch entries** in `port/jar-patches.json`.
- **Progression & content:** **16 Ages**, **1,446** exact item rules, **394** patterns, **150** tags, **567** namespaces, **47** Age-mapped dimensions (6 custom `oalgocraft:age*` realms + `latexcraft:latex_dimension` + `nuclearcraftneohaul:nuclear_wasteland` + 39 vanilla/modded), and **10** structures in `config/oalgocraft/ages.json`.
- **Quests, GuideME books & classes:** **16** FTB Quests Age chapters (**672** main quests in `quests/content/`) + Codex + **16** bilingual (EN/IT) chaptered GuideME Age books (`age_01`–`age_16`) + 6 Pufferfish's Skills classes (`K`, 2 points per Age).
- **Recent releases (`v1.0.58`–`v1.0.73`, 2026-12-30):**
  - **`v1.0.73` (PR `#1361`):** 14-mod MC 26.4 / Java 25 performance bundle (`18` JARs: `ModernFix-mVUS`, `Does It Tick?` + `Chunk Activity Tracker`, `Gnetum`, `Cerulean`, `Ixeris`, `RRLS` ported to `26.4.0.32-beta`, `Fast Item Frames` ported to `puzzleslib 26.4.1`, `Fast Paintings`, `RSLS`, `Sodium Leaf Culling` + `Sodium Options API`, `Async Logger`, `Put a Plug In It`, `Neruina` + `Configurable` ported to `26.4`, `Krypton Reno` + `SpringLotus` ported to `26.4` with native Windows x86_64 `RecastXZ 3`). Verified A/B on RTX 5090 (**+93.8%** Normal FPS, **+47.9%** Bliss Vulkan FPS, **-37.1%** MSPT, **-691 MiB** Heap) and live ZGC dedicated server (`Done (8.700s)!`, `20.0 TPS`, `0` errors).
  - **`v1.0.72` (PR `#1356`):** Fixed Create mechanical drills breaking bedrock/unbreakable blocks (`KotlinAddons-Suite` Primity negative-hardness guard + `Create-Suite` `isBreakable` guard + `kubejs/data/create/tags/block/non_breakable.json`).
  - **`v1.0.71` (PR `#1355`):** LatexCraft full plant/grate/door/LabPBR/structure hardening (`240/240` NBT structures passing `--strict`), AntiqueAtlas `xenoflux:vio_caldera` mapping, and `WATCHDOG PC` UI polish.
  - **`v1.0.70` (PR `#1354` + wave):** 1:1 desktop-mirrored Web Server panel (LAN/Tailscale) in `OalgoCraft.Server.exe`, **XenoFlux**, **Create Low-Heated**, and collaborator PR wave (`#1325`–`#1345`).
  - **`v1.0.59`–`v1.0.69`:** Full **LatexCraft** multi-biome dimension overhaul (10 biomes, vaulted caves, 10 bosses, 240 structures, LabPBR 1.3, Bliss Vulkan `world0_Latex_Dimension/` shaders, custom audio), launcher **Main/Development** channels (`v1.0.68`), **NuclearCraft: Neohaul**, and **Celestech** 26.4 ports.
  - **`v1.0.40`–`v1.0.58`:** Potato Mode (`OPT-11`), NameTag 6-Theme HUD, `/back`, `/unstuck`, `/control_create`, unified `fbxskins-1.3.0.jar`, WebView2 `OalgoCraft.Server.exe` migration, and DH/Bliss/Create stability waves.

## Historical release — v1.0.39 (2026-12-27)

- **Platform:** Minecraft **26.4** / **NeoForge 26.4.0.32-beta** / **Java 25 LTS** — port complete and live ([PORT_26_4.md](PORT_26_4.md)).
- **Live distribution:** **`124` live server JARs** (incl. `create-aeronautics-bundled-26.4-1.3.2.jar`, `sable-neoforge-26.4-2.0.7.jar`, `FastWorkbench-NeoForge-26.4.jar`, and server-only `gpucraft-2.0.6.jar`; the `v1.0.22` catalog snapshot in [MODLIST_26_4.md](MODLIST_26_4.md) records the underlying 30-suite fusion layout).
- **Progression & content:** **16 Ages**, **1,374** exact item rules, **378** patterns, **139** tags, **470** namespaces, **36** Age-mapped dimensions (6 custom `oalgocraft:age*` realms + 30 vanilla/modded), and **10** structures in `config/oalgocraft/ages.json`. Server-authoritative Age synced via `oalgo_age`.
- **Quests, GuideME books & classes:** 16 FTB Quests Age chapters (**584** main quests, +157 branching optional quests in PR `#1144`) + 16 consolidated Codex chapters (**958** quests; **1,542** emitted quests total across **32** chapters); **16 bilingual (EN/IT) chaptered GuideME Age books** (`age_01`–`age_16`, `232` pages: 116 EN + 116 IT); team-aware Age unlock bridge; and 6 Pufferfish's Skills classes (`K`, 2 points per Age).
- **Recent releases (`v1.0.36`–`v1.0.39`, 2026-12-27):**
  - **`v1.0.39` (PR `#1149`):** Blacklisted `simulated:*`, `aeronautics:*`, and `offroad:*` in `config/carryon-common.toml` `forbiddenTiles`.
  - **`v1.0.38` (PR `#1148` + `#1146`):** Overrode `distanthorizons/shaders/fog/blaze/frag.fsh` for Veil 4.4.1 forward-decl NPE (25/25 DH Blaze shaders pass Veil + SPIR-V `vulkan1.2`) and centered Amendments `SignEditScreen` in `Supplementaries-Suite-26.4.jar`.
  - **`v1.0.37` (PR `#1145`):** Overrode `distanthorizons/shaders/ssao/blaze/frag.fsh` to avoid Veil 4.4.1 unary `++` semicolon drop.
  - **`v1.0.36` (PR `#1144`):** 16-Age progression overhaul, +157 branching EN/IT quests (`427 -> 584`), 16/16 GuideME EN/IT updates, and Create: Aeronautics / Offroad / Simulated / Sable tiering (Ages 5–7, 10).
- **Custom gear & core/client mods:** 224 tiered tools/weapons/armor pieces (with MC 26.4 equipment assets under `equipment/` and `textures/entity/equipment/`), custom relics/attunements/catalyst, `oalgocraft-core` (6 RAM & boot optimization mixins `#354`, `ServerLevelDifficultyDeadlockMixin` `10464af3`, `DayNightCycleController` `#1054`), and `oalgocraft-client` (title screen, one-time `PEGI18` startup audio, `TitleScreenMixin` texture release `#359`, `CubeMapPreloadMixin` Vulkan fix `#1017`, **39** unified multi-tab Creative mod families).
- **Worldgen, navigation & visuals:** Terratonic + Biomes O' Plenty Overworld (`#282`, `#292`), **JourneyMap** + **Antique Atlas** (replacing Xaero; Tough As Nails removed `#278`), **Distant Horizons 3.4.1 + SeedGen 0.9.1** Vulkan LODs (`#955`, `#959`–`#963`, `#996`, `#999`, `#1145`, `#1148`), **`OalgoCraft-UI`** and **Motschen's Better Leaves 9.6** enabled by default (`#331`, `#987`), and `OalgoCraft-Bliss-Vulkan` shaders (OFF by default, toggleable with **`F8`**).
- **Launchers & distribution:** `OalgoCraft-Setup.exe` (Cloudflare R2 sync, tuned Java 25 G1GC `IHOP=65`/`MaxHeapFreeRatio=60` `#674`, `-XX:AOTMode=off`, DH migration `#959`, hardened lock/SHA-256 checks `#753`/`#755`/`#984`), **`OalgoCraft.Server.exe`** UI (`GPUCraft v2.0.6`, Watchdog, RCON announcements, live Mod Search), and `modpack.zip` (configs, KubeJS, quests, GuideME books, resource packs, shaders — `0` JARs).

## Historical release — v1.0.26 (2026-12-26)

- **Distribution (`v1.0.26`):** `132` client JARs in Cloudflare R2 (`Iris` present, `Radiante` absent), `122` server JARs, `133` union, `546` mod IDs across `30` fused suites.
- **Progression (`v1.0.26`):** `596` item rules, `181` patterns, `17` tags, `469` namespaces, `427` main Age quests (`1,385` emitted quests total).
- **Asymmetric day/night cycle (`#1054`):** `DayNightCycleConfig` and `DayNightCycleController` in `oalgocraft-core` run a **15-minute day / 5-minute night** Overworld cycle (`config/oalgocraft/day_night_cycle.json`).

## v1.0.23–v1.0.26 Milestones (2026-12-24 to 2026-12-26)

- **`v1.0.26` (2026-12-26):** Asymmetric 15m day / 5m night Overworld cycle (`#1054`), published two-layer worldgen chunk-difficulty deadlock fix (`10464af3`: `oalgocraft-core` + `Quark-Suite` `CHECK_OK 1/1`), `oalgocraft-client` Vulkan `CubeMapPreloadMixin` (`#1017`), and launcher bump (`#1067`). Verified: CI `6/6` green, `check_age_books.py` `16 age(s), 0 problem(s)`, `ci_checks.py` `0 problem(s)`, `ci_coverage.py` `10719/10719`, server boot `Done (5.417s)!` with `0` ERRORs.
- **`v1.0.25` (2026-12-26):** GuideME Age Books polish (`#1035`) removing `1,607` raw quest keys, `231` raw IDs in prose, `22` dev-jargon strings, `104` EN + `104` IT `UniqueIndex` duplicate `item_ids:` conflicts, and `2,045` stray backtick spans across `230/232` pages, plus 6 strict checks in `scripts/check_age_books.py`; launcher bump (`#1052`).
- **`v1.0.24` (2026-12-26):** Complete 16-Age FTB Quests audit (`#1010`), 16 bilingual chaptered GuideME Age books (`#1011`), Wave-6 JEI/mob/storage/tech/magic/DH/shader/core-lib fixes (`#985`–`#1006`), `AetherTitleScreen` `ModsButton` fix (`#1012`/`#1013`), `CubeMap` preload (`#1017`), and `iaf_bliss_iris` patcher registration + launcher bump (`#1018`).
- **`v1.0.23` (2026-12-26):** Distant Horizons `3.4.1` + SeedGen `0.9.1` + Bliss-Vulkan DH fixes (`#955`, `#959`–`#963`), off-thread worldgen difficulty deadlock fix (`#1008`), G1GC `IHOP=65`/`MaxHeapFreeRatio=60` & `-Dmax.bg.threads` tuning (`#674`), CI-built installer & launcher hardening (`#753`, `#755`, `#984`), and Wave 3–4 suite/worldgen fixes.

## v1.0.22 Baseline Engineering & QA Summary (42 Post-v21 PRs, `#341`–`#389`)

- **Wave 1 Zero-Bug Sweep (`#341`–`#353`, `#358`, `#365`, `#368`):** Patched `BlockEntity.getUpdateTag` across 41+ BEs, eliminated all pack-wide `ItemAccess.forStack` empty-stack crash sites (`0` remaining), fixed double-blur screen CTDs, Better-Leaves missing textures, and IE/Ars Nouveau/IceAndFire/AE2/Create runtime issues.
- **Wave 2 Deep Java, GC & VRAM Optimizations (`#354`–`#367`, `#373`, `#377`, `#379`, `#382`):**
  - `oalgocraft-core` 6 RAM/boot mixins (`#354`), VS2 `OalgoCompactBlockStateMap` + `OalgoKrunchIdleSkip` (`-97%` alloc churn, `#355`/`#366`), GeckoLib/AzureLib/TaCZ lazy loading (`#355`), FerriteCore post-bake `ModelBakery` pruning (`#357`).
  - Atlas & VRAM budget (`#356`, `#373`): `blocks.png` `8192x8192x2` (mip=2), `items 4096x4096`, `particles 4096x1024`, `gui 2048x2048`, `-340 MiB` non-atlas VRAM, `-38.26 MB` title screen textures (`#359`).
  - Startup & tick optimizations across Moonlight, Balm, Ars Nouveau (`#359`), DH/SeedGen (`#360`, `#371`), G1GC Remark/IHOP & thread pools (`#361`), Fusion lock-free `OalgoFusionBakeCache` & ETF/EMF (`#362`, `#382`), Create (`#363`, `#379`), `crimson_curse` tick storm (`#364`), and JEI (`#367`, `#377`, `#380`).
- **Worldgen, Leak & UI Fixes:** IE blockstate loot worldgen deadlock (`#341`), 5 mods leaking old `ClientLevel` references (`#345`), releasing stopped integrated server (`#347`), eliminating 4x Creative tab rebuild on world entry (`#375`), and Mekanism unloaded-config guard (`#372`).
- **Zero-Warn Blitz (`#380`–`#389`):** Synced 23 drifted `config/*.toml` schemas (`#384`) and resolved startup/runtime warnings across JEI (`#380`), Supplementaries/Hexerei (`#381`), Fusion (`#382`), DH/SeedGen (`#383`, `#389`), Track 3 `pack.mcmeta`/Easy Mob Farm/dead refmaps (`#385`), Track 5 Create/Quark/Draconic/GlitchCore (`#386`), Track 8 Macabre/AE2/Sophisticated/builtin (`#387`), and Track 2 Blueprint & legacy structure `.nbt` (`#388`).
- **4-Rig NVIDIA NOCA QA & Live Dedicated Server:** Verified end-to-end across RTX 5090, RTX 5080, RTX 3070 8 GB, and GTX 1060 6 GB client rigs plus the LAN dedicated server (**20.000 TPS**, **1.886 ms/t** Overworld, `Done 9.876s`, **36** loaded dimensions). See [PERFORMANCE.md](PERFORMANCE.md).

## Historical Runtime Verification (2026-12-12 Passes 1–5)

- Java unit tests (`AgeRulesTest`), static validators (`validate_ages.py`, `check_gear.py`, `check_quest_content.py`, `check_dimensions.py`), and CI checks (`ci_checks.py`, `agents.py validate`) pass.
- Dedicated server + client + singleplayer passes verified all 16 Ages in dependency order (`scripts/progression_test.py`), FTB party sync and offline catch-up (`scripts/team_test.py`), the Age 16 Singularity catalyst ritual and boss, Crafter/Deployer/dispenser/Curios lock enforcement, natural spawn gating (`scripts/feature_test.py`), force-loaded chunk ticking while empty, and Almost Unified material consolidation (`scripts/gen_unify.py`).

## Still open

- Full unassisted survival playthrough through all 16 Ages and late-game boss balance tuning (the Singularity guardian currently takes ~7 HP per 500-damage hit).
- Claiming all quest rewards directly from the quest book and testing full AE2/RS autocrafting, Chemica, Power Grid, and TFMG machine chains in live survival play.
- Live playtesting of individual Pufferfish's Skills abilities in combat and full Italian-locale quest/Codex text in-game.
- Born in Chaos summoned mobs (maggots from dying zombies, baby spiders) bypass the natural spawn gate (controllable via gamerules `maggotsAppearance` and `babySpiderSpawn`).
- Crash Assistant `help_link` is still a placeholder (`CHANGE_ME`).
