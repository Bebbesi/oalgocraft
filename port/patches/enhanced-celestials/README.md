# Enhanced Celestials: MC 26.4 port

- **Slug:** `enhanced-celestials`
- **Upstream repository:** `https://github.com/CorgiTaco-MC/Enhanced-Celestials`
- **Branch / commit:** `1.21.X` @ `02dfc2f3441274d742d6ccdd1253899ee97acd01`
- **Licence (LICENSE file at that commit):** `LGPL-3.0-only` (`LICENSE`)
- **Mod id / version:** `enhancedcelestials` / `6.0.2.6+26.4`
- **Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `corgilib [9.0.0,)`, `dataanchor [6.0.0,)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java 25
- **Built jar:** `Enhanced-Celestials-neoforge-26.4-6.0.2.6+26.4.jar` (`1532822` bytes, SHA-256 `34ed6574e3a429e795ff73dd6ff3fc8de02feee3aae904ca6a3bbf96ebf7bea1`)

## Changes

- Build & metadata:
  - Migrated `NeoForge` from Architectury Loom / Shadow / ModPublisher to standalone `net.neoforged.moddev:2.0.150` + Gradle `9.9.4` + Java `25`, compiling `Common/src/main/java` and bundling `Common/src/main/resources` + `Common/src/main/generated/resources` directly (excluding `architectury.common.json`, `enhancedcelestials.accesswidener`, and `datagen/**`).
  - Wired `corgilib` and `dataanchor` via property-driven `fileTree` (`-PportedLibsDir`, defaulting to `libs/`), avoiding hardcoded paths.
  - Converted `enhancedcelestials.accesswidener` to `NeoForge/src/main/resources/META-INF/accesstransformer.cfg` (dropping the 2 removed `BuiltInRegistries` entries and renaming `MobSpawnSettings.spawners` to `spawnsByCategory`).
  - Added `META-INF/services/` files directly for `IPlatformHelper` and `RegistrationService` (dropping `auto-service`).
  - Updated `neoforge.mods.toml` (`license = "LGPL-3.0-only"`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `corgilib [9.0.0,)`, `dataanchor [6.0.0,)`), `pack.mcmeta` (`pack_format: 104`), and `enhancedcelestials.mixins.json` (`compatibilityLevel: "JAVA_25"`).
- Rendering (Vulkan-native, zero OpenGL/GLFW/`GlStateManager`):
  - Replaced `MixinWorldRenderer` (`RenderSystem.setShaderColor`/`setShaderTexture`) with `MixinSkyRenderer` targeting `SkyRenderer.renderMoon`: scales moon via `@ModifyArg` on `applyCelestialBodyTransform`, tints moon via `@ModifyArg` on `DynamicGpuData.writeTransform`, and supports custom moon texture sheets via `RenderPass` + `RenderPipelines.sky(SkyElement.CELESTIAL)` + `TextureManager.getTexture(...)` using vanilla `MoonPhase` quad winding.
  - Replaced `MixinLightMapTexture` (`LocalCapture` on `LightTexture.updateLightTexture`) with `MixinLightmapRenderStateExtractor` targeting `LightmapRenderStateExtractor.extract` to tint `LightmapRenderState.skyLightColor`.
  - Updated `ECWorldRenderer.eventLightMap` to derive sky darkening from MC 26.4 `Level.getSkyDarken()` (`int` 0..11) and `Math.clamp`.
  - Updated `EC2AnnouncementScreen` and `EC2LinksScreen` to `GuiGraphicsExtractor`, `extractRenderState`/`extractBackground`, `MultiLineLabel.visitLines`, `ConfirmLinkScreen.confirmLink`, and `minecraft.gui.setScreen(...)`; updated `EC2AnnouncementTrigger` to `minecraft.gui.screen()` / `minecraft.gui.setScreen(...)`.
- MC 26.4 & NeoForge 26.4 API updates:
  - Replaced `ResourceLocation` with `Identifier`, `ResourceKey.location()` with `.identifier()`, `level.isClientSide` with `.isClientSide()`, `isDay()`/`isNight()` with `isBrightOutside()`/`isDarkOutside()`, `getDayTime()` with `getOverworldClockTime()`, `setDayTime(...)` with `ServerClockManager.setTotalTicks(...)`, `registryOrThrow`/`getHolderOrThrow`/`getTag` with `lookupOrThrow`/`getOrThrow`/`get`, `displayClientMessage` with `sendOverlayMessage`/`sendSystemMessage`, `tag.getLong` with `tag.getLongOr(..., -1L)`, `ClickEvent` codec with `ClickEvent.CODEC`, `ResourceOrTagKeyArgument` with `ResourceOrTagArgument`, and `FMLLoader.isProduction()` with null-checked `FMLLoader.getCurrentOrNull()`.
  - Updated `ECModBusEventsHandler`, `EnhancedCelestialsNeoForge`, and `NeoForgeRegistrationService` to `NewDatapackRegistryEvent.worldRegistry(...)`, `DeferredRegister.create(registry.key(), ...)`, explicit `bus.addListener(...)` / `@Mod(dist = Dist.CLIENT)` (replacing removed `EventBusSubscriber` bus enum), and `RegisterCommandsEvent` with `Commands.hasPermission(new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER))` (replacing removed `server.MixinCommands`).
  - Updated mixins: `MixinWorldEntitySpawner` (`mobsAt` 5-arg signature + `WeightedList` + `MobSpawnSettings.getMobsToSpawn`; removed hook on deleted `NaturalSpawner.getRoughBiome`), `MixinEntityDensityManager` (`canSpawnForCategoryGlobal`), `MixinSlimeEntity` (`cubemob.Slime`, `EntitySpawnReason`, `serverLevel.getMoonBrightness(pos)`), `MixinBlock` (explicit `popResource(Level, BlockPos, ItemStack)`), `MixinLivingEntity` (`sendOverlayMessage`), `EnchantmentMenuMixin` (`lambda$slotsChanged$0`), `AnvilMenuMixin` (`ItemCombinerMenuSlotDefinition` ctor param), `MixinClientPlayer` (`LocalPlayer.<init>` 9-arg signature), and `MixinClientWorld` (dropped `extends Level`).
- Data JSON migrations:
  - Renamed `"spawners"` to `"spawns_by_category"` in all 8 `data/enhancedcelestials/enhancedcelestials/lunar/event/*.json` files to match MC 26.4 `MobSpawnSettings.CODEC`.
  - Converted float-typed integer bounds (`1.0` -> `1`, etc.) in `minecraft:uniform` `count` and `levels` providers across 15 `data/enhancedcelestials/append_loot_tables/minecraft/chests/*.json` files to match MC 26.4 `ints.ConstantValue.INLINE_CODEC` (`Codec.INT`).

## Removed or degraded

- `MixinWorldEntitySpawner.useLunarSpawner(BlockPos, ChunkAccess, ...)` targeting `NaturalSpawner.getRoughBiome` was removed because `NaturalSpawner.getRoughBiome` no longer exists in MC 26.4; lunar mob spawning overrides still run via `NaturalSpawner.mobsAt` + `getRandomPosWithin` + `LocalMobCapCalculator` + `NaturalSpawner.SpawnState.canSpawnForCategoryGlobal`.
- `NaturalSpawner.SpawnState.canSpawnForCategoryLocal` is delegated to `LocalMobCapCalculator.canSpawn`, which `MixinLocalMobCapCalculator` already overrides.

## Build and checks

- Built with `gradlew.bat :NeoForge:jar --no-daemon` against `Corgilib-NeoForge-26.4-9.0.0.1.jar` and `dataanchor-neoforge-26.4-6.0.0.2.jar` (`BUILD SUCCESSFUL`).
- `check_jar.py`: `OK` (`72 classes, max major 69, 165 entries`, `0` OpenGL/GLFW/`GlStateManager`/Fabric references, valid JSON and `neoforge.mods.toml`, AT present, `accesswidener`/`architectury`/`datagen` excluded).
- Verified mixin target method/field signatures statically via `javap` against MC 26.4.
- `changes.patch.txt`: `git apply --reverse --check` passed (UTF-8 no BOM, LF, no binaries, no local paths).
- Not tested in game.
