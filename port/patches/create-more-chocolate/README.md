# create-more-chocolate (`create_chocolate` 3.6.0) — MC 26.4 Port

- **Output JAR**: `out/jars/create_chocolate-26.4-3.6.0.jar`
- **Size**: 583,659 bytes
- **SHA-256**: `E99D2D2510370C02FA996EA43F54DC67857E2A558239344945C5707EA6F4AAE9`
- **Target Stack**: Minecraft 26.4, NeoForge 26.4.0.32-beta, Create-Suite 26.4 (6.0.11), Java 25 (`--release 25`, bytecode major 69), Vulkan renderer
- **Classes**: 27 compiled classes (22 Java source files kept, 3 obsolete datagen-only worldgen classes removed)
- **Verification**: `verify_jar.py` `[PASS]` (`27 classes, max_major=69, errors=0, warnings=0`, `check_jar_links.py rc=0: 27 changed classes, 0 new problems`)
- **Zero forbidden calls**: 0 `RenderSystem`, 0 `FogShape`, 0 OpenGL/GLFW/`GlStateManager`, 0 `net.neoforged.neoforge.fluids.FluidType`, 0 `dev/oalgocraft/port`

## Key Migration Changes

1. **Fluids & Fog (Vulkan-safe, ZERO `RenderSystem` calls)**
   - Migrated all 7 fluids (`dark_chocolate`, `white_chocolate`, `caramel`, `royal_chocolate`, `vegan_chocolate`, `apple_sauce`, `almond_milk`) from removed `FluidType` + dual Source/Flowing pairs to single unified `ModFluids.ChocolateFlowingFluid extends BaseFlowingFluid` using `Fluid.Properties.of()` + `FluidPropertiesExtension`.
   - Rewrote `ModFluidTypes.java` as a clean client-side helper registering `IClientFluidExtensions` (overlay texture, `modifyFogColor` with `Vector4f`, `modifyFogRender` with `FogData`) and `RegisterFluidModelsEvent` (`FluidModel.Unbaked` with `Material` + `FluidTintSource`).
   - Added `assets/create_chocolate/atlases/blocks.json` to stitch `fluid/` sprites into the blocks atlas.
   - Renamed stray space in `assets/create_chocolate/textures/fluid/white_chocolate_still.png .mcmeta` -> `white_chocolate_still.png.mcmeta`.
   - Removed legacy `ItemBlockRenderTypes.setRenderLayer` and `EventBusSubscriber.Bus` from `CreateChocolate.java`.

2. **Blocks & Items (all `.setId(...)` guaranteed)**
   - `ModBlocks`: switched all registrations to `BLOCKS.registerBlock(name, factory, () -> props)` and `ModItems.ITEMS.registerSimpleBlockItem(...)`. Updated `SoundType.WOOD` -> `BlockSoundSets.WOOD`, `Blocks.BROWN_WOOL` -> `Blocks.WOOL.brown()`, `BlockSetType.OAK` -> `BlockSetType.DEFAULT_WOOD`, `noCollission()` -> `noCollision()`. Removed stale `@Override` annotations on `getFlammability`/`getFireSpreadSpeed`.
   - `AlmondLeavesBlock`: passed `Optional.empty()` to `LeavesBlock` constructor.
   - `ModFlammableRotatedPillarBlock`: replaced removed `AxeItem` check with `ItemTags.AXES`.
   - `RoyalChocolateCakeBlock`: `MobEffects.MOVEMENT_SPEED` -> `MobEffects.SPEED`.
   - `ModItems`: switched all registrations to `ITEMS.registerItem` / `ITEMS.registerSimpleItem` (guaranteeing `.setId(...)` and fixing `HARD_CHOCOLATE_BOOTS` durability typo). Migrated `ItemNameBlockItem` -> `BlockItem` with `.useItemDescriptionPrefix()`, cake items with `.useBlockDescriptionPrefix()`, armor to `props.humanoidArmor(material, ArmorType.*)`, and tools to `props.{pickaxe,axe,shovel,hoe,sword}(ToolMaterial, dmg, spd)`.
   - `DrinkItem`: `UseAnim` -> `ItemUseAnimation`.
   - `ModFoods`: separated `FoodProperties` and `Consumable` (`Consumables.defaultFood()` / `defaultDrink()`, `.consumeSeconds(0.8F)` for former `.fast()`, `ApplyStatusEffectsConsumeEffect`), renamed `MOVEMENT_SPEED`->`SPEED`, `DAMAGE_RESISTANCE`->`RESISTANCE`, `JUMP`->`JUMP_BOOST`, `DAMAGE_BOOST`->`STRENGTH`.
   - `ModArmorMaterials` & `ModToolTiers`: migrated to MC 26.4 `ArmorMaterial` record + `EquipmentAssets.ROOT_ID` and `ToolMaterial` record with item repair tags (`repairs_*_armor.json`, `*_tool_materials.json`). Fixed `HARD_CHOCOLATE_TOOL` incorrect blocks tag from `NEEDS_IRON_TOOL` -> `INCORRECT_FOR_IRON_TOOL`, royal -> `INCORRECT_FOR_DIAMOND_TOOL`.
   - Added `assets/create_chocolate/equipment/{hard_chocolate,royal_chocolate}.json` and copied armor layer PNGs to `textures/entity/equipment/{humanoid,humanoid_leggings}/`.

3. **Worldgen, Loot Modifiers, Loot Tables, and Recipes**
   - Removed obsolete datagen-only `ModBiomeModifiers.java`, `ModConfiguredFeatures.java`, `ModPlacedFeatures.java`.
   - Updated `ModTreeGrowers.java` to MC 26.4 `TreeGrower(WeightedList, WeightedList, WeightedList, ResourceKey<Feature>)` using `Registries.FEATURE`.
   - Migrated `data/create_chocolate/worldgen/configured_feature/almond.json` -> `worldgen/feature/almond.json` (flat MC 26.4 schema with `below_trunk_provider: "minecraft:soil_beneath_tree"` and `id`/`properties` state providers). Updated `placed_feature/almond_placed.json` `would_survive.state`.
   - Migrated `AddItemModifier.java` to NF 26.4 `LootModifier(Optional<Holder<LootItemCondition>>, int)` constructor/codec.
   - Migrated all **68** loot tables and **2** global loot modifiers (`vanilla_seed_to_short_grass.json`, `vanilla_seed_to_tall_grass.json`) to MC 26.4 schema (`condition` singular, `type` instead of `condition`/`function` inside objects, `modifier` instead of `functions`, `minecraft:match_block` instead of `block_state_property`, `minecraft:tool/can_shear` & `can_silk_touch`, integer `rolls`/`count`).
   - Unwrapped **99** Create recipe `results[].item: {"id": ...}` wrappers to Create 26.4 flat `results[]: {"id": ...}` format (0 legacy `"item":`/`"tag":` remaining across 204 recipes).
