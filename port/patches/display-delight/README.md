# `displaydelight` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `displaydelight`
- **Version**: `1.7.0`
- **JAR**: `displaydelight-neoforge-26.4-1.7.0.jar` (`1253929` B, SHA-256 `FDF6F1960F063F2BCC4FCF97E9A1C9F8045CAAA5B2048753E479D7359F16243B`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# display-delight (Display Delight) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/jkvin114/display-delight-neoforge`
- **Branch / Starting commit:** `main` @ `184d453`
- **Mod ID / Version:** `displaydelight` `1.7.0`
- **Dependencies:** `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, optional `farmersdelight`
- **Artifact:** `out/jars_r5/displaydelight-neoforge-26.4-1.7.0.jar` (1,251,157 bytes; SHA-256 `A448F7A68D6A1E9EF86557EDAFF5164DC21F1993374E6A46E12916DC87BDF297`)
- **Verification:** `verify_jar.py --skip-links`: `PASS` (45 classes, `max_major=69`, `errors=0`, `warnings=0`, `0` GL/GLFW/`GlStateManager`). Static audit: `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `plural_dirs=0`, `old_lt=0`, `old_adv=0`, `old_rec=0`, `item_defs=382`, `en_us_keys=406`.
- **Tested in game:** No (compiled and verified with `verify_jar.py` + static audits only)

## Changes
- **Build & metadata (`build.gradle`, `settings.gradle`, `gradle.properties`, `META-INF/neoforge.mods.toml`, `pack.mcmeta`):**
  - Migrated to ModDevGradle `2.0.150` / Gradle `9.9.4` / NeoForge `26.4.0.32-beta` / Java `25` (`--release 25`), compiling against `FarmersDelight-Suite-26.4.jar`.
  - Updated `neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`) and `pack.mcmeta` (`min_format: 104`, `max_format: 129`).
- **MC 26.4 & NeoForge 26.4 API migrations:**
  - `AlphaOverrideVertexConsumer.java`: implemented MC 26.4 `VertexConsumer#setUv3(float, float)` and `#setColor(int)`.
  - `DisplayBlocks.java`, `PlatedBlocks.java`, `SmallPlatedBlocks.java`: migrated `PushReaction.DESTROY` -> `PushReaction.POPPED` and `BlockBehaviour.Properties#setId(...)`.
  - Migrated all block classes (`AbstractItemBlock`, `AbstractStackablePlatedFoodBlock`, `BlockHelper`, `DrinkBlock`, `EmptyPlateBlock`, `EmptySmallPlateBlock`, `FoodBlock`, `HotDrinkBlock`, `SimplePlatedFoodBlock`, `SmallPlatedFoodBlock`, `StackablePlateFoodBlock`, and `fiery/*`) to MC 26.4 block/sound/interaction APIs.
- **Data & assets:**
  - Migrated `data/displaydelight/loot_table/blocks/food_plate.json` and `small_food_plate.json` from legacy `conditions`/`condition` to MC 26.4 `condition`+`type`.
  - Verified all 1,377 JSONs, 327 PNGs, 382 item definitions, and 406 `en_us.json` entries.
