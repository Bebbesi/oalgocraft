# taczaddon (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Slug**: `taczaddon`
- **Upstream repository**: https://github.com/Mafuyu404/TACZ-addon
- **Branch / commit**: `1-21-1` @ `9bb3f57bac9c1e9ade707b8e1b50ef70f351fbe7`
- **License**: `GPL-3.0-only` (verified from upstream `LICENSE`)
- **Mod id / version**: `taczaddon` `1.2.0`
- **Target**: Minecraft `26.4` (`[26.4,26.5)`), NeoForge `26.4.0.32-beta` (`[26.4,)`), ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25`
- **Dependencies**:
  - Required: `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `tacz` (compiled against `tacz-neoforge-26.4-1.2.0-hotfix2.jar`)
  - Optional (compiled and kept active): `jei` (`JEI-Suite-26.4.jar`), `sophisticatedbackpacks` / `sophisticatedcore` (`Sophisticated-Suite-26.4.jar`), `curios` (`Curios-Suite-26.4.jar`)
- **Build configuration**: Pass `-PpackModsDir=<dir>` or set `OALGO_MODS_DIR` pointing at the MC 26.4 pack dependency jars (`tacz-neoforge-26.4-1.2.0-hotfix2.jar`, `JEI-Suite-26.4.jar`, `Sophisticated-Suite-26.4.jar`, `Curios-Suite-26.4.jar`, `Create-Suite-26.4.jar`). No local paths are hardcoded.
- **Built jar**: `taczaddon-1.2.0-neoforge-26.4.jar` (`400705` bytes, SHA-256 `2bcc85f5d00082692e62f02399d8bbe9e74597ffecea50ea87b041a7448eabe0`)
  - `check_jar.py`: `212 classes, max major 69, 261 entries`, `OK` (0 OpenGL/GLFW/`GlStateManager`/Fabric API references)

## Changes

