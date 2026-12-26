# Hostile Neural Networks (`hostilenetworks`) — MC 26.4 Port

- **Mod ID**: `hostilenetworks`
- **Version**: `7.1.0`
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`), Vulkan / RenderPearl, SDL3
- **Output JAR**: `out/jars/hostileneuralnetworks-26.4-7.1.0.jar` (524,977 bytes)
- **Verification**: `verify_jar.py` **PASS** — `118 classes, max_major=69, errors=0, warnings=0`, `check_jar_links.py rc=0: 118 changed classes, 0 new problems`, all JSON/mcmeta valid.

## Dependencies (`compileOnly`)
- `Placebo-Suite-26.4.jar`
- `Curios-Suite-26.4.jar`
- `JEI-Suite-26.4.jar`
- `Jade-mc26.4-NeoForge-26.4.1.jar` (added in `build.gradle` to compile `HostileJadePlugin.java` cleanly)

## Key Changes (30 files)
See `changes.patch.txt` for the full change summary by file.

- **Client registration & HUD (`HostileClient.java`, `DeepLearnerHudRenderer.java`)**:
  - Replaced removed `RegisterGuiLayersEvent` / `GuiLayer` with `RegisterHudLayersEvent` / `HudLayer` (1-arg `render(GuiGraphicsExtractor)`).
  - Replaced removed `RegisterMenuScreensEvent`, `EntityRenderersEvent.RegisterRenderers`, `RegisterColorHandlersEvent.ItemTintSources`, and `RegisterItemModelsEvent` with `RegisterEvent` targeting `ClientRegistries.{MENU_SCREEN,BLOCK_ENTITY_RENDERER,ITEM_TINT_SOURCE_TYPE,ITEM_MODEL_TYPE}`.
  - Updated `RegisterPictureInPictureRenderersEvent` lambda to 0-arg supplier (`new GhostEntityPipRenderer(Minecraft.getInstance().getEntityRenderDispatcher())`).
  - Replaced `Minecraft.getInstance().screen` with `Minecraft.getInstance().gui.screen()`.
- **Rendering / Ghost Pipeline (`DataCenterRenderer.java`, `DataModelGhostRenderer.java`, `GhostCollector.java`, `GhostEntityPipRenderer.java`, `GhostVertexConsumer.java`)**:
  - Replaced removed `ShapeRenderer.renderShape(...)` with `SubmitNodeCollector.submitShapeOutline(pose, Shapes.create(state.outline), RenderTypes.lines(), OUTLINE_COLOR, 1.0F, false)`.
  - Replaced removed `PoseStack.mulPose(Quaternionf)` with `pose.rotateDegrees(Axis.*, ...)` / `pose.rotate(Quaternionf)`.
  - Updated `GhostCollector` to full MC 26.4 `OrderedSubmitNodeCollector` signature set (`UvMapping`, `ItemQuads`, `submitShapeOutline`, `submitTextBackground`, `submitCrumblingOverlay`, `submitQuadParticleGroup`, `submitGizmoPrimitives`) and `RenderTypes.entityTranslucentCull(texture)`.
  - Updated `GhostEntityPipRenderer` to match MC 26.4 `PictureInPictureRenderer` / `GuiEntityRenderer` (`super()`, `renderToTexture(state, poseStack, collector)`, `gameRenderer.lighting().setupFor(...)`).
  - Implemented `VertexConsumer.setUv3(float, float)` in `GhostVertexConsumer`.
- **Blocks / Tile Entities / Items / Menus / Net**:
  - Removed obsolete `MapCodec codec()` overrides in `DataCenterBlock`, `DataCenterIOPortBlock`, `LootFabBlock`, `SimChamberBlock`.
  - Updated `BlockEntity.getUpdateTag` parameter from `HolderLookup.Provider` to `HolderGetter.Provider` in `DataCenterIOPortTileEntity`, `DataCenterTileEntity`, `LootFabTileEntity`.
  - Replaced `Mth.clamp(int, int, int)` with `Math.clamp(int, int, int)` in `DataCenterTileEntity`, `LootFabTileEntity`, `DataCenterScreen`.
  - Updated `DeepLearnerItem.Provider` to override `IMenuProviderExtension#writeClientSideData(AbstractContainerMenu, RegistryFriendlyByteBuf)` and removed 2-arg `openMenu` calls in `DeepLearnerItem` and `OpenDeepLearnerPayload`.
  - Replaced `ChatFormatting.{WHITE,GOLD}.getColor()` with `TextColor.{WHITE,GOLD}.getValue()` in `BlankDataModelItem`.
  - Updated `Slot` / `ResourceHandlerSlot` constructors in `DeepLearnerMenu` with explicit `Slot.Section`.
