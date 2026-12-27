# Create: More Girder (`createmoregirder` 2.3.0) — MC 26.4 Port

- **Target stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Struts `1.3.1-mc26.4` / Java `25` (`--release 25`, bytecode major `69`) / Vulkan
- **Output JAR**: `out\jars\create-more-girder-26.4-2.3.0.jar` (`1,390,542` B)
- **Verification**: `toolchain/verify_jar.py` -> **PASS** (`171 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0: 171 changed classes, 0 new problems`)
- **Graphics / Windowing**: Zero OpenGL, GLFW, `GlStateManager`, or `RenderSystem` calls.
- **Mixins**: `createmoregirder.mixins.json` (`JAVA_25`, no refmap), all 13 common + 4 client mixin targets verified against live `Create-Suite-26.4.jar` and MC `26.4`.

## Key Changes
1. **Catnip / Create 6.0.11 API relocations**:
   - `net.createmod.catnip.{data,gui,math,outliner,placement,render,theme}.*` -> `net.createmod.catnip.api.*`
   - `CachedBuffers` -> `com.simibubi.create.foundation.render.CachedBuffers` (and `CreateSuperByteBuffer`)
   - `net.minecraft.client.renderer.MultiBufferSource` -> `com.simibubi.create.foundation.render.MultiBufferSource`
   - `PlacementHelpers.register(...)` returns `IPlacementHelper` (migrated all 27 girder variants from `int placementHelperId` / `getPlacementHelperId()` to `IPlacementHelper placementHelper` / `getPlacementHelper()`, `placeInWorld` -> `placeInLevel`).
2. **MC 26.4 Rendering / BakedModel / BakedQuad migration**:
   - Replaced `BakedModelWrapper<BakedModel>` with `com.simibubi.create.foundation.model.BakedModelWrapperWithData` (`gatherModelData(...)`) across `ConnectedGirderModel`, `AndesiteMetalGirderConnectedModel`, `CopycatBracketBakedModel`, `CopycatGirderBakedModel`, `CopycatMetalGirderBakedModel`, `CopycatGirderStrutBakedModel`, and `GirderStrutModelBuilder`.
   - Ported `GirderGeometry`, `GirderMeshQuad`, `GirderStrutModelManipulator`, `CopycatStrutTextureRemapper`, and `GirderStrutBlockEntityRenderer` to MC 26.4 record-based `BakedQuad`, `BakedQuad.MaterialInfo`, `UVPair`, `BakedQuadHelper`, `RenderTypes.{solid,cutout,translucent}MovingBlock()`, `LightCoordsUtil`, `PrimitiveTopology.QUADS`, and `AtlasManager.getAtlasOrThrow(AtlasIds.BLOCKS)`.
   - Rewrote `GirderStrutCostOverlay` for `GuiGraphicsExtractor` + `HudLayer` (`RegisterHudLayersEvent`, `VanillaHudLayers.HOTBAR`, zero `RenderSystem`).
3. **MC 26.4 Core / Block / Item / NBT / Events**:
   - `ResourceLocation` -> `Identifier`, `SoundType` -> `BlockSoundSet`/`BlockSoundSets`, `PushReaction.NORMAL` -> `PUSH_PULL`, `ModConfig.Type.SERVER` -> `SYNCED`, `Mth.clamp` -> `Math.clamp`, `Fluids.WATER.getSource(false)` -> `getSource()`, `Direction.getNearest` -> `getApproximateNearest`, `Direction.getNormal` -> `getUnitVec3i`.
   - `level.isClientSide` -> `level.isClientSide()`, `level.random` -> `level.getRandom()`, `ItemInteractionResult` -> `InteractionResult`, `AxeItem` -> `ItemTags.AXES`.
   - `Block.updateShape` migrated to 8-arg MC 26.4 signature; `Block.onRemove` -> `affectNeighborsAfterRemoval`; `DirectionProperty` -> `EnumProperty<Direction>`; `SoundEvents` `Holder<SoundEvent>`/`.hitSound()`.
   - `CompoundTag` getters migrated to `*Or` / `*OrEmpty`; 2-arg `contains(k, type)` -> 1-arg `contains(k)`.
   - `Item.appendHoverText` migrated to 5-arg `TooltipDisplay` + `Consumer<Component>` signature; `Screen.hasShiftDown()` -> `Minecraft.getInstance().hasShiftDown()`; `Inventory.selected` -> `getSelectedSlot()`; `displayClientMessage` -> `sendOverlayMessage`; `placeItemBackInInventory` -> `add(...)` + `Block.popResource(...)`.
   - `DustParticleOptions` migrated to packed RGB `int` constructor and 7-arg `level.addParticle`.
   - `@EventBusSubscriber` scoped with `modid = CreateMoreGirder.MODID` (removed legacy `bus = ...`).
4. **Mixins**:
   - Updated `BakedModelWrapperWithDataMixin` descriptor (`net/minecraft/client/renderer/block/BlockAndTintGetter`, `net/neoforged/neoforge/model/data/ModelData`).
   - Updated `BracketedKineticBlockModelMixin` to inject into `gatherModelData(...)` (matching Create 26.4).
   - Updated `TrackRendererMixin` redirect target to `com/simibubi/create/foundation/render/CachedBuffers;partial(...)Lcom/simibubi/create/foundation/render/CreateSuperByteBuffer;`.
   - Updated `SchematicExportMixin` to MC 26.4 `CompoundTag` getters.
5. **Datagen Removal**:
   - Deleted obsolete `AndesiteGirderGenerator`, `CMGBracketGenerator`, `GenericGirderGenerator` (all generated blockstates/models/loot tables/recipes are already bundled in `src/main/resources/`).
   - Stripped `.blockstate(...)`, `.model(...)`, and `.loot(...)` Registrate datagen calls from `CMGBlocks.java`.
   - Verified `pack.mcmeta` (`[104, 0]`..`[129, 0]`), `neoforge.mods.toml`, zero plural data dirs, zero bad JSON.
