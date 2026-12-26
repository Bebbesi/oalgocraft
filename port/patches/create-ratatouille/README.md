# Ratatouille (`ratatouille`) — MC 26.4 Port

- **Source:** Decompiled from upstream 1.21.1 JAR `sources/create-ratatouille/jars/create_ratatouille-1.21.1-1.4.1.jar` using Vineflower (per #312, replacing the stale 1.19.2 git repo).
- **Output JAR:** `i:\Desktop\oalgo 25.12.2026\out\jars\ratatouille-1.4.1-mc26.4.jar`
- **Size:** `863,739` bytes
- **Classes:** `125` (`max_major=69`, compiled with `--release 25`)
- **SHA-256:** `43C82A2C9519593C7EF08D7F4C7415524012DB42AE24C4CFA6D848865E289946`
- **Target:** MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` (`Create-Suite-26.4.jar`) / Farmer's Delight (`FarmersDelight-Suite-26.4.jar`) / JEI (`JEI-Suite-26.4.jar`) / Java `25` / Vulkan

## Verification

```
[PASS] ratatouille-1.4.1-mc26.4.jar: 125 classes, max_major=69, errors=0, warnings=0
[LINK] check_jar_links.py rc=0:
  125 changed classes, 0 new problems
SUMMARY: jars=1 errors=0 warnings=0
```

- GL/GLFW/`GlStateManager`/`dev.oalgocraft.port` hits: `0`
- `assets/ratatouille/items/*.json`: `51`
- `data/*/recipe/**/*.json`: `100`
- Worldgen issues: `0`
- Loot table & advancement schema checks: `PASS` (`condition.type`, `recipes` array)

## Summary of Changes

- Replaced stale 1.19.2 sources with Vineflower-decompiled `create_ratatouille-1.21.1-1.4.1.jar` (120 top-level Java files + resources; stripped `META-INF/jarjar`, `MANIFEST.MF`, `.cache`).
- Updated `gradle.properties` (`mod_id=ratatouille`, `mod_name=Ratatouille`, `mod_version=1.4.1-mc26.4`, `mod_group=org.forsteri.ratatouille`), `build.gradle` (added `FarmersDelight-Suite-26.4` + `sable-companion`), and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge`, `minecraft`, `create`, `farmersdelight`, `ratatouille.mixins.json`).
- Updated `ratatouille.mixins.json` (`JAVA_25`, removed refmap) and all 5 mixins against live MC 26.4 / Create 6.0.11 / Farmer's Delight 26.4 jars: `AirCurrentMixin`, `AirFlowParticleMixin`, `FarmBlockMixin` (`FarmlandBlock.isNearWater`), `NozzleBlockEntityMixin` (`@ModifyArg` on `tick -> Level.addParticle`), `RichSoilFarmlandBlockMixin` (`isNearWater`, 2-arg `FarmlandBlock` ctor).
- Separated client initialization into `RatatouilleClient` (`@Mod(value = Ratatouille.MOD_ID, dist = Dist.CLIENT)`): `CRPartialModels.init()`, `PonderIndex.addPlugin(new CRPonderPlugin())`, `ClientRegistries.PARTICLE_PROVIDER`.
- Migrated NeoForge 26.4 Transfer API (`Capabilities.Item.BLOCK`, `Capabilities.Fluid.BLOCK`, `CreateItemStackHandler`, `CombinedResourceHandler<ItemResource>`, `TransferHelper`, `ResourceHandler<FluidResource>` in `CompostFluidTank`), `SmartBlockEntity` `write/read` (`BlockPos.CODEC`, `getIntOr`, `getCompoundOrEmpty`, `Optional` NBT helpers), `RecipeManager` via `ServerLevel.recipeAccess()`, and `AbstractCookingRecipe.cookingTime()`.
- Removed obsolete `FluidType` density/lighter-than-air calls (`CRFluids`, `CompostFluidTank`, `CompostTowerBlockEntity`, `CompostTowerRenderer`, `IrrigationTowerBlock`, `IrrigationTowerBlockEntity`, `IrrigationTowerRenderer`), adding `isSameFluid`, `isGas`, and `getFluidDensity` helpers in `CompostFluidTank`.
- Updated `CompostTowerBlockItem` / `OvenBlockItem` to sanitize `DataComponents.BLOCK_ENTITY_DATA` (`TypedEntityData`) inside `place(...)` instead of removed 5-arg `updateCustomBlockEntityTag`.
- Updated `OvenBlockEntity.Inventory` recipe selection to run in `onContentsChanged(int, ItemStack)` (transaction-commit safe, avoiding removed `TransactionContext.addCloseCallback`).
- Migrated blocks/items to MC 26.4 (`affectNeighborsAfterRemoval`, 8-arg `updateShape`, `BonemealSource.INTERACTION`, `Prediction.SERVER_ONLY`, `ItemCooldowns.addCooldown(ItemStack, int)`, `player.addItem`, `DataComponents.EQUIPPABLE`, `EntityTypes.PIG`, `EntitySpawnReason.EVENT`, `BlockSoundSets`, `LightCoordsUtil`).
- Replaced removed `FurnaceFuelBurnTimeEvent` (`CRFuels.java`) with `data/neoforge/data_maps/item/furnace_fuels.json`.
- Updated all renderers (`CompostTowerRenderer`, `IrrigationTowerRenderer`, `MechanicalDemolderRenderer`, `OvenFanRenderer`, `SpreaderRenderer`, `SqueezeBasinRenderer`, `ThresherRenderer`) to `com.simibubi.create.foundation.render.{CachedBuffers,CreateItemRenderHelper,CreateSuperByteBuffer,MultiBufferSource,RenderTypes}`, `net.minecraft.client.renderer.rendertype.RenderTypes.solidMovingBlock()`, and `PoseStack.rotateDegrees(Axis, float)`.
- Updated all 12 JEI integration files (`RatatouilleJei`, `AssemblyCategory`, `BakeSmokingCategory`, `BakingCategory`, `CompostingCategory`, `DemoldingCategory`, `FreezingCategory`, `SqueezingCategory`, `ThreshingCategory`, `AnimatedCompostTower`, `AnimatedDemolder`, `AnimatedOven`, `AnimatedSqueeze`, `AnimatedThresher`) to `GuiGraphicsExtractor`, `Matrix3x2fStack`, `0xFF` alpha text colors, `CreateRecipeCategory.getResultItem`, `FluidIngredient.fluids()`, `Ingredient.items()`, and `GuiGameElement.submit(graphics)`.
- Normalized resources: `pack.mcmeta` (`[104,0]`..`[129,0]`), singular data dirs, flattened 97+ recipes, fixed 18 fluid ingredients (`"fluid"`/`"type":"neoforge:single"` -> `"ingredient"`), flattened 2 `sequenced_assembly` sequence item objects, updated 9 `loot_table/blocks/*.json` to MC 26.4 `"condition": {"type": "minecraft:survives_explosion"}`, updated 23 `recipe_unlocked` advancements to `"recipes": [...]`, generated 51 `assets/ratatouille/items/*.json`.

## Caveats

- Sable sub-level crop lookup inside `SpreaderBlockEntity.addCorpBuffer` was simplified to the main level so `sable-companion` remains strictly optional at runtime.
- `CRBlocks` keeps Create's standard double-indirected `CreateRegistrate.blockModel(() -> OvenModel::standard)` / `CompostTowerModel::standard` supplier pattern (matching `AllBlocks`), and `SpreaderParticleData` implements Create's `ICustomParticleDataWithSprite` (meta factory only invoked from `RatatouilleClient` on `Dist.CLIENT`).
- 4 benign `[removal]` deprecation warnings (`VecHelper.getCenterOf` and `NBTHelper.writeCompoundList`).
- `CompostFluidTank.getFluidDensity` / `isGas` hardcodes Ratatouille's own fluid densities (`bio_gas`: `-150`, `compost_tea`: `1050`, `compost_fluid`: `1400`, `compost_residue_fluid`: `1450`, others: `1000`) because NeoForge 26.4 removed `FluidType`.
