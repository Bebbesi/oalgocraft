# ae2-draconic-fusion-autocrafter — MC 26.4 Port

- **Mod ID**: `ae2_draconic_fusion_autocrafter`
- **Version**: `26.4-0.1.7`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (`--release 25`, class major 69)
- **Dependencies**: `AE2-Suite-26.4.jar`, `Draconic-Suite-26.4.jar`

## Changes
- `Ae2DraconicFusionAutocrafterMod`: `ResourceLocation` -> `Identifier`; removed `DraconicPatternProviderPart.registerPartModels()` call (AE2 26.4 removed `PartModels`).
- `DraconicPatternProviderBlock`: Added `(BlockBehaviour.Properties)` constructor; updated `getCloneItemStack` to `(LevelReader, BlockPos, BlockState, boolean)`.
- `DraconicPatternProviderPart`: Removed removed `PartModels` / `PartModel` / `IPartModel` / `getStaticModels()` code (AE2 26.4 resolves part models via assets).
- `FusionRoutingService`: Migrated `level.getRecipeManager().getAllRecipesFor(...)` -> `level.recipeAccess().recipeMap().byType(...)`; removed obsolete `catalyst.getItems()` loop (`StackIngredient.getCount()` handles stack counts).
- `ModBlocks`: Switched `BLOCKS.register(...)` to `BLOCKS.registerBlock(..., () -> BlockBehaviour.Properties.of().strength(2.2f, 11.0f))` (auto-sets block ID); replaced `BlockEntityType.Builder` with `new BlockEntityType<>(factory, Set.of(...))`.
- `ModItems`: Switched to `ITEMS.registerSimpleBlockItem(...)` and `ITEMS.registerItem(...)` (auto-sets item IDs).
- Converted all 3 recipes under `data/ae2_draconic_fusion_autocrafter/recipe/` to MC 26.4 flat string ingredients (including `draconicevolution:fusion_crafting` `catalyst` + `ingredients`).
- Added `assets/ae2_draconic_fusion_autocrafter/items/me_draconic_pattern_provider.json` and `me_draconic_pattern_provider_panel.json`.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge = "[26.4.0-beta,)"`, `minecraft = "[26.4,26.5)"`) and `pack.mcmeta` (`pack_format: 104, min_format: 84, max_format: 129`).
