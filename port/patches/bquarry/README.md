# BQuarry (`bquarry`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source**: `sources/bquarry/decompiled/` (Forge 1.20.1, MCreator-based)
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, class major `69`), Vulkan (`GuiGraphicsExtractor` / `GuiPipeline`)
- **Output JAR**: `out/jars/bquarry-1.0.1-mc26.4.jar` (232,794 bytes)
- **SHA-256**: `A31FA553ECCE7A5BDDD76BA26F1F7B18DB9E6F006F7A4AFCE3043EA2D179C850`
- **Verification**: `verify_jar.py` **PASS** (`56 classes, max_major=69, errors=0, warnings=0`, `check_jar_links.py rc=0: 56 changed classes, 0 new problems`)

## Key Changes
1. **Registration & Entrypoints**:
   - Ported `BquarryMod` off legacy Forge `SimpleChannel`/`MinecraftForge.EVENT_BUS`/`SidedThreadGroups`; registered `RegisterCapabilitiesEvent` for `Capabilities.Item.BLOCK` & `Capabilities.Energy.BLOCK`.
   - Switched `BquarryModBlocks` to `DeferredRegister.Blocks.registerBlock(...)` (`BlockSoundSets.METAL`) and `BquarryModItems` to `DeferredRegister.Items.registerItem(...)`/`registerSimpleBlockItem(...)` (ensures MC 26.4 `Properties.setId`).
   - Switched `BquarryModBlockEntities` to `new BlockEntityType<>(QuarryBlockEntity::new, block)`.
   - Moved `BquarryModScreens` to `@Mod(value = "bquarry", dist = Dist.CLIENT)` using `DependentDeferredRegister.createMenuScreens("bquarry")`.
   - Scoped `@EventBusSubscriber(modid = "bquarry")` on `BquarryModTabs`, `BquarryCustomCreativeTab`, and `QuarryTooltipsProcedure` (`value = Dist.CLIENT`).
   - Dropped empty dead-code `BquarryModBrewingRecipes` (removed unused JEI dependency).
2. **Block & BlockEntity**:
   - `QuarryBlock`: removed obsolete `CODEC`/`codec()`/`getLightBlock()`, migrated `useItemOn` + `useWithoutItem` (1-arg `serverPlayer.openMenu(quarryBlockEntity)`), `affectNeighborsAfterRemoval`, 4-arg `getAnalogOutputSignal`.
   - `QuarryBlockEntity`: implemented `IMenuProviderExtension#writeClientSideData` writing `BlockPos`, migrated `saveAdditional(ValueOutput)`/`loadAdditional(ValueInput)` (`ContainerHelper.saveAllItems/loadAllItems`), `getUpdateTag(HolderGetter.Provider)`.
   - **Energy & Item Transfer API**: replaced `EnergyStorage`/`IItemHandler`/`LazyOptional` with `SimpleEnergyHandler`, `WorldlyContainerWrapper`, `Capabilities.Item.BLOCK`/`Capabilities.Energy.BLOCK`, `Transaction.openRoot()`, and `ResourceHandlerUtil.insertStacking`.
   - **Fuel**: migrated `ForgeHooks.getBurnTime` to MC 26.4 `DataComponents.COOKING_FUEL` (`ResolvableInt.getFromItem` with `LootContext`).
   - **Tags/Enchantments/Advancements**: switched void drops to `c:*` tags (with `forge:*` fallback) and `Identifier`, `Enchantments` lookup via `registryAccess().lookupOrThrow(Registries.ENCHANTMENT)`, `AdvancementHolder` via `getServer().getAdvancements().get(...)`.
   - Replaced removed `SoundEvents.ANVIL_PLACE` with `SoundEvents.ANVIL_LAND`.
3. **Menu & Screen (Vulkan)**:
   - `QuarryGUIMenu`: `Slot` with `Slot.Section.{FUEL, INPUT, RESULT, INVENTORY, HOTBAR}`, `SimpleContainer` fallback on client, `DataSlot` sync.
   - `QuarryGUIScreen`: migrated to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, 1-arg `extractBackground`/`extractLabels`, `KeyEvent` (`InputConstants.KEY_ESCAPE`), `Math.clamp`, and added `0xFF` alpha byte to all text & fill colors.
4. **Items & Resources**:
   - Updated `QuarryWrenchItem` + all 29 upgrade `Item` subclasses to accept `Item.Properties` (preserving exact `Rarity` & stack size 1).
   - Fixed all 10 `data/bquarry/advancement/bquarry/*.json` (`display.icon.item` -> `display.icon.id`).
   - Fixed self-referential `"parent": "quarry_model"` cycle and removed `"format_version"` across `assets/bquarry/models/block/*.json`.
   - Validated 31 `items/*.json`, 31 flat-string recipes, `pack.mcmeta` (`104`, `[84..129]`), `neoforge.mods.toml`, and stripped any UTF-8 BOMs.
