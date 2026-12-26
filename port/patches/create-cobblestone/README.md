# create-cobblestone (MC 26.4 Port)

- **Mod ID**: `createcobblestone`
- **Version**: `1.5.1-mc26.4`
- **Target Stack**: Minecraft 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 (`Create-Suite-26.4.jar`) / Java 25 (`--release 25`, bytecode major 69) / Vulkan
- **Verification**: `verify_jar.py` PASS (23 classes, max_major=69, errors=0, warnings=0, `check_jar_links.py` 0 new problems)

## Key Porting Changes
- Removed obsolete `data/provider/*` datagen classes and empty `createcobblestone.mixins.json`.
- Updated `pack.mcmeta` (`min_format: 104, max_format: 129`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.0,)"`).
- Flattened `data/createcobblestone/recipe/mechanical_generator.json` object keys to MC 26.4 flat strings.
- Fixed `data/createcobblestone/advancement/recipes/redstone/mechanical_generator.json` `recipe_unlocked` `"recipe"` -> `"recipes"` array.
- Added `assets/createcobblestone/items/mechanical_generator.json`.
- `Config.java` / `CreateCobblestoneCommon.java`: `ModConfig.Type.COMMON` -> `LOCAL`, `ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`.
- `EventBusSubscriber.java` / `ResourceReloadListener.java`: migrated to `AddServerReloadListenersEvent` and MC 26.4 `PreparableReloadListener.reload(SharedState, Executor, PreparationBarrier, Executor)`.
- `GeneratorType.java` / `GeneratorTypeLoader.java` / `Network.java`: `ResourceLocation` -> `Identifier`, `BuiltInRegistries.BLOCK.get` -> `getValue`, `CustomData` -> `TypedEntityData`, `getString` -> `getStringOr`.
- `MechanicalGeneratorBlock.java`: `ItemInteractionResult` -> `InteractionResult`, updated `getCloneItemStack(LevelReader, BlockPos, BlockState, boolean)`.
- `MechanicalGeneratorBlockEntity.java`: `Capabilities.Item.BLOCK` + `VanillaContainerWrapper.of(be)`, `TypedEntityData`, direct goggle tooltip `Component`.
- `MechanicalGeneratorBlockItem.java`: 5-arg `appendHoverText` + `TooltipDisplay` + `Consumer<Component>`, 2-arg `onCraftedBy`, `TypedEntityData.copyTagWithoutId()`.
- `MechanicalGeneratorRenderer.java`: `com.simibubi.create.foundation.render.MultiBufferSource`, renders generated block faces via `CachedBuffers.block(...)` with `RenderTypes.solidMovingBlock()`.
- `CreateCobblestoneLang.java` / `Blocks.java` / `CreativeTabs.java`: updated Catnip API packages (`catnip.api.lang.*`, `catnip.api.client.lang.*`), removed obsolete Registrate datagen calls, `ResourceKey.create(...)` for `getBaseTabKey()`.
