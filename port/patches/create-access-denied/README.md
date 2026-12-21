# Create: Access Denied (`create_access_denied`) — MC 26.4 NeoForge Port

- **Modrinth slug:** `create-access-denied`
- **Mod ID:** `create_access_denied`
- **License:** MIT
- **Upstream repository:** `https://github.com/5w14/create-access-denied`
- **Upstream base commit:** `a1f1567` (1.21.1 NeoForge `0.0.4`)
- **Target version:** `0.0.4+c6.0.10.mc26.4` for Minecraft `26.4` / NeoForge `26.4.0.32-beta` / JDK 25

## Summary of Changes

- Updated `gradle-wrapper.properties` (Gradle `9.9.3`), `build.gradle` (`net.neoforged.moddev` `2.0.150`, Java 25, removed Parchment and legacy mixin annotationProcessor, resolved Create 26.4 + nested JiJ `catnip`/`ponder`/`flywheel` via `OALGO_PORT_JARS` env var), `gradle.properties`, and `neoforge.mods.toml` (`neoforge [26.4.0.32-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.10,)`).
- Updated `create_access_denied.mixins.json` to `JAVA_25`, removed legacy `refmap`, and removed `MinecraftAccessor` (MC 26.4 exposes `Minecraft.services().profileRepository()` publicly).
- Migrated `AccessDenied` (`ResourceLocation` -> `Identifier`), `AccessDeniedClient` (`Minecraft.services().profileRepository()`, `ProfileLookupCallback.onProfileLookupSucceeded(String, UUID)`), and `LogisticNetworkMixin` (`UUIDUtil.uuidToIntArray`/`uuidFromIntArray` + `IntArrayTag` + `getListOrEmpty`).
- Updated `StockTickerInteractionHandlerMixin` injection target to Create 26.4 `MenuBase.openMenu(Player, MenuProvider, Consumer)V` (verified via `javap -c` against `create-26.4-6.0.11.jar`).
- Updated `StockKeeperRequestScreenMixin`, `AccessControlScreen`, and `PlayerEditBox` to MC 26.4 GUI/input/network APIs (`GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `Matrix3x2fStack`, `extractRenderState`, `extractBlurredBackground`, `extractWidgetRenderState`, `MouseButtonEvent`, `KeyEvent`, `InputConstants.KEY_RETURN`, `minecraft.mouseHandler.releaseMouse()`, `minecraft.gui.setScreen`, `ClientPacketDistributor.sendToServer`, `DefaultPlayerSkin`, `SkinManager.get`, `GameProfile.id()/name()`, `Catnip` `api` packages, opaque ARGB text colors), eliminating all direct `GLFW` and `RenderSystem` calls.

## Verification

- Bytecode scan: `0/0/0/0/0 GL11=0` (zero OpenGL/GLFW/GlStateManager/blaze3d.opengl references).
- ASM `VerifyJars`: `15` classes, `108` methods, `fail=0`, `testzip=None`, `sigs=0`.
- Isolated headless NeoForge `26.4.0.32-beta` boot + 2s live ticking + `/stop` with `create-26.4-6.0.11.jar`: `Done (0.214s)!`, 0 mod/mixin errors, clean `/stop` `rc=0`, 0 registered items (0 `ages.json` impact).
