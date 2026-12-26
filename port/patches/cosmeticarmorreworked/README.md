# cosmeticarmorreworked

## Slug
`cosmeticarmorreworked`

## Upstream repository
`https://github.com/zlainsama/CosmeticArmorReworked`

## Branch / commit
`master-neoforge` @ `b4ce07f8df817898c8289cf15c2e530411fb97a8` (1.21.5 / NeoForge 21.5.56-beta)

## Licence
Minecraft Mod Public License 1.0.1 (`MMPL 1.0.1`, from upstream `LICENSE.txt`). Under MMPL 1.0.1 section 6, modified source files and patches derived from this mod are redistributed under the terms of the MMPL 1.0.1 license.

## Mod id / version
- Mod id: `cosmeticarmorreworked`
- Version: `26.4-v1-neoforge`
- Display name: `CosmeticArmorReworked`
- Author: `zlainsama`

## Dependencies
- `minecraft`: `[26.4,26.5)` (`required`, `BOTH`)
- `neoforge`: `[26.4,)` (`required`, `BOTH`)

## Target
- Minecraft `26.4` (pack format resource `104` / data `129`)
- NeoForge `26.4.0.32-beta`
- ModDevGradle `2.0.150`
- Gradle `9.4.1`
- Java `25` (Vulkan-native; 0 OpenGL / GLFW / `GlStateManager` / Fabric refs)

## Built jar
- File: `cosmeticarmorreworked-26.4-v1-neoforge.jar`
- Size: `84234` bytes
- SHA-256: `df215ce874115a59bac9d256443c77cc2f2ac2fe0fa2b5780edcbeae5b02a776`
- Stats: `40 classes`, `78 entries`, `max major 69` (Java 25)

## Changes
- **Build & metadata**:
  - `build.gradle`: switched to `net.neoforged.moddev` `2.0.150`, Java 25 toolchain, `neoForge {}` block, and `processResources` expansion for both `META-INF/neoforge.mods.toml` and `pack.mcmeta`.
  - `gradle.properties`: updated to MC `26.4`, `minecraft_version_range=[26.4,26.5)`, `neo_version=26.4.0.32-beta`, `neo_version_range=[26.4,)`, `mod_version=26.4-v1-neoforge`.
  - `gradle/wrapper/gradle-wrapper.properties` / `settings.gradle`: Gradle `9.4.1`, `foojay-resolver-convention` `1.0.0`.
  - `META-INF/neoforge.mods.toml`: added explicit `type = "required"` dependencies for `minecraft` and `neoforge`.
  - `cosmeticarmorreworked-mixins.json`: bumped `compatibilityLevel` to `JAVA_25`.
  - `pack.mcmeta`: migrated to MC 26.4 `min_format: 104` / `max_format: 104`.
- **Removed `ItemStackHandler` replacement (`CAStacksBase`)**:
  - Reimplemented `CAStacksBase` standalone without the removed `net.neoforged.neoforge.items.ItemStackHandler`, preserving `stacks`, `getSlots`, `getStackInSlot`, `setStackInSlot`, `insertItem`, `extractItem`, `getSlotLimit` (`Item.ABSOLUTE_MAX_STACK_SIZE`), `getStackLimit`, `isItemValid`, `validateSlotIndex`, `onLoad`, `onContentsChanged`, `setSize`, `isSkinArmor`, `setSkinArmor`, `isHidden`, `setHidden`, `forEachHidden`, `serializeNBT`, and `deserializeNBT`.
  - Preserved the `.cosarmor` NBT schema (`Size`, `Items` with `Slot`/`isSkinArmor`, `Hidden`) using `ItemStack.CODEC` with `provider.createSerializationContext(NbtOps.INSTANCE)`.
- **Resource & packet identifiers**:
  - Replaced `ResourceLocation` with `Identifier` in `ContainerCosArmor`, `GuiCosArmorInventory`, and all 6 payload classes (`PayloadOpenCosArmorInventory`, `PayloadOpenNormalInventory`, `PayloadSetHiddenFlags`, `PayloadSetSkinArmor`, `PayloadSyncCosArmor`, `PayloadSyncHiddenFlags`).
- **Rendering & mixin (`AvatarRenderer`)**:
  - `MixinPlayerRenderer`: retargeted from `PlayerRenderer` to `AvatarRenderer` and updated both `@Inject` annotations to `extractRenderState(Lnet/minecraft/world/entity/Avatar;Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;F)V` (verified via `javap` against patched MC 26.4 bytecode).
  - `PlayerRenderHandler`: updated parameter types to `Avatar` / `AvatarRenderState` with an `instanceof Player` guard before accessing `Player#getInventory()`.
