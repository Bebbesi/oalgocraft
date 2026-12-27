# immersive-mechanical — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `immersive_mechanical`
- **Version**: `26.4-0.0.0-pre6`
- **Output JAR**: `out/jars/immersive_mechanical-26.4-0.0.0-pre6.jar` (855,681 B)
- **SHA-256**: `632A089DC31BFE14756AC885105DD8038AA41B34A6FEE7E8D5AAD3851D144786`
- **Target stack**: MC `26.4` / NeoForge `26.4.0.32-beta` / Java `25` (`--release 25`, bytecode major `69`) / Vulkan (`RenderPearl`)
- **Verification**: `verify_jar.py` `PASS` — `222 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0 (222 changed classes, 0 new problems)` (including strict JSON/mcmeta/advancement checks).

## Key Changes
- **Build & Metadata**:
  - Upgraded to Gradle `9.9.4`, ModDevGradle `2.0.150`, Java 25 (`--release 25`).
  - Wired `compileOnly` against `ImmersiveEngineering-Suite-26.4`, `Create-Suite-26.4`, `JEI-Suite-26.4`, `Jade-mc26.4-NeoForge-26.4.1`, `KubeJS-Suite-26.4`, and nested libs (`Registrate-MC26.4-1.6.0+nknown`, `BlockModelSplitter-2.0.1`, `DualCodecs-0.1.2-mc26.4`).
  - Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), `pack.mcmeta` (`pack_format: 104, min_format: 84, max_format: 129`), and `immersive_mechanical.mixins.json` (`compatibilityLevel: "JAVA_25"`, moved client mixins `BasicClientPropertiesMixin` & `DynamicModelMixin` to `"client"`, removed unused `StructureTemplateManagerMixin` & `IEOBJItemRendererInvoker`).
  - Excluded dead datagen (`data/**`, `registrate/devData/**`, `IMLootHelper.java`), unused `FlyWheelParticleModel.java`, and optional `immersive_engineering_js`-only KubeJS schemas (`IMKubeJSPlugin` kept as no-op).
- **Transfer API & Core MC 26.4 APIs**:
  - Migrated all item/fluid/energy handlers & capabilities to `ImmersiveEngineering-Suite-26.4`'s `blusunrize.immersiveengineering.api.compat.transfer.*` bridge (`IECapabilities`, `ItemStackHandler`, `FluidTank`, `IEnergyStorage`, `IItemHandler`, `IFluidHandler`, `SlotItemHandler`, `FluidUtil`).
  - Migrated `ResourceLocation` -> `Identifier`, `ModConfig.Type.SERVER` -> `SYNCED`, `Mth.clamp(int/float)` -> `Math.clamp`, `ChunkPos` record accessors (`.x()`, `.z()`, `ChunkPos.containing`), `level.isClientSide()`, `getMinY()`, `BlockSoundSets`, `HolderSetCodec`, `Blocks.COPPER_BLOCK.weathering().unaffected()`, `NewDatapackRegistryEvent.worldRegistry`, `ValueIOSerializable` (`IMBEAttachmentData`), `ValueInput`/`ValueOutput` (`Landmine` + `hurtServer`), `CompoundTag` `*Or` getters, `ItemStack.CODEC` serialization, 5-arg `Slot(..., Slot.Section.INVENTORY)`, 5-arg `appendHoverText`, `affectNeighborsAfterRemoval`, `entityInside` (6-arg), `RenderShape.INVISIBLE`.
  - Updated `RecipeSerializer` (now final record) across `IERecipeEntry`, `RecipeBuilder`, `IMRecipe`, `IndustrialFurnaceRecipe`, `PyrolyseOvenRecipe`, and `LandmineDisguiseRecipe`.
  - Retargeted `RecipeManagerMixin` from removed `SimpleJsonResourceReloadListener.apply` to `RecipeMap.create(HolderLookup<Recipe<?>>)` using `ResourceKey<Recipe<?>>`.
  - Updated `DynamicModelMixin` to IE 26.4 `StandaloneModelKey` (`IEApi.ieLoc` intercept).
  - Updated `DynamicPackResources` (`MetadataSectionType`, `PackMetadataSection.SERVER_TYPE`, `InclusiveRange`) and `DynamicDataPackManager` (`openMetadata`/`openResources`).
  - Updated `MainMixinPlugin` to `LoadingModList.get()`.
- **Vulkan / GUI / Compat**:
  - Migrated all 4 GUI screens (`GreenHouseScreen`, `IndustrialFurnacesScreen`, `PyrolyseOvenScreen`, `SmallMiningMachineScreen`) to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `0xFF` alpha text colors, `ContainerInput`, and `gameMode.handleContainerInput`.
  - Migrated all 7 renderers (`GreenHouseRender`, `LaserTurretRender`, `LandmineRender`, `BearingRender`, `FlyWheelCoilRender`, `FlyWheelRender`, `SmallMiningMachineRender`, `CoilRender`) to `SubmitNodeCollector` + `EntityRenderState` + IE 26.4 `DynamicModel` + `RenderTypes` + `Sheets.cutoutBlockItemSheet()` — zero `RenderSystem.setShader*` / GL / GLFW calls.
  - Registered `TURRET_LASER` and all multiblock renderers via NeoForge 26.4 `DependentDeferredRegister.createBlockEntityRenderers`.
  - Updated JEI (`IMJei`, `MineralMixCategory`, `GeneratorFuelCategory`, `PyrolyseOvenCategory`, `LandmineDisguiseCraftingExtension`) and Jade 26.4 (`CoilIconProvider` -> `Element` / `JadeUI.item`).
- **Data & Assets**:
  - Fixed all 16 `minecraft:recipe_unlocked` advancements (`"recipe"` string -> `"recipes": [...]` array).
  - Flattened all 32 recipe JSONs to MC 26.4 flat string ingredients (`"mod:item"`, `"#tag"`).
  - Generated 34 `assets/immersive_mechanical/items/*.json` item definitions.
