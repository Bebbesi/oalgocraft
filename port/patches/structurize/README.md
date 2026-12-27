# `structurize` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `structurize`
- **Version**: `26.4-1.0.840-port26.4`
- **JAR**: `structurize-neoforge-26.4-1.0.840-port26.4.jar` (`1057013` B, SHA-256 `C80C852367D63FA9D995A6D96D46176158365741B4D9E2B3040B991107070E64`)
- **Owning Suite**: `Decor-Furniture-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# structurize (`ldtteam/Structurize`) — MC 26.4 / NeoForge Port

- **Slug:** `structurize`
- **Upstream repository:** `https://github.com/ldtteam/Structurize`
- **Branch / commit:** `version/1.21` @ `4748f223d18165a0f39dba9675daa062fff34137` (`further fixes (#864)`)
- **Official MC 26.4 release:** None found on CurseForge (latest 1.21.1: `structurize-1.0.840-1.21.1.jar`) or Modrinth.
- **License:** `GPL-3.0` (upstream `LICENSE` is GNU General Public License Version 3; `neoforge.mods.toml` lists `GPL 3.0`)
- **Mod id / version:** `structurize` / `26.4-1.0.840-port26.4`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.0`, Java `25`
- **Dependencies:**
  - `neoforge` required `[26.4,)`
  - `minecraft` required `[26.4,26.5)`
  - `blockui` required `[26.4,)` (built against `blockui-neoforge-26.4-0.0.1.jar`)
  - `domum_ornamentum` required `[1.0.0-mc26.4,)` (built against `domum_ornamentum-neoforge-26.4-1.0.0-mc26.4.jar`; Maven version ordering places `1.0.0-mc26.4 < 1.0.0`, so `[1.0.0-mc26.4,)` matches PR #1039 as well as future releases)
- **Built jar:** `structurize-neoforge-26.4-1.0.840-port26.4.jar` (`1057623` bytes, SHA-256 `d01d3d71f6759f555f96177dc26148882849f3b52612d97a3488e7b1e021c276`)
- **Diff patch:** [changes.patch.txt](changes.patch.txt) (`115` files changed, `2307` insertions, `3111` deletions; `430717` bytes, `9191` lines)

## Changes

### Build, Metadata & Access Transformers
- `build.gradle`, `gradle.properties`, `gradle/wrapper/gradle-wrapper.properties`: standalone ModDevGradle `2.0.150`, Java `25`, Gradle `9.4.0`, NeoForge `26.4.0.32-beta`, optional `flatDir` from `portedLibsDir` / `PORTED_LIBS_DIR` environment variable (no hardcoded local paths).
- `src/main/resources/META-INF/neoforge.mods.toml`: updated `blockui` (`[26.4,)`) and `domum_ornamentum` (`[1.0.0-mc26.4,)`) dependency ranges, and added explicit `[[accessTransformers]] file="META-INF/accesstransformer.cfg"` for FML 13 runtime application.
- `src/main/resources/META-INF/accesstransformer.cfg`: removed obsolete GL/worldgen entries (`RenderStateShard.setupState`, `GlStateManager*`, `NoiseBasedChunkGenerator.createNoiseChunk`, `SurfaceRules*`), exposed `ChunkPalettedStorageFix$MappingConstants`, `FLOWER_POT_MAP`, and `NOTE_BLOCK_MAP`, and updated `Frustum.cubeInFrustum(DDDDDD)I`.

### Vulkan-Native Rendering & Client (0 OpenGL/GLFW/Fabric)
- Removed legacy OpenGL/custom model loader classes (`ChunkOffsetBufferBuilderWrapper`, `OverlaidBakedModel`, `OverlaidGeometry`, `OverlaidModelLoader`) and unused legacy GLSL shader `src/main/resources/assets/structurize/shaders/alpha.frag`.
- Added `client/RecordedMesh.java` (CPU vertex recorder with optional alpha modulation) and `client/RenderFluidBlock.java` (`FluidModel` + `QuadBakingVertexConsumer`).
- Rewrote `BlueprintHandler`, `BlueprintRenderer` (uses `RecordedMesh` + `SubmitCustomGeometryEvent` + `EntityRenderDispatcher.extractEntity/submit` + `BlockEntityRenderDispatcher.tryExtractRenderState/submit`), `TagSubstitutionRenderer` (BER + `SpecialModelRenderer<CapturedBlock>` + `Unbaked`), `WorldRenderMacros` (`SubmitCustomGeometryEvent` + `RenderTypes.debugQuads()/debugFilledBox()/lines()` + `submitText`), `WorldRenderContext`, `ClientItemStackTooltip`, `ModKeyMappings` (`InputConstants.KEY_*`, `Type.KEYBOARD`, `KeyMapping.Category`, `mc.gui.screen()`), `ClientEventSubscriber` (`RenderHudLayerEvent.Pre` + `VanillaHudLayers`), and `ClientLifecycleSubscriber` (`AddClientReloadListenersEvent` + `RegisterEvent` for `ClientRegistries.BLOCK_ENTITY_RENDERER` and `ClientRegistries.SPECIAL_MODEL_RENDERER_TYPE`).

### Core, Transfer API, Commands, Storage & Data
- Migrated `ResourceLocation` to `Identifier` (preserving `OutOfJarResourceLocation` from `blockui`), replaced removed `net.minecraft.util.Tuple` with local `util/Tuple.java`, moved `ModelData` imports to `net.neoforged.neoforge.model.data.ModelData`, replaced `Mth.clamp` with `Math.clamp`, and updated `DataVersion` to include `v26_4(5136, "26.4", UPCOMING)`.
- Migrated inventory handling (`ItemStackUtils`, `InventoryUtils`, `IStructureHandler`, `CreativeStructureHandler`) from `IItemHandler` to `ResourceHandler<ItemResource>` + `Transaction` + `VanillaContainerWrapper.of`.
- Updated block/item/entity/NBT APIs: `BlockSoundSets.WOOD`, `EnumProperty<Direction>`, `SpeleothemThickness`, `Blocks.FARMLAND`/`Blocks.DIRT_PATH`, `ItemTags.BEDS`, `Item.BY_BLOCK`, `BucketItem.getContent()`, `LiquidBlockContainer.canPlaceLiquid(..., FluidState)`, `Item.canDestroyBlock(...)` (replacing `canAttackBlock`), `ItemStackTemplate` `getCraftingRemainder`, `EntitySpawnReason.LOAD`, `TagValueInput`/`TagValueOutput`, `ValueInput`/`ValueOutput`, `snapTo`, `DeferredRegister.createDataComponents`, `ByteBufCodecs.idMapper`, `LevelRenderer.invalidateCompiledGeometry`, `mc.isLocalServer()`, `getGameProfile().name()`, `player.sendSystemMessage`, and `player.playSound`.
- Updated commands (`PasteCommand`, `PasteFolderCommand`, `ScanCommand`, `UpdateSchematicPackCommand`, `UpdateSchematicsCommand`): `NameAndId`, `source.getServer().registryAccess()`, `PermissionSet.ALL_PERMISSIONS`, and `StringArgumentType.word()` with Brigadier suggestions replacing removed `EnumArgument`.
- Replaced removed `IModFile.findResource` in `ClientStructurePackLoader` and `ServerStructurePackLoader` with `StructurePacks.resolveModBlueprintDir`, using `getContents().getContentRoots()` and retained jar `FileSystem` instances (handles dev directories, production JARs, and Windows path separators cleanly).

### Assets & Data JSONs
- Moved `data/structurize/tags/blocks/null_placement.json` to `data/structurize/tags/block/null_placement.json` and `src/main/generated/resources/data/structurize/loot_tables/blocks/blocktagsubstitution.json` to `src/main/resources/data/structurize/loot_table/blocks/blocktagsubstitution.json`.
- Migrated all 6 recipes in `src/main/resources/data/structurize/recipe/*.json` to MC 26.4 string-ingredient format (`#tag` / `mod:item`).
- Added 9 MC 26.4 client item definitions in `src/main/resources/assets/structurize/items/*.json` (8 `minecraft:model` plus `blocktagsubstitution.json` using `minecraft:special` with `structurize:tag_substitution`) and simplified `models/block/blocktagsubstitution.json`.

## Removed / Degraded / Deferred Items
- `src/main/java/com/ldtteam/structurize/datagen/**` is excluded from `sourceSets.main.java` and `LifecycleSubscriber.onDatagen` was removed; all 6 generated tag JSONs are already checked into `src/datagen/generated/structurize` and packaged as resources.
- `BlockUtils.getWorldgenBlock` was simplified after MC 26.4 replaced `SurfaceRules` with density-volume `MaterialRule`: on `NoiseBasedChunkGenerator` worlds it returns the existing solid non-fluid block at the position or falls back to `Blocks.STONE.defaultBlockState()`. Unused inner class `OurWorldGenRegion` was removed.
- `ItemScanTool.onCommandBlockCopy` and `onCommandBlockPaste` parse `/structurize scan ...` command tokens directly (including quoted filenames and `~` relative coordinates) because MC 26.4 removed `Commands.getDispatcher()`; `ItemScanTool.onTeleport` runs via `Commands.performPrefixedCommand`.
- `BlockTagSubstitution` item rendering uses `SpecialModelRenderer` (`structurize:tag_substitution`) instead of the removed custom `OverlaidModelLoader` / `OverlaidBakedModel`.
- `WindowShapeTool` and `WindowTagTool` keep deprecated-for-removal `onKeyTyped(char, int)` overrides (4 compiler warnings; compiles cleanly).
- `pack.mcmeta` is absent in upstream `src/main/resources` (unchanged).

## Build & Checks
- `gradlew.bat build --no-daemon` (via `gradle_gate.py`): `BUILD SUCCESSFUL` (4 deprecation warnings only).
- Unit test inside FML 13.0.0 (`:test`, loaded with `blockui 26.4-0.0.1` and `domum_ornamentum 1.0.0-mc26.4`): `RotationMirrorTest.testCalcDifferenceTowards` passed (`1` test, `0` skipped, `0` failures, `0` errors).
- `check_jar.py`: `OK` (`262 classes, max major 69, 697 entries`; `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `blockui [26.4,)`, `domum_ornamentum [1.0.0-mc26.4,)`; license `GPL 3.0`).
- Bytecode scan across all 262 `.class` files: 0 OpenGL, GLFW, `GlStateManager`, `RenderSystem`, `ShaderInstance`, Blaze3D `VertexBuffer`, or Fabric API references (the substring `VertexBuffer` appears solely in Structurize's private method `BlueprintRenderer.clearVertexBuffers()`).
- Patch hygiene: UTF-8 no BOM, LF line endings with trailing LF, 0 binary diffs, 0 local paths, `git apply --reverse --check` exited `0`.

Not tested in game.
