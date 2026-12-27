# `mcwbiomesoplenty-neoforge-26.4-1.6` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `mcwbiomesoplenty-neoforge-26.4-1.6`
- **Version**: `26.4`
- **JAR**: `mcwbiomesoplenty-neoforge-26.4-1.6.jar` (`7588347` B, SHA-256 `45FAAF8D793AD1F84883AE20DF8F4A051F1AD3C935048F51810C63AB1E6B3EEA`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Macaw's Biomes O' Plenty: MC 26.4 port

- **Slug:** `mcwbiomesoplenty`
- **Upstream repository:** `https://github.com/Samlegamer/Macaw-s-Addons` (project folder `BOP/26.3-Multi`)
- **Branch / commit:** `main` @ `82af3ef41106c56a4dee4afcb4837f9f96e3d05d`
- **Licence:** conflicting: CC0-1.0 and All Rights Reserved (`BOP/26.3-Multi/LICENSE` is `CC0 1.0 Universal`; `BOP/_GlobalRsc/globalgradle.properties` sets `mod_license=All Rights Reserved`, which ends up in `neoforge.mods.toml`; Modrinth `macaws-biomes-o-plenty` lists `LicenseRef-All-Rights-Reserved`).
- **Mod id / version:** `mcwbiomesoplenty` / `26.4-1.6`
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `biomesoplenty` `[0,)`, `addonslib` `[26.4-1.0,)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `mcwbiomesoplenty-neoforge-26.4-1.6.jar` (`7573734` bytes, SHA-256 `3c6b43ac423c6752522af618b800ef02b2132ff63087cfcfceb7112d02bd3300`)

## Changes

- Bumped ModDevGradle to `2.0.150`, `minecraft_version=26.4`, `minecraft_version_range=[26.4,26.5)`, `neo_form_version=26.4-1`, `neoforge_version=26.4.0.32-beta`, and `version=26.4-1.6`.
- Disabled `fabric` and `forge` subprojects in `settings.gradle` (NeoForge-only build, matching PR #977 `addonslib`).
- Updated `neoforge.mods.toml` dependency ranges: `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `biomesoplenty` `[0,)`, `addonslib` `[26.4-1.0,)`.
- Replaced `curse.maven` and `com.github.glitchfiend` dependencies in `common/build.gradle` and `neoforge/build.gradle` with relative `libs/` references (`addonslib-neoforge-26.4-1.0.jar`, `GlitchCore-Suite-26.4.jar`, `Macaws-Suite-26.4.jar`, `JEI-Suite-26.4.jar`).
- **API change (`McwBOP.java`):** Replaced removed `SoundType` constants (`NETHER_WOOD`, `CHERRY_WOOD`, `CHERRY_LEAVES`) with `ResourceKey<BlockSoundSet>` and `BlockSoundSets` to match MC 26.4 and `addonslib` 26.4.
- **API change (`McwBOPNeoForge.java`):** Migrated data generation from `DataGenerator.getPackOutput()` / `DatapackBuiltinEntriesProvider.forReloadableLayer(...)` to NeoForge 26.4 `GatherDataRegistryEntriesEvent` (`event.add(RecipesNeoForge.create())`) and `gatherDataEvent.addProvider(output -> ...)` using `gatherDataEvent.registries()`.
- Verified all 97 `biomesoplenty:*` item/block references across all generated recipes against `GlitchCore-Suite-26.4.jar` (0 missing); 26.3 generated recipes, advancements, tags, and item definitions already match 26.4 format.

## Removed or degraded

None known.

## Build and checks

- `:neoforge:build`: `BUILD SUCCESSFUL` (including `javadocJar` and `sourcesJar`; project has no tests; data generation not re-run).
- `check_jar.py`: `OK` (`10 classes, max major 69, 18361 entries`; 0 OpenGL/GLFW/`GlStateManager`/Fabric API references).
- No mixins and no access transformer.
- Not tested in game.

## Use

Private LAN server use, patch only: do not redistribute the modified jar or its assets.
