# Chipped — NeoForge 26.4 Port

- **Upstream:** https://github.com/terrarium-earth/Chipped
- **Base branch / commit:** `26.x` @ `e9f8f541b1477dab1f89d1888654fc44432d10a1`
- **License (verified in repo `LICENSE`):** Terrarium License v1 (`MIT` for Code: `.java`, `.kt`, `.gradle`, `.gradle.kts`, `.properties`, `.toml`, `.mcmeta`, `data/`, shaders, docs; All Rights Reserved for Non-Code assets). This PR includes **strictly Code files only** (21 files, `81,535` bytes, 0 assets, 0 binaries, 0 jars), matching the same policy used for `handcrafted`.
- **Output jar:** `chipped-neoforge-26.4-5.0.0.jar` (`4,696,436` bytes post-JSON-migration; 95 classes, max class major 69)
- **Verification:** `check_jar.py` -> `OK`; `check_json_26_4.py`: `json=207 | ERR=0 WARN=7 INFO=0` (**not tested in game**).

## Dependencies (from installed 26.4 pack `mods/`)
- `AdAstra-Suite-26.4.jar` (`resourcefullib`, `athena`)
- `JEI-Suite-26.4.jar` (`jei` optional)
- `com.teamresourceful:yabn:1.0.3`, `com.teamresourceful:bytecodecs:1.0.2` (compileOnly)
- Wired via `-PpackModsDir=<path>` or `OALGO_MODS_DIR` env var.

## Key Changes
1. **Build system:** Replaced multi-loader Architectury/Loom setup with standalone `net.neoforged.moddev` `2.0.150` + Gradle `9.9.4` + Java `25`, compiling `common/src/main/{java,resources}` and `neoforge/src/main/{java,resources}`.
2. **Excluded files:** `**/compat/rei/**` (REI not in the 26.4 pack) and `fabric.mod.json`.
3. **MC 26.4 / NeoForge 26.4.0.32-beta API updates:**
   - `BlockRegistries.java`: inlined the 16 standard `DyeColor` RGB values (removed `getTextureDiffuseColor()`).
   - `ModBlocks.java`: migrated vanilla color block references to `ColorCollection` (`Blocks.WOOL.*`, etc.), waxed copper, `PointedDripstoneBlock(BlockState, Properties)`.
   - `DirectionBlock.java`, `WorkbenchBlock.java`: removed `codec()` overrides; `SpecialLanternBlock.java`: updated APIs.
   - `ChippedBlockItemProperties.java`, `WorkbenchMenu.java`, `ChippedRecipe.java`: updated to MC 26.4 signatures (`Slot.Section`, recipe API).
   - Client (`ChippedItemModel.java`, `FakeLevelPreviewRenderer.java`, `RenderWindowWidget.java`, `ScrollableLayout.java`, `SlotWidget.java`, `WorkbenchScreen.java`, `ClientNetwork.java`, `ChippedClientNeoForge.java`, `ChippedNeoForge.java`): migrated `ItemQuads.split(...)`, `PictureInPictureRenderer`, `GuiGraphicsExtractor` / `extractContents`, `ClientRegistries`, `AbstractWidget.isHovered() || isFocused()`.
   - `META-INF/neoforge.mods.toml`: updated ranges to `minecraft [26.4,26.5)` and `neoforge [26.4,)`.
4. **Data audit:** 0 loot tables in jar, 33 recipes (`chipped:workbench` using bare string/tag entries). The 13 `recipe/conversions/*.json` files use `neoforge:tag_empty` conditions alongside bare string `#c:storage_blocks/...` `ingredients` (already 26.4-compatible format).

## Known Limitations / Untested
- REI compat excluded (`**/compat/rei/**`).
- **Not tested in game** — compile and `check_jar.py` only.
