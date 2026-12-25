# another-furniture (Another Furniture) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/crispytwig/AnotherFurniture`
- **Branch / Starting commit:** `26.2` @ `55cb1a18cd`
- **License:** MIT (code), All Rights Reserved (`/common/src/main/resources/`, `/fabric/src/main/resources/`, `/forge/src/main/resources/`) — **code-only PR (`changes.patch.txt` excludes `common/src/main/resources/` completely)**
- **Mod ID / Version:** `another_furniture` `5.0.1`
- **Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)` (optional upstream Create compat was already commented out in branch `26.2`)
- **Artifact:** `another_furniture-neoforge-26.4-5.0.1.jar` (2,450,997+ bytes; `check_jar.py`: 71 classes, max major 69, 4286 entries -> `OK`)
- **Tested in game:** No (compiled and verified with `check_jar.py` only)
- **Removed or reduced features:**
  - `AFFurnaceFuelRegistry.register(...)` is currently a no-op because upstream `FurnaceFuelEvent.java` was already commented out on branch `26.2` (in MC 26.4 fuel values are data-driven).
  - Create compat (`CreateCompat.java`, `SeatMovementBehavior.java`, etc.) was already commented out upstream on branch `26.2`.
  - Note: because `common/src/main/resources/` is ARR, the following local resource edits present in the compiled jar are **excluded** from `changes.patch.txt` and must be applied locally when packaging:
    1. `common/src/main/resources/another_furniture.common.mixins.json`: `compatibilityLevel` `JAVA_21` -> `JAVA_25`.
    2. All 181 `common/src/main/resources/data/another_furniture/loot_table/**/*.json`: migrated from legacy `conditions`/`condition`/`functions`/`function`/`copy_name` and float `rolls` to MC 26.4 `condition`+`type`, `modifier`+`type`, `copy_components` (`include: ["minecraft:custom_name"]`), and integer `rolls`.

## Changes
- Build & metadata (`settings.gradle`, `build.gradle`, `gradle.properties`, `gradle/wrapper/gradle-wrapper.properties`, `neoforge/build.gradle`, `neoforge/src/main/resources/META-INF/neoforge.mods.toml`, `neoforge/src/main/resources/another_furniture.mixins.json`):
  - Upgraded Gradle wrapper to `9.9.4`, switched `:neoforge` from Architectury Loom to `net.neoforged.moddev` `2.0.150` targeting MC `26.4` / NeoForge `26.4.0.32-beta` / Java `25`, compiling `../common/src/main/{java,resources}` directly.
  - Updated `neoforge.mods.toml` ranges to `neoforge [26.4,)` and `minecraft [26.4,26.5)`.
- Platform & Mixins:
  - `AFRegistry.java`, `AFFurnaceFuelRegistry.java`: delegated `@ExpectPlatform` methods to `AFRegistryImpl` (dropped Architectury injectable annotations).
  - Stripped Fabric `@Environment(EnvType.CLIENT)` from `FlowerBoxRenderer`, `GrandfatherClockRenderer`, `ServiceBellButtonRenderer`, `ShelfRenderer`, `SmallShelfRenderer`, `TombstoneRenderer`, `SeatRenderer`; stripped `@PlatformOnly(PlatformOnly.FORGE)` from `FlowerBoxBlockEntity` and `ShelfBlockEntity`.
- MC / NeoForge 26.4 API migrations:
  - `AFBlocks.java`: `SoundType.*` -> `BlockSoundSets.*`, `PushReaction.DESTROY` -> `PushReaction.POPPED`.
  - 16 waterlogged blocks: `Fluids.WATER.getSource(false)` -> `Fluids.WATER.getSource()`.
  - 5 `BaseEntityBlock`s (`DrawerBlock`, `FlowerBoxBlock`, `ServiceBellBlock`, `ShelfBlock`, `SmallShelfBlock`): removed removed `simpleCodec` / `codec()` boilerplate.
  - `FlowerBoxBlockEntity.java`, `ShelfBlockEntity.java`: `getUpdateTag(HolderLookup.Provider)` -> `getUpdateTag(HolderGetter.Provider)`; `FlowerBoxBlockEntity`: `getSoundType().getBreakSound()` -> `getSounds(level).breakSound()`.
  - `FlowerBoxRenderer.java`, `ShelfRenderer.java`: `poseStack.mulPose(q)` -> `poseStack.rotateAround(q, 0f, 0f, 0f)`.
  - `ServiceBellButtonRenderer.java`: passed `state.breakProgress == null ? 0 : state.breakProgress.progress()` to `submitModelPart`.
  - `BlockInteractionEvent.java`: `player.swing(hand)` -> `player.swing(hand, SwingAnimation.DEFAULT, true)`.
  - `AFRegistryImpl.java`, `AnotherFurnitureNeoForgeClient.java`: migrated entity and block entity renderer registration to `RegisterEvent` over `ClientRegistries.{ENTITY_RENDERER, BLOCK_ENTITY_RENDERER}`.
