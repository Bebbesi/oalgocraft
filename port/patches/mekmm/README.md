# Mekanism: MoreMachine (`mekmm`) 1.4.3 — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `mekmm` (packages: `com.jerry.mekmm`, `com.jerry.mekaf`, `com.jerry.meklg`, `com.jerry.meklm`)
- **Output JAR**: `out/jars/mekmm-1.4.3-mc26.4.jar` (3,568,764 bytes)
- **SHA-256**: `27999225E90005BD02D19CC2334627CF56016CA281D7F4F5C5FF189ADDA410EB`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Mekanism `10.8.0` (`Mekanism-Suite-26.4.jar`) / Java `25` (`--release 25`, bytecode major `69`) / Vulkan
- **Verification**:
  - `gradlew.bat build --no-daemon`: `BUILD SUCCESSFUL` (`build2.log`)
  - `toolchain/verify_jar.py`: `PASS` (`508 classes, max_major=69, errors=0, warnings=0`, `check_jar_links.py rc=0: 508 changed classes, 0 new problems`)
  - Bytecode audit: `0` references to `org/lwjgl/opengl`, `org/lwjgl/glfw`, `GlStateManager`, `dev/oalgocraft/port`, `HelloWorldMod`; `0` server-reachable `net/minecraft/client/` leaks (10 unreferenced `holiday_info` classes have 0 non-holiday callers)
  - All 16 mixin targets in `mekmm.mixins.json` verified as concrete classes in Mekanism 10.8.0

## Key Changes

