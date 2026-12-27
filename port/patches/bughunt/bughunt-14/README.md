# bughunt-14 — Decor-Furniture-R5-Suite Deep Bug Hunt, Fix & Java 25 Optimization

- **Suite:** `out/suites/Decor-Furniture-R5-Suite-26.4.jar` (9 mods audited: `blockui`, `domum_ornamentum`, `structurize`, `twigs`, `handcrafted`, `another_furniture`, `simplylight`, `beb`, `more_beautiful_torches`)
- **Build & verification host:** `<worker-host>` (`<host>@<lan-ip>`, Temurin JDK `25.0.5.1` `javac --release 25`, scratch `<local-qa-sandbox>` cleaned)
- **Staged totals:** **8 target JARs patched** (`116` `entries_replace`: `100` `.class` + `14` `.json` + `2` `.cfg`; `0` `entries_delete`), **1 audited clean** (`more_beautiful_torches-neoforge-26.4-3.1.1.jar`).
- **Manifest:** `out/patches/bughunt/bughunt-14/patch_manifest.json` (`SHA-256: AE57BAC0FE7D14F79CBCB925A3576D594E19D4E2BE2C8C1592728764278ADE93`)

## Summary of Bugs Fixed & Optimizations Staged

1. **`out/jars_r5/blockui-neoforge-26.4-0.0.1.jar`** (`24` `.class`, `1` `.cfg`):
   - Fixed `META-INF/accesstransformer.cfg` dot typo in `ItemStackRenderState.firstLayer()Lnet.minecraft...` -> `Lnet/minecraft...` (prevented FML 13 AT application -> runtime `IllegalAccessError` in `BlockStatePipRenderer`).
   - Fixed `Parsers.COLOR` (6-digit `#RRGGBB` now ORs `0xFF000000` so MC 26.4 doesn't skip drawing it; 8-digit `#FFxxxxxx` uses `parseUnsignedInt`; null-safe; precompiled `TRANSLATION_PATTERN`) and `Color.rgbaToInt(Matcher)` (fixed always-false `groupCount() > 4` and `(int) Double.parseDouble(...) * 255` truncation to `0`).
   - Added opaque-alpha fallback in `BOGuiGraphics.drawString` & `AbstractTextElement.innerDrawSelf` for 24-bit RGB colors (`(color & 0xFC000000) == 0`).
   - Fixed `UiRenderMacros.blitRepeatable` using `GUI_POS_TEX_TRIANGLES` (`POSITION_TEX`) instead of `GUI_POS_TEX_COLOR_TRIANGLES` when `colorModulation != null`, guarded `pixWidth`/`pixHeight == 0` div-by-0, and fixed `UiRenderMacros.line/hLine/vLine` passing 0/negative bounds to `ScreenRectangle` (culling horizontal/vertical lines).
   - Fixed `ItemIcon.updateTooltipIfNeeded` NPE after `clearDataAndScheduleTooltipUpdate()` nulls `itemStack`; guarded `EntityIcon` `Optional.get()` and null renderer.
   - Reused per-frame `Projection`/`Matrix4f`/`Matrix3x2f`/`CountingMatrix3x2fStack` in `BOScreen` + null-safe crash details (`BOScreen`, `Pane.getXmlRelatedId`); removed render-thread `synchronized` locks in `Pane` (`volatile` focus + null-checked `peekScissorStack`); fixed `BlockStatePipRenderer` null `CameraRenderState`/renderer + directional fluid normals + cached `STONE` stack; wrapped `SingleBlockFakeLevel` context helpers in `try/finally` to prevent `ClientLevel` leaks.

2. **`out/jars_r5/domum_ornamentum-neoforge-26.4-1.0.0-mc26.4.jar`** (`17` `.class`, `1` `.cfg`):
   - **Critical crash fix:** `MateriallyTexturedItemModel.resolveItemTint` checked `originalTintIndex() < cuboid.tints.size()` without `>= 0` guard — untinted blocks (`-1`) threw `IndexOutOfBoundsException(-1)` whenever any materialized DO item rendered!
   - Fixed `MateriallyTexturedBlockStateModel` & `MateriallyTexturedBlockTintProvider` checking `MateriallyTexturedBlockEntity` instead of `IMateriallyTexturedBlockEntity` + `level.getModelData(pos)` fallback (restores `DynamicTimberFrameBlock` rendering/tinting and `ModelGhostRenderer` preview retexturing).
   - Fixed `DynamicTimberFrameBlockEntity` `getLevel().registryAccess()` NPE in `saveAdditional` (`BuiltInRegistries.BLOCK.byNameCodec()`), fixed discarded `input.read(BLOCK_ENTITY_TEXTURE_DATA, ...)` in `loadAdditional`, and added client `requestModelDataUpdate()` in `MateriallyTexturedBlockEntity.loadAdditional`.
   - Fixed invisible decimal text color `4210752` (`0x00404040` -> `0xFF404040`) and raw `itemGroups.size()` in `ArchitectsCutterScreen`.
   - Added bounded `ITEM_QUAD_CACHE` in `RetexturingHandler.retexturedQuads` (cleared on reload) eliminating per-frame quad allocations in GUI/JEI; guarded `ModelGhostRenderer` & `MateriallyTexturedBlockPreviewRenderHandler` against null level/player/hand and preserved quad biome tint RGB.
   - Fixed `META-INF/accesstransformer.cfg` erased `Enum` descriptor on `BlockModelGenerators.condition`.

3. **`out/jars_r5/structurize-neoforge-26.4-1.0.840-port26.4.jar`** (`37` `.class`, `1` `.json`):
   - **Live spam fix:** Replaced `properties.durability(0)` with `.stacksTo(1)` in `ItemScanTool` (`sceptersteel`) and `ItemTagTool` (`sceptertag`), fixing MC 26.4 `ItemStackTemplate` validation errors (`damage 0 >= max damage 0`).
   - **Vulkan preview fix:** Switched `WorldRenderMacros.GLINT_LINES_WITH_WIDTH` & `COLORED_TRIANGLES_NC_ND` from `RenderTypes.debugFilledBox()` (`TRIANGLE_STRIP`) to `RenderTypes.debugQuads()` (`QUADS`) matching `emitCuboidQuads`, and cleared transient `ClientLevel`/`LocalPlayer` refs in `finally`.
   - Fixed `ItemStackUtils` calling `ItemAccess.forStack(stack)` on empty `ItemFrame`/`ItemEntity` stacks (`IllegalArgumentException`) and null `provider.getLevel()`.
   - Fixed invisible `0x000000` -> `0xFF000000` button text in `AbstractBlueprintManipulationWindow` (1x) and `WindowExtendedBuildTool` (3x).
   - Migrated dead `onKeyTyped` overrides in `WindowShapeTool` and `WindowTagTool` to `onKeyEvent`/`onCharactedEvent` (restores live typing updates + fixed duplicate `positionsList` build & bounds check).
   - Fixed `ClientLevel` leak in `ClientEventSubscriber.onDisconnect` (`BlueprintHandler.clearCache()` + `RenderingCache.clear()`).
   - Added null/config guards in `BlueprintRenderer` & `BlueprintBlockAccess`; trimmed backing arrays in `RecordedMesh.finish()`; rewrote `RenderFluidBlock` to emit fluid quads directly to `VertexConsumer` (0 `QuadBakingVertexConsumer`/`ImmutableList`/`Vec3` allocations); reused static `EMPTY_TINTS` in `TagSubstitutionRenderer`.
   - Recognized OalgoCraft `LazyDataFixer$ProxyDataFixer` in `DataFixerUtils` & `Structurize` (eliminates false startup ERROR banner without triggering eager DFU build); guarded `Files.isDirectory` in `ServerStructurePackLoader`; added `"particle": "#0"` to `assets/structurize/models/block/blockinfoposter.json`.

4. **`out/jars_r5/twigs-neoforge-26.4-3.1.0.jar`** (`1` `.class`, `1` `.json`):
   - **Live crash fix:** Fixed `TwigsCreativeModeTab.addAfter` throwing `IllegalArgumentException: Itemstack 1 minecraft:calcite already exists in the tab's list` during JEI startup / creative tab population (dedups against `getParentEntries()`/`getSearchEntries()` and uses `insertAfter`).
   - Fixed `data/twigs/tags/worldgen/biome/schist_generates.json` (`#c:mountain` -> `#c:is_mountain`).

5. **`out/jars_r5/handcrafted-neoforge-26.4-4.0.3.jar`** (`5` `.class`, `9` `.json`):
   - Fixed `Seat` & `SittableBlock`: record `SITTING_POSITIONS.put(...)` on spawn, remove in `WrappedLevelCallBack.onRemove`, and discard orphaned empty seats (`tickCount > 20 && getPassengers().isEmpty()`).
   - Fixed `FancyPainting` (`setDirection` calls `super.setDirection` to recalculate hitbox/yRot; removed broken un-namespaced `variant` overwrite in `addAdditionalSaveData` while preserving legacy load fallback) & `FancyPaintingRenderer` (graceful `medium` fallback instead of `IllegalStateException`).
   - Added `"particle": "#frame"` to all 8 `assets/handcrafted/models/block/fancy_bed/bed_*.json` templates (eliminates all 11 live `handcrafted:item/*_fancy_bed` MaterialBaker warnings); bumped `handcrafted-common.mixins.json` `JAVA_21` -> `JAVA_25`.

6. **`out/jars_r5/another_furniture-neoforge-26.4-5.0.1.jar`** (`8` `.class`, `3` `.json`):
   - Added explicit `modid = AnotherFurniture.MOD_ID` on `BlockInteractionEventImpl` and propagated `InteractionResult` cancellation when toggling shutters through glass.
   - Guarded `BlockItem` casts in `FlowerBoxBlockEntity` & `FlowerBoxRenderer`, null-guarded `markUpdated()` & used `ProblemReporter.DISCARDING` in `FlowerBoxBlockEntity`/`ShelfBlockEntity`, cached `BlockDisplayContext` in `FlowerBoxRenderer`, reused `ItemStackRenderState` slots in `ShelfRenderer`, fixed `ServiceBellButtonRenderer` passing `breakProgress` as `outlineColor`, removed redundant `Vec3` allocation in `SeatEntity`.
   - Added `"particle": "#all"` to `assets/another_furniture/models/item/template/curtain.json` (eliminates all 16 live `another_furniture:item/*_curtain` warnings); migrated `#forge:glass`/`#forge:glass_panes`/`#forge:mushrooms` tags to `#c:glass_blocks`/`#c:glass_panes`/`#c:mushrooms`.

7. **`out/jars_r5/simplylight-neoforge-26.4-1.5.3.jar`** (`6` `.class`):
   - Fixed invisible `0x404040` -> `0xFF404040` text across all 3 labels in `EdgeEditorGUI`.
   - Precomputed 16-state `VoxelShape[16]` cache in `EdgeLight`, returned `InteractionResult.SUCCESS` when crouching to open editor, and added `level.isLoaded(pos)` + 64-block player proximity guards in `EdgeLight.updateShape`/`SLNetwork`.

8. **`out/jars_r5/BEB-neoforge-26.4-7.0.0.jar`** (`2` `.class`):
   - Fixed F3+T resource reload breakage in `BEBClientEventsNeo.onRegisterModel` (`putIfAbsent` -> `computeIfAbsent` so `StandaloneModelKey` identity stays in sync with `ModelManager`).
   - Short-circuited `ItemModelResolverMixin` on `!stack.is(Items.ENCHANTED_BOOK)` before `EnchantmentHelper.getEnchantmentsForCrafting(stack)`.

9. **Audited clean:** `more_beautiful_torches-neoforge-26.4-3.1.1.jar` (`32` classes `major=69`, `0` GL/GLFW, `0` missing links/assets).

## Verification
- `javac --release 25` (`rc=0` across all 54 patched Java files on `<worker-host>`)
- `javap -v` on all `100/100` staged `.class` files: `major=69`, `0` GL/GLFW/`GlStateManager`/`blaze3d/opengl`/`net/fabricmc`
- `java -Xverify:all`: `99/99` non-mixin classes verified (`0` `VerifyError`, `1` mixin target verified via `javap`)
- OW2 ASM 9.11 `SuiteLinkVerifier` on scratch-spliced `Decor-Furniture-R5-Suite-26.4.jar` (82,844 indexed classes): `AT ok=40 bad=0`, `MISSING CLASSES=0`, `MISSING METHODS=0`, `MISSING FIELDS=0`
- `json.load` on all `14/14` staged `.json` + `patch_manifest.json` (`PASS`); post-patch legacy tags = `0`, missing-particle concrete models = `0`
- `toolchain/verify_jar.py --skip-links`: `8/8` scratch-spliced individual R5 JARs + scratch-spliced `Decor-Furniture-R5-Suite-26.4.jar` **PASS** (`errors=0, warnings=0`)
