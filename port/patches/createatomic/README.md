# createatomic (Create: Atomic) — MC 26.4 Port

- **Output JAR**: `out\jars\createatomic-1.3.2-mc26.4.jar` (`1,025,875` B)
- **SHA-256**: `21CA3931826FF273E49BD35489BD141C2CFC508EEE0B2804137ED3D4C8FDE4F2`
- **Mod ID / Version**: `createatomic` / `1.3.2-mc26.4` (upstream NeoForge 1.21.1 `1.3.2`)
- **Java / Bytecode**: `--release 25` (major `69`)
- **Mixins**: `createatomic.mixins.json` (empty `"mixins": []`, `JAVA_25`, no refmap)
- **Verify**: `verify_jar.py` -> **PASS** (`94 classes, max_major=69, errors=0, warnings=0`), `check_jar_links.py rc=0: 94 changed classes, 0 new problems` (includes MC 26.4 worldgen checks from #349).

## Key changes
- Restored real `gradle.properties` & `neoforge.mods.toml` metadata (`Create: Atomic`, `MRH0`, MIT, required `create >= 6.0.11`, optional `jei`).
- **Server-safe client isolation**: moved all `BlockEntityRenderer`, `EntityRenderer`, `ParticleProvider`, `PonderIndex.addPlugin`, and `AtomicPartials.init()` out of `CreateAtomic` into `@Mod(value = CreateAtomic.MODID, dist = Dist.CLIENT)` `AtomicClientSetup` using NeoForge 26.4 `DependentDeferredRegister` (`DeferredHolder.create(...)`). Removed client `initializeClient` overlay hook from common `HazmatArmorItem`.
- **Transfer API**: ported `ReactorCasingBlockEntity` to `CreateFluidTank` + `ResourceHandler<FluidResource>`, `RTGBlockEntity` and `RTGBlockItem` to `EnergyHandler` + `SnapshotJournal` + `Transaction.openRoot()` + `ItemAccess`, and `Utility.getTextComponent` to `EnergyHandler`.
- **MC 26.4 / Create 6.0.11 APIs**:
  - `AtomicArmorMaterials` -> MC 26.4 `ArmorMaterial` record + `EquipmentAsset`; `HazmatArmorItem` extends `Item` with `humanoidArmor(...)`.
  - `AtomicEntities` -> `ResourceKey<EntityType<?>>`.
  - `AtomicBlocks` -> `MapColor.COLOR_*`, stripped datagen `.blockstate`/`.transform(customItemModel())` calls, kept `.build()` before `.register()`.
  - `AtomicItems` -> stripped `.model(...)` datagen calls; `RodItem`/`FuelRodItem`/`RadioactiveItem` updated to 5-arg `appendHoverText` and `ServerLevel`/`EquipmentSlot` `inventoryTick`.
  - `ReactorCasingBlock` & `ReactorRedstoneInterfaceBlock` -> `affectNeighborsAfterRemoval`, `neighborChanged(..., Orientation, boolean)`, `BlockSoundSets.METAL`, `getAnalogOutputSignal(..., Direction)`.
  - `RodAssemblyBlock` -> 8-arg `updateShape`, `ServerLevel` `onExplosionHit`, `InteractionResult` (`tryInsert` / `TRY_WITH_EMPTY_HAND`), `Containers.dropItemStack`.
  - `TurbineBlock` -> `PlacementHelpers.register` returning `IPlacementHelper` (`placeInLevel`), `neighborChanged(..., Orientation, boolean)`.
  - `NuclearBombBlock` / `NuclearBombEntity` / `NuclearBombRenderer` -> `ValueInput`/`ValueOutput`, `hurtServer`, `ServerLevel` `wasExploded`, `EntityRenderer<NuclearBombEntity, State>` + `SubmitNodeCollector`.
  - `MushroomCloudParticle` -> `SingleQuadParticle` + `Layer.TRANSLUCENT` + 9-arg `ParticleProvider`.
  - `AtomicIcons` -> `GuiPipeline.TEXTURED`, `LightCoordsUtil`, `RenderTypes.text`.
  - `ReactorCasingRenderer`, `RodAssemblyRenderer`, `TurbineRenderer` -> `CachedBuffers`, `RenderTypes.cutoutMovingBlock()`.
  - `ObservePacketPayload` -> `ClientPacketDistributor.sendToServer`; `CreateAtomic` -> `playBidirectional(serverHandler, clientHandler)`.
  - `RadioactivityEffect` -> `ServerLevel` `applyEffectTick`, `entity.typeHolder().is(...)`, `MobEffects.{STRENGTH,SPEED,NAUSEA}`.
  - Excluded non-runtime `datagen/**` providers (keeping `CATagRegister.java` and runtime stub `AtomicBlockStateGen.java`).
- **Worldgen fix (#349/#405)**: moved `data/createatomic/worldgen/configured_feature/uranium_ore.json` -> `data/createatomic/worldgen/feature/uranium_ore.json`, flattened legacy `{"Name": "..."}` BlockState objects to plain strings, and flattened the `minecraft:ore` `"config"` wrapper.
- **Recipe fixes (#425)**: removed 5 dead/duplicate legacy recipes referencing non-existent items or duplicating modern recipes (`crafting/{depleted_uranium,depleted_uranium_nuggets,raw_uranium,refined_uranium}.json`, `splashing/crushed_uranium_ore.json`); updated `rolling/{plutonium_rod,refined_uranium_rod}.json` to MC 26.4 `createaddition:rolling` schema (`ingredients`, `results[].id`, `#c:ingots/uranium`).

## Caveats
- `NuclearBombRenderer.submit` applies fuse shake transform without drawing the TNT block model (MC 26.4 removed `BlockRenderDispatcher.renderSingleBlock`).
- `HazmatArmorItem` drops the custom helmet screen overlay (`initializeClient` removed from common `Item`); full-set radioactivity clearing still works server-side.
- `ReactorCasingBlockEntity` leaves `boiler.tick()` deferred and light level/reversed flags defaulted (`FluidType` removed in NeoForge 26.4).
