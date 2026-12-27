# Create: Polymer (`createpolymer`) — MC 26.4 Port

- **Upstream**: `create_polymer-1.0.3-neoforge-1.21.1.jar` (MC 1.21.1 / NeoForge)
- **Output JAR**: `out/jars/createpolymer-1.0.3-mc26.4.jar`
- **SHA-256**: `49B6A25DB18D81857022CCE37EF02A37C92207DB6601F757C94025B64DBF1937`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Java 25 (major `69`)
- **Verification**: `verify_jar.py` PASS (`31 classes, max_major=69, errors=0, warnings=0, 31 changed classes, 0 new problems`)

## Key Migration Changes
1. **Metadata**: Fixed `modId` from staged `create_polymer` to real **`createpolymer`**, version `1.0.3-mc26.4`, `displayName="Create: Polymer"`.
2. **Blocks & Items**:
   - Added explicit `.setId(ResourceKey)` to all 17 block `Properties.of()` and all 3 standalone item `Properties` plus `BlockItem`/`DoubleHighBlockItem` wrappers (required in MC 26.4).
   - `BlockSoundSet` -> `BlockSoundSets`, `BlockSetType.OAK` -> `BlockSetType.DEFAULT_WOOD`, `noCollission()` -> `noCollision()`.
   - `RubberLeavesBlock`: Passed `Optional.empty()` to `LeavesBlock` constructor and updated `isViewBlocking` to 4-arg `StateArgumentPredicate<AABB>`.
   - Removed obsolete `ItemAbilities.AXE_STRIP` `getToolModifiedState` overrides from log/wood blocks.
   - `TreetapItem`: Updated `appendHoverText` to MC 26.4 `(ItemStack, TooltipContext, TooltipDisplay, Consumer<Component>, TooltipFlag)`.
   - `TreetapRightClickProcedure`: Replaced `BuiltInRegistries.SOUND_EVENT.get(...)` with `getValue(...)`.
3. **Core Mod / Networking**:
   - `CreatepolymerMod`: Replaced removed `Tuple` with local `WorkItem` class and added typed cast for `playBidirectional`.
4. **Worldgen / Data / Removed Events**:
   - Migrated `StructureFeature` to MC 26.4 `Feature` interface + `MapCodec` registered on `Registries.FEATURE_TYPE`, replaced `getStructureManager().getOrCreate(...)` with `getStructureTemplateManager().get(...)`, `RegistryCodecs.homogeneousList` -> `RegistryCodecs.holderSet`, `new BlockPos(Vec3i)` -> 3-int constructor.
   - Migrated `RubberSaplingBlock` `TreeGrower` to `WeightedList<ResourceKey<Feature>>` + `Registries.FEATURE`.
   - Migrated `data/createpolymer/worldgen/configured_feature/rubber_tree.json` to `data/createpolymer/worldgen/feature/rubber_tree.json` (unwrapped `config`).
   - Replaced removed `CreatepolymerModFuels` (`FurnaceFuelBurnTimeEvent`) with `data/neoforge/data_maps/item/furnace_fuels.json`.
   - Removed obsolete `CreatepolymerModTrades` (`WandererTradesEvent` / `BasicItemListing` removed in NeoForge 26.4).
   - Removed corrupt 0-byte upstream recipe file `data/create/recipe/cutting/runtime_generated/compat/create/tag_runtime_generated/compat/createpolymer/rubber_to_rubber_planks.json`.

## Caveats
- Wandering trader rubber sapling trade (`CreatepolymerModTrades`) was removed because `WandererTradesEvent`/`BasicItemListing` were removed in NeoForge 26.4.
- Log/wood axe-stripping `getToolModifiedState` override was removed (`ItemAbilities.AXE_STRIP` removed in NeoForge 26.4).
