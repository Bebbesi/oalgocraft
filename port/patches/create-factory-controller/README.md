# Create: Factory Controller — MC 26.4 Port

- **Source**: Create: Factory Controller `1.3.0` (MC 1.21.1 / NeoForge)
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, Java `25` (`--release 25`, class major `69`), Vulkan
- **Mod ID**: `createfactorycontroller`
- **Version**: `1.3.0-mc26.4`
- **Output JAR**: `out/jars/createfactorycontroller-1.3.0-mc26.4.jar` (`2,462,371` bytes, `478` classes, `max_major=69`)
- **SHA-256**: `D246BDD95FD0BE4C966044D734D070779F165AFA6DCD1C938DDFD41C26A089A8`

## Build & Dependency Notes
- Compiled strictly with `--release 25` (`org.gradle.daemon=false`, `-Xmx3G`).
- `compileOnly` deps: `Create-Suite-26.4.jar`, `JEI-Suite-26.4.jar`, `CC-Suite-26.4.jar`, `InventoryProfilesNext-neoforge-26.4-2.3.9.jar`, `Registrate-MC26.4-1.6.0+nknown.jar`.
- `neoforge.mods.toml`: `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`.
- `pack.mcmeta`: `min_format=[104,0]`, `max_format=[129,0]`.

## Key Changes
1. **Uninstalled optional integrations removed / stubbed**:
   - Removed uninstalled compat packages (`content/compat/{deployer,emi,gas}`, `CflFluidProvider`, `CreateFluidProvider`, `HigherLogisticsPatchIntegration`, `LogisticsControlIntegration`, `ProductionOrdersTab`, `ProductionOrdersStrip`, `ProductionPatternRenderer`) and 10 dead mixins (`Emi*`, `Generic*`, `LogisticsGenericManagerMixin`, `LogisticsManagerMixin`, `PackageRepackageHelperMixin`, `RequestPromiseQueueMixin`, `SendPackageMixin`, `TunablePortableTickerSendOrderMixin`).
   - Kept GL-free stubs for `DeployerCompat`, `JecharactersCompat`, `HigherLogisticsPatchCompat`, `LogisticsControlCompat`, and `CfcMixinPlugin`.
2. **Mixins audited (`createfactorycontroller.mixins.json`)**:
   - `compatibilityLevel: "JAVA_25"`, no refmap, 1 common + 5 client mixins: `StockTickerBlockEntityMixin`, `AddressEditBoxAccessor`, `DestinationSuggestionsAccessor` (`net.createmod.catnip.api.data.IntAttached`), `FontAccessor` (`Identifier`), `GuiGraphicsInvoker` (`setTooltipForNextFrameInternal`), `StockKeeperRequestScreenMixin` (`GuiGraphicsExtractor`, `MouseButtonEvent`, `gui.setScreen`).
3. **Vulkan / MC 26.4 GUI & Rendering migration**:
   - Deleted legacy `assets/createfactorycontroller/shaders/`.
   - Rewrote `BatchedBlitter`, `TiledSpriteRenderer`, `ItemIconAtlas`, `ResourceIconRenderer`, `BatchedLabelRenderer`, `ComponentRenderingHelper`, `FluidGuiRender`, `TerminalHoverTip` (`HudLayer`), `TinyButtonHelper`, `VirtualConnectionRenderer`, `SpriteNumbersRender`, `CustomComponentTooltip`, `ItemGridTooltip`, and ponder `ControllerScreenElement` with zero OpenGL/GLFW/`GlStateManager` calls.
   - Migrated all screens and widgets (`FactoryControllerScreen`, `SearchState`, `SearchSuggestions`, `ControllerToolbar`, `ControllerOverlayScreen`, `ComponentSettingsScreen`, `ArithmeticTubeSettingsScreen`, `BlueprintFormScreen`, `BlueprintLibraryScreen`, `BlueprintPlaceScreen`, `BlueprintMaterialDisplay`, `ConfigureRecipeScreen`, `ConfigureRedstoneLinkScreen`, `NetworkSettingsScreen`, `BrassDiodeSettingsScreen`, `LogicalTubeSettingsScreen`, `ManualSourceSettingsScreen`, `RedstoneRequesterSettingsScreen`, `SetItemScreen`, `ProductionOrdersScreen`, `OrderStatusToast`, `InteractiveAreaWidget`, `VerticalScrollView`, `PlayerInventoryWidget`, `GraphicButton`, `HelpButton`, `ControllerAddressEditBox`, `Virtual*Widget`, `Callout`, `ControllerSession`, etc.) to `GuiGraphicsExtractor`, `Matrix3x2fStack`, `GuiPipeline.TEXTURED`, 1-arg `extractWidgetRenderState`, SDL3 1-based `MouseButtonEvent`/`MouseButtonInfo`, 4-arg `KeyEvent`, `CharacterEvent`, `Minecraft.getInstance().gui.screen()`/`gui.setScreen()`, `renderables.add(...)`, `SlotWidget`, `resize(int, int)`, and `0xFF`-alpha text colors.
