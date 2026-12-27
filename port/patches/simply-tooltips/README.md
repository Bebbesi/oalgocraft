# `simplytooltips` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `simplytooltips`
- **Version**: `0.1.5`
- **JAR**: `SimplyTooltips-neoforge-26.4-0.1.5.jar` (`5498554` B, SHA-256 `F6A849ACA73158244A27D2256C273974AEFB3B758CBB6A03D3DDDEA9BD568AE7`)
- **Owning Suite**: `Combat-Weapons-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# simply-tooltips (Simply Tooltips)

- **Slug:** `simply-tooltips`
- **Upstream repository:** `https://github.com/Sweenus/simplytooltips`
- **Branch / commit:** `master` @ `f5f366580c3719771f2285d27176824ab5a75a1f`
- **Licence:** `Timefall Development License 1.2` (from upstream `LICENSE.txt`). Private LAN server use, patch only: do not redistribute the modified jar or its assets.
- **Mod id / version:** `simplytooltips` / `0.1.5`
- **Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `architectury [23.2.3,)`, `fzzy_config [0.7.7,)` (build requires `-PpackModsDir=<mods_dir>` or `OALGO_MODS_DIR=<mods_dir>` containing `Fzzy-Effects-Suite-26.4.jar`; `dev.architectury:architectury-neoforge:23.2.3` and `org.jetbrains.kotlin:kotlin-stdlib:2.2.20` resolve from Maven).
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25`, Vulkan / RenderPearl (no OpenGL/GLFW/`GlStateManager`/Fabric API).
- **Built jar:** `SimplyTooltips-neoforge-26.4-0.1.5.jar` (`5497840` bytes, SHA-256 `ee3ffc01b3a1438252e46c62b715f6f711d461a617a04ab31316663986ad0a5f`)

## Changes
- Collapsed the Architectury Loom multi-loader Yarn build into a single plain NeoForge ModDevGradle `2.0.150` project compiling `common/src/main/java` and `neoforge/src/main/java` with Java `25` (`gradle-9.9.4-bin.zip`, no Fabric target).
- Updated `neoforge/src/main/resources/META-INF/neoforge.mods.toml` (`loaderVersion = "[4,)"`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `architectury [23.2.3,)`, `fzzy_config` migrated from `mandatory = true` to `type = "required"` `[0.7.7,)`), set `simplytooltips.mixins.json` `compatibilityLevel` to `JAVA_25`, and added `neoforge/src/main/resources/pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
- Migrated all `common/` and `neoforge/` Java sources from Yarn `1.21.1` to Mojmap MC `26.4`: `GuiGraphicsExtractor` / `Matrix3x2fStack` (`pose()`), `GuiPipeline.TEXTURED`, `ClientTooltipComponent.extractText` / `extractImage`, `Minecraft.gui.screen()` / `hud.getChat()`, `Identifier`, `Component`, `BuiltInRegistries`, `ItemStack.forEachModifier`, `Attributes.ATTACK_DAMAGE` / `ATTACK_SPEED`, `Item.BASE_ATTACK_*_ID`, `DataComponentType.codec()`, `TagKey.create`, `Resource.open()`, `ResourceManager.listResources`, `KeyMapping.Category.register`, `InputConstants` (0 `org.lwjgl.glfw` references), `Screen.extractRenderState` / `extractBackground` / `KeyEvent` / `MouseButtonEvent`, `AbstractWidget.extractWidgetRenderState` / `updateWidgetNarration`, and `ExternalTextureProvider` + `TextureResources.from2dImage` for the color wheel texture.
- Updated `SimplyTooltipsNeoForgeClient` from `RegisterClientReloadListenersEvent` to `AddClientReloadListenersEvent` and registered `TooltipKeybinds.CATEGORY`.
- Rewrote `DrawContextMixin` against `GuiGraphicsExtractor` (`setTooltipForNextFrame` overloads incl. NeoForge's `(Font, List, Optional, ItemStack, int, int, Identifier, int)` overload and `tooltip(..., ItemStack)`) and `ScreenScrollMixin` against `MouseHandler.onScroll(JDD)V` (all mixin descriptors verified via `javap` against patched MC 26.4 bytecode).
- Updated `TooltipGifRecorder` (live in-game `H` capture) to MC 26.4 async `Screenshot.takeScreenshot(mainRenderTarget(), consumer)`, `NativeImage.getPixel`, and `ClickEvent.OpenFile`.

## Removed or degraded
- **`TooltipBatchExporter` (offscreen batch GIF export):** MC 26.4 removed immediate `DrawContext` / `SimpleFramebuffer` / `RenderSystem` projection rendering in favor of deferred `GuiRenderState` + RenderPearl (Vulkan). `TooltipExportApi` and all method signatures are preserved, but `TooltipBatchExporter.start` reports `UnsupportedOperationException` via `listener.onItemFailed` until an offscreen RenderPearl `GuiRenderer` pass is implemented. Live in-game GIF recording (`TooltipGifRecorder`) remains ported.
- **No binary assets in patch:** `changes.patch.txt` is text-only (no `.png`/`.gif`/binaries).

## Build and checks
- `gradle_gate.py -- .\gradlew.bat build --no-daemon`: `BUILD SUCCESSFUL` (0 errors).
- `check_jar.py`: `147 classes, max major 69, 229 entries` -> `OK` (0 OpenGL/GLFW/`GlStateManager`/Fabric refs, all JSON/mcmeta valid, mixin classes present, no unexpanded `${}`).
- `git apply --reverse --check`: passed.
- Not tested in game.
