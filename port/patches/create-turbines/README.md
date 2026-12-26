# Create: Turbines (`turbines`) — MC 26.4 Port

- **Mod ID**: `turbines`
- **Version**: `1.3.233`
- **Output JAR**: `out/jars/turbines-neoforge-26.4-1.3.233.jar`
- **Size**: `1,862,805` bytes (`519` entries, `141` classes, bytecode major `69` / `--release 25`)
- **SHA-256**: `F2E8EA14CA8C25E43ACC49E9372E9F2421CFC38B1A694B6E5364FF3D29990C67`
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, Sable `2.0.7`, Registrate `1.6.0`, Java `25` (`--release 25`), Vulkan / SDL3
- **Mixins**: None

## Key Changes

### Removed Uninstalled Compat (5 files)
- Deleted `src/main/java/com/xciel/turbines/compat/emi/` (2 files) and `compat/rei/` (3 files) — zero incoming references in the mod, and EMI/REI are not installed on MC 26.4. Remaining Java files: **99**.

### API & Package Migration
- **Catnip / Create 6.0.11 relocations**:
  - `net.createmod.catnip.animation|data|gui|lang|math|render|theme.*` → `net.createmod.catnip.api.*` (`CachedBuffers` → `com.simibubi.create.foundation.render.CachedBuffers`).
  - `net.createmod.catnip.net.base.{BasePacketPayload,CatnipPacketRegistry}` → `com.simibubi.create.foundation.networking.*`.
  - `CatnipServices.NETWORK.sendToServer(...)` → `ClientNetworkHelper.INSTANCE.sendToServer(...)` (`DiagnoserScreen`).
  - `CatnipServices.PLATFORM.executeOnClientOnly(...)` → `PlatformHelper.INSTANCE.executeOnClientOnly(...)` (`NetworkDiagnoserBlock`).
  - `NeoForgeCatnipServices.FLUID_RENDERER.renderFluidBox(...)` → `com.simibubi.create.foundation.fluid.FluidRenderer.renderFluidBox(...)` (`HydroTurbineShaftRenderer`).
  - `AnimationTickHolder.getRenderTime(level)` → `AnimationTickHolder.getRenderTime()`.
  - `OpenAirTurbineRenderer`: typed `CreateSuperByteBuffer` and replaced `rotateCentered` with `translate(0.5f,0.5f,0.5f).rotate(new Quaternionf().rotateY(rad)).translate(-0.5f,-0.5f,-0.5f)`.
  - `STFluids`: migrated `REGISTRATE.fluid(...)` to `REGISTRATE.standardFluid("pearlescent_dew").model(...).properties(b -> b.lightEmission(15)).lightLevel(15)`.
- **NeoForge 26.4 Transfer API (`ResourceHandler`)**:
  - `Capabilities.FluidHandler.BLOCK` / `Capabilities.ItemHandler.BLOCK` → `Capabilities.Fluid.BLOCK` / `Capabilities.Item.BLOCK`.
  - `FluidTank` / `ItemStackHandler` → `CreateFluidTank` / `CreateItemStackHandler` (`SteamBoilerBlockEntity`, `LavaDuctShaftBlockEntity`, `HydroTurbineIOBlockEntity`).
  - `SteamBoilerBlockEntity.combinedFluidHandler` and `HydroTurbineIOBlockEntity.{InletPipeHandler,ExhaustPipeHandler}` implemented directly as `ResourceHandler<FluidResource>` with `SnapshotJournal` commit callbacks (no silent bypass, no aborted-tx state mutation).
  - `SteamBoilerBlock`, `SteamBlockPlacement`, `SteamEjectorBlockEntity` migrated to `TransferHelper` + `ResourceHandler`.
- **MC 26.4 Core / World / Block / Data**:
  - `ResourceLocation` → `Identifier`; `ItemInteractionResult` → `InteractionResult` (`TRY_WITH_EMPTY_HAND`/`SUCCESS`); `DirectionProperty` → `EnumProperty<Direction>`.
  - `SoundType` → `BlockSoundSets`; loot `ConstantValue.exactly(1)` → `Holder.direct(new ConstantValue(1))`.
  - `Level.isClientSide` → `isClientSide()`; `Level.random` → `getRandom()`; `Direction.getNormal()` → `getUnitVec3i()`.
  - `BlockState.isSolidRender(level, pos)` → `isSolidRender()`; `Fluids.WATER.getSource(false)` → `getSource()`; `Fluids.FLOWING_WATER` checks → `FluidTags.WATER` (+ `!isSource()` where flowing-only).
  - `onRemove` → `affectNeighborsAfterRemoval`; 8-arg `updateShape` (`PressurizedPipeBlock`); `neighborChanged(..., Orientation, boolean)`; `getOcclusionShape(BlockState)`; `getCloneItemStack(LevelReader, BlockPos, BlockState, boolean)`.
  - `PressuredSandBlock`: implemented `getDustColor(BlockState, BlockGetter, BlockPos)` and removed obsolete `simpleCodec` override.
  - `ReinforcedGlassBlock`: updated `BlockAndTintGetter` to `net.minecraft.client.renderer.block.BlockAndTintGetter` and removed obsolete `@Override` on `shouldDisplayFluidOverlay`.
  - `SteamBoilerBlock`: `bucket.content` → `bucket.getContent()`, resolved `ResourceKey<Item>` bucket via `BuiltInRegistries.ITEM.getValue(...)`.
  - `SteamBoilerBlockEntity`: `ItemHelper.getBurnTime(level, stack)` and `fuelFluid.getHoverName()`.
  - `CompoundTag` getters migrated to `*Or(...)` / `getCompoundOrEmpty(...)`.
  - `GreenNentiaBlockEntity`: `ParticleTypes.BUBBLE_COLUMN_UP` → `BubbleColumnUpParticleOptions.HALF_POP`.
  - `LiquidFuelManager`: migrated to `SimpleJsonResourceReloadListener<JsonElement>(ExtraCodecs.JSON, FileToIdConverter.json("turbines/liquid_fuel"))`, `AddServerReloadListenersEvent`, `BuiltInRegistries.FLUID.getValue(...)`, and `fluid.builtInRegistryHolder().is(tagKey)`.