- **Build & metadata**:
  - Upgraded to ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25` (`options.release = 25`), `settings.gradle` updated with NeoForged releases repository.
  - Replaced 1.21.1 Maven coordinates with `compileOnly(files(...))` resolved from `-PpackModsDir` / `OALGO_MODS_DIR`.
  - Updated `neoforge.mods.toml` (`minecraft [26.4,26.5)`, `neoforge [26.4,)`, `license = "GPL-3.0-only"`; removed optional dependency entries for deferred mods).
  - Updated `taczaddon.mixins.json` to `compatibilityLevel: "JAVA_25"` and removed `LeawindAimModeResolverMixin`.
- **NeoForge 26.4 Transfer API & core MC 26.4 APIs**:
  - Replaced removed `net.neoforged.neoforge.items.*` (`IItemHandler`, `IItemHandlerModifiable`, `ItemHandlerHelper`, `InvWrapper`, `PlayerMainInvWrapper`, `Capabilities.ItemHandler`) with `ResourceHandler<ItemResource>`, `IndexModifier<ItemResource>`, `VanillaContainerWrapper.of(...)`, `PlayerInventoryWrapper.of(...)`, `RangedResourceHandler`, and `Capabilities.Item`. Added `ItemHandlerUtil` helper bridging slot operations onto `Transaction` / `ItemUtil`.
  - Rewrote `BlockInventoryHandler`, `ReadOnlyCompositeItemHandler`, `ExtractingCompositeItemHandler`, `MainInventoryTransaction`, `ExternalSourceExtraction`, `AggregateQueryHandler`, `PhysicalSourceFilter`, and `ContainerMaster` against the Transfer API.
  - Replaced `ResourceLocation` with `Identifier` (`readIdentifier`/`writeIdentifier`, `ResourceKey.identifier()`), `net.minecraft.Util` with `net.minecraft.util.Util`, `GameProfile.getName()` with `name()`, `Entity.getTags()` with `entityTags()`, `ServerPlayer.serverLevel()` with `level()`, `Level.getRecipeManager()` with `recipeAccess()`, `PacketDistributor.sendToServer` with `ClientPacketDistributor.sendToServer`.
  - Migrated `CompoundTag` / `Tag` calls to Optional-returning APIs (`getStringOr`, `getBooleanOr`, `getCompoundOrEmpty`, `getListOrEmpty`, `asString().orElse("")`, `contains(key)`).
  - Migrated `Inventory` access (`selected` -> `getSelectedSlot`/`setSelectedSlot`, `getSelected()` -> `getSelectedItem()`, `items` -> `getNonEquipmentItems()`, `VirtualInventory` constructor passes `new EntityEquipment()`, `InventoryAccessor` drops removed `compartments` field).
  - Changed `CommonConfig` registration from removed `ModConfig.Type.COMMON` to `ModConfig.Type.LOCAL`, and updated `FMLEnvironment.dist` to `FMLEnvironment.getDist()`.
  - Migrated `RuleRegistry` to `DeferredRegister<GameRule<?>>` (`Registries.GAME_RULE`, id `taczaddon:liberate_attachment`) and wired sync updates via `GameRuleChangedEvent`.
  - Migrated `DataDrivenSmithingRecipe` / `DataDrivenSmithingRecipeSerializer` to the MC 26.4 `SmithingRecipe` record `RecipeSerializer` API (`templateIngredient`, `baseIngredient`, `additionIngredient`, `assemble(input)`, `placementInfo`, `isSpecial`, `group`, `showNotification`), and moved `data/taczaddon/recipes/*.json` to `data/taczaddon/recipe/*.json` with string ingredients.
- **Vulkan-native GUI, input & mixin updates (zero OpenGL/GLFW)**:
  - Replaced all `org.lwjgl.glfw.GLFW` constants (`KeyBindings`, `AimCameraController`, `GunSwitchController`) with `InputConstants` (`KEY_TAB`, `PRESS`, `RELEASE`, `Type.KEYBOARD`, `MOUSE_BUTTON_RIGHT`), `KeyMapping.Category`, and `MouseButtonEvent` (`isLeftMouse`).
  - Migrated `GuiGraphics` to `GuiGraphicsExtractor`, `Minecraft.screen` to `Minecraft.gui.screen()`, `Minecraft.getToastManager()` to `Minecraft.gui.toastManager()`, `Screen.hasShiftDown()` to `Minecraft.getInstance().hasShiftDown()`, `DropDown` to `extractWidgetRenderState` / `mouseClicked(MouseButtonEvent, boolean)`, `ItemIconToast` to `ToastManager` / `GuiPipeline.TEXTURED` / `extractRenderState`.
  - Updated `AbstractContainerScreenMixin` (`extractRenderState` + `extractSlots` highlight overlay), `InventoryScreenMixin` (`SlotWidget` + `ContainerInput`), and `GunSmithTableScreenMixin` (`extractRenderState`, `GuiGraphicsExtractor.text`/`fakeItem`, `ImageButton.<init>` taking `Identifier`, `RecipeHolder.id().identifier()`).
- **Optional integration updates (kept active)**:
  - **Sophisticated Backpacks / Core**: updated `SophisticatedInventoryAccess`, `SophisticatedBackpackMutations`, `SophisticatedContentsSync`, `SophisticatedBackpacksIntegration`, `SophisticatedBackpacksIntegrationImpl`, `SophisticatedBackpacksCompat`, and `BinaryContracts` for `ContainerContents` records, `InventoryHandler` Transfer API, and `onContentsUpdated()`.
  - **Curios**: updated `CuriosCompatInner` and `CuriosAmmoService` for `ResourceHandler<ItemResource>`.
  - **JEI**: updated `JeiPlugin` for `Identifier` (`getRecipesGui()` logs a deprecation-for-removal warning in JEI 26.4 but still compiles and works).
- **Static mixin verification**:
  - Verified all active mixin targets and invocation descriptors against MC 26.4, TaCZ 26.4 (`tacz-neoforge-26.4-1.2.0-hotfix2.jar`), and Sophisticated 26.4 (`Sophisticated-Suite-26.4.jar`) bytecode (`javap`), including `GunSmithTableScreen`, `AbstractGunItem`, `ModernKineticGunScriptAPI`, `InteractKey`, `LocalPlayerReload`, `LivingEntityShoot`, `LocalPlayerShoot`, `GunSmithTableMenu`, `ClientMessageUnloadAttachment`, `GunRefitScreen`, `ClientAmmoCount`, `AimKey`, `VirtualOemAttachment`, and `SmithingMenu`.

## Deferred Optional Integrations & Removed Items

The following optional integrations are not available for MC 26.4 and were deferred:

- **AutoJS / Rhino**: build-time dependency removed (no direct Java references in `src/`).
- **Create Storage (`fxntstorage`)**: `CreateStorageBackpacksCompatInner` and `CreateStorageBlocksCompatInner` removed; `CreateStorageCompat` kept as a safe no-op facade.
- **Beyond Integration (`beyond_integration`)**: `BeyondAmmoClientCompatInner` and `BeyondAmmoServerCompatInner` removed; `BeyondIntegrationCompat` and `BeyondAmmoClientCompat` kept as safe no-op facades.
- **Shoulder Surfing Reloaded (`shouldersurfing`)**: `TaczAddonShoulderSurfingPlugin` and `shouldersurfing_plugin.json` removed.
- **Leawind's Third Person (`leawind_third_person`) & Perspective API (`perspective_api`)**: `LeawindAimCamera` and `LeawindAimModeResolverMixin` removed.
- Note: `VanillaAimCamera` retains harmless `ModList.isLoaded` checks with zero linkage to removed mods.
- Note: The `liberateAttachment` gamerule is now registered in `Registries.GAME_RULE` as `taczaddon:liberate_attachment`.

## Build and Checks

- `gradle_gate.py -- ./gradlew build --no-daemon -PpackModsDir=<mods>`: `BUILD SUCCESSFUL` (1 warning: deprecated `IJeiRuntime.getRecipesGui()`).
- `check_jar.py`: `OK` (`212 classes, max major 69, 261 entries`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`, 0 GL/GLFW/`GlStateManager`/Fabric references).
- `git apply --reverse --check`: exit `0`.

Not tested in game.
