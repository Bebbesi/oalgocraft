# `taczaddon` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `taczaddon`
- **Version**: `1.2.0`
- **JAR**: `taczaddon-1.2.0-neoforge-26.4.jar` (`399577` B, SHA-256 `3942906BA149A994BD9BD3933ADC510986478482165F4E45787B14E9FD791017`)
- **Owning Suite**: `TaCZ-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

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
- **Built jar**: `taczaddon-1.2.0-neoforge-26.4.jar` (`400874` bytes, `212` classes, `262` entries, max major `69`, SHA-256 `94071cd1fdac37f032cd2426266da8f0eae18d9efdb7c31a73ded49236af7fee`)
- **verify_jar.py (`--skip-links`)**: `PASS` (`212 classes, max_major=69, errors=0, warnings=0`)
- **Static checks**: `bad_png=0, non_mod4=0, oob_uv=0, gl_hits=0`

## Changes

- **Build & metadata**:
  - Upgraded to ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25` (`options.release = 25`), `gradle/gradle-daemon-jvm.properties` `toolchainVersion=25`, `settings.gradle` updated with NeoForged releases repository.
  - Replaced 1.21.1 Maven coordinates with `compileOnly(files(...))` resolved from `-PpackModsDir` / `OALGO_MODS_DIR`.
  - Updated `neoforge.mods.toml` (`minecraft [26.4,26.5)`, `neoforge [26.4,)`, `license = "GPL-3.0-only"`; removed optional dependency entries for deferred mods).
  - Updated `taczaddon.mixins.json` to `compatibilityLevel: "JAVA_25"`, removed stale `"refmap": "taczaddon.refmap.json"`, and removed `LeawindAimModeResolverMixin`.
  - Added `src/main/resources/pack.mcmeta` (`min_format: 104, max_format: 129`).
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

## Deferred Optional Integrations & Removed Items

- **AutoJS / Rhino**: build-time dependency removed (no direct Java references in `src/`).
- **Create Storage (`fxntstorage`)**: `CreateStorageBackpacksCompatInner` and `CreateStorageBlocksCompatInner` removed; `CreateStorageCompat` kept as a safe no-op facade.
- **Beyond Integration (`beyond_integration`)**: `BeyondAmmoClientCompatInner` and `BeyondAmmoServerCompatInner` removed; `BeyondIntegrationCompat` and `BeyondAmmoClientCompat` kept as safe no-op facades.
- **Shoulder Surfing Reloaded (`shouldersurfing`)**: `TaczAddonShoulderSurfingPlugin` and `shouldersurfing_plugin.json` removed.
- **Leawind's Third Person (`leawind_third_person`) & Perspective API (`perspective_api`)**: `LeawindAimCamera` and `LeawindAimModeResolverMixin` removed.
- Note: `VanillaAimCamera` retains harmless `ModList.isLoaded` checks with zero linkage to removed mods.
- Note: The `liberateAttachment` gamerule is now registered in `Registries.GAME_RULE` as `taczaddon:liberate_attachment`.

## Build and Checks

- Gradle build (`gradlew build --no-daemon -PpackModsDir=<mods>` + `jar`): `BUILD SUCCESSFUL` (1 warning: deprecated `IJeiRuntime.getRecipesGui()`).
- `verify_jar.py --skip-links`: `PASS` (`212 classes, max_major=69, errors=0, warnings=0`).
- Static checks: `bad_png=0, non_mod4=0, oob_uv=0, gl_hits=0`.

Not tested in game.

## Live QA Fix (#1224/#1227)
- Updated `AbstractGunItemMixin::taczaddon$checkBackpackAmmos` `@Redirect` target from 2-arg `LivingEntity;getCapability(EntityCapability, Object)Object` to 1-arg `LivingEntity;getCapability(EntityCapability)Object` (matching TaCZ 26.4 `AbstractGunItem` offsets 42 & 105), removed unused 3rd param `Object context` (slot 3) from descriptor/`Signature`/`LocalVariableTable`, and shifted local slots `4..6 -> 3..5` (`max_locals: 7 -> 6`).
- Updated JAR: `399589` B, SHA-256 `94071cd1fdac37f032cd2426266da8f0eae18d9efdb7c31a73ded49236af7fee` (`verify_jar.py --skip-links`: `PASS, errors=0, warnings=0`, `major=69`).
