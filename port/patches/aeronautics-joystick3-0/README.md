# aeronautics-joystick3-0 (`aeronautics_joystick` 1.0.0) — MC 26.4 Port

- Target: MC 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 / Sable 2.0.7 / Create-Aeronautics 1.3.2 / Java 25 (`--release 25`, class major 69) / Vulkan + SDL3
- JAR: `out/jars/aeronautics_joystick-1.0.0.jar`

## Key Changes
- Relocated `ResourceLocation` -> `Identifier`, `Util` -> `net.minecraft.util.Util`, Catnip packages -> `net.createmod.catnip.api.*`.
- `AeronauticsJoystickMod`: `.setId(ResourceKey)` on `BlockBehaviour.Properties`, `new BlockEntityType<>(JoystickBlockEntity::new, false, block)`.
- `AeronauticsJoystickClient`: migrated to NeoForge 26.4 `DependentDeferredRegister.createMenuScreens` / `createBlockEntityRenderers`, dropped removed `ItemBlockRenderTypes.setRenderLayer`, added `IEventBus` constructor parameter.
- `JoystickBlock`: `DirectionProperty` -> `EnumProperty<Direction>`, removed `BaseEntityBlock#codec()`, `level.isClientSide()`, `serverPlayer.openMenu(joystick)` (uses `IMenuProviderExtension#writeClientSideData`).
- `JoystickBlockEntity`: migrated `ItemStackHandler` -> `CreateItemStackHandler`, `saveAdditional(ValueOutput)` / `loadAdditional(ValueInput)` using `UUIDUtil.CODEC` + `ItemStack.OPTIONAL_CODEC.listOf()`, `getUpdateTag(HolderGetter.Provider)`, implemented `writeClientSideData`.
- `JoystickMenu`: `SlotItemHandler` -> `ResourceHandlerSlot(..., Slot.Section.CONTAINER)`, player slots with `Slot.Section.INVENTORY` / `HOTBAR`.
- `JoystickMovementBehaviour`: `CreateItemStackHandler`, `getCompoundOrEmpty`, `isClientSide()`.
- `JoystickClientInputHandler`: **SDL3 mouse button fix** (`event.getMouseButtonInfo().isRightMouse()` instead of GLFW `getButton() == 1`, which fired on left-click!), `minecraft.gui.screen()`, `Math.clamp`, `ClientPacketDistributor.sendToServer`.
- `JoystickRenderer`: `com.simibubi.create.foundation.render.{MultiBufferSource,CreateSuperByteBuffer}`, `RenderTypes.cutoutMovingBlock()`, `Math.clamp`.
- `JoystickScreen`: `AbstractContainerScreen` 5-arg ctor `(menu, inv, title, 176, 206)`, `extractRenderState` / `extractLabels`, `GuiGraphicsExtractor.text` with explicit `0xFF` alpha colors (`0xFFF2F6F8`, `0xFFCFD4DB`, `0xFFE6EAEC`), 9-arg `blit` with UV coords.
- `JoystickNetworking`: `player.level()` / `player.level().getServer()`, `player.openMenu(joystick)`.
- Normalized `META-INF/neoforge.mods.toml`, `pack.mcmeta` (`[104,0]..[129,0]`), and generated `assets/aeronautics_joystick/items/joystick.json`.
