# fluidic-tanks (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)

- **JAR:** `out/jars/fluidic_tanks-1.1.1-mc26.4.jar` (`1,009,665` B)
- **SHA-256:** `6A16C460B06324566F8FF8270C7254F46EDC6D4DC9FE8A789A50A0A932489CBC`
- **Bytecode:** 54 classes, max major `69` (`--release 25`)
- **Verification:** `verify_jar.py` PASS (`0 errors, 0 warnings, 0 new link problems`)

## Key Changes
- **Build & Deps:** Ported on `port_template` (Gradle 9.9.4, MDG 2.0.150, Java 25) with `compileOnly` against `Create-Suite-26.4` and `Registrate-MC26.4-1.6.0+nknown`.
- **Transfer API & BlockEntities:** Migrated `FluidicTankBlockEntity`, `FluidicVaultBlockEntity`, `DuplicatingFluidicVaultBlockEntity`, `FaucetBlockEntity`, `FluidicTankNetworkHandler`, `FluidicVaultNetworkHandler`, and `FluidicSteamTankBlockEntity` to NeoForge 26.4 `ResourceHandler<FluidResource/ItemResource>`, `CreateFluidTank`, `BoilerData.BoilerFluidHandler`, `Transaction.openRoot()`, `ValueInput`/`ValueOutput`, `HolderGetter.Provider`, and `new BlockEntityType<>(supplier, Set.of(...))`.
- **Blocks & Items:** Replaced `SoundType` with `BlockSoundSets`, `ItemInteractionResult` with `InteractionResult`, removed `FluidUtil`/`ItemHandlerHelper` (bucket interaction via Transfer API + `Prediction.SERVER_ONLY`, comparator fill calc), updated 8-arg `updateShape`, 6-arg `neighborChanged`, 4-arg `getAnalogOutputSignal`, `affectNeighborsAfterRemoval`, 4-arg `isViewBlocking`, `FluidicTankBlockItem.appendHoverText` (`TooltipDisplay` + `Consumer<Component>`), and `FluidicTankItemData` (`CUSTOM_DATA` + `FluidStack.OPTIONAL_CODEC`).
- **Rendering (Vulkan):** Rewrote `FluidicTankRenderer` to `BlockEntityRenderer<FluidicTankBlockEntity, State>` + `BlockEntityRenderState` + `SubmitNodeCollector.submitCustomGeometry(RenderTypes.translucentMovingBlock())` with zero OpenGL/GLFW/GlStateManager. Registered via `DependentDeferredRegister.createBlockEntityRenderers().registerRenderer(...)`. Removed legacy `FluidicTankItemRenderer` & `FluidicTankItemBakedModel`.
- **Particles & Effects:** Updated `FaucetFluidBehaviors` to packed RGB `DustParticleOptions`, `isInstantaneous()`/`applyInstantaneousEffect(ServerLevel, ...)`, 2-arg `PotionContents.forEachEffect`, removed `EffectCures`/`DripstoneDripInfo`/`CampfireBlock.dowse`.
- **Create Compat & Mixin:** Updated `FluidicSteamTankBlock`, `FluidicSteamTankBlockEntity`, `FluidicCreateCompat`, and `SteamEngineBlockEntityMixin` (`(BlockEntity)(Object)this`, `JAVA_25`, `require = 0`) against Create 6.0.11 (`Create-Suite-26.4.jar`).
- **Resources:** Stripped UTF-8 BOMs, converted recipes & advancements (`recipe_unlocked` `"recipes"` array, flat string ingredients), added 19 `assets/fluidic_tanks/items/*.json`, updated `pack.mcmeta` & `neoforge.mods.toml`.
