# Dis-Enchanting Table — MC 26.4 / NeoForge 26.4.0.32-beta Port

**Status:** Built, `check_jar.py` OK, `check_json_26_4.py` `json=12 | ERR=0 WARN=0 INFO=0` (**not tested in game**)  
**License:** `Unlicense` (verified in upstream root `LICENSE`, GitHub API SPDX `Unlicense`, and `gradle.properties`; code/metadata diff only with no binary assets or jars).

## Upstream & Artifact
- **Upstream:** `https://github.com/Mods-For-Lupin-OLD/Dis-Enchanting-Redux`
- **Branch / Commit:** `1.21.9` @ `22b228fcaf87549812ff87897dcedab38a800d9a`
- **Artifact:** `disenchanting_table-neoforge-26.4-26.4-5.1.0.jar` (`130,715` bytes post-JSON-migration; pre-migration build was `130,705` bytes; `41` classes, max class major `69` / Java 25, `110` entries)
- **Toolchain:** Standalone NeoForge `26.4.0.32-beta`, `net.neoforged.moddev 2.0.150`, Gradle `9.9.4`, Java `25`
- **Dependencies (`META-INF/neoforge.mods.toml`):**
  - `neoforge` required `[26.4,)`
  - `minecraft` required `[26.4,26.5)`
  - `monolib` required `[3.1.0,)` (compiled against `monolib-neoforge-26.4-4.1.2.jar` with legacy `com.cursee.monolib.api.common.sailing.SailingApi` bridge)

## Patch (`changes.patch.txt`)
Code and text metadata diff only (`35,302` bytes, `21` files, UTF-8 without BOM, no binary assets or jars, passes strict `git apply --check` on upstream `1.21.9` @ `22b228f`):
- `net.minecraft.resources.ResourceLocation` -> `net.minecraft.resources.Identifier` across `common/` and `neoforge/`.
- `DisEnchantingTableClientNeoForge`: replaced removed `EntityRenderersEvent.RegisterRenderers` and `RegisterMenuScreensEvent` with NeoForge 26.4 `DependentDeferredRegister.createBlockEntityRenderers(...)` and `createMenuScreens(...)` using `DeferredHolder.create(...)`.
- `DisEnchantingTableScreen`: migrated `GuiGraphics` -> `GuiGraphicsExtractor`, `RenderPipelines.GUI_TEXTURED` -> `GuiPipeline.TEXTURED`, `renderBg(...)` -> `extractBackground(GuiGraphicsExtractor)`, `drawString(...)` -> `text(...)`, `resize(Minecraft, int, int)` -> `resize(int, int)`; removed reassignment of final `this.font` and manual `renderTooltip(...)`.
- `DisEnchantingTableRenderer`: `CameraRenderState` moved to `renderer.state.level`; `poseStack.mulPose(Axis.*.rotationDegrees(...))` -> `poseStack.rotateDegrees(Axis.*, ...)`.
- `DisEnchantingTableMenu`: added required `Slot.Section` arguments to `Slot(...)` constructors.
- `ModBlockEntity`: `HolderLookup.Provider` -> `HolderGetter.Provider` in `getUpdateTag`.
- `S2CBlockEntityUpdatePacket`: `new ChunkPos(pos)` -> `ChunkPos.containing(pos)`.
- `SimpleInventoryBlockEntity` + `DisEnchantingTableBlockEntity`: removed dropped `SimpleContainer.addListener(...)` call and overrode `setChanged()` to delegate to `DisEnchantingTableBlockEntity.this.setChanged()`.
- `DisEnchantingTableClient` + `DisEnchantingTableServer`: replaced missing shaded `com.cursee.moandjiezana.toml.Toml` with a minimal server-safe flat TOML parser (`parseFlatToml`, `parseBool`, `parseInt`).
- `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: updated loader/dependency placeholders and dropped empty `[[mixins]]` declarations.
- `common/src/main/resources/pack.mcmeta`: added MC 26.4 format (`min_format: 104`, `max_format: 129`).
- `common/src/main/resources/data/disenchanting_table/loot_table/blocks/disenchanting_table.json`: migrated loot table schema for MC 26.4 (`condition` / `modifier`).

## Excluded / Upstream Notes
- `fabric/` subproject excluded (NeoForge-only port).
- `META-INF/common_accesstransformer.cfg` omitted (unneeded in MC 26.4).
- `disenchanting_table.mixins.json` and `disenchanting_table.neoforge.mixins.json` omitted along with 2 unreferenced template mixin files (`MixinMinecraft`, `MixinTitleScreen`): both mixin configs had empty `mixins`/`client`/`server` arrays upstream.
- Pre-existing upstream notes preserved as-is: `DisEnchantingTableScreen` toggle button is dev-only (`isDevelopmentEnvironment()`), and `ModMenus.DISENCHANTING_MENU` (manual mode) has no screen registered in `DisEnchantingTableClientNeoForge` (identical to upstream `1.21.9`).
- **Not tested in game.** Runtime behavior (manual-mode menu screen, block entity rendering, config loading, and `monolib-neoforge-26.4-4.1.2.jar` integration) should be verified before gameplay.
