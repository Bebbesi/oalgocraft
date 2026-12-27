# Create Aeronautics: Toolgun (`create_aeronautics_toolgun`) — MC 26.4 / NeoForge 26.4.0.32-beta / Vulkan Port

Ported `create-aeronautics-toolgun` from `sources/create-aeronautics-toolgun/repo/` (commit `b706488`, `mod_version=0.3.9`) to Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11` (`Create-Suite-26.4.jar`), Sable `2.0.7`, Create-Aeronautics/Simulated/Offroad `1.3.2`, Java `25` (`--release 25`, bytecode major `69`), native Vulkan, and SDL3.

## Artifact
- **JAR**: `out\jars\create_aeronautics_toolgun-26.4-0.3.9.jar`
- **Size**: `1,889,309` bytes
- **Classes**: `514` (bytecode major `69..69` / Java 25)
- **SHA-256**: `7A1F24BD99F6F15FB5CC15498CC9FE39540D3060F2C5C07AB10A17B171C5551F`
- **Note on `0.3.9` vs `0.4.0` JAR**: `sources/create-aeronautics-toolgun/jars/create_aeronautics_toolgun-0.4.0.jar` reports `version="0.4.0"` and ships `LICENSE`, while the git repo at `b706488` has `mod_version=0.3.9` in `gradle.properties`. Class/resource comparison confirmed **all 348 top-level classes** (345 `.java` files + 3 package-private types `VModBlock`, `VModShip`, `VModShipInfo` in `VModSchematic.java`) and **all asset/data resources match identically**.

## Verification
- `gradlew.bat build --no-daemon --console=plain`: `BUILD SUCCESSFUL` (0 errors, `--release 25`, `max_major=69`).
- `python toolchain/verify_jar.py out/jars/create_aeronautics_toolgun-26.4-0.3.9.jar --base-mods C:\oalgo_v3_test\game\mods`:
  - **`[PASS]`**: `514 classes, max_major=69, errors=0, warnings=0`
  - **Bytecode link check**: `0` unexpected link errors (all `481` entries reported by `check_jar_links.py` are `sable` / `aeronautics` / `simulated` / `offroad` / `veil` references, which are absent from `base_mods`).
  - **Forbidden GL/GLFW/GSM scan**: `0` hits (`org/lwjgl/opengl/`, `org/lwjgl/opengles/`, `org/lwjgl/glfw/`, `GlStateManager`, `blaze3d/opengl/`).
  - **Strict JSON scan**: `0` bad `.json`/`.mcmeta` files (UTF-8 BOMs stripped from 5 files).
  - **No `dev/oalgocraft/port` classes**, **no stale mixins/refmaps**.

## Key Changes
1. **Build & Metadata**:
   - Ported onto `port_template` (ModDevGradle `2.0.150`, Java 25, `org.gradle.daemon=false`, `-Xmx3G`, `compileOnly files(...)` against `work/aero-deps/*`, `Create-Suite-26.4.jar`, `JEI-Suite-26.4.jar`, `Registrate-MC26.4-1.6.0+nknown.jar`, `sable-companion-common-1.21.1-1.6.0.jar`).
   - Normalized `src/main/templates/META-INF/neoforge.mods.toml` (`modLoader="javafml"`, `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `modId="create_aeronautics_toolgun"`, `version="0.3.9"`).
   - Added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
2. **Optional Compat & Mixin Cleanup**:
   - Excluded optional classes referencing absent mods `dev.rew1nd.sableschematicapi` (`DockingMapper`, `FireControlBlueprintCompat`, `SableBlueprintApiCompatImpl`) and `dev.silvergold.simulatedcoasters` (`CoastersRuntimeBridge`); kept `ModList.get().isLoaded(...)` guards returning safe empty/no-op values in `SableBlueprintApiCompat` and `CoastersBlueprintCompat`.
   - Dropped `create_aeronautics_toolgun.mixins.json` and the 6 `@Pseudo` mixins: `RapierVoxelColliderBakeryMixin` + `PhysicsColliderBlockGetterAccess` (verified via `javap` that `sable-neoforge-26.4-2.0.7.jar` already includes the `PhysicsColliderBlockGetter.setup(state)` fix upstream), 3 `coasters` mixins, and `letitwalk` `WalkerCoreBlockEntityMixin` (absent mods; MC 26.4 replaced `read(CompoundTag, ...)` with `ValueInput`).
3. **MC 26.4 / NeoForge 26.4 Core API Migration**:
   - Added `com.enxv.aeronauticsstructuretool.util.TagCompat` preserving MC 1.21.1 NBT layout (UUID `int[4]` via `UUIDUtil`, `contains(tag, k, type)`, `TAG_ANY_NUMERIC=99`, `getList(tag, k, type)`, `getElementType(list)`, `getIntArray`/`getLongArray`/`getByteArray`, `writeBlockPos`/`readBlockPos`).
   - Bulk-migrated `ResourceLocation` -> `Identifier`, `.dimension().location()` -> `.identifier()`, `Mth.clamp` -> `Math.clamp`, `CompoundTag` `Optional` getters -> `*Or(...)`/`getCompoundOrEmpty(...)`/`keySet()`, `ChunkPos` record accessors (`containing`/`unpack`/`pack`/`x()`/`z()`), `level.isClientSide()`, `serverLevel()` -> `level()`, `getMinBuildHeight()` -> `getMinY()`, `getMinSection()` -> `getMinSectionY()`, `displayClientMessage` -> `sendOverlayMessage`/`sendSystemMessage`, `GameProfile#name()`, `Registry#getValue()`, `LongTag#longValue()`, `EntityType#create(level, EntitySpawnReason.LOAD)`, `PermissionSet`/`Permissions`, `CustomModelData` 4-list record, `ItemUseAnimation`, `InteractionResult`, `ModConfig.Type.SYNCED`, `FMLEnvironment.getDist()`, `ClientPacketDistributor.sendToServer`, `net.createmod.catnip.api.client.lang.FontHelper`.
   - Migrated `BlueprintInventoryMaterialCapture` & `PortableStructurePrinterInventory` to NeoForge 26.4 `ResourceHandler<ItemResource>` + `Capabilities.Item.BLOCK` + `Transaction.openRoot()` + `ItemStack.CODEC`.
   - Migrated `PortableStructurePrinterBlock` (`useItemOn`, `affectNeighborsAfterRemoval`, 1-arg `propagatesSkylightDown`, `MapCodec.unit`), `PortableStructurePrinterBlockEntity` (`ValueOutput`/`ValueInput` + `CompoundTag.CODEC` + `ItemStack.CODEC`), `ConstraintSavedData`/`RepairIdSavedData`/`PrinterSettingsSavedData` (`SavedDataType` + `CompoundTag.CODEC`), `ModBlockEntities` (`new BlockEntityType<>(...)`), and `ClientHooks` (`DependentDeferredRegister.createBlockEntityRenderers`, `RenderHudEvent.Post`).
4. **Vulkan / SDL3 Client Migration (`client/**`)**:
   - Zero `org.lwjgl.glfw.GLFW` (`ClientToolInputController`, `MagneticGunClientController` migrated to `InputConstants` + `KeyMapping.Category` + `minecraft.hasControlDown()` + `Inventory#getSelectedSlot/setSelectedSlot`).
   - All 14 `client/screen/**` files migrated to `GuiGraphicsExtractor` (`Matrix3x2fStack`, `text`/`centeredText`/`textWithWordWrap`, `0xFF` alpha text colors, `isVisible()`/`setVisible()`, `isHovered() || isFocused()`, `minecraft.gui.screen()`/`setScreen()`, SDL3 `MouseButtonEvent` 1-based `isLeftMouse()`/`isRightMouse()`, `KeyEvent`, `CharacterEvent`).
   - All 11 `client/render/**` files migrated off GL/`ShaderInstance`/`VertexBuffer`/`RegisterShadersEvent`/`MultiBufferSource`/`BEWLR`/`ModelResourceLocation`/`RenderGuiEvent`: `ClientToolOverlayRenderer` & `ContainerCaptureHud` use `RenderHudEvent.Post` + `GuiGraphicsExtractor`; `PortableStructurePrinterBlockEntityRenderer` uses `BlockEntityRenderer<BE, PrinterRenderState>` + `SubmitNodeCollector`; `SimpleWeldGhostRenderer` clears `failedLevel` cleanly (no `ClientLevel` leaks).
5. **Resource Normalization**:
   - Stripped UTF-8 BOMs from 5 JSON files (`en_us.json`, `zh_cn.json`, `container_group1..3.json`).
   - Flattened all 3 recipe JSONs (`magnetic_gun`, `portable_structure_container`, `survival_structure_tool`) to MC 26.4 flat string ingredients.
   - Generated MC 26.4 item definitions under `assets/create_aeronautics_toolgun/items/*.json` for all 6 registered items (`structure_tool`, `survival_structure_tool`, `magnetic_gun`, `creative_magnetic_gun`, `portable_structure_container`, `disposable_vehicle_container`).

## Caveats
- **Vulkan Preview Stubs**: Raw OpenGL/custom-shader world & GUI previews (`SaveSelectionPreviewRenderer`, `SimpleWeldGhostRenderer` mesh draw, `ClientPlacementPreviewMesh`, `ClientBeamRenderer` world draw, `StructurePreviewRenderCache`/`StructurePreviewRenderer`) are clean Vulkan-safe no-ops pending native MC 26.4 `RenderPipeline` / `PictureInPictureRenderer` ports. Item definitions render their static `*_body` / `*_group1` models; printer BE renders container item + containment core cubes + particle bursts via `SubmitNodeCollector`.
- **Excluded Optional Compat**: `sable_schematic_api` (`DockingMapper`, `FireControlBlueprintCompat`, `SableBlueprintApiCompatImpl`) and `simulatedcoasters` (`CoastersRuntimeBridge`) + `letitwalk` mixin are disabled/excluded because those mods are not in the MC 26.4 stack.
- Not yet live-booted in Gate 3/4.
