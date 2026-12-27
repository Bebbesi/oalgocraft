# `extradelight` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `extradelight`
- **Version**: `26.4-2.7.2`
- **JAR**: `extradelight-neoforge-26.4-26.4-2.7.2.jar` (`11160205` B, SHA-256 `696CC75CA2C3B02F2229B28875420190BB8E9A787A16EA1C49D2ACE4809D6C4E`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# ExtraDelight — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `extradelight`
- **Version**: `26.4-2.7.2`
- **Upstream**: <https://github.com/Lance5057/ExtraDelight> (branch `1.21`, PR #1070)
- **License**: CC BY-NC-SA 4.0 Deed (documentation only in this directory; no upstream assets redistributed)
- **Target Runtime**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, class major `<= 69`)
- **Dependencies**: Farmer's Delight (`farmersdelight >= 1.2`), optional JEI integration

## Summary of Port Changes

### Build & Metadata
- Updated Gradle build to `net.neoforged.moddev` `2.0.150`, Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`).
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`) and `pack.mcmeta` (`min_format: 104`, `max_format: 129`).
- Cleaned `META-INF/accesstransformer.cfg` (removed obsolete SRG entry; retained `Screen.addRenderableWidget`).
- Excluded unused 1.21.1 datagen and removed Patchouli/legacy model-loader sources from compilation.

