# simplylight (Simply Light) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `Flanks255/simplylight` (branch `1.21.1-multi`, license: `MIT`)
- **Artifact:** `simplylight-neoforge-26.4-1.5.3.jar` (`modId`: `simplylight`, `version`: `1.5.3`)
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
