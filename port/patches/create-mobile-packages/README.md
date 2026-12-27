# Create: Mobile Packages (`create_mobile_packages`) — MC 26.4 Port

- **JAR**: `out/jars/create_mobile_packages-0.7.8-mc26.4.jar`
- **Size**: `550,427` bytes (`134` mod classes + `90` classes in nested `create_factory_abstractions-1.4.8-mc26.4.jar`, `max_major=69` / Java 25)
- **SHA-256**: `9E806A28BBBE54C14B0672BE896F4B2B1E8195E9CB7889A7EE808DC991CA12E1`
- **Embedded Jar-in-Jar**: `META-INF/jarjar/create_factory_abstractions-1.4.8-mc26.4.jar` (`ZIP_STORED`, compiled by `@cfa-porter`) with `META-INF/jarjar/metadata.json`.
- **Verification**:
  - `verify_jar.py`: `PASS (134 classes, max_major=69, errors=0, warnings=0)`
  - `check_jar_links.py`: `rc=0 (224 changed classes, 0 new problems)`
  - Bytecode hygiene: `GL/GLFW/GlStateManager hits = 0`, common registry client-class hits = `0`.
  - Resources: singular data dirs (`curios`, `entities`, `recipe`, `tags`, `tags/item`), strict JSON (`0` parse errors), `assets/create_mobile_packages/items/*.json` (`4/4` match item models), `pack.mcmeta` `[104,0]..[129,0]`.

## Summary of Changes
- **Dependencies & Metadata**: Updated `META-INF/neoforge.mods.toml` (`modId="create_mobile_packages"`, `version="0.7.8-mc26.4"`, `displayName="Create: Mobile Packages"`, `loaderVersion="[13,)"`, required `neoforge`/`minecraft`/`create`, optional `jei`/`curios`/`jade`). Embedded ported `create_factory_abstractions-1.4.8-mc26.4.jar` via NeoForge Jar-in-Jar (`ZIP_STORED`).
- **Mixins**: Audited `create_mobile_packages.mixins.json` (`JAVA_25`, no refmap) and `LogisticsNetworkMixin` against live `Create-Suite-26.4.jar` (`LogisticsNetwork.owner`, `<init>(UUID)`, `write(HolderLookup.Provider)`, `read(CompoundTag, HolderLookup.Provider)`).
- **Create 6.0.11 / Transfer API / Catnip**: Migrated `CreateItemStackHandler` (`com.simibubi.create.foundation.transfer.CreateItemStackHandler`), `ResourceHandlerSlot` / `StackCopySlot.setStackCopy`, `Transaction.openRoot()`, `CatnipPacketRegistry(modId, "1")`, `RegisteredObjectsHelper`, `Permissions.COMMANDS_GAMEMASTER`, and Registrate `.renderer(() -> DroneEntityRenderer::new)` in `CMPEntities`.
- **MC 26.4 / Vulkan / SDL3**:
  - All GUI classes (`PortableStockTickerScreen`, `NetworkSettingsScreen`, `PlayerNetworksScreen`, `BeePortScreen`, `MobilePackagerEditScreen`, `TrashScreen`, `SimpleToast`, `PackageToast`, `CMPGuiTextures`, `CMPIcons`, `ToastOverlayRenderer`) migrated to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `Matrix3x2fStack`, `extractRenderState`, `MouseButtonEvent`/`KeyEvent`/`CharacterEvent`, `RenderHudEvent.Post`, `Minecraft.getInstance().gui.setScreen/screen()`, `0xFF` explicit text alpha, zero OpenGL/GLFW/RenderSystem.
  - `CMPKeys`: `InputConstants.isKeyDown(int)` (zero GLFW).
  - `BeePortBlock`: `EnumProperty<Direction>`, `affectNeighborsAfterRemoval`.
  - `RoboEntity` / `RoboBeeEntity`: `hurtServer`, `ValueInput`/`ValueOutput`, `Prediction.SERVER_ONLY`, `canBeCollidedWith(Entity)`.
  - `DronePortTracker` / `RoboManager`: `SavedDataType` with `CompoundTag.CODEC` (deferred `VirtualRobo` hydration on `ServerLevel`).
  - `PortableStockTicker`: `TagValueOutput` + `ItemStack.CODEC` for category copying, `sendOverlayMessage`, `InteractionResult`.
  - `RoboBeeItem`: 5-arg `appendHoverText`, `InteractionResult.PASS`.
  - `CommonEvents`: `GameProfile.name()`.
  - `RoboTrashStore` / `CMPHelper` / `BeePortBlockEntity`: `Optional` NBT getters (`getDoubleOr`/`getStringOr`/`getListOrEmpty`) and string UUIDs.
  - `CMPDataComponents`: removed `org.jetbrains.annotations.ApiStatus`.

## Caveats / Dropped Optional Compat
- `compat/emi/` removed (EMI not installed in MC 26.4 suite).
- `compat/fluidlogistics/` (`CFLBridge`, `CFLClientBridge`) replaced with clean no-op stubs (Create FluidLogistics optional; fluid-key record added for JEI transfer compilation).
- `OpenEditMenuPacket`: MC 26.4 removed `ServerPlayer.openMenu(MenuProvider, Consumer<RegistryFriendlyByteBuf>)`, so it opens `SimpleMenuProvider` directly (server constructs `MobilePackagerEditMenu` with `originalPackage` and syncs slots normally).
- `PortableStockTickerScreen` scrollbar drag cursor warping removed (zero GLFW/SDL3 direct import); dragging tracks cursor smoothly.
- `DroneControllerTransferHandler` reads JEI output slot view instead of removed `Recipe.getResultItem(RegistryAccess)`.
