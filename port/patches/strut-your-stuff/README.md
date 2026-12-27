# Strut Your Stuff (`strut-your-stuff`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **JAR**: `out/jars/struts-1.3.1-mc26.4.jar`
- **Mod ID / Version**: `struts` / `1.3.1-mc26.4`
- **SHA-256**: `251DF5835E71D2A56816163410350772613486E7AAAE03F1B77498F7E0562DEC`
- **Source**: `sources/strut-your-stuff/decompiled/` (`struts-1.3.1.jar`)
- **Java / Bytecode**: Java 25 (`--release 25`, max class major `69`)
- **Verifier**: `verify_jar.py` -> **PASS** (79 classes, 0 errors, 0 warnings, 0 new link problems, strict JSON/mcmeta valid)
- **Downstream unblocked**: `create-bits-n-bobs`, `create-more-girder`

## Key Changes
1. **Metadata & Mixins**:
   - Updated `META-INF/neoforge.mods.toml`: `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, optional `create="[6.0.11,)"`.
   - Updated `pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`.
   - Updated `struts.mixins.json`: `compatibilityLevel: "JAVA_25"`, removed obsolete `StrutRenderSystemAccessor` (raw `RenderSystem.shaderLightDirections` field accessor removed on Vulkan).
2. **Vulkan / Flywheel / Rendering**:
   - `DiffuseHelper`: uses world-space normalized light vectors directly instead of `StrutRenderSystemAccessor`.
   - `StrutBlockEntityRenderer`: migrated to MC 26.4 `BlockEntityRenderer<StrutBlockEntity, BlockEntityRenderState>` (`StrutFlywheelVisual` handles Vulkan rendering).
   - `FlywheelMeshBuilder`: uses `BakedQuadHelper.extractVertices(quad)`, `quad.direction().getUnitVec3i()`, and `ModelUtil.getMaterial(ChunkSectionLayer.SOLID, false)`.
   - `StrutFlywheelVisual`: removed obsolete `cl.effects().constantAmbientLight()`.
   - `StrutGeometry` & `StrutMeshQuad`: MC 26.4 `BakedQuad` + `BakedQuad.MaterialInfo` + `UVPair.pack`, `poseStack.rotate`, `Direction.getApproximateNearest`, `Math.clamp`.
   - `StrutModelBuilder`: decoupled from removed `BakedModelWrapper`.
   - `StrutModelManipulator`: switched to `PartialModel.of(...)` + `BakedQuadHelper.getQuads`.
   - `Microliner*` & `StrutPlacementEffects`: `RenderTypes.linesTranslucent()` with mandatory `.setLineWidth(1.0F)` for Vulkan vertex format compliance.
   - `StrutInteractionHandler`: removed legacy `RenderHighlightEvent.Block`/`RenderLevelStageEvent.Stage`/`renderBuffers()`, switched to `ClientPacketDistributor.sendToServer`, `SwingAnimation.DEFAULT`, `level.getRandom()`, `BlockSoundSet`, `.setLineWidth(1.0F)`.
   - `CapAccumulator`: uses `Minecraft.getInstance().getAtlasManager().getAtlasOrThrow(AtlasIds.BLOCKS).getSprite(...)`.
3. **MC 26.4 / NeoForge 26.4 APIs & Hot-Path Opts**:
   - `StrutBlockEntity`: migrated `saveAdditional`/`loadAdditional`/`handleUpdateTag` to `ValueOutput`/`ValueInput` + `CompoundTag.CODEC`; replaced `.stream().anyMatch(...)` in `tick()` with plain loop.
   - `StrutBlock` & `GirderStrutStructureBlock`: `EnumProperty<Direction>`, `BlockSoundSet` via `state.getSounds(level)`, `Fluids.WATER.getSource()`, `PushReaction.PUSH_PULL`, `affectNeighborsAfterRemoval`.
   - `StrutBlockItem`: `InteractionResult.SUCCESS`, `face.getUnitVec3i()`, `player.sendOverlayMessage`, `BlockSoundSet`.
   - `GirderStrutStructureShapes`: `ChunkPos.containing(pos)`, `pos.immutable()`.
   - `BlockyStrutLineGeometry` & `SurfaceClippingHelper`: `Math.clamp`, `BlockPos::immutable`.
   - `StrutBreakerHelper`: `Vec3.atCenterOf`, `player.getInventory().add`.
   - `StrutYourStuff` & `StrutsCompatMixinPlugin`: `FMLLoader.getCurrent().getDist()` / `getLoadingModList()`.
   - `StrutYourStuffClient`: `AddClientReloadListenersEvent`.
   - `StrutBlocks`: `BlockSoundSets.NETHERITE_BLOCK`, `noCollision()`, `PushReaction.POPPED`.
   - `GirderStrutStructureRestoreHandler`: `BreakBlockEvent`.
   - `IAntiClippedShadowLighter`: replaced `.stream().map(...).reduce(...)` with direct loop sampling `LightLayer`.
   - Wired `toolchain/nested_libs/sable-companion-common-1.21.1-1.6.0.jar` as `compileOnly`.