### 1. Metadata, Mixins & Access Transformer
- Removed template package `dev/oalgocraft/port/`.
- `META-INF/neoforge.mods.toml`: `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `mekanism="[10.8,)"`, wired `mekmm.mixins.json` and `META-INF/accesstransformer.cfg`.
- `META-INF/accesstransformer.cfg`: removed legacy `GuiGraphics` entry; retained `Biome.getTemperature(BlockPos)F`.
- `mekmm.mixins.json`: `JAVA_25`, 13 common + 3 client mixins, no refmap, removed `MixinMekanismEmi`.
- `pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`.
- Restored `META-INF/services/com.jerry.mekmm.api.datamaps.IMoreMachineDataMapTypes` and `META-INF/services/mekanism.common.integration.computer.IComputerMethodRegistry`.
- **`MixinMekanismBlocks.java` ordinal shift fix (CRITICAL)**: Mekanism 10.8.0 shifted all `BlockDeferredRegister.register(String, Function, BiFunction)` ordinals in `MekanismBlocks.<clinit>` by `+1`; updated all 9 `@ModifyArg` ordinals (`13→14`, `18→19`, `19→20`, `20→21`, `21→22`, `22→23`, `23→24`, `31→32`, `33→34`) so `CHEMICAL_OXIDIZER`, `CHEMICAL_DISSOLUTION_CHAMBER`, `CHEMICAL_WASHER`, `CHEMICAL_CRYSTALLIZER`, `PRESSURIZED_REACTION_CHAMBER`, `ISOTOPIC_CENTRIFUGE`, `NUTRITIONAL_LIQUIFIER`, `PIGMENT_EXTRACTOR`, and `PAINTING_MACHINE` match their exact fields.
- **`MixinTileEntity*`**: updated to `energyContainer()`, `0`, trailing `problemPath()`, and Mekanism 10.8 book category generics (`Oxidizing`, `PigmentExtracting`, `Painting`).

### 2. MC 26.4 / Mekanism 10.8.0 API & Transfer API Migration
- **Block/Item Registration IDs**: Fixed `BlockMoreMachineResource` + `MoreMachineBlocks.registerResourceBlock` to pass `props` through instead of calling `BlockBehaviour.Properties.of()` (preventing `NullPointerException: Block id not set` during `RegisterEvent`). Fixed `MoreMachineBlocks` missing parens on replicators, `Function<Properties, BLOCK>`, `Predicate<ItemResource>`, `HeatCapacitorBuilder.basicCreator(...)`, and `OreBlockType` using `BlockItem`.
- **Energy / Fluid / Chemical / Item Transfer API**: Migrated all tiles, factories, generators, and `ComputerEnergyContainerWrapper` to NeoForge 26.4 `Transaction.openRoot()`, `IEnergyContainer.{getAmountAsLong,getCapacityAsLong,getNeededAsLong}`, `ChemicalInventorySlot.{fillTankFromSlot,drainTankIntoSlot,fillTankOrConvert}` (5-arg `fillOrConvert`), `FluidInventorySlot.{fillTankFromSlot,drainTankIntoSlot}`, `EnergyInventorySlot.{drainContainerIntoSlot,fillContainerOrConvert}`, `InputInventorySlot.at` 2-arg `BiPredicate`, and `ItemStack.typeHolder()`. Replaced `chemicalTank.setEmpty(tx)` with `extract(..., AutomationType.INTERNAL)` on `TileEntityPlantingFactory` and `TileEntityReplicatingFactory`.
- **Slot Sections & Recipes**: Replaced removed `Slot.Section.EXTRA` with `Slot.Section.{INPUT,SECOND_INPUT,RESULT}`. Converted `RecipeSerializer<T>` to `new RecipeSerializer<>(codec, streamCodec)`, `RecipeContainers.of(...)` to `new RecipeContainers(...)`, `IngredientCreatorAccess.chemicalStack().fromHolder(...)`, `IngredientCreatorAccess.item().fromHolder(...)`, and `InputHelper.getInputHandler(...)`. Implemented `hasItemOutput()` across `TileEntityRecipeMachine` subclasses and updated `TileEntityMoreMachineFactory` to `updateAndProcess(serverLevel)` and `OneInputCachedRecipe` constructor.
- **Heat & World APIs**: Migrated `TileEntityWirelessTransmissionStation` to `ITileHeatHandler.simulate(tx)` / `simulateAdjacent(tx)` and `IHeatHandler.{getTemperature,handleHeat(double, tx)}`. Updated `WorldUtil` (`getBaseTemperature()`, `getDefaultClockTime()`, `getRandom()`, `getLightDampening()`), `MoreMachineBounding` (`LevelReader`, `getUnitVec3i()`), and `MoreMachineBlockShapes` (`Map<Direction, VoxelShape>` via `VoxelShapeUtils.rotateHorizontal`).
- **Upgrades & DataMaps**: Migrated `MoreMachineBlockTypes` to `AttributeUpgradeSupport.DEFAULT_MACHINE_UPGRADES` / `withEnergyUsage` / `withEnergyStorage`, `MoreMachineDataMapTypes` to `MekanismRegistries.Keys.CHEMICAL`, and `MoreMachineChemicals` to `.key().identifier().getPath()`.
- **Client / GUI / Vulkan**: Migrated GUIs and widgets to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `extractWidgetRenderState(guiGraphics)`, `GuiBar.renderBarContents(guiGraphics, double)`, `GuiTextField.configureDigitalBorderInput(Consumer)`, `IClickable.onClick(element, event, doubleClick)`, `GuiSequencedSlotDisplay` with `SlotDisplay.Composite`, `IGuiWrapper.getImageWidth()`, `isFocused()`, and `0xFF`-alpha colors (`0xFF101010`). Fixed `ClientRegistration` BER ambiguity via `registerSimple(...)`.
- **JEI**: Updated `MoreMachineJEI`, `MMCatalystRegistryHelper`, `MoreMachineRecipeViewerRecipeType` (`IHasTranslationKey` lambdas on `FakeRVRecipeType`), and all 7 recipe categories (`SlotDisplay.Composite`, `getCodec`, `getIdentifier`, `RecipeIngredientRole.INPUT` replacing removed `CATALYST`).

### 3. Data & Asset Normalization
- Zero legacy plural directories under `data/` (`loot_table/blocks`, `recipe/`, `advancement/`).
- 307/307 recipes flattened to `"ingredient"` string schema.
- 203 `assets/{mekmm,mekanism}/items/*.json` definitions added.
- 180/180 loot tables migrated.
- 6 chemical datapack JSONs in `data/mekmm/mekanism/chemical/`.

## Excluded Optional Compatibility / Dead Code (`build.gradle`)
Excluded in `sourceSets.main.java.exclude` because upstream targets are absent or superseded in the MC 26.4 environment (0 remaining internal callers):
- `dev/oalgocraft/**` (template stub)
- `com/jerry/datagen/**`, `com/jerry/mekmm/api/datagen/**` (pre-generated resources already bundled)
- `com/jerry/mekmm/mixin/MixinUpgrade.java`, `com/jerry/mekmm/mixin/MixinUpgradeUtils.java` (Mekanism 10.8 upgrade system is now datapack/Holder-based)
- `com/jerry/mekmm/client/recipe_viewer/emi/**`, `com/jerry/mekmm/mixin/client/recipe_viewer/MixinMekanismEmi.java` (EMI absent; JEI active)
- `com/jerry/mekmm/common/integration/ultimine/**` (FTB Ultimine integration)
- `com/jerry/mekmm/common/integration/crafttweaker/**` (CraftTweaker absent)
- `com/jerry/mekmm/common/integration/{recipe,ae2,immersiveengineering,mysticalagriculture}/**` (0 callers anywhere in codebase)

## Known Caveats
- `TileEntityMoreMachineFactory.sortInventory()` is currently a no-op stub pending MC 26.4 Transfer API slot-swap helper.
- `TileEntityMoreMachineFactory.findRecipe(...)` and replicator `getRecipeType()` / `getRecipe(int)` return `null` (replicators remain data-map driven via `IMoreMachineDataMapTypes`).
- `MMRecipeViewerUtils` returns `List.of()` for synthetic replicator recipe previews.
- `jei` `addRecipeCatalyst(ItemLike, IRecipeType<?>...)` emits deprecation-for-removal compiler warnings (11 total warnings, 0 errors); still functional in `JEI-Suite-26.4.jar`.
- Evolved Mekanism (`evolvedmekanism`) optional tier integration disabled (`isEMLoadAndTierOrdinalAboveOverLocked()` returns `false`).

## Macro-Wave 1 RegistryDataLoader Fix (#722 -> v8)
- **3 loot tables (`large_heat_generator`, `solar_heat_generator`, `wireless_transmission_station`)**: Removed obsolete `"mekanism:heat_data"` from `copy_components.include`.
- **65 recipe errors (61 `planting` + 3 `recycler` + 1 `presser`)**: Migrated `BasicPlantingRecipe`, `BasicRecyclerRecipe`, `BasicStamperRecipe`, `BasicTripleItemToItemRecipe`, `BasicPresserRecipe`, `PlantingRecipeSerializer`, `RecyclerRecipeSerializer`, and `MoreMachineRecipeSerializer` from `ItemStack.CODEC` / `ItemStack.STREAM_CODEC` (and eager `ItemStack` storage) to `ItemStackTemplate.CODEC` / `ItemStackTemplate.STREAM_CODEC` (lazy `.create()` at runtime, matching Mekanism 10.8.0's `BasicSawmillRecipe` / `BasicItemStackToItemStackRecipe`).
- **Verify**: `verify_jar.py` 509 classes, max_major=69, errors=0, warnings=0, 0 new link problems.

## Incomplete Recipe Polish (#849 -> v9)
- **Root cause (65 non-fatal ERRORs)**: `BasicPlantingRecipe`, `BasicRecyclerRecipe`, `BasicStamperRecipe`, and `BasicTripleItemToItemRecipe` returned `PlacementInfo.NOT_PLACEABLE`, causing Mekanism 10.8.0's `MekanismRecipeType` to log `Incomplete recipe detected`.
- **Fix**: Implemented lazy `PlacementInfo.create(...)` matching Mekanism's `SingleInputRecipe$ItemInputRecipe.placementInfo()`.
- **Verify**: NERV `verify_jar.py` 509 classes, max_major=69, errors=0, warnings=0, 0 new link problems.

## Round 3 Live Probe Fix (#1029 -> v10)
- **Root cause (6 blocks `AttributeEnergy` crash on `setBlock`)**: Mekanism 10.8.0's `.withEnergyStorage(LongSupplier)` registers `AttributeEnergyStorage` (not `AttributeEnergy`); `AttributeEnergy` is only added by `.withEnergyUsage(...)`.
- **Fix**:
  - `TileEntityMoreMachineGenerator.java:58`: switched `Attribute.getOrThrow(getBlockHolder(), AttributeEnergy.class).getStorage()` -> `Attribute.getOrThrow(getBlockHolder(), AttributeEnergyStorage.class).getAsLong()` (fixes `solar_heat_generator`, `large_gas_burning_generator`, `large_wind_generator`, `large_heat_generator`).
  - `MoreMachineBlockTypes.java`: added `.withEnergyUsage(() -> 0)` before `.withEnergyStorage(...)` on `WIRELESS_CHARGING_STATION` and `WIRELESS_TRANSMISSION_STATION`.
- **Verify**: Spliced 2 compiled `.class` files (`major=69`) into `out/jars/mekmm-1.4.3-mc26.4.jar` (3,576,809 B, SHA-256 `22D9511989F1F436A74305AE12C68884997D7FFC7D5D6AACB5CE8129B3F32255`), preserving all Round 2 LED/model/JSON patches. `verify_jar.py --skip-links`: `PASS, 509 classes, max_major=69, errors=0, warnings=0`.

## Round 3 Live Probe Fix (#1035 -> v11)
- **Root cause (2 `setBlock` errors + 1 latent `setupIOConfig` overload mismatch)**:
  - `TileEntityWirelessChargingStation.<init>`: `setupItemIOConfig(chargeSlot, dischargeSlot, null)` triggered `InventorySlotInfo.<init>:13` NPE (`List.of(null)`); `setupIOConfig(ENERGY, energyContainer, RelativeSide.FRONT)` resolved to generic `setupIOConfig(type, CONTAINER, CONTAINER)` (`ClassCastException: RelativeSide cannot be cast to IEnergyContainer`).
  - `TileEntityWirelessTransmissionStation.<init>`: 4 `setupIOConfig(type, container, RelativeSide.*)` calls resolved to the 2-container overload.
  - `TileEntityPlantingStation.<init>`: latent `setupIOConfig(CHEMICAL, chemicalTank, RelativeSide.RIGHT)` when `randomizedConsumption` is `false`.
- **Fix**:
  - `TileEntityWirelessChargingStation`: `setupIOConfig(TransmissionType.ITEM, chargeSlot, dischargeSlot)` + `setupIOConfig(TransmissionType.ENERGY, energyContainer).setDataType(DataType.INPUT, RelativeSide.FRONT)`.
  - `TileEntityWirelessTransmissionStation`: switched all 4 to 2-arg `setupIOConfig(type, container).setDataType(DataType.INPUT_OUTPUT, side)`.
  - `TileEntityPlantingStation`: switched to 2-arg `setupIOConfig(CHEMICAL, chemicalTank)` + `setDataType(DataType.INPUT_OUTPUT, RelativeSide.RIGHT)` + `setCanEject(false)`.
- **Verify**: Spliced 3 TileEntity `.class` files + `$ComputerHandler` inner classes (`major=69`) into `out/jars/mekmm-1.4.3-mc26.4.jar` (3,577,041 B, SHA-256 `8F436CFDC6486E4BF233970B6631D23DDF7B776D57EFBCBEDCC59B451C500A81`). `verify_jar.py --skip-links`: `PASS, 509 classes, max_major=69, errors=0, warnings=0`.

## Replicator Screen Fix (2026-12-30)
- Replicators and replicating factories return `null` from `getRecipeType()`. Mekanism's `GuiMekanismTile.createRecipeBookComponent` now skips the recipe book for them instead of throwing, which had kicked the player. Applied to `Mekanism-Suite-26.4.jar` by `port/tools/patch_mekanism_recipe_book_null_type_26_4.py`.
