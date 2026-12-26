# Create Terminal (`createterminal`) — MC 26.4 Port

- **Upstream**: `createterminal-1.21.1-1.0.4.jar` (MC 1.21.1 / NeoForge)
- **Output JAR**: `out/jars/createterminal-1.0.4-mc26.4.jar`
- **SHA-256**: `C09BBA53B90D76809475018A8BAFB3B5A6FEC5FD60188B6902C6E68B5564E351`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / JEI `32.4.0.8` / Java 25 (major `69`)
- **Verification**: `verify_jar.py` PASS (`36 classes, max_major=69, errors=0, warnings=0, 36 changed classes, 0 new problems`)

## Key Migration Changes
1. **Metadata**: Fixed `modId` from staged `create_remote_terminal` to real **`createterminal`**, version `1.0.4-mc26.4`, `displayName="Create Terminal"`.
2. **Input / SDL3 / Client**:
   - `ClientKeyBind`: Replaced `GLFW.GLFW_KEY_G` with `InputConstants.KEY_G` and `KeyMapping.Category.MISC` (zero GLFW imports).
   - `KeyInputHandler`: Replaced `Screen.hasControlDown()`/`hasShiftDown()` with `Minecraft.getInstance().hasControlDown()`/`hasShiftDown()`, `displayClientMessage(..., true)` with `sendOverlayMessage(...)`, `Inventory.selected` with `getSelectedSlot()`/`setSelectedSlot(int)`.
   - `CreateTerminalClient`: Removed obsolete `ItemProperties.register(...)` (replaced by item model definitions).
3. **Items / Menus / Entities / Recipes**:
   - `ModItems`: Added `.setId(ResourceKey)` to `basicItem(String)`.
   - `RemoteTerminalItem`, `AdvancedRemoteTerminalItem`, `CreativeRemoteTerminalItem`: Migrated `InteractionResultHolder<ItemStack>` -> `InteractionResult`, `ServerPlayer.openMenu(provider, consumer)` -> `MenuProvider#writeClientSideData`, `appendHoverText` to MC 26.4 5-arg signature, `.dimension().location()` -> `.dimension().identifier()`, `BuiltInRegistries.*.get(...)` -> `getValue(...)`, `CompoundTag` `Optional` getters -> `getLongOr`/`getStringOr`, `displayClientMessage` -> `sendOverlayMessage`.
   - `MemoryCoreItem`: Updated `appendHoverText` signature.
   - `TerminalProtocolDisc`: Updated `Cat`/`Parrot` packages (`animal.feline.Cat`, `animal.parrot.Parrot`) and `getPersistentData().getIntOr(...)`.
   - `StyleUtils`: Replaced `player.server` with `player.level().getServer()`.
   - `AdvancedRemoteTerminalRecipe`: Extended `CustomRecipe`, removed `DummyCraftingContainer`, lazy item checks (safe for static init).
   - `TerminalExpandMixingRecipe`: Migrated `Capabilities.ItemHandler.BLOCK`/`IItemHandler` to `Capabilities.Item.BLOCK`/`ResourceHandler<ItemResource>`, updated `rollResults(RandomSource)` and `getSerializer()`.
   - `ModRecipes`: Replaced removed `SimpleCraftingRecipeSerializer` with `new RecipeSerializer<>(MapCodec.unit(...), StreamCodec.unit(...))` and called `.toVanilla()` on `StandardProcessingRecipe.Serializer`.
4. **Mixins / Ponder / JEI**:
   - `LogisticallyLinkedClientHandlerMixin`: Relocated `Outliner` to `net.createmod.catnip.api.client.outliner.Outliner`, fixed `.identifier()` and `CompoundTag` `Optional` getters.
   - `TerminalPonderScenes`: Relocated `Pointing`/`ElementLink`/`EntityElement`, fixed `getValue(...)` and `.identifier()`.
   - `JEIPlugin` & `TerminalRecipeCategory`: Updated `IRecipeType` import to `mezz.jei.api.recipe.types.IRecipeType`, `FluidType.BUCKET_VOLUME` -> `1000`, `guiGraphics.drawString(...)` -> `guiGraphics.text(..., color | 0xFF000000, false)`.

## Caveats
- Item style visual overrides previously driven by `ItemProperties.register` are disabled at runtime in `CreateTerminalClient` (items still function identically and store style components).
