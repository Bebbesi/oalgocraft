# OalgoCraft build status

## Current release — v1.0.22 (2026-12-23)

- **Platform:** Minecraft **26.4** / **NeoForge 26.4.0.32-beta** / **Java 25 LTS** — port complete and live ([PORT_26_4.md](PORT_26_4.md)).
- **30-Suite JAR Fusion (`#369`, `#370`, `#374`):** **539 mod IDs** consolidated into **30 fused suites** — **130** fused client JARs and **120** fused server JARs (16 client-only JARs stripped from server).
- **Progression & content:** **16 Ages**, **535** item rules, **60** patterns, **8** tags, **468** namespaces, **35** Age-mapped dimensions (6 custom `oalgocraft:age*` realms + 29 vanilla/modded), and **10** structures in `config/oalgocraft/ages.json`. Server-authoritative Age synced via `oalgo_age`.
- **Quests & classes:** 16 FTB Quests Age chapters + full **Codex** overhauled with EN/IT localization (`#249`, `#256`), team-aware Age unlock bridge, and 6 Pufferfish's Skills classes (2 points per Age).
- **Custom gear & core/client mods:** 224 tiered tools/weapons/armor pieces, custom relics/attunements/catalyst, `oalgocraft-core` (with 6 MC 26.4 RAM & boot optimization mixins, `#354`), and `oalgocraft-client` (title screen, one-time `PEGI18` startup audio, `TitleScreenMixin` texture release `#359`, 36 unified multi-tab Creative mod families `#280`/`#296`/`#298`/`#315`).
- **Worldgen, navigation & visuals:** Terratonic + Biomes O' Plenty Overworld (`#282`, `#292`), **JourneyMap** + **Antique Atlas** (replacing Xaero; Tough As Nails removed `#278`), **Distant Horizons 3.4.1 + SeedGen 0.9.1** Vulkan LODs (`#332`, `#360`, `#383`, `#389`), **Motschen's Better Leaves 9.6** bundled and enabled by default (`#331`), and `OalgoCraft-Bliss-Vulkan` shaders (OFF by default, toggleable with `K`, `#312`, `#326`).
- **Launchers & distribution:** `OalgoCraft-Setup.exe` (v1.0.22 client launcher with Cloudflare R2 sync and tuned Java 25 G1GC + `-XX:AOTMode=off`), `OalgoCraft.Server.exe` (dedicated server manager with Watchdog, RCON announcements, and live Mod Search `#255`/`#259`/`#287`), and offline archive `OalgoCraft-v1.0.22-v5-all.zip`.

## v1.0.22 Engineering & QA Summary (42 Post-v21 PRs, `#341`–`#389`)

- **Wave 1 Zero-Bug Sweep (`#341`–`#353`, `#358`, `#365`, `#368`):** Patched `BlockEntity.getUpdateTag` across 41+ BEs, eliminated all pack-wide `ItemAccess.forStack` empty-stack crash sites (`0` remaining), fixed double-blur screen CTDs, Better-Leaves missing textures, and IE/Ars Nouveau/IceAndFire/AE2/Create runtime issues.
- **Wave 2 Deep Java, GC & VRAM Optimizations (`#354`–`#367`, `#373`, `#377`, `#379`, `#382`):**
  - `oalgocraft-core` 6 RAM/boot mixins (`#354`), VS2 `OalgoCompactBlockStateMap` + `OalgoKrunchIdleSkip` (`-97%` alloc churn, `#355`/`#366`), GeckoLib/AzureLib/TaCZ lazy loading (`#355`), FerriteCore post-bake `ModelBakery` pruning (`#357`).
  - Atlas & VRAM budget (`#356`, `#373`): `blocks.png` `8192x8192x2` (mip=2), `items 4096x4096`, `particles 4096x1024`, `gui 2048x2048`, `-340 MiB` non-atlas VRAM, `-38.26 MB` title screen textures (`#359`).
  - Startup & tick optimizations across Moonlight, Balm, Ars Nouveau (`#359`), DH/SeedGen (`#360`, `#371`), G1GC Remark/IHOP & thread pools (`#361`), Fusion lock-free `OalgoFusionBakeCache` & ETF/EMF (`#362`, `#382`), Create (`#363`, `#379`), `crimson_curse` tick storm (`#364`), and JEI (`#367`, `#377`, `#380`).
- **Worldgen, Leak & UI Fixes:** IE blockstate loot worldgen deadlock (`#341`), 5 mods leaking old `ClientLevel` references (`#345`), releasing stopped integrated server (`#347`), eliminating 4x Creative tab rebuild on world entry (`#375`), and Mekanism unloaded-config guard (`#372`).
- **Zero-Warn Blitz (`#380`–`#389`):** Synced 23 drifted `config/*.toml` schemas (`#384`) and resolved startup/runtime warnings across JEI (`#380`), Supplementaries/Hexerei (`#381`), Fusion (`#382`), DH/SeedGen (`#383`, `#389`), Track 3 `pack.mcmeta`/Easy Mob Farm/dead refmaps (`#385`), Track 5 Create/Quark/Draconic/GlitchCore (`#386`), Track 8 Macabre/AE2/Sophisticated/builtin (`#387`), and Track 2 Blueprint & legacy structure `.nbt` (`#388`).
- **4-Rig NVIDIA NOCA QA & Live Dedicated Server:** Verified end-to-end across **`kay`** (RTX 5090), **`asus-rog`**, **`flyinguwu`** (GTX 1060 6 GB), **`nerv`** (RTX 3070), and **`drake`** dedicated server (**20.000 TPS**, **1.886 ms/t** Overworld, `Done 9.876s`, **36** loaded dimensions). See [PERFORMANCE.md](PERFORMANCE.md).

## Historical Runtime Verification (2026-12-12 Passes 1–5)

- Java unit tests (`AgeRulesTest`), static validators (`validate_ages.py`, `check_gear.py`, `check_quest_content.py`, `check_dimensions.py`), and CI checks (`ci_checks.py`, `agents.py validate`) pass.
- Dedicated server + client + singleplayer passes verified all 16 Ages in dependency order (`scripts/progression_test.py`), FTB party sync and offline catch-up (`scripts/team_test.py`), the Age 16 Singularity catalyst ritual and boss, Crafter/Deployer/dispenser/Curios lock enforcement, natural spawn gating (`scripts/feature_test.py`), force-loaded chunk ticking while empty, and Almost Unified material consolidation (`scripts/gen_unify.py`).

## Still open

- Full unassisted survival playthrough through all 16 Ages and late-game boss balance tuning (the Singularity guardian currently takes ~7 HP per 500-damage hit).
- Claiming all quest rewards directly from the quest book and testing full AE2/RS autocrafting, Chemica, Power Grid, and TFMG machine chains in live survival play.
- Live playtesting of individual Pufferfish's Skills abilities in combat and full Italian-locale quest/Codex text in-game.
- Born in Chaos summoned mobs (maggots from dying zombies, baby spiders) bypass the natural spawn gate (controllable via gamerules `maggotsAppearance` and `babySpiderSpawn`).
- Crash Assistant `help_link` is still a placeholder (`CHANGE_ME`).