### Core & Gameplay APIs (MC 26.4 / NF 26.4)
- **MC 26.4 Block/Item Registration IDs**: Added `EDRegistrationContext` (`DeferredRegister.Blocks` / `DeferredRegister.Items` ThreadLocal context) so every `BlockBehaviour.Properties` and `Item.Properties` automatically receives `.setId(ResourceKey)` prior to `Block` / `Item` construction across all 1,300+ registrations (`ExtraDelightBlocks`, `ExtraDelightItems`, `AestheticBlocks`, `Fermentation`, `Strawberry`, `SummerCitrus`, `LanceNestAPI`). Live QA fix (#1262/#1263): wrapped all 37 remaining multi-line `Properties.ofFullCopy(...)` declarations (`ExtraDelightBlocks`: `CHEESE_STAIRS_BLOCK`, `BUTTER_STAIRS_BLOCK`, `CORN_TOP`, and all 25 `*_FLUID_BLOCK`s; `Fermentation`: 7 jar blocks; `SummerCitrus`: 2 jar blocks) with `EDRegistrationContext.withBlockId(...)` (verified 0 missing `withBlockId`/`withItemId` sites repo-wide), and proactively chained `.mapColor(MapColor.PLANT)` on all 8 `ofFullCopy(Blocks.WHEAT)` crop registrations lacking an explicit `mapColor` (`GingerCrop`, `ChiliCrop`, `MallowRootCrop`, `GarlicCrop`, `CucumberCrop`, `SoybeanCrop`, `StrawberryCrop`, `MintCrop`) to prevent `Blocks.WHEAT`'s `AGE_7` map-color lambda crash. Live QA fix #2 (#1338/#1339): wrapped `ExtraDelightItems.WHIPPED_CREAM` (`new MilkBottleItem.Properties()`) and `DeprecatedItem.<init>` (`new Properties()`) with `EDRegistrationContext.withItemId(...)` (verified 0 remaining `new *Properties(` sites missing ID binding repo-wide).
- **Native NeoForge 26.4 Transfer API**: Implemented `com.lance5057.extradelight.compat.transfer` (`IItemHandler`, `IItemHandlerModifiable`, `ItemStackHandler`, `IFluidHandler`, `FluidTank`, `SlotItemHandler`, `RecipeWrapper`) backed directly by NeoForge 26.4 `ItemStacksResourceHandler` / `FluidStacksResourceHandler` / `ResourceHandler<ItemResource|FluidResource>` and `Transaction`. Updated `FancyTank`, `WellFluidCapability`, `OvenItemHandler`, and `ExtraDelightCapabilities` to register native `Capabilities.Item.BLOCK` and `Capabilities.Fluid.BLOCK`.
- **Serialization & NBT**: Added `EDNbtBridge` bridging `BlockEntity` `ValueInput`/`ValueOutput` (`loadAdditional`, `saveAdditional`, `handleUpdateTag`, `onDataPacket`) and `ItemStack`/`FluidStack` `CODEC` serialization, plus `ItemStack.getCraftingRemainder()` (`ItemStackTemplate`).
- **Fluids**: Ported `BasicFluid`, `FluidRegistration`, `ExtraDelightFluids`, `EDLiquidBlock`, and `FluidKey` to NeoForge 26.4 `Fluid.Properties` and `BaseFlowingFluid` (resolving `Fluid.getBucket()` `ResourceKey<Item>` via `EDFluidHelper`).
- **Recipes & JEI**: Ported all 18 `Recipe`/`RecipeSerializer` classes (`RecipeBookCategory`, `PlacementInfo`, `Ingredient.CODEC`, `SizedFluidIngredient.CODEC`, `ServerLevel` recipe lookup via `EDRecipeHelper`) and all 15 JEI integration categories/interpreters. Live QA fix #3 (#1350/#1351): replaced `Ingredient.of(Items.AIR)` in `EDRecipeHelper.emptyIngredient()` and `ofTag(...)` fallback with a static `ICustomIngredient` singleton (`test -> false`, `items -> Stream.empty()`, `isSimple -> false`, wrapped via `.toVanilla()`) so MC 26.4 `Ingredient.<init>` never throws `UnsupportedOperationException: Ingredient can't contain air`.
- **Worldgen & Portals**: Ported `CornTop` (`TeleportTransition`), `CornMazeEvents`, `CornMazeFeature`, `CornMazeRail` (`getStructureTemplateManager()`), `FruitLeafPlacer`, `CinnamonTreeFeature`, and wild crop features. Live QA fix #4 (#1356/#1357): added `CinnamonTreeFeature.createCodec()` factory (returning a distinct `TreeFeature.CODEC.xmap(...)` `MapCodec` per call and storing `registeredCodec` so `CinnamonTreeFeature#codec()` returns the matching registered instance) and updated all 7 tree `FEATURE_TYPE` entries in `ExtraDelightFeatures` (`cinnamon_tree`, `hazelnut_tree`, `apple_tree`, `lemon_tree`, `lime_tree`, `orange_tree`, `grapefruit_tree`) to register distinct `MapCodec` instances instead of sharing `CinnamonTreeFeature.CODEC`.
- **Global Loot Modifiers**: Ported `FoodLoot` to NeoForge 26.4 `LootModifier.codecStart` (`Optional<Holder<LootItemCondition>>`, `priority`).

### Client Rendering & UI (Zero GL/GLFW)
- Ported all 22 `BlockEntityRenderer` classes, `RenderUtil`, `NoModelRenderer`, and `AdvancedDisplayBlockRenderer` to MC 26.4 `BlockEntityRenderState` + `SubmitNodeCollector` + `ItemModelResolver` (`EDRenderHelper`).
- Ported all Screens and widgets (`extractRenderState(GuiGraphicsExtractor)`, `GuiPipeline.TEXTURED`, `GuiGraphicsExtractor.text` with opaque alpha, `Minecraft.getInstance().gui.screen()`, `LightCoordsUtil`).
- Updated client registration (`ExtraDelightClientEvents`, `LanceNestAPIClient`) to `RegisterEvent` with `ClientRegistries.BLOCK_ENTITY_RENDERER` and `ClientRegistries.MENU_SCREEN`.
- Zero direct OpenGL, GLFW, or `GlStateManager` references.

### Data & Assets Migration
- Migrated all legacy plural `recipes/` directories to singular `recipe/`, flattened 2,458+ recipe ingredients to MC 26.4 string format, replaced `neoforge:false` conditions, and guarded optional cross-mod recipes (`create`, `patchouli`, etc.) with `neoforge:mod_loaded`.
- Migrated 2,177 advancement `minecraft:recipe_unlocked` triggers (`"recipe"` -> `"recipes": [...]`).
- Migrated 9 worldgen `configured_feature` files to `worldgen/feature/` and updated BlockState JSON objects.
- Converted all 21 global loot modifier JSONs from `"conditions": [...]` to singular `"condition"`.
- Generated 1,494 `assets/extradelight/items/*.json` item definitions (100% coverage of registered ExtraDelight items).
- Padded 21 non-mod4 PNG textures to mod-4 RGBA dimensions.
- Added 177 missing `en_us.json` localization keys (2,139 total entries; 100% coverage for ExtraDelight blocks and items).

## Verification Results

- **Artifact**: `out/jars_r5/extradelight-neoforge-26.4-26.4-2.7.2.jar`
- **`toolchain/verify_jar.py`**:
  - `PASS`: `556 classes`, `max_major=69`, `errors=0`, `warnings=0`
  - `check_jar_links.py`: `rc=0` (`556 changed classes, 0 new problems`)
  - GL / GLFW / `GlStateManager` references: `0`
- **Asset / JSON / Lang Audit**:
  - `bad_json=0`, `bad_adv=0`, `plural_tags=0`
  - `bad_png=0`, `non_mod4=0`, `oob_uv=0`
  - `glm_files=22` (all 21 GLMs valid singular `condition`)
  - `item_defs=1494` (`100%` ExtraDelight item coverage)
  - `en_us.json`: `2139` keys (`100%` ExtraDelight block/item coverage)

## Round 37/38 RegistryDataLoader Fixes
- `data/extradelight/dimension_type/corn.json`: flattened `monster_settings.{monster_spawn_block_light_limit, monster_spawn_light_level}` up to top level (verified against vanilla MC 26.4 `dimension_type/*.json`).
- `data/extradelight/worldgen/biome/cornfield.json`: moved `minecraft:visual/{water_color, grass_color, foliage_color}` out of `attributes` into `effects: {water_color, grass_color, foliage_color}` (verified against vanilla MC 26.4 `badlands.json` and biome attr registry).
- Synced `work/r5-delight/extradelight/{src/generated/resources,build/resources/main}/...`.
- `verify_jar.py --skip-links`: `errors=0 warnings=0`. Final JAR: `11159752` B, SHA-256 `FAC4CF1CFA4299ED2142D9D72F80CBFA2E3796FCF58EEF16832853B2EEEABF15`.

## Stage-2 RegistryDataLoader Fixes (r39 -> r40)
- Switched `ItemStack.CODEC`/`OPTIONAL_CODEC` and `FluidStack.CODEC`/`OPTIONAL_CODEC` -> `ItemStackTemplate.CODEC`/`FluidStackTemplate.CODEC` (+ `ExtraCodecs.optionalEmptyMap`) with lazy materialization across 17 recipe classes (`FeastRecipe`, `ShapedWithJarRecipe`, `ToolOnBlockRecipe`, `DynamicJamRecipe`, `DynamicSkewerRecipe`, `DynamicToastRecipe`, `TanghuluRecipe`, `ChillerRecipe`, `DoughShapingRecipe`, `DryingRackRecipe`/`Serializer`, `EvaporatorRecipe`, `JuicerRecipe`, `MeltingPotRecipe`, `MixingBowlRecipe`, `MortarRecipe`, `OvenRecipe`, `VatRecipe`) + 2 JEI categories (`ChillerRecipeCategory`, `MeltingPotRecipeCategory`).
- Compiled remotely on `qa-host-a` (`C:\jdk-25\bin\javac.exe --release 25`, 37 classes, 0 errors, 0 stub leaks).
- JSONs migrated: `209` loot tables (`air`->`empty`, `block_state_property`->`match_block`), `3` advancements, `309` recipes (`utensil`, `cutting` `neoforge:ingredient_type`, `bottlefluid`, mixed compound arrays).
- Final JAR: `extradelight-neoforge-26.4-26.4-2.7.2.jar` (`11158975` B, SHA-256 `D6BD4961F7E8A5A624FEF85522B1C8CA3B5360FB87F6B038601EDB3E2D8F4A4D`, `verify_jar.py --skip-links`: `errors=0 warnings=0`).
