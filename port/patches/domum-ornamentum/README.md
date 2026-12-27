# `domum_ornamentum-neoforge-26.4-1.0.0-mc26.4` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `domum_ornamentum-neoforge-26.4-1.0.0-mc26.4`
- **Version**: `26.4`
- **JAR**: `domum_ornamentum-neoforge-26.4-1.0.0-mc26.4.jar` (`1114791` B, SHA-256 `914DBE14DF3A2997AFD6CA6F51D66427A46717FD89237B3C5C7CC9CA7404129A`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# domum-ornamentum (Domum Ornamentum) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Slug:** `domum-ornamentum`
- **Upstream repository:** `ldtteam/Domum-Ornamentum` (`https://github.com/ldtteam/Domum-Ornamentum`)
- **Base branch / commit:** `port/26.1` @ `0e29cbb629ff6d07366236b8c070b03a67e507c5`
- **Official 26.4 release:** None found on Modrinth or CurseForge (no existing PR on `Bebbesi/oalgocraft`).
- **License:** `GPL-3.0-only` (verified from upstream `LICENSE`, GNU General Public License v3.0; `LICENSE` is packaged inside the built JAR).
- **Mod id / version:** `domum_ornamentum` / `1.0.0-mc26.4`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java `25` (max class major `69`), Vulkan-native (0 OpenGL / GLFW / `GlStateManager` / Fabric API refs).
- **Dependencies (`META-INF/neoforge.mods.toml`):**
  - `neoforge`: `required`, `[26.4,)`
  - `minecraft`: `required`, `[26.4,26.5)`
  - `jei`: `optional`, `[32.4,)` (`CLIENT`; compiled against JEI 32.4.0.8 API)
  - Note: `domum-ornamentum` has no Java or `neoforge.mods.toml` dependencies on `blockui` or `structurize`.
- **Built JAR:** `domum_ornamentum-neoforge-26.4-1.0.0-mc26.4.jar` (`1117078` bytes, SHA-256 `2cdc4073ceba8cadd8619753eebff3db9d5e7fa6f9d826cb8b85c6bbb11c2e50`)
- **Patch diff:** `changes.patch.txt` (280 files, UTF-8 without BOM, LF, text only, no binaries or local paths)

## Summary of 26.4 Changes
- **Build & Metadata (`build.gradle`, `settings.gradle`, `gradle.properties`, `gradle/wrapper/gradle-wrapper.properties`, `META-INF/neoforge.mods.toml`, `META-INF/accesstransformer.cfg`):**
  - Replaced `com.ldtteam.tableau.all` (`0.0.114`) with `net.neoforged.moddev` `2.0.150`, Gradle `9.4.1`, Java `25`, NeoForge `26.4.0.32-beta`, and `processResources` expansion for `neoforge.mods.toml` (`[26.4,)` / `[26.4,26.5)` / optional `jei` `[32.4,)`).
  - Wired `src/api/java` into `main` Java sources and `src/datagen/generated/domum_ornamentum/{client,server}` into `main` resources so the primary JAR ships the API and all generated assets/data.
  - Optional JEI compile dependency is read via `-PoalgocraftModsDir` or `OALGOCRAFT_MODS_DIR` (no hardcoded local paths).
  - Removed 4 stale AT entries from `META-INF/accesstransformer.cfg` (`net.minecraft.client.renderer.block.model.BakedQuad *`, `hasAmbientOcclusion`, `RecipeProvider.getName`, `LootTableProvider.getName`) and updated `BlockModelGenerators.registerSimpleTintedItemModel` descriptor to `net/minecraft/client/color/item/ItemTintSource`.
- **Client Registries & Rendering (Vulkan-native):**
  - Added `client/ModClientRegistries.java` using `ClientRegistries.ITEM_MODEL_TYPE`, `NeoForgeClientRegistries.Keys.BLOCK_STATE_MODEL_TYPE`, `ClientRegistries.RANGE_SELECT_ITEM_MODEL_PROPERTY_TYPE`, and `DependentDeferredRegister.createMenuScreens`, replacing removed `RegisterItemModelsEvent`, `RegisterBlockStateModels`, `RegisterRangeSelectItemModelPropertyEvent`, and `RegisterMenuScreensEvent` subscribers.
  - Migrated `ModRenderPipelineSnippets`, `ModRenderPipelines`, and `ModRenderTypes` to `com.mojang.renderpearl.api.pipeline.{BlendFunction,ColorTargetState,CompareOp,DepthStencilState,PrimitiveTopology}`, `BindGroupLayouts`, `RenderPipelines.{GLOBALS_SNIPPET,MATRICES_FOG_SNIPPET}`, and `RenderSetup.nonOitBuilder(...)`.
  - Migrated `MateriallyTexturedBlockPreviewRenderHandler` and `ModelGhostRenderer` from `RenderLevelStageEvent.AfterLevel` / `MultiBufferSource` to `SubmitCustomGeometryEvent` + `SubmitNodeCollector.submitCustomGeometry(...)` using precompiled `RenderTypes.entityTranslucent(TextureAtlas.LOCATION_BLOCKS)` / `RenderTypes.debugQuads()` and `GameRenderer.mainCamera()`.
  - Updated `MateriallyTexturedItemModel` to `layer.setQuads(ItemQuads.split(quads))`, `RetexturingHandler` to 5-arg `MutableQuad.setSprite(...)`, and `ArchitectsCutterScreen` to `GuiPipeline.TEXTURED`, `extractBackground(GuiGraphicsExtractor)`, `extractRenderState(GuiGraphicsExtractor)` tooltip handling, and 3-arg `SimpleSoundInstance.forUI(..., 1.0F, 0.25F)`.
- **Blocks, Containers, Block Entities, JEI & Utilities:**
  - Migrated `SoundType` / `getSoundType` across 39 files to `ResourceKey<BlockSoundSet>` / `BlockSoundSets` / `getSounds(...)` (including `IMateriallyTexturedBlock.getDOSounds`).
  - Updated `FlowingFluid.getSource(false)` -> `getSource()`, `Mth.clamp` -> `Math.clamp`, `PushReaction.PUSH_ONLY` -> `PushReaction.PUSH`, `BlockSetType.OAK` -> `BlockSetType.DEFAULT_WOOD`, `Items.WHITE_CONCRETE_POWDER` -> `Items.CONCRETE_POWDER.pick(DyeColor.WHITE)`, and removed obsolete `codec()` / `simpleCodec(...)` overrides from `PanelBlock`, `PostBlock`, and `ShingleSlabBlock`.
  - Updated `ArchitectsCutterContainer` slots with `Slot.Section` (`INPUT`, `RESULT`, `INVENTORY`, `HOTBAR`).
  - Updated `MateriallyTexturedBlockEntity` and `DynamicTimberFrameBlockEntity` `getUpdateTag(HolderGetter.Provider)`.
  - Updated `SingleBlockLevelReader` (`getUncachedBiome`, removed `getBiomeManager()`), `ModBlocks` (`BuiltInRegistries.BLOCK`/`ITEM`), `ArchitectsCutterRecipeBuilder` (`net.minecraft.advancements.triggers.Criterion`, `RecipeUnlockAdvancementBuilder`), `ArchitectsCutterGuiHandler` (`getLeftPos()`/`getTopPos()`), and `ArchitectsCutterCategory` (`OutputRenderer.getTooltip` with `Item.TooltipContext, Player, TooltipFlag`).
- **Datagen & Generated 26.4 Data JSONs:**
  - Migrated all recipe, loot table, tag, language, and model providers to 26.4 APIs (`GatherDataRegistryEntriesEvent`, `RecipeProvider.asBootstrap(...)`, `LootTableProvider` as `SingleRegistryBootstrap`, `MatchBlock.blockMatches`, `ContextIntProviders.exactly`, `UniformContainerBase.Builder`, `WeatheringCopperCollection`, `ColorCollection`, `Tags.BlockItems.*.block()`, `TagAppender<T>`, `ModBlockTagsProvider.blockTag` wrapper, and `Factory` method references).
  - Migrated all 98 generated block loot tables under `src/datagen/generated/domum_ornamentum/server/data/domum_ornamentum/loot_table/` to MC 26.4 schema (`condition`/`modifier` singular keys, `type` discriminator, `minecraft:match_block`, integer `rolls`/`count`, removed `bonus_rolls: 0.0`).
  - Migrated all 56 generated recipe advancements under `src/datagen/generated/domum_ornamentum/server/data/domum_ornamentum/advancement/` (`minecraft:recipe_unlocked` `conditions.recipe` -> `conditions.recipes`).
  - Verified all 98/98 items have `assets/domum_ornamentum/items/*.json` definitions and tags already use singular `tags/block` and `tags/item`.

## Removed or Degraded Features
- None (all blocks, Architect's Cutter GUI/container/recipes, materially textured block & item models, ghost placement preview, JEI plugin, API, and datagen providers are preserved and compile cleanly).
- Note: `ModelGhostRenderer` uses precompiled `RenderTypes.entityTranslucent(TextureAtlas.LOCATION_BLOCKS)` / `RenderTypes.debugQuads()` for Vulkan safety; custom `ModRenderPipelines` / `ModRenderTypes` remain defined and updated for 26.4.
- Note: `src/junit` unit tests were not wired into Gradle `test` during this build; 7 benign deprecation warnings remain (`DeferredRegister.create(Registry, String)` and JEI `IIngredientRenderer.render`).

## Build and Checks
- Build: `python gradle_gate.py -- gradlew.bat build -PoalgocraftModsDir=<mods_dir> --no-daemon -q` -> `BUILD SUCCESSFUL` (`0` errors, `7` deprecation warnings).
- `check_jar.py`:
  ```text
  mod domum_ornamentum 1.0.0-mc26.4 | license GPL-3.0-only
    dep neoforge required [26.4,)
    dep minecraft required [26.4,26.5)
    dep jei optional [32.4,)
  288 classes, max major 69, 1284 entries
  OK
  ```
- Patch verification: `git apply --reverse --check` exited `0`; UTF-8 without BOM, LF, 0 binary patches, 0 local paths.

Not tested in game.
