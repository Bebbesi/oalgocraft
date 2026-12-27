# `pizzadelight-neoforge-26.4-2.0.1` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `pizzadelight-neoforge-26.4-2.0.1`
- **Version**: `26.4`
- **JAR**: `pizzadelight-neoforge-26.4-2.0.1.jar` (`251774` B, SHA-256 `D451A24BCC07A4F70D0C29D47CF78A3AB113CAACFE99674B196CD885CD2F7C15`)
- **Owning Suite**: `standalone`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# pizzadelight (Pizza Delight) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/Tiviacz1337/PizzaDelight`
- **Branch / Starting commit:** `1.21.1` @ `ee3c114`
- **Mod ID / Version:** `pizzadelight` `2.0.1`
- **Dependencies:** `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `farmersdelight`
- **Artifact:** `out/jars_r5/pizzadelight-neoforge-26.4-2.0.1.jar` (251,744 bytes; SHA-256 `7A1B2FB1E62887E67ADE99E87DA376BB24F8EE9F8634C21A2E4475E19B1D42AD`)
- **Verification:** `verify_jar.py --skip-links`: `PASS` (76 classes, `max_major=69`, `errors=0`, `warnings=0`, `0` GL/GLFW/`GlStateManager`). Static audit: `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `plural_dirs=0`, `old_lt=0`, `old_adv=0`, `old_rec=0`, `item_defs=20/20`, `en_us_keys=88`.
- **Tested in game:** No (compiled and verified with `verify_jar.py` + static audits only)

## Collision Audit vs `out/jars_r4/farmerspizzeria-1.3.0-mc26.4.jar`
Audited all 17 `pizzadelight` recipes, item/block IDs, tags, and data paths against all 45 items, 84 normalized recipe signatures, and 31 tag files in Round 4's `farmerspizzeria-1.3.0-mc26.4.jar`:
- **Exact data path collisions:** `0` (`[]`).
- **Namespace / item / block ID collisions:** `0` (`pizzadelight:*` vs `farmerspizzeria:*`; only shared path stem is `rolling_pin`, cleanly isolated by namespace).
- **Crafting grid / cutting board / cooking recipe input collisions:** `0`.
  - `rolling_pin`: `pizzadelight:rolling_pin` uses horizontal `"CXC"` (`#c:rods/wooden` + `#minecraft:logs`), while `farmerspizzeria:rolling_pin` uses diagonal `"  a" / " b " / "a  "` (`minecraft:stick` + `#minecraft:planks`).
  - Cutting board: `pizzadelight` cuts `#c:crops/tomato`, `#c:crops/onion`, `#c:mushrooms`, `#pizzadelight:dough` (using `#pizzadelight:rolling_pins`), and `pizzadelight:cheese_block`. `farmerspizzeria` only cuts its own `farmerspizzeria:*_pizza` blocks and uses `farmerspizzeria:pizza_compiling` / `create:deploying` for dough assembly.
- **Result:** Zero conflicts; both mods coexist cleanly without recipe or tag shadowing.

## Changes
- **Build & metadata (`build.gradle`, `gradle.properties`, `META-INF/neoforge.mods.toml`, `pack.mcmeta`):**
  - Migrated to ModDevGradle `2.0.150` / Gradle `9.9.4` / NeoForge `26.4.0.32-beta` / Java `25` (`--release 25`), compiling against `FarmersDelight-Suite-26.4.jar`.
  - Updated `neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`) and `pack.mcmeta` (`min_format: 104`, `max_format: 129`).
- **MC 26.4 & NeoForge 26.4 API migrations:**
  - `ModClientEventHandler.java`: migrated menu screen and block entity renderer registration to `RegisterEvent` over `ClientRegistries.MENU_SCREEN` and `ClientRegistries.BLOCK_ENTITY_RENDERER`.
  - `ModBlocks.java`, `BasinBlockEntity.java`, `CheeseBlock.java`, `PizzaBlock.java`: migrated `SoundType.FUNGUS` -> `BlockSoundSets.FUNGUS`, block break/place sounds to `state.getSounds(level).breakSound()`/`.placeSound()`, and `ModTags.KNIVES` (`#c:tools/knife`) / `ModTags.HEAT_SOURCES` (`#farmersdelight:heat_sources`).
  - `BaseBlockEntity.java`: updated `getUpdateTag(HolderGetter.Provider)`.
  - `PizzaBlockEntity.java`, `PizzaStationBlockEntity.java`, `PizzaRenderer.java`: migrated `ItemStack#getItemHolder()` / `getTags()` to `BuiltInRegistries.ITEM`.
  - `PizzaMenu.java`, `PizzaStationMenu.java`, `PizzaStationResultSlot.java`: migrated to 5-arg `Slot` (`Slot.Section.INVENTORY`/`HOTBAR`), `Prediction.SERVER_ONLY`, `ItemStackTemplate` `getCraftingRemainder()`, and `ResourceHandlerSlot#setStackCopy` override (since `StackCopySlot#setChanged()` is `final`).
  - `ModVanillaCompat.java` + `data/neoforge/data_maps/item/compostables.json`: replaced removed `ComposterBlock.COMPOSTABLES` with NeoForge 26.4 `compostables` data map (`tomato_slice`, `onion_slice`, `mushroom_slice` @ `0.3`).
- **Data & assets:**
  - Verified all 17 recipes (flat string ingredients, `{id, count}` results), loot tables, tags, 20 `assets/pizzadelight/items/*.json` item definitions, PNGs (`bad_png=0, non_mod4=0`), models (`oob_uv=0`), and `en_us.json` (88 keys).
