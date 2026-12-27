# mekapumps (MC 26.4 / NeoForge 26.4.0.32-beta / Java 25)

- **Source**: `mekapumps-1.0.2.jar` (1.21.1 NeoForge, decompiled)
- **Output**: `out/jars/mekapumps-26.4.0-1.0.2.jar`
- **Mod ID**: `mekapumps`
- **Dependencies**: `mekanism` 10.8 (`Mekanism-Suite-26.4.jar`)
- **Verification**: `verify_jar.py` PASS — 19 classes, `max_major=69`, 0 errors, 0 warnings, 0 new link problems.

## Changes
- Retargeted build to Gradle 9.9.4 + ModDevGradle 2.0.150 + NeoForge 26.4.0.32-beta + Java 25 (`--release 25`).
- Updated `MekaPumps`: `ModConfig.Type.COMMON` -> `ModConfig.Type.SYNCED`; client screen registration moved to `MenuScreenDeferredRegister` via `FMLEnvironment.getDist() == Dist.CLIENT`.
- Updated `GuiHyperPump`: `GuiGraphics` -> `GuiGraphicsExtractor`, `EnergyDisplay.of(handler, false)`, `fluidTank.resource()` / `amountAsLong()` / `getNeededAsLong(...)`.
- Updated `TileEntityHyperPump` for **Mekanism 10.8.0** + **NF 26.4 Transfer API**:
  - `IFluidTankHolder`/`IEnergyContainerHolder`/`IInventorySlotHolder` -> `IContainerHolder<T>` / `ISingleContainerHolder<T>` via `MekContainerHelper` and `BasicSingleHolder`.
  - `Slot.Section.INPUT` / `RESULT` / `FUEL` for Mekanism inventory slots.
  - Wrapped server tick transfer logic in `Transaction.openRoot()` (`tx.commit()`).
  - Replaced `IFluidHandler` cache with `Capabilities.FLUID.createCache(...)` returning `BlockCapabilityCache<ResourceHandler<FluidResource>, Direction>`, and cleared `fluidTargets` + cached upgrade `Holder`s inside `setLevel(Level)` to prevent cross-world leaks.
  - Replaced `Upgrade.FILTER`/`SPEED` enum constants with `UpgradeIds.FILTER`/`SPEED` resolved from `MekanismRegistries.Keys.UPGRADES` via `getComponent().getUpgrades(...)`.
  - Cached static `WATER_RESOURCE` and used `MekanismFluids.HEAVY_WATER.asResource()` (zero per-tick allocation).
  - Renamed helper method `getEnergyContainer()` -> `machineEnergy()` (parent method is `final`).
- Updated `BlockHyperPump` / `PumpBlockTypes` / `PumpBlocks`: `BlockDeferredRegister.registerMekItem`, `MekanismBlockItem`, `withEnergyUsage`/`withEnergyStorage` (1:1 FE), `AttributeUpgradeSupport.DEFAULT_MACHINE_UPGRADES`.
- Updated `PumpUpgradeRecipe` / `PumpUpgradeSerializer`: MC 26.4 `CraftingRecipe` API (`assemble(CraftingInput)`, `group()`, `placementInfo()`, `display()`, `showNotification()`, `ShapedRecipe.SERIALIZER`).
- Converted all 4 `data/mekapumps/recipe/*.json` shaped recipe keys from object form to MC 26.4 string form.
- Generated 4 missing MC 26.4 `assets/mekapumps/items/<tier>_electric_pump.json` definitions.
- Updated `META-INF/neoforge.mods.toml` and `pack.mcmeta` (`min_format: 104, max_format: 129`).
