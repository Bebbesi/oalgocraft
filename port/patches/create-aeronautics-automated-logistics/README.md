# Create Aeronautics: Automated Logistics 0.7.0 — MC 26.4 / NeoForge 26.4.0.32-beta / Vulkan Port

Ported `create-aeronautics-automated-logistics` (`modId: create_aeronautics_automated_logistics`, version `0.7.0`, 253 upstream Java files excluding `src/test`) from MC 1.21.1 / NeoForge 21.1.229 to MC 26.4 / NeoForge 26.4.0.32-beta / Create `6.0.11` (`Create-Suite-26.4.jar`) / Sable `2.0.7` / Create-Aeronautics `1.3.2` / Java 25 (`--release 25`, bytecode major `69`) / Native Vulkan.

## Artifact
- **JAR**: `out\jars\create_aeronautics_automated_logistics-26.4-0.7.0.jar`
- **Size**: `1,745,393` bytes
- **Classes**: `453` (`max_major=69`)
- **SHA-256**: `6F33D207DC79C8B8373ADD091485E626A3D72F841C207A0A7D294256F2796EE4`
- **Workspace**: `work\aero-bb-create-aeronautics-automated-logistics\`

## Verification Summary
- **`toolchain\verify_jar.py`**:
  - `[PASS] create_aeronautics_automated_logistics-26.4-0.7.0.jar: 453 classes, max_major=69, errors=0, warnings=0`
  - `check_jar_links.py`: `178` expected link lines against external Aero/optional JARs (`sable`, `simulated`, `aeronautics`, `ftbteams`, `journeymap`, `jade`), **`0` unexpected link errors**.
- **Bytecode graphics scan (all 453 classes)**: **`0`** hits for `org/lwjgl/opengl`, `org/lwjgl/opengles`, `org/lwjgl/glfw`, `GlStateManager`, `blaze3d/opengl`, or `RenderSystem`.
- **Mixin audit**: All 6 client-only aeronautics mixins (`BasePropellerBlockEntityMixin`, `HotAirBurnerBlockEntityMixin`, `MechanicalBearingBlockEntityMixin`, `PropellerBearingBlockEntityMixin`, `SmartPropellerBlockEntityMixin`, `SteamVentBlockEntityMixin`) verified via `javap` against live `aeronautics-neoforge-26.4-1.3.2.jar` and `Create-Suite-26.4.jar`; `compatibilityLevel` updated to `JAVA_25`, no stale refmap. Absent `simurail` mixin config and `PhysicsBogeyBlockEntityMixin` removed.

## Key Port Changes
1. **Build & Metadata**:
   - Rebuilt on `port_template\` (ModDevGradle `2.0.150`, Gradle `9.9.4`, Temurin JDK 25, `--release 25`, `org.gradle.daemon=false`, `-Xmx3G`).
   - Wired `compileOnly` against `work\aero-deps\*`, `C:\oalgo_v3_test\game\mods\{Create-Suite,JEI-Suite,FTB-Suite,Jade,journeymap,AE2-Suite,Mekanism-Suite,Sophisticated-Suite}`, `toolchain\nested_libs\{Registrate,sable-companion,conditional-mixin,mixinextras}`, and extracted `libs\journeymap-api-neoforge-26.4-2.0.0.jar`.
   - Normalized `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.10,)"`, `aeronautics_bundled="[1.3.0,)"`), added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`), flattened all 4 crafting recipes, and added `assets/create_aeronautics_automated_logistics/items/*.json` for all 6 items.
