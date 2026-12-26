# CROWNS (`crowns` 2.2.5) — MC 26.4 Port

- **Target stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Formic API `2.5.1-mc26.4` / Java `25` (`--release 25`, bytecode major `69`) / Vulkan
- **Output JAR**: `out\jars\crowns-26.4-2.2.5.jar`
- **SHA-256**: `872568FF405CC263868A1BC1CCB96E4399A2955B922BFD9E76DC5597A1DF47D0`
- **Verification**: `toolchain/verify_jar.py` -> **PASS** (`163 classes, max_major=69, errors=0, warnings=0`)
- **Graphics / Windowing**: Zero OpenGL, GLFW, or `GlStateManager` calls (existing `org.lwjgl.system.NonnullDefault` annotations removed).
- **Mixins**: `crowns.mixins.json` (`JAVA_25`, no refmap), all 8 mixin targets verified against live `Create-Suite-26.4.jar` and MC `26.4`.

## Key Changes
1. **Catnip / Ponder / Create 6.0.11 / Formic API relocations**:
   - `net.createmod.catnip.*` -> `net.createmod.catnip.api.*` (`ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`, networking payloads -> `com.simibubi.create.foundation.networking.*`, `CatnipServices.NETWORK` -> `PacketDistributor.sendToPlayersTrackingEntityAndSelf`).
   - `net.createmod.ponder.{api,foundation}.*` -> `net.createmod.ponder.api.client.*` (`PonderScene.getWorld()` -> `getLevel()`).
   - `com.rae.formicapi.foundation.*` -> `com.rae.formicapi.fondation.*`; dropped trailing `boolean` arg in `ConjugateGradient.solve(...)`.
   - `CachedBuffers` -> `com.simibubi.create.foundation.render.CachedBuffers` (`CreateSuperByteBuffer`); `MultiBufferSource` -> `com.simibubi.create.foundation.render.MultiBufferSource`.
   - Added `CROWNSLang.forGoggles(LangBuilder, List<Component>, int)` bridging `LangBuilder` to `CreateLang.CreateLangBuilder.forGoggles`.
   - `PacketInit`: `CatnipPacketRegistry(CROWNS.MODID, "1")` and namespaced `CROWNS.resource(name)` payload IDs.
2. **NeoForge 26.4 Transfer / Fluid / Capability / Event migration**:
   - Replaced `IFluidHandler` / `FluidTank` / `Capabilities.FluidHandler.BLOCK` with `CreateFluidTank` / `SmartFluidTank` / `Capabilities.Fluid.BLOCK` (`fill(stack, simulate)` / `drain(amt, simulate)`).
   - Removed deleted `CoriumFluidType.java` (`FluidType` removed in NF 26.4); simplified `CoriumFluid` to extend `BaseFlowingFluid` directly (`Fluid.Properties`, `Supplier<? extends LiquidBlock>`, `tick(ServerLevel, BlockPos, BlockState, FluidState)`).
   - Updated `FluidInit` for Registrate 1.6.0 `fluid(...)`; updated `CreativeModeTabsInit` to use `.getBucket().orElseThrow()`.
   - Updated `CROWNS.onAddReloadListeners` to `AddServerReloadListenersEvent` with `Identifier` keys.
   - Updated `ParticleTypeInit` to register via `RegisterEvent` + `ClientRegistries.PARTICLE_PROVIDER` (`FlowParticleData` uses `ParticleResources.SpriteParticleRegistration`, `FlowParticle.Factory.createParticle` takes 9th `RandomSource` param).
   - Updated `DebugRenderer` to `RenderLevelStageEvent.AfterTranslucentParticles` + `mc.gameRenderer.mainCamera().position()`, scoped `@EventBusSubscriber(modid = CROWNS.MODID, value = Dist.CLIENT)`.
   - Updated `ClientEvents` with `modid = CROWNS.MODID`.
3. **MC 26.4 Core / Block / Explosion / NBT / SavedData / Entity**:
   - Removed `org.lwjgl.system.NonnullDefault` and `net.minecraft.MethodsReturnNonnullByDefault` annotations/imports.
   - `ResourceLocation` -> `Identifier`, `dimension().location()` -> `dimension().identifier()`, `level.isClientSide` -> `isClientSide()`, `level.random` -> `getRandom()`, `Direction.getNormal` -> `getUnitVec3i`, `ChunkPos.x/z` -> `x()/z()`, `getMinSection/getMaxSection` -> `getMinSectionY/getMaxSectionY`, `section.getNoiseBiome` -> `section.getBiomes().get`, `isSolidRender(l, p)` -> `isSolidRender()`, `propagatesSkylightDown(state)`.
   - `Block.onRemove` -> `affectNeighborsAfterRemoval`; `HeatExchangerBlock.updateShape` -> 8-arg MC 26.4 signature; `AssemblyBlock.getCloneItemStack` -> 4-arg; `BlockInit.isViewBlocking` -> 4-arg lambda.
   - `PhysicsWorldData` & `SteamFlowData`: migrated `SavedData.Factory` to `SavedDataType<T>` with `CompoundTag.CODEC.xmap(...)`; migrated `CompoundTag` getters to `*Or`/`*OrEmpty`, `keySet()`, 1-arg `contains(k)`.
   - Rewrote `NuclearExplosion.nuclearExplosion` using MC 26.4 `ServerExplosion`, `hurtServer`, `syncVelocity`, `EventHooks.onExplosionDetonate`/`getExplosionKnockback`.
   - Updated `DustColorTransitionOptions` & `DustParticleOptions` to int RGB constructors.
   - Updated `DamageSourceInit` to `lookupOrThrow`, `CommandsInit` to `Permissions.COMMANDS_GAMEMASTER`, `TagsInit` to `typeHolder().is(tag)` / `defaultFluidState().is(tag)`, `EntityInit` to `clientTrackingRange`/`updateInterval`/`EntityRenderer<? super T, ?>`, `TurbineStageBlock` to `addAndPickItem`, `AssemblyBlockEntity` to `DataComponentGetter`, `SolidCoriumBlock`/`UraniumOreBlock` to `isClientSide()`.
   - Stripped obsolete Registrate `.blockstate()`, `.model()`, `.transform(customItemModel())` calls from `BlockInit`, `FluidInit`, `ItemInit`.
4. **Recipes & Assets**:
   - Converted 3 `fuel_assembly_*.json` recipes (`fuel_assembly_mid`, `fuel_assembly_military`, `fuel_assembly_natural`) from legacy `{"item": ..., "components": ...}` key objects to NeoForge 26.4 `{"type": "neoforge:components", "items": "crowns:fuel_rod", "components": ...}`.
5. **Mixins**:
   - `FluidTankMixin`: retargeted `FluidTank` -> `com.simibubi.create.foundation.transfer.CreateFluidTank` (`fill(Lnet/neoforged/neoforge/fluids/FluidStack;Z)I`).
   - `FluidTransportBehaviourMixin`: `FluidStack.isSameFluidSameComponents`, `DataComponentMap`, `availableFlow.set(...)`.
   - `LangMixin`: updated return type from `LangBuilder` to `CreateLang.CreateLangBuilder` (matching `CreateLang.fluidName`).
   - `ServerLevelMixin`: removed `extends Level`; retargeted `onBlockStateChange` -> `updatePOIOnBlockStateChange`.
