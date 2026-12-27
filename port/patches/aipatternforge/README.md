# aipatternforge — MC 26.4 Port

- **Mod ID**: `aipatternforge`
- **Version**: `26.4-1.3.3`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (`--release 25`, class major 69) / Vulkan
- **Dependencies**: `AE2-Suite-26.4.jar`, `JEI-Suite-26.4.jar`

## Changes
- **Server->Client Recipe Sync (MC 26.4 clients no longer have a full `RecipeManager`)**:
  - Added `SyncRecipesPayload` (`CustomPacketPayload`) registered via `RegisterPayloadHandlersEvent` (`playToClient`), sent from `AiPatternForgeBlockEntity.createMenu(...)`.
  - Rewrote `RecipeCatalog` as a leak-free client cache populated from `SyncRecipesPayload` (holds zero `Level`/`RegistryAccess` refs; cleared on `ClientPlayerNetworkEvent.LoggingOut`).
- `AiPatternForgeBlock`: Removed `CODEC`/`codec()`, migrated `useItemOn` to `InteractionResult.SUCCESS` / `SUCCESS_SERVER` / `TRY_WITH_EMPTY_HAND` and `serverPlayer.openMenu(forge)` (using `IMenuProviderExtension#writeClientSideData`).
- `AiPatternForgeBlockEntity`: Implemented `IMenuProviderExtension`, migrated `saveAdditional`/`loadAdditional` to `ValueOutput`/`ValueInput`, `level.recipeAccess().recipeMap().byType(...)`, `WeakReference<ServerLevel>` cache cleared on `ServerStoppedEvent`, `ShapedRecipe.assemble(CraftingInput)` / `ShapelessRecipe.result().create()` / `SingleItemRecipe.assemble(SingleRecipeInput)`, `Ingredient.items()`, `player.drop(..., Prediction.SERVER_ONLY)`, `sendOverlayMessage`, and `Identifier`.
- `AiPatternForgeMenu`: Updated `Slot` constructors with `Slot.Section.INVENTORY` / `Slot.Section.HOTBAR`.
- `AIPatternForgeMod`: `BLOCKS.registerBlock(..., () -> Properties.of()...)`, `ITEMS.registerSimpleBlockItem`, `new BlockEntityType<>(..., Set.of(...))`, `ServerStoppedEvent` cache cleanup, payload registration.
- `AIPatternForgeClient`: Migrated `RegisterMenuScreensEvent` -> `RegisterEvent` on `ClientRegistries.MENU_SCREEN`; added `ClientPlayerNetworkEvent.LoggingOut` cache invalidation.
- `AiPatternForgeScreen`: Migrated to `GuiGraphicsExtractor` (`GuiPipeline.TEXTURED`, `text`, `item`, `fakeItem`, `itemDecorations`, `setTooltipForNextFrame`), `MouseButtonEvent` (SDL3 1-based `isLeftMouse()`), `KeyEvent` + `InputConstants.KEY_*`, `InputConstants.isKeyDown(KEY_TAB)`, `Minecraft.hasShiftDown()`/`hasControlDown()`, `Math.clamp`, fixed `imageWidth`/`imageHeight` via 5-arg `super(...)`, replaced `openUri` with `ConfirmLinkScreen.confirmLinkNow(this, URI)`, used synced `entry.inputs()` for TAB recipe overlay.
- `AIPatternForgeJEIPlugin`: `ResourceLocation` -> `Identifier`.
- Converted `data/aipatternforge/recipe/ai_pattern_forge.json` to MC 26.4 flat string ingredients; added `assets/aipatternforge/items/ai_pattern_forge.json`; updated `META-INF/neoforge.mods.toml` and `pack.mcmeta`.