4. **Core API, Registries, Transfer, NBT, Audio**:
   - `CFCBlocks`, `CFCItems`, `CFCBlockEntityTypes`: pre-keyed `registerBlock`/`registerItem`/`registerSimpleItem`, `BlockSoundSets.WOOD`.
   - `CreateFactoryController`: common-only init, `ModConfig.Type.SYNCED`.
   - `CreateFactoryControllerClient`: `KeyMapping.Category`, `InputConstants.Type.KEYBOARD`, `RegisterEvent` on `ClientRegistries.BLOCK_ENTITY_RENDERER` & `MENU_SCREEN`, `AddClientReloadListenersEvent`, `RegisterHudLayersEvent`.
   - `FactoryControllerBlock` / `FactoryControllerBlockEntity` / `TerminalMenuProvider` / `FactoryControllerMenu`: `MapCodec.unit`, 6-arg `neighborChanged`, `affectNeighborsAfterRemoval`, `IMenuProviderExtension`, `writeClientSideData`, `Slot.Section`.
   - Transfer API: `ResourceHandler<ItemResource>` (`AdjacentContainerSource`, `ArrangementUnpackingHandler`), `ResourceHandler<FluidResource>` (`FluidCompat`).
   - Persistence & NBT: `CfcNbt`, `SavedDataType` (`ConfigDataFixer`, `NetworkSettingsStore`, `ProductionOrderManager`), `TypedEntityData.of` (`RetuneCarriedPacket`), `Inventory.getNonEquipmentItems()`/`getItem()`/`player.getOffhandItem()`, `Prediction.SERVER_ONLY` (`PickComponentPacket`, `ReturnCarriedPacket`).
   - Items & Sounds: 5-arg `appendHoverText`, `sendOverlayMessage`, `BlockSoundSets` sound lookup (`FactoryControllerTerminalItem`), `BuiltInRegistries.SOUND_EVENT.wrapAsHolder` (`ScreenSounds`), `Fluid.getBucket()` via `BuiltInRegistries.ITEM.getValue`.
   - Desktop URI open fallback (`java.awt.Desktop`) in `HelpButton` and `FileBlueprintStorage`.
   - Resource normalization: legacy recipe ingredients flattened, 8 `assets/createfactorycontroller/items/*.json` added, `help_button_doc_languages.txt` (`en,zh-hans,ru`), 0 `neoforge:false` / `neoforge:item_exists`.

## Known Caveats
- `ConfigureRecipeScreen#matchCraftingRecipe` returns `null` on MC 26.4 client because `ClientLevel.recipeAccess()` does not expose full recipe listings.
- `ProductionOrdersScreen` renders a 2D Blaze Burner icon fallback instead of the removed 3D GL `BlazeBurnerRenderer` / `InventoryScreen.renderEntityInInventoryFollowsMouse` portrait.
- `BrassDiodeSettingsScreen` omits the `AllPartialModels.FLEXPEATER_INDICATOR` overlay (`GuiGameElement.of(PartialModel)` removed in Catnip 26.4); the diode block model itself renders normally.
- `CustomComponentTooltip` delegates to vanilla `setTooltipForNextFrameInternal` via `GuiGraphicsInvoker`.
- `FactoryControllerJeiPlugin.java:78` emits 1 benign `[removal]` warning for `IJeiRuntime#getRecipesGui`.
- `ArithmeticTubeSettingsScreen` uses `EditBox#setResponder` for character filtering (`EditBox#setFilter` removed in MC 26.4).
- `BlueprintPlacement`, `StockPacket`, `SyncPanelDeltaPacket`, `SyncPanelStatePacket` keep upstream client-side method references (`Minecraft.getInstance()`) inside method bodies only (not `<clinit>` / `RegisterEvent`).
