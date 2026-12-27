# create-security-program — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source Slug**: `create-security-program`
- **Mod ID**: `create_security`
- **Display Name**: `Create: Security`
- **Output JAR**: `create_security-2.01-mc26.4.jar`
- **Size**: `234,008` bytes
- **Classes**: `48` (max bytecode major `69`, Java 25 `--release 25`)
- **SHA-256**: `936BB799822396160B11441D18CD80F78130946FDBA574FC793772DF449CBB26`
- **Verification**: `verify_jar.py` PASS (`errors=0, warnings=0, 48 changed classes, 0 new link problems`)

## Key Changes
- Fixed real metadata in `gradle.properties` and `META-INF/neoforge.mods.toml`: `modId="create_security"`, `version="2.01-mc26.4"`, `displayName="Create: Security"`, dependencies `neoforge` `[26.4.0-beta,)`, `minecraft` `[26.4,26.5)`, `create` `[6.0.0,)`.
- Audited `create_security.mixins.json` (`JAVA_25`): `CreativeTabMixin` targets `CreativeModeTab.buildContents(CreativeModeTab.ItemDisplayParameters)` and shadows `displayItems`/`displayItemsSearchTab`, all verified present verbatim in MC 26.4.
- Dropped obsolete datagen classes `CSDatagen.java` and `ReaderBlockStateGenerator.java` (generated blockstates/models/recipes already bundled in resources); removed `.blockstate(...)`/`.recipe(...)` calls in `Index.java` and `CSDatagen.addExtraRegistrateData()` in `CreateSecurity.java`.
- Migrated Create/Catnip packages: `net.createmod.catnip.lang.*` -> `net.createmod.catnip.api.client.lang.*`, `net.createmod.catnip.gui.*` -> `net.createmod.catnip.api.client.gui.*`, `net.createmod.catnip.theme.Color` -> `net.createmod.catnip.api.theme.Color`, `net.createmod.catnip.math.Pointing` -> `net.createmod.catnip.api.math.Pointing`, `net.createmod.catnip.registry.RegisteredObjectsHelper` -> `net.createmod.catnip.api.registry.RegisteredObjectsHelper`, `net.createmod.catnip.api.network.*` -> `com.simibubi.create.foundation.networking.*`, `CachedBuffers` -> `com.simibubi.create.foundation.render.CachedBuffers`, `SuperByteBuffer` -> `CreateSuperByteBuffer`.
- Updated `CreateSecurityClient` after Catnip removed `BaseConfigScreen`.
- Migrated `PacketInit` to `CreateSecurity.asResource(...)` and `CreateSecurity.MODID` namespace instead of colliding with Create's registry; updated `InscriberScreen` to `ClientPacketDistributor.sendToServer(...)` and `extractLabels(...)` with `0xFF` alpha on all text colors.
- Updated `GuiTextures` to `GuiGraphicsExtractor.blit(GuiPipeline.TEXTURED, ...)` with verified `256x256` texture sheet dimensions and `0xFF575F7A` font color; removed `RenderSystem.setShaderColor` from `ConfigurableButton` (Vulkan).
- Migrated `CardInscriberInventoryWrapper`, `CardReaderInventoryWrapper`, `InscriberBE`, and `ReaderBE` to NeoForge 26.4 Transfer API (`ResourceHandler<ItemResource>`, `Capabilities.Item.BLOCK`, `ItemUtil.insertItemReturnRemaining`, `Transaction.openRoot()`).
- Updated `InscriberMenu` to use vanilla `Slot(Container, int, int, int, Slot.Section)` backed by `SmartInventory`.
- Updated `SmartEncryptedInventory` and `CardItem` for MC 26.4 `ItemStack.CODEC`, `Optional` NBT getters (`getIntOr`/`getBooleanOr`/`getFloatOr`/`getCompoundOrEmpty`/`getListOrEmpty`/`getByteArray`), `Item.appendHoverText(..., TooltipDisplay, Consumer<Component>, ...)`, `ClientTooltipComponent` (`getHeight(Font)`, `extractImage(..., GuiGraphicsExtractor)`), and `player.getInventory().getNonEquipmentItems()`.
- Updated `GateBlock`, `InscriberBlock`, and `ReaderBlock` (`neighborChanged(..., Orientation, ...)`, removed `simpleCodec`/`CODEC`, `useWithoutItem` direct return); updated `GateBE`, `InscriberBE`, and `ReaderBE` (`InteractionResult.TRY_WITH_EMPTY_HAND`, `MenuBase.openMenu`, `facing.getStepX()/getStepZ()`).
- Updated `GateRenderer` and `InscriberRenderer` to `RenderTypes.cutoutMovingBlock()`.
- Removed `@EventBusSubscriber.Bus.MOD` and removed `org.jetbrains.annotations` annotations from `CSStress`/`CSServer`/`Index`.
- Zero OpenGL/GLFW/GlStateManager calls, zero `dev/oalgocraft/port`, zero `ClientLevel` leaks.
