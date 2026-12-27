# `mcwbyg-neoforge-26.4-1.6` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `mcwbyg-neoforge-26.4-1.6`
- **Version**: `26.4`
- **JAR**: `mcwbyg-neoforge-26.4-1.6.jar` (`13798284` B, SHA-256 `4198691D55C20FC7B6E1D8A8468B1CA3BF134D9E0CC2126E9A875BD95116B6F2`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Macaw's Oh The Biomes We've Gone (mcwbyg): MC 26.4 port

- **Slug:** `mcwbyg`
- **Upstream repository:** `https://github.com/Samlegamer/Macaw-s-Addons` (project folder `BYG/1.21.4-Multi`)
- **Branch / commit:** `main` @ `82af3ef41106c56a4dee4afcb4837f9f96e3d05d`
- **Licence:** conflicting: CC0-1.0 and All Rights Reserved (`BYG/1.21.4-Multi/LICENSE` is `CC0 1.0 Universal`; `BYG/_GlobalRsc/globalgradle.properties` sets `mod_license=All Rights Reserved`, which ends up in `neoforge.mods.toml`).
- **Mod id / version:** `mcwbyg` / `26.4-1.6`
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `biomeswevegone` `[0,)`, `addonslib` `[26.4-1.0,)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.7.1`, Java 25
- **Built jar:** `mcwbyg-neoforge-26.4-1.6.jar` (`13772822` bytes, SHA-256 `07d8aa5d945f6f07bc3c6c6ae8a54f1d5b8d9fe125d6ea953dfd0bc853549cc4`)

## Changes

- Bumped Gradle wrapper to `9.7.1`, ModDevGradle to `2.0.150` (commented out `fabric-loom`), `foojay` to `1.0.0`, `java_version=25`, `minecraft_version=26.4`, `minecraft_version_range=[26.4,26.5)`, `neo_form_version=26.4-1`, `neoforge_version=26.4.0.32-beta`, and `version=26.4-1.6`.
- Disabled `fabric` and `forge` subprojects in `settings.gradle` (NeoForge-only build, matching PR #977 `addonslib` and PR #1030 `mcwbiomesoplenty`).
- Removed `parchment` blocks from `common/build.gradle` and `neoforge/build.gradle`, bumped Mixin/MixinExtras compile deps, and replaced `curse.maven` deps with relative `libs/` references (`Oh-The-Biomes-Weve-Gone-NeoForge-5.0.0+mc26.4.jar`, `addonslib-neoforge-26.4-1.0.jar`, `Macaws-Suite-26.4.jar`, `JEI-Suite-26.4.jar`, `GeckoLib-Suite-26.4.jar`, `Corgilib-NeoForge-26.4-9.0.0.1.jar`, `ohthetreesyoullgrow-neoforge-26.4-12.0.4.jar`, `GlitchCore-Suite-26.4.jar`).
- Updated `neoforge.mods.toml` dependency ranges: `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `biomeswevegone` `[0,)`, `addonslib` `[26.4-1.0,)`.
- **API change (`McwByg.java`):** Replaced removed `SoundType.CHERRY_LEAVES` with `ResourceKey<BlockSoundSet>` / `BlockSoundSets.CHERRY_LEAVES` to match MC 26.4 and `addonslib` 26.4.
- **API change (`ClientNeoForge.java`):** Updated `RegisterColorHandlersEvent.Block` -> `RegisterColorHandlersEvent.BlockTintSources`.
- **API change (`McwBygNeoForge.java` & `RecipesNeoForge.java`):** Removed obsolete `APIRenderTypes` calls in `clientSetup`, migrated `RecipesNeoForge` to `MultiRegistryBootstrap`, and migrated data generation to NeoForge 26.4 `GatherDataRegistryEntriesEvent` + `gatherDataEvent.addProvider(output -> ...)` using `gatherDataEvent.registries()`.
- **Data migration:** Migrated all 4,005 generated recipe unlock advancements (`data/mcwbyg/advancement/**`) from `"recipe":` to `"recipes":` inside `minecraft:recipe_unlocked` conditions.
- Cross-checked all 219 `biomeswevegone:*` recipe references against `Oh-The-Biomes-Weve-Gone-NeoForge-5.0.0+mc26.4.jar` (0 missing), verified 0 unmigrated recipe unlock advancements, 0 object-style recipe ingredients across 4,005 recipes, and 0 invalid blockstate JSONs.

## Removed or degraded

None known (`APIRenderTypes` calls removed because block render types are handled natively in MC 26.x, matching `mcwbiomesoplenty` 26.3/26.4).

## Build and checks

- `:neoforge:build`: `BUILD SUCCESSFUL` (including `javadocJar` and `sourcesJar`; project has no tests; data generation not re-run).
- `check_jar.py`: `OK` (`10 classes, max major 69, 35063 entries`; 0 OpenGL/GLFW/`GlStateManager`/Fabric API references).
- No mixins and no access transformer.
- Not tested in game.

## Use

Private LAN server use, patch only: do not redistribute the modified jar or its assets.
