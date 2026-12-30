# createpackage (Create Package) — MC 26.4 Port

- **Output JAR**: `out\jars\createpackage-1.0.0-mc26.4.jar` (`661,922` B)
- **SHA-256**: `1591B53A5B0215D816933AD1FCD9120237A1A3CD9DB935848A8EF1AB5A09BF32`
- **Mod ID / Version**: `createpackage` / `1.0.0-mc26.4` (upstream NeoForge 1.21.1 `1.0.0`)
- **Java / Bytecode**: `--release 25` (major `69`)
- **Mixins**: none
- **Verify**: `verify_jar.py` -> **PASS** (`169 classes, max_major=69, errors=0, warnings=0`), `check_jar_links.py rc=0: 169 changed classes, 0 new problems` (includes MC 26.4 worldgen checks from #349).

## Key changes
- Restored real `gradle.properties` & `neoforge.mods.toml` metadata (`Create Package`, `lhy512103`, MIT, required `create >= 6.0.11`, `ae2 >= 19.2.0`).
- `ModBlocks` / `ModItems` / `ModBlockEntities`: migrated to `BLOCKS.registerBlock(...)`, `ITEMS.registerItem(...)` / `registerSimpleBlockItem(...)` / `registerSimpleItem(...)` (all IDs set for MC 26.4 `RegisterEvent`), `new BlockEntityType<>(...)`, `BlockSoundSets.METAL`.
- Transfer API: ported `InventoryAccess`, `SupplyActions`, `PackageDistributorBlockEntity`, and `KineticPatternProviderBlockEntity` to NeoForge 26.4 `ResourceHandler<ItemResource>` / `ResourceHandler<FluidResource>`, `Capabilities.{Item,Fluid}.BLOCK`, and `Transaction.openRoot()`.
- Persistence: added `NbtValueHelper` bridging `ValueInput`/`ValueOutput` (`TagValueInput`/`TagValueOutput`) with AE2 `AEKey`/`AEItemKey`/`GenericStack`/`ItemStack` and `CompoundTag` `*Or`/`*OrEmpty` accessors.
- Client/Vulkan: replaced `MechanicalPackagePatternHighlighter` GL/Tesselator/BufferUploader rendering with Create's Vulkan-safe `Outliner.getInstance().showAABB(...)`; replaced `CreatePackageRenderTypes` `RenderStateShard` with `RenderTypes.linesTranslucentNoDepthWrite()`; ported `CreatePackageClient` to `RegisterEvent` + `ClientRegistries.MENU_SCREEN`; `AutoRouteKeys` on `InputConstants.Type.KEYBOARD`, `KeyMapping.Category`, `mc.gui.screen()`, `ClientPacketDistributor.sendToServer`; `MechanicalPatternConverterScreen` & `CreatePackagePatternProviderScreen` on `GuiGraphicsExtractor` with `0xFF` alpha text colors.
- Menus/Compat/Recipes: `ClientActionKey<Void>` in `KineticPatternProviderMenu` / `ExtendedKineticPatternProviderMenu`; `Slot.Section` in `MechanicalPatternConverterMenu`; `IMenuProviderExtension#writeClientSideData` in `MechanicalPatternConverterItem`; `ServerLevel#recipeAccess()` in `MechanicalCrafterPlans`/`AssemblyRecipeMatcher`/`MachinePlanFactory`; `Ingredient#items()` and `SizedFluidIngredient#ingredient().fluids()`.

## Caveats
- Optional `ae2utility` and `ftbultimine` integrations are safe no-ops (`ae2utility` absent; FTB Ultimine right-click API absent in `FTB-Suite-26.4.jar`).
- Optional `Jade` tooltip renders text lines without inline item elements (`IElementHelper` removed in Jade 26.4).
- `CreatePackagePatternProviderScreen.LockReason` renders status text without the legacy `Icon.getBlitter()` sprite.

## Sync Id Fix (2026-12-30)
- `KineticPatternProviderMenu` / `ExtendedKineticPatternProviderMenu`: `@GuiSync` ids `40`, `41`, `42` moved to `2640`, `2641`, `2642`. JDT Time Accelerators adds `40` to `45` to AE2's `PatternProviderMenu`, so opening either block kicked the player. Applied to `AE2-Suite-26.4.jar` by `port/tools/patch_createpackage_sync_ids_26_4.py`.
