# `casualnessdelight` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `casualnessdelight`
- **Version**: `0.6.1`
- **JAR**: `casualnessdelight-neoforge-26.4-0.6.1.jar` (`295053` B, SHA-256 `77692EB9CBBB1BE810C578575DA412AEDD1797EDF2AB32E01AAEE176AEAFC45B`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# casualnessdelight (Casualness Delight) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/UsubaShihori/Casualness-Delight`
- **Branch / Starting commit:** `1.21-Neo` @ `aaeffbb`
- **Mod ID / Version:** `casualnessdelight` `0.6.1`
- **Dependencies:** `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `farmersdelight`
- **Artifact:** `out/jars_r5/casualnessdelight-neoforge-26.4-0.6.1.jar` (295,390 bytes; SHA-256 `5FD55C77A4119AD888C2F7297CFCC600ED203D1842745988E515FC7400725CD0`)
- **Verification:** `verify_jar.py --skip-links`: `PASS` (34 classes, `max_major=69`, `errors=0`, `warnings=0`, `0` GL/GLFW/`GlStateManager`). Static audit: `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `old_lt=0`, `old_adv=0`, `old_rec=0`, `item_defs=52/52`, `en_us_keys=66`.
- **Tested in game:** No (compiled and verified with `verify_jar.py` + static audits only)

## Changes
- **Build & metadata (`build.gradle`, `settings.gradle`, `gradle.properties`, `META-INF/neoforge.mods.toml`, `pack.mcmeta`):**
  - Migrated to ModDevGradle `2.0.150` / Gradle `9.9.4` / NeoForge `26.4.0.32-beta` / Java `25` (`--release 25`), compiling against `FarmersDelight-Suite-26.4.jar`.
  - Updated `neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`) and `pack.mcmeta` (`min_format: 104`, `max_format: 129`).
- **MC 26.4 & NeoForge 26.4 API migrations:**
  - `ModBlocks.java`: migrated `SoundType.*` -> `BlockSoundSets.*` (`net.minecraft.world.level.block.sounds.BlockSoundSets`), `PushReaction.DESTROY` -> `PushReaction.POPPED`, `DeferredRegister.Blocks#registerBlock` (12/12 blocks auto-set `.setId(...)`; 52/52 items in `ModItems.java` via `ITEMS.registerItem`), and added `.mapColor(MapColor.PLANT)` to `BUDDING_CAPSICUMS_CROP` (`BlockBehaviour.Properties.ofFullCopy(Blocks.WHEAT).mapColor(MapColor.PLANT)`) to avoid MC 26.4 `Blocks.WHEAT` `AGE_7` `mapColor` crash.
  - `CapsicumsVineBlock.java`: updated `playerDestroy` to MC 26.4 `(ServerLevel, ServerPlayer, ...)`.
  - `CheeseWheelBlock.java`, `DeepFryingPanBlock.java`, `PaperWrappedFishBlock.java`: removed removed `simpleCodec`/`codec()` boilerplate, replaced `SoundEvents.*` block sounds with `state.getSounds(level).breakSound()`/`.placeSound()`, `Fluids.WATER.getSource()`, `PushReaction.POPPED`, `player.sendOverlayMessage(...)`, and `player.drop(..., Prediction.SERVER_ONLY)`.
  - `DeepFryingPanBlockEntity.java`: migrated to NeoForge 26.4 `ResourceHandler`/`Transaction` and `player.sendOverlayMessage(...)`.
  - `RottenEffect.java`: updated `entity.onEquippedItemBroken(itemstack, EquipmentSlot.HEAD)`.
  - `CopyDeepFryingPanFunction.java`: updated `context.getOptional(LootContextParams.BLOCK_ENTITY)`.
- **Data & assets:**
  - Stripped UTF-8 BOM from 4 `budding_capsicum_stage*.json` block model files.
  - Renamed `data/casualnessdelight/worldgen/configured_feature/` -> `worldgen/feature/`.
  - Migrated 37 `recipe_unlocked` advancements (`recipe` -> `recipes: [...]`), 43 recipes (flat string ingredients), and 10 loot tables (`modifier`/`type`/`condition`).
  - Generated 52 `assets/casualnessdelight/items/*.json` item definitions for all items.
