# create-new-age-accumulators — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `create_new_age_accumulators` (`Create: Accumulators`)
- **Version**: `1.7.0-mc26.4`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (`--release 25`, class major `69`) / Vulkan
- **Source**: `sources/create-new-age-accumulators/decompiled_cf/`

## Key Changes
1. **Energy & Item Transfer API (MC 26.4 / NF 26.4)**:
   - Migrated all 4 accumulator block entities (`AccumulatorBlockEntity`, `CreativeAccumulatorBlockEntity`, `NickelCadmiumAccumulatorBlockEntity`, `NuclearWasteHeatAccumulatorBlockEntity`) from removed `EnergyStorage` to `SimpleEnergyHandler` (exact upstream capacities/transfer rates preserved: `1.2M`, `568M`, `600k`, `60M` FE) using `onEnergyChanged(int)`.
   - Migrated `CreateNewAgeAccumulatorsModBlockEntities` capabilities to `Capabilities.Item.BLOCK` (`VanillaContainerWrapper.of(be)`) and `Capabilities.Energy.BLOCK`; explicit `modid = "create_new_age_accumulators"` on `@EventBusSubscriber`; replaced `BlockEntityType.Builder.of(...).build(null)` with `new BlockEntityType<>(...)`.
   - Migrated `AccumulatorOnTickUpdateProcedure`, `NCAccumulatorOnTickUpdateProcedure`, and `CreativeAccumulatorOnTickProcedure` to `Capabilities.Energy.BLOCK` + `EnergyHandler` + `Transaction.openRoot()`.
2. **Registry IDs & Block/Item Lifecycle**:
   - Migrated `CreateNewAgeAccumulatorsModBlocks` to `DeferredRegister.Blocks.registerBlock(...)` and all 7 block constructors to accept `BlockBehaviour.Properties` (`.setId(...)` guaranteed).
   - Migrated `CreateNewAgeAccumulatorsModItems` to `registerItem` / `registerSimpleBlockItem` and all 13 item constructors to accept `Item.Properties`.
   - Migrated `ValueInput`/`ValueOutput`, `HolderGetter.Provider`, `affectNeighborsAfterRemoval`, 4-arg `getAnalogOutputSignal`, `BlockSoundSets.METAL`, `Identifier`, `world.getRandom()` (no per-tick `RandomSource.create()`).
   - Moved `CreativeAccumulatorBlock.appendHoverText` to `ItemTooltipEvent` in `CreateNewAgeAccumulatorsMod`.
3. **Resources & Worldgen**:
   - Normalized `pack.mcmeta` (`[104,0]..[129,0]`), `neoforge.mods.toml` (`loaderVersion="[13,)"`, NF `[26.4.0-beta,)`, MC `[26.4,26.5)`).
   - Renamed `data/minecraft/tags/blocks` -> `tags/block`, flattened 17 recipes, generated 20 `assets/create_new_age_accumulators/items/*.json`.
   - Migrated `data/create_new_age_accumulators/worldgen/configured_feature/lithium_ore.json` -> `worldgen/feature/lithium_ore.json` with flattened MC 26.4 `BlockState` JSON.
4. **Hygiene**:
   - Zero mixins, zero OpenGL/GLFW/`GlStateManager`, zero `ClientLevel` leaks.
   - Removed unused MCreator `registerNetworking` / `MESSAGES` boilerplate.