- **Vulkan / GUI / Particles / BERs**:
  - Zero OpenGL, GLFW, `GlStateManager`, or `RenderSystem` references (`STGuiTextures.bind()` is a no-op; `blit` uses `GuiPipeline.TEXTURED`).
  - `DiagnoserScreen`: migrated to `GuiGraphicsExtractor`, `graphics.text(...)` with explicit `0xFF` alpha colors (`0xFFFFFFFF`, `0xFF592424`, `0xFF55FF55`, `0xFFFF5555`), self-managed `guiLeft`/`guiTop`/`setWindowSize`, `extractRenderState(GuiGraphicsExtractor)`, SDL3 `MouseButtonEvent.isLeftMouse()` and `KeyEvent`, and `ClientNetworkHelper.INSTANCE.sendToServer(...)`.
  - `SteamTurbineClient`: removed `ItemBlockRenderTypes.setRenderLayer(...)` calls and registered all 9 block entity renderers via `RegisterEvent` on `ClientRegistries.BLOCK_ENTITY_RENDERER` (removed legacy `BlockEntityRenderers.register(...)` stubs from the 9 renderer classes).
  - Renderers updated to `com.simibubi.create.foundation.render.MultiBufferSource` and `RenderTypes.solidMovingBlock()` / `cutoutMovingBlock()`.
  - `HydroParticleClient` / `BlueHydroPoofParticle`: migrated to `RegisterEvent` on `ClientRegistries.PARTICLE_PROVIDER` using `ParticleResources.instantiateSpriteParticleRegistration(...)`, `SingleQuadParticle.Layer.TRANSLUCENT`, and `RandomSource` parameter on `createParticle(...)`.

### Resource Normalization
- Flattened all **23** legacy recipe JSON files under `data/turbines/recipe/` (`key`, `ingredients`, `ingredient`).
  - `mixing/pearlescent_dew.json`: converted `{"type":"neoforge:single","amount":1000,"fluid":"minecraft:lava"}` → `{"amount":1000,"ingredient":"minecraft:lava"}` (verified against Create 6.0.11 `ProcessingRecipeParams` / `SizedFluidIngredient` live recipes in `Create-Suite-26.4.jar`).
- Generated **26** MC 26.4 item definitions under `assets/turbines/items/<id>.json` (`minecraft:model` → `turbines:item/<id>`).
- Verified zero `builtin/entity` special models, zero block models referencing `item/` textures, and strict JSON validity on all `.json`/`.mcmeta` files inside the final JAR.

## Verification
```
[PASS] turbines-neoforge-26.4-1.3.233.jar: 141 classes, max_major=69, errors=0, warnings=0
[LINK] check_jar_links.py rc=1:
  no class: com/xciel/turbines/content/sjth/SteamJetThrusterBlockEntity.sable$physicsTick -> dev/ryanhcode/sable/api/physics/force/ForceGroup
  no class: com/xciel/turbines/content/sjth/SteamJetThrusterBlockEntity.sable$physicsTick -> dev/ryanhcode/sable/api/physics/force/ForceGroups
  no class: com/xciel/turbines/content/sjth/SteamJetThrusterBlockEntity.sable$physicsTick -> dev/ryanhcode/sable/api/physics/force/QueuedForceGroup
  no class: com/xciel/turbines/content/sjth/SteamJetThrusterBlockEntity.sable$physicsTick -> dev/ryanhcode/sable/sublevel/ServerSubLevel
  no class: com/xciel/turbines/content/sjth/SteamJetThrusterBlockEntity.sable$physicsTick -> foundry/veil/platform/registry/RegistryObject
  141 changed classes, 5 new problems
```
- **0** errors, **0** warnings, **0** GL/GLFW/`GlStateManager`/`RenderSystem` refs, **0** static `ClientLevel` / `ItemStack` leaks, and **0** non-`sable`/`veil` link errors (the 5 reported links are solely against `sable-neoforge-26.4-2.0.7` and `veil-neoforge-26.4-4.4.1`, which are not in `check_jar_links.py`'s base-mods dir).

## Caveats
- EMI/REI compat removed (not installed on MC 26.4).
- Two benign `[removal]` javac warnings remain: `AllItemTags.BLAZE_BURNER_FUEL_SPECIAL` (`SteamBoilerBlockEntity.java:403`) and `DeferredRegister.create(Registry<T>, String)` (`Turbines.java:48`).
- `DiagnoserScreen#extractRenderState` passes `(0, 0)` as `mouseX`/`mouseY` to `renderWindow`/`renderAdditional` (neither method uses cursor coordinates).
- Not yet live-booted in Gate 3/4.