2. **Core MC 26.4 & NeoForge 26.4 Migrations**:
   - `ResourceLocation` → `Identifier`, `DirectionProperty` → `EnumProperty<Direction>`, `ResourceKey.location()` → `.identifier()`, `Level.isClientSide` → `.isClientSide()`, `ServerPlayer.serverLevel()` → `.level()`, `ServerPlayer.server` → `.level().getServer()`, `ServerPlayer.hasPermissions(2)` → `permissions().hasPermission(Permissions.COMMANDS_GAMEMASTER)`, `FastColor.ARGB32` → `ARGB`, `Mth.clamp` → `Math.clamp`, `ChunkPos.x/z` → `.x()/.z()`, `new ChunkPos(BlockPos)` → `ChunkPos.containing(BlockPos)`, `Entity.hasImpulse/hurtMarked` → `needsSync`, `ServerLevel.getDayTime()` → `clockManager().getInstance(WorldClocks.OVERWORLD).totalTicks()`, `Minecraft.screen` → `gui.screen()`, `Minecraft.getToasts()` → `gui.toastManager()`, `ModConfig.Type.COMMON` → `LOCAL`.
   - Added `util/NbtCompat.java` (UUID string codec + `BlockPos` `IntArrayTag`/`CompoundTag` helpers) and `util/MenuOpenCompat.java` (`IMenuProviderExtension#writeClientSideData` wrapper replacing removed 2-arg `ServerPlayer.openMenu`).
   - Migrated all 8 `SavedData` classes to `SavedDataType` + `CompoundTag.CODEC.xmap(...)`.
   - Wrapped all 5 `BlockEntity` classes (`AirshipStation`, `ShipTransponder`, `AdvancedTransponder`, `DriveModule`, `LogisticsTerminal`) to `saveAdditional(ValueOutput)` / `loadAdditional(ValueInput)` via `CompoundTag.CODEC`.
   - Migrated `ModBlocks` to `BLOCKS.registerBlock(...)` + `BlockSoundSets.METAL`, `ModBlockEntities` to `new BlockEntityType<>(...)`, `Block.onRemove` cleanup into `BlockEntity.preRemoveSideEffects`, `DriveModuleBlock.updateShape` to MC 26.4 8-arg signature, `Slot` constructors to include `Slot.Section`.
   - Migrated `CargoCapabilityAccess` and `LinkedCargoSnapshot` to NeoForge 26.4 `Capabilities.Item.BLOCK` / `Capabilities.Fluid.BLOCK` + `ResourceHandler<ItemResource/FluidResource>` + `Transaction.openRoot()`.
   - Updated `DockLinkLifecycleService` from removed `BlockEvent.BreakEvent` to `BlockDropsEvent`.
   - Updated `LogisticsBlockItem` to `TooltipDisplay` + `Consumer<Component>` and `net.createmod.catnip.api.client.lang.FontHelper`.
   - Updated `CreateAeronauticsAutomatedLogisticsClient` to `DependentDeferredRegister.createMenuScreens`, `RenderHudEvent.Post`, `RenderLevelStageEvent.AfterTranslucentParticles`, and `net.createmod.ponder.api.client.PonderIndex`.
   - Migrated all Catnip/Ponder imports to `net.createmod.catnip.api.*` and `net.createmod.ponder.api.client.*`, `CFluidType.fluid` → `type.fluid()`, `BuiltInRegistries.BLOCK.get` → `.getValue`.
3. **GUI / SDL3 / Vulkan Zero-GL Migrations**:
   - Migrated all screens/widgets/overlays (`AirshipScheduleScreen`, `AirshipStationScreen`, `ShipTransponderScreen`, `DriveModuleScreen`, `LogisticsTerminalScreen`, `ClippedEditBox`, `TransponderReopenHoldingScreen`, `MiniIconButton`, `AtlasIcon`, `ListDropdown`, `MapMarkerRenderUtil`, `LinkPromptOverlayRenderer`, `MenuActionBarClientState`) to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, 2D `Matrix3x2fStack`, `extractBackground`/`extractRenderState`/`extractLabels`/`extractWidgetRenderState`, `MouseButtonEvent` (1-based SDL3 `isLeftMouse()`/`isRightMouse()`), `KeyEvent`, `CharacterEvent`, `InputConstants` (zero `org.lwjgl.glfw.GLFW`), `ClientPacketDistributor.sendToServer`, and `0xFF` alpha text colors.
4. **Optional Compatibility Handling**:
   - **Kept native**: `FTB Teams` (`FTB-Suite-26.4.jar`), `Jade` (`Jade-mc26.4-NeoForge-26.4.1.jar`), `JourneyMap` (`journeymap-neoforge-26.4-6.0.12.jar` + extracted `journeymap-api-neoforge-26.4-2.0.0.jar`, `Context` import updated to `journeymap.api.v2.common.Context`).
   - **Guarded/excluded absent mods**: Removed `create_aeronautics_automated_logistics.simurail.mixins.json` + `PhysicsBogeyBlockEntityMixin` (`simurail` absent), removed `XaeroMinimapShipMapCompat` (`xaerominimap` absent; `XaeroWorldMapShipMapCompat` retained via pure reflection), stubbed `FtbChunksShipMapCompat` and removed `FtbChunksShipMapBridge` / `FtbChunksLargeMapOverlayRenderer` (`ftbchunks` absent in `FTB-Suite-26.4.jar`).

## Caveats
- `LogisticsTerminalTopPreviewRenderer` is currently a safe no-op on MC 26.4 Vulkan because `RenderLevelStageEvent.AfterTranslucentParticles` no longer exposes a legacy immediate-mode `MultiBufferSource` (terminal UI screen and world blocks function normally).
- `sable` overlaps Mixin targets with `VS2-Suite-26.4.jar` and marks `scalablelux` incompatible — run in **Profile A** (without `VS2-Suite` and `ScalableLux`).
