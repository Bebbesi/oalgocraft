# ModularBees — MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 Port

- **Mod ID**: `modularbees`
- **Target Version**: `26.4-3.4-neoforge`
- **Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`), Vulkan/RenderPearl
- **Output JAR**: `out\jars\modularbees-26.4-3.4-neoforge.jar`
- **Dependencies**: `glodium` (in `AE2-Suite-26.4`), `productivebees-26.4-13.13.0`, `productivelib-26.4-0.2.0` (nested); optional `ae2`, `jei`, `computercraft`, `mekanism`, `kubejs`

## Verification
- Built cleanly with Gradle `9.9.4` + ModDevGradle `2.0.150` + Temurin JDK `25.0.5.1+2-LTS`
- `verify_jar.py`: `PASS` (210 classes, `max_major=69`, 0 errors, 0 warnings, 0 new link problems, strict JSON/mcmeta/advancement checks clean)
- Zero `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, or `GlStateManager` references in compiled bytecode
- Zero `dev/oalgocraft` split-package leftovers

## Key Changes
1. **Core / Registry / Config**:
   - `ModConfig.Type.COMMON` -> `LOCAL`.
   - `MBRegistryHandler` decoupled from Glodium's `DeferredRegister`-based `RegistryHandler`, registering blocks, items, block entity types, single-fluid `dragon_breath`, menus, recipe types/serializers, creative tab, and capabilities cleanly on NeoForge 26.4 events.
   - Explicit `BlockBehaviour.Properties.setId(...)` / `Item.Properties.setId(...)` added for all 21 blocks and 9 items.
   - `ModularBees` client-guards `TooltipHook` and `MBClientRegistryHandler.MENU_SCREENS` registration via `FMLEnvironment.getDist().isClient()`.
2. **Transfer API & Serialization**:
   - Migrated all capability hosts (`ItemHandlerHost`, `FluidHandlerHost`, `EnergyHandlerHost`), listeners (`SlotListener`, `TankListener`), proxies (`ProxyItemInventory`, `ProxyFluidInventory`), `RandomAccessTank`, `MBItemInventory`, `MBBigItemInventory`, `MBFluidInventory`, `MBEnergyInventory`, `ContainerMBBase`, slots (`MBInventorySlot`, `DisplaySlot` extending `ResourceHandlerSlot`), and all hive/centrifuge/AE2 tile entities to NeoForge 26.4 `ResourceHandler<ItemResource>` / `ResourceHandler<FluidResource>` / `EnergyHandler` + `Transaction.openRoot()` / `ResourceHandlerUtil.move(...)`.
   - Migrated all `BlockEntity` serialization (`saveAdditional`/`loadAdditional`, `saveTag`/`loadTag`) to `ValueInput`/`ValueOutput` (including `IManagedGridNode#serialize`/`deserialize` for AE2 hatches).
   - Guarded `ItemAccess.forStack(...)` against empty stacks in `GameUtil#getFluidFromItem`.
   - Fixed `BeeTable.BeeCache` static `Entity` cache leak (now instance-scoped).
   - Fixed `ElectrodeRecipe`, `CombCentrifugeLookup`, and `TooltipHook` caches to clear on `ServerStoppedEvent` / `ClientPlayerNetworkEvent.LoggingOut`.
3. **Fluids / Recipes / Menus**:
   - Ported `FluidDragonBreath` to MC 26.4 single-fluid `BaseFlowingFluid` + `RegisterFluidModelsEvent` (`FluidModel.Unbaked`) + `IClientFluidExtensions`; moved light level `8` to `BlockFluidDragonBreath`.
   - Removed stale `modularbees:dragon_breath_flow` from `data/c/tags/fluid/dragon_breath.json`.
   - Ported `ElectrodeRecipe` and `TreaterRecipe` to `RecipeSerializer` record and MC 26.4 `Recipe` interface (`group()`, `placementInfo()`, `recipeBookCategory()`, `showNotification()`).
   - Ported `MBGuiHandler` from removed 2-arg `player.openMenu` to `MenuProvider#writeClientSideData`.
4. **Client GUI & Models (Vulkan / Zero GL)**:
   - Rewrote `PicData.java` to remove all raw `GL11`, `Tesselator`, `BufferUploader`, and `GameRenderer` calls in favor of `GuiGraphicsExtractor.blit(GuiPipeline.TEXTURED, ...)`.
   - Migrated all GUI screens, widgets, elements (`MBBaseGui`, `BeeDisplay`, `FluidTankDisplay`, `EnergyDisplay`, `ProcessDisplay`, `IconButton`, `MB*Gui`, `ME*GUI`), and JEI categories to `GuiGraphicsExtractor` / `extractRenderState` / `extractBackground` / `extractLabels` / `extractContents` with `0xFF` ARGB alpha (`DEFAULT_TEXT_COLOR = 0xFF404040`).
   - Migrated screen registration to `DependentDeferredRegister.createMenuScreens`.
   - Converted all 19 `modularbees:connect_model` block models to vanilla `minecraft:block/cube` JSON models and excluded the obsolete `client/model/**` loader and `StandardItemTransform.java`.
   - Updated `TooltipHook` and `JEIPlugin` to use `RecipesReceivedEvent` (`RecipeMap`).
5. **Mixins / AT**:
   - Updated `ModelManagerMixin` to MC 26.4's `PreparableReloadListener$SharedState` `reload` signature (`require = 0`).
   - Updated `AbstractContainerScreenMixin` to `extractSlotContents` (`require = 0`) + `graphics.item`/`itemDecorations`.
   - Verified `BeeDataMixin` and `ItemBlockCardboardBoxMixin` targets via `javap` against MC 26.4 and Mekanism 10.8.
   - Trimmed unused `TextureAtlas.width/height` entries from `META-INF/accesstransformer.cfg`.
   - Excluded `datagen/**` and Patchouli `NeoForgeClientXplatImplMixin.java`.
6. **Data & Assets**:
   - Converted all 30 `minecraft:recipe_unlocked` advancements from `"recipe"` string to `"recipes": [...]` array.
   - Converted all crafting recipes, `treater_food`, `electrode_netherite` (`smithing_transform`), `bottle/dragon_breath.json`, and `centrifuge/honey_jelly.json` to MC 26.4 / ProductiveBees 26.4 flat-string schemas (`neoforge:item_exists` -> `neoforge:registered`).
   - Added 30 `assets/modularbees/items/*.json` item definitions (plus static item/block model stubs where previously dynamic).