- **GUI & client events**:
  - `GuiCosArmorInventory`: migrated from `GuiGraphics` to `GuiGraphicsExtractor`, `RenderType::guiTextured` to `GuiPipeline.TEXTURED`, `renderLabels` to `extractLabels`, `render` to `extractRenderState` (calling `effects.extractRenderState(graphics)` before `super.extractRenderState(graphics)`), `renderBg` to `extractBackground` (using `EntityPortraitWidget.extractEntityInInventoryFollowsMouse`), `mouseReleased(MouseButtonEvent)`, and `ClientPacketDistributor.sendToServer`. Used full-alpha ARGB text color `-12566464`.
  - `GuiCosArmorButton` / `GuiCosArmorToggleButton`: migrated `renderWidget` to `extractContents(GuiGraphicsExtractor)`, `RenderType::guiTextured` to `GuiPipeline.TEXTURED`, `isHoveredOrFocused()` to `isHovered() || isFocused()`, and `drawCenteredString` to `centeredText` with full-alpha `0xFFFFFFFF`.
  - `GuiHandler`: updated `getGuiLeft()`/`getGuiTop()` to `getLeftPos()`/`getTopPos()`, `screen.getMinecraft().setScreen(...)` to `screen.getMinecraft().gui.setScreen(...)`, `button.visible = ...` to `button.setVisible(...)`, `PacketDistributor.sendToServer` to `ClientPacketDistributor.sendToServer`, and replaced removed `RegisterMenuScreensEvent` with `DependentDeferredRegister.createMenuScreens(ModConstants.MODID)` registered on the mod event bus inside the client guard.
  - `KeyHandler`: switched to `KeyMapping.Category.INVENTORY`, `mc.gui.screen()`, and `ClientPacketDistributor.sendToServer`.
- **Containers, server logic, commands, and configs**:
  - `ContainerCosArmor`: passed `Slot.Section.EQUIPMENT` to the 3 custom `Slot(...)` constructors, updated `craftingrecipe.assemble(craftinginput)`, `playerIn.level().isClientSide()`, and `player.drop(stack1, false, Prediction.PREDICTED)`.
  - `InventoryCosArmor`: updated `startOpen` / `stopOpen` parameter type from `Player` to `ContainerUser`.
  - `InventoryManager`: migrated `GameRules.KEEP_INVENTORY` (`net.minecraft.world.level.gamerules.GameRules`), `player.level()` (`instanceof ServerLevel`), `Commands.hasPermission(CommandPermissionLevels.LEVEL_GAMEMASTERS)` for `/clearcosarmor`, `Commands.hasPermission(CommandPermissionLevels.LEVEL_ALL)` for `/coshat`, and null-checked `NbtIo.read(Path)`.
  - `ModConfigs`: migrated `ModLoadingContext.get().getActiveContainer()` to accepting `ModContainer` directly, and `ModConfig.Type.COMMON` (removed in NeoForge 26.4) to `ModConfig.Type.LOCAL` (section `Local`).
  - `ModObjects` / `NeoForgeCosmeticArmorReworked`: replaced `FMLEnvironment.dist` with `FMLEnvironment.getDist()` and switched `DeferredRegister.create(BuiltInRegistries.MENU, ...)` to `DeferredRegister.create(Registries.MENU, ...)`.
- **Features preserved**: cosmetic armor slots, skin-armor per-slot toggles, client-side temporary disable toggle, hidden flags API and sync payloads, `/clearcosarmor` and `/coshat` commands, `CosArmorDeathDrops` event and `keep_inventory` handling, creative inventory button, recipe book integration, key mapping, and all client/local config entries.

## Removed or degraded
- **`InventoryScreenAccess` removed**: `InventoryScreen` no longer exposes `xMouse`/`yMouse` fields in MC 26.4, and `EntityPortraitWidget.extractEntityInInventoryFollowsMouse` reads `graphics.mouseX()`/`graphics.mouseY()` directly. Smooth cursor-angle carry-over via reflection when switching between `InventoryScreen` and `GuiCosArmorInventory` was dropped; `oldMouseX`/`oldMouseY` remain updated in `extractRenderState` for API compatibility.
- **Common config renamed to local**: NeoForge 26.4 removed `ModConfig.Type.COMMON`, so common settings (`CosArmorKeepThroughDeath`, `CosArmorDisableRecipeBook`, `CosArmorDisableCosHatCommand`) now register under `ModConfig.Type.LOCAL` (`[Local]` table in `cosmeticarmorreworked-local.toml`).
- **`CAStacksBase` no longer extends `ItemStackHandler`**: NeoForge 26.4 removed `net.neoforged.neoforge.items.ItemStackHandler`. External mods casting `CAStacksBase` to `ItemStackHandler` are unsupported (though all public inventory methods remain intact).

## Build and checks
- Build: `python <tools>/gradle_gate.py -- gradlew.bat build --no-daemon` -> `BUILD SUCCESSFUL` (0 errors, 0 warnings)
- `check_jar.py`: `OK` (`40 classes, max major 69, 78 entries`, `minecraft required [26.4,26.5)`, `neoforge required [26.4,)`, 0 GL/GLFW/`GlStateManager`/Fabric refs)
- Mixin bytecode verification: `javap` confirmed `AvatarRenderer#extractRenderState(Lnet/minecraft/world/entity/Avatar;Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;F)V` matches both `@Inject` descriptors in compiled `MixinPlayerRenderer.class`

Not tested in game.