- **GUI Screens (6 screens)**:
  - Migrated `extractBackground`, `extractLabels`, `extractRenderState`, and `AbstractWidget.extractWidgetRenderState` to MC 26.4 1-arg signatures; routed custom tooltips through `extractRenderState` using `gfx.mouseX()` / `gfx.mouseY()`.
  - Replaced `widget.visible = ...` with `widget.setVisible(...)`.
  - Replaced `pushGuiLayer` / `popGuiLayer` with `Minecraft.getInstance().gui.{push,pop}ScreenLayer`.
  - Replaced `SimpleSoundInstance.forUI(event, 1.0F)` with 1-arg `SimpleSoundInstance.forUI(event)`.
  - Replaced `String.format(Locale.ROOT, "%.1f", ...)` hot-path calls in `DataCenterScreen` with zero-alloc integer tenths helper `formatTenths(int)`.
  - Verified all `gfx.text(...)` calls carry explicit `0xFF` alpha byte; zero SDL3 0-based mouse button comparisons.
- **Data / Predicates / Sounds / Commands / Datagen**:
  - `BlockAttunement`: `net.minecraft.advancements.predicates.BlockPredicate`.
  - `EntityAttunement`: `net.minecraft.advancements.predicates.entity.EntityPredicate`.
  - `BlockDataModel`: `BlockSoundSet` / `getSounds(level)` / `breakSound()` + `EntityTypes.ITEM`.
  - `HostileEvents`: `PlayerInteractEvent.EntityInteract` replacing `EntityInteractSpecific`.
  - `GenerateModelCommand` / `GiveModelCommand`: local `suggestStrings(...)` replacing `SharedSuggestionProvider.suggest`, `CommandPermissionLevels.LEVEL_GAMEMASTERS`, explicit `.floatValue()`, `Prediction.SERVER_ONLY` in `ServerPlayer.drop`.
  - `HostileNetworks`: `Tabs.HNN_TAB.unwrapKey().orElseThrow()`, updated `GatherDataEvent.Client` handler to `e.addProvider(...)`.
  - `BlockTagProvider`, `LootProvider`, `HNNRecipeProvider`: updated for MC 26.4 `Tags.BlockItems`, `Blocks.STAINED_GLASS.black()`, `Items.STAINED_GLASS.black()`, `SingleRegistryBootstrap` / `LootTableSubProvider.Context` / `BootstrapContext`.
- **Assets / JSON**:
  - Fixed missing trailing comma in `assets/hostilenetworks/lang/pt_br.json:130`.
  - Verified 14 `assets/hostilenetworks/items/*.json` match all 14 registered items (the 2 extra models `data_model_anchor.json` and `data_model_base.json` are intentional helper sub-models).
  - Verified 0 `minecraft:recipe_unlocked` singular `recipe` issues, 0 dict recipe ingredients, 0 `neoforge:item_exists` conditions, 0 OpenGL/GLFW/GlStateManager calls, 0 `ClientLevel` leaks (`ClientEntityCache` clears on `LevelEvent.Unload`).
