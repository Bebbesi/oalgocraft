# `more_beautiful_torches-neoforge-26.4-3.1.1` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `more_beautiful_torches-neoforge-26.4-3.1.1`
- **Version**: `26.4`
- **JAR**: `more_beautiful_torches-neoforge-26.4-3.1.1.jar` (`3531408` B, SHA-256 `D7873664BEBAFF413EDB5A9462148016BD5B42826C6753190C8C8E7138AC7AC4`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# more-beautiful-torches — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Slug:** `more-beautiful-torches`
- **Upstream repository:** `https://github.com/Mods-For-Lupin/More-Beautiful-Torches-Mod`
- **Branch / commit:** `26.1.2` @ `2de3438c29761a4c371b0ce985f3f9fd612a9edb`
  - No existing PR on `Bebbesi/oalgocraft`; no official NeoForge 26.4 release on Modrinth (latest NeoForge is `3.1.1` for `26.1`/`26.1.1`/`26.1.2`).
- **License:** `Unlicense` (verified from upstream `LICENSE` and `gradle.properties`; note that Modrinth metadata lists `LicenseRef-All-Rights-Reserved`).
- **Mod id / version:** `more_beautiful_torches` `3.1.1`
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)` (standalone; MonoLib removed)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java `25`, Vulkan native (0 OpenGL/GLFW/`GlStateManager`/Fabric references)
- **Built jar:** `more_beautiful_torches-neoforge-26.4-3.1.1.jar` (`3515941` bytes, SHA-256 `6bd71e8c7ddbbf963d35c3817f86bcf6ce02dd3ef4d1dc17008704aeff98d6cd`)
- **Patch diff:** `changes.patch.txt` (text only, UTF-8 without BOM, LF, zero binaries or local paths)

## Summary of 26.4 Changes
- **Build & Metadata:**
  - Updated `gradle.properties` (`minecraft_version=26.4`, `neo_form_version=26.4-1`, `neoforge_minecraft_version_range=[26.4,26.5)`, `neoforge_version=26.4.0.32-beta`), `build.gradle` (`net.neoforged.moddev:2.0.150`, dropped `fabric-loom` and `mergeJarsCustom`), `settings.gradle` (`common` + `neoforge` only), and `gradle-wrapper.properties` (`gradle-9.4.1-bin.zip`).
  - Removed MonoLib dependency from `common/build.gradle`, `neoforge/build.gradle`, and `neoforge.mods.toml`.
  - Updated `neoforge.mods.toml` (`neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`), `pack.mcmeta` (`min_format: 129`, `max_format: [129, 0]`), and both `*.mixins.json` (`compatibilityLevel: "JAVA_25"`).
- **Gameplay & Registry APIs:**
  - Removed `Sailing.register(...)` MonoLib call in `MoreBeautifulTorches.java`.
  - Switched `ModTabs.java` to `Services.PLATFORM.tabBuilder()` and updated `NeoForgePlatformHelper.tabBuilder()` to `CreativeModeTab.builder().withTabsBefore(CreativeModeTabs.SPAWN_EGGS)`.
  - Updated `ModBlocks.java` for MC 26.4 `BlockSoundSets.WOOD`, `ColorCollection` (`Blocks.DYED_TERRACOTTA.*()`, `Blocks.WOOL.*()`), and `WeatheringCopperCollection` (`Blocks.COPPER_BLOCK.weathering().*()`, `Blocks.CUT_COPPER.weathering().*()`).
- **NeoForge 26.4 DataGen Migration (generates all 9,466 native 26.4 asset/data files via `:neoforge:runData`):**
  - Migrated `MBTDatagenClient` to `event.addProvider(...)` (including `MBTBlockTagProvider`); migrated `MBTDatagenServer` to `GatherDataRegistryEntriesEvent` (`event.recipe(...)`, `event.lootTable(...)`) registered in `MoreBeautifulTorchesNeoForge`.
  - Updated `MBTModelProvider` (`super(output)`), `MBTLanguageProvider` (`super(output, "en_us")`), `MBTBlockTagProvider` (`super(output, lookupProvider)`, `TagAppender<Block>`, `.builtInRegistryHolder().key()`), `MBTBlockLootProvider` (`LootTableSubProvider.Context`), and `MBTRecipeProvider` (extends `RecipeProvider` taking `BootstrapContext<Recipe<?>>` and `BootstrapContext<Advancement>`).
  - Added `_side.png` fallback in `MBTTorchTextureProvider.readSourceTexture(...)` for `purpur_pillar` and `quartz_pillar` (whose flat block PNGs are `*_side.png` in MC 26.4).

## Removed or Degraded Features
- Removed MonoLib `Sailing.register(...)` banner call (no gameplay impact; makes the mod standalone).
- Generated resources (`common/src/generated/resources`, untracked upstream) are excluded from the text-only patch and regenerated cleanly by running `./gradlew :neoforge:runData --no-daemon` before `./gradlew :neoforge:jar --no-daemon`.

## Build and Checks
- Built via `gradle_gate.py -- ./gradlew :neoforge:runData --no-daemon` (`BUILD SUCCESSFUL`, `9466` files written: `1100` block textures, `880` item defs, `1760` blockstates, `880` recipes, `880` block loot tables, `5` block tags across all 220 materials x normal/soul/copper/redstone) followed by `gradle_gate.py -- ./gradlew :neoforge:jar --no-daemon` (`BUILD SUCCESSFUL`).
- `check_jar.py`:
  ```text
  mod more_beautiful_torches 3.1.1 | license Unlicense
    dep neoforge required [26.4,)
    dep minecraft required [26.4,26.5)
  32 classes, max major 69, 9543 entries
  OK
  ```
- Mixin targets verified against MC 26.4 patched source (`Minecraft.<init>`, `TitleScreen.init()V`).

Not tested in game.
