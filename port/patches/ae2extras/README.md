# ae2extras — MC 26.4 Port

- **Mod ID**: `ae2extras`
- **Version**: `26.4-1.0.0`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (`--release 25`, class major 69)
- **Dependencies**: `AE2-Suite-26.4.jar` (`ae2`, optional `appmek`), `Mekanism-Suite-26.4.jar`

## Changes
- `AE2Extras`: `ResourceLocation` -> `Identifier`; added `blockProps(id)` / `itemProps(id)` / `noStackProps(id)` helpers calling `.setId(ResourceKey.create(...))` (mandatory in MC 26.4 for static block/item construction).
- `ModBlocks`, `AE2ExtrasItems`, `AE2ExtrasMekCompat`, `MItems`: Updated all block/item constructors to pass explicit keyed `Properties` (`CraftingUnitBlock`, `EnergyCellBlock`, `useBlockDescriptionPrefix()`).
- `AE2ExtrasNeoforge`: Migrated `RegisterEvent` to `helper.register(...)`, removed `ModDatagen` (excluded `datagen/**`), updated `BlockEntityTypeAddBlocksEvent.modify`, `Upgrades.add`, and `FMLCommonSetupEvent.enqueueWork`.
- `AE2ExtrasClient`: Migrated `RegisterMenuScreensEvent` -> `RegisterEvent` on `ClientRegistries.MENU_SCREEN` via `InitScreens.ScreenRegistrar`; removed obsolete `ItemBlockRenderTypes.setRenderLayer` and `RegisterColorHandlersEvent.Item` (`AE2ExtrasMekCompatClient` emptied).
- `AE2ExtrasStorageCellModels` & `PortableCellExItem`: `ResourceLocation` -> `Identifier`, `BuiltInRegistries.ITEM.getKey(this)`.
- `MonoStorageCellItem`: Replaced `InteractionResultHolder` / `sidedSuccess` with `InteractionResult.SUCCESS` / `SUCCESS_SERVER`.
- `MonoCellScreen`: Migrated to `GuiGraphicsExtractor`, `KeyEvent`, `InputConstants.KEY_ESCAPE`, `extractRenderState`, and `0xFF404040` text alpha.
- `PacketHandler`: Replaced `PacketDistributor.sendToServer(packet, ...)` with `ClientPacketDistributor.sendToServer(packet)`.
- `NeoForgePlatformHelper`: `FMLLoader.isProduction()` -> `FMLLoader.getCurrent().isProduction()`.
- Removed obsolete 1.21.1 `ModelBakeryMixin` / `BuiltInModelsEx` / `CraftingUnitModelProviderEx` / example `MixinMinecraft` and mixin configs (stale refmap removed).
- Data & assets: Fixed all **64** `minecraft:recipe_unlocked` advancement JSONs (`"recipe"` -> `"recipes": [...]`), converted all **64** recipe JSONs to MC 26.4 flat string ingredients, generated all **52** missing `assets/ae2extras/items/*.json` item definitions, updated `META-INF/neoforge.mods.toml` and `pack.mcmeta`.
