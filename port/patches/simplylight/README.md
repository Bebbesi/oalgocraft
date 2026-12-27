# `simplylight` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `simplylight`
- **Version**: `1.5.3`
- **JAR**: `simplylight-neoforge-26.4-1.5.3.jar` (`1125881` B, SHA-256 `DBDB640E4BD708A5B70585899F3C42A722846450DEBE1C1CDBE7D0BABE9BC196`)
- **Owning Suite**: `Decor-Furniture-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# simplylight (Simply Light) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `Flanks255/simplylight` (branch `1.21.1-multi`, license: `MIT`)
- **Artifact:** `simplylight-neoforge-26.4-1.5.3.jar` (`1,125,881` B, `37` classes, `max_major=69`, `SHA-256: DBDB640E4BD708A5B70585899F3C42A722846450DEBE1C1CDBE7D0BABE9BC196`, `modId`: `simplylight`, `version`: `1.5.3`)
- **GL/GLFW scan:** `0` GL/GLFW/`GlStateManager` references across all classes (`max_major <= 69`)
- **Patch diff:** `changes.patch.txt`

## Summary of 26.4 Changes
- Updated Gradle wrapper to `9.9.4`, `net.neoforged.moddev` to `2.0.150`, Java toolchain to `25`, NeoForge to `26.4.0.32-beta`, JEI API to `32.4.0.8`, and `settings.gradle` to build `common` and `neoforge` only (removed Parchment mappings).
- Updated `neoforge/src/main/resources/META-INF/neoforge.mods.toml` for `neoforge [26.4,)` and `minecraft [26.4,26.5)`.
- Migrated `ResourceLocation` to `Identifier` across `common` and `neoforge`.
- Updated `BaseBlockItem` from `Equipable` to `DataComponents.EQUIPPABLE` (`Equippable.builder(EquipmentSlot.HEAD)`), updated `appendHoverText` to `(ItemStack, TooltipContext, TooltipDisplay, Consumer<Component>, TooltipFlag)`, and replaced `Screen.hasShiftDown()` / `I18n.exists()` with `Minecraft.getInstance().hasShiftDown()` / `Language.getInstance().has()`.
- Updated `EdgeEditorGUI` to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `Button.builder(...)`, `extractRenderState`, `extractBackground`, `extractContents`, `gg.text(...)`, and `ClientPacketStuff` to `Minecraft.getInstance().setScreenAndShow(...)`.
- Updated block/fluid APIs (`noCollision()`, `PushReaction.PUSH_PULL` / `POPPED`, `Fluids.WATER.getSource()`, `level.isClientSide()`, `SimpleWaterloggedBlock.canPlaceLiquid(..., FluidState)`, `LampBlock.neighborChanged(..., Orientation, boolean)`, `LampPost.getMaxY()` / `affectNeighborsAfterRemoval(...)`).
- Updated `NeoForgePlatformHelper` (`FMLLoader.getCurrent().isProduction()`, `ClientPacketDistributor.sendToServer`), `JEIPlugin` (`Language.getInstance().has`), `RecipeUnlocker` (`tag.getIntOr`, `player.level().getServer()`, `recipe.id().identifier().getNamespace()`), and excluded dev-only `datagen`/`data` sources from runtime compilation.
- **Proactive live QA fix (`#1289`):** Added `ThreadLocal` `ResourceKey` propagation in `SLBlockReg` + `.setId(...)` in `LampBase` and `BaseBlockItem` (plus `.useBlockDescriptionPrefix()`), fixing all `160` blocks and `160` items that previously bypassed `DeferredRegister.Blocks`/`Items` ID injection (compiled remotely on `qa-host-a` via `C:\jdk-25\bin\javac.exe --release 25`).
