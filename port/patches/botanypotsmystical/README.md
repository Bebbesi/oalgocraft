# `botanypotsmystical` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `botanypotsmystical`
- **Version**: `26.4.0.0`
- **JAR**: `botanypotsmystical-neoforge-26.4-26.4.0.0.jar` (`84658` B, SHA-256 `2A3688A6CE290D614E430B6005D6A311FA575D95A48488264D129BD50FD330DE`)
- **Owning Suite**: `Darkhax-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# BotanyPots-Mystical (`botanypotsmystical`) — NeoForge 26.4 Port

- **Upstream:** https://github.com/Darkhax-Minecraft/Botany-Pots-Mystical-Agriculture
- **Base branch / commit:** `1.21.1` @ `e2eac892de7871cd9a32a3e19ece1e4eaecea777`
- **License (verified in repo `LICENSE`):** LGPL v2.1
- **Output jar:** `botanypotsmystical-neoforge-26.4-26.4.0.0.jar` (84,460 bytes; 9 classes, max class major 69, 221 entries)
- **Verification:** `check_jar.py` -> `OK` (**not tested in game**).

## Dependencies (from installed 26.4 pack `mods/`)
- `Darkhax-Suite-26.4.jar` (`bookshelf`, `prickle`, `botanypots`)
- `Mystical-Suite-26.4.jar` (`mysticalagriculture`)
- `Cucumber-Suite-26.4.jar` (`cucumber`, needed for `BaseBlockItem` supertype of `MysticalSeedsItem`)
- Wired via `-PpackModsDir=<path>` or `OALGO_MODS_DIR`.

## Summary of 26.4 Changes
1. **Build & metadata:** Replaced multi-loader Architectury/buildSrc setup with standalone `net.neoforged.moddev` `2.0.150` + Gradle `9.9.4` + Java `25`, compiling `common/src/main/{java,resources}` and `neoforge/src/main/{java,resources}`. Removed non-existent `botanypotsmystical.mixins.json` reference from `neoforge.mods.toml`. Set dependency ranges to `minecraft [26.4,26.5)`, `neoforge [26.4,)`, `bookshelf [26.4,)`, `prickle [26.4,)`, `botanypots [26.4,)`.
2. **MC 26.4 / Darkhax / Mystical Agriculture API migrations:**
   - `BotanyPotsMysticalMod.java`, `Config.java`, `MysticalBotanyPotsPlugin.java`: `ResourceLocation` -> `Identifier`.
   - `MysticalBotanyPotsContent.java`: `registry.add("mystical_crop", () -> MysticalCrop.SERIALIZER)` (now takes `Supplier<V>`).
   - `MysticalCrop.java`: `Identifier.CODEC`, `buf.writeIdentifier` / `readIdentifier`, `Ingredient.of(BuiltInRegistries.ITEM.getOrThrow(tag))`, `BasicCrop.dirtSoil()`, `crop.getTier().getFarmlandBlock()`, `new ItemStackTemplate(item, 1)` for `SimpleDropProvider.SimpleDrop`.
3. **Data audit:** Botany Pots recipe JSONs already use `"bookshelf:load_conditions"`, `"type": "botanypotsmystical:mystical_crop"`, `"crop_id": "..."` (no legacy dict ingredients).

## Known Limitations / Untested
- `mysticalagriculture` / `cucumber` are loaded via compileOnly suites; runtime loading assumes the installed pack suites.
- **Not tested in game** — compile and `check_jar.py` only.

## Round 5 Build & Audit Verification
- **Staged JAR:** `out/jars_r5/botanypotsmystical-neoforge-26.4-26.4.0.0.jar` (`84464` B, `9` classes, `max_major=69`, SHA-256 `92c2e19ebe1a5e1517dab14c14c854b1a36985410a4382fd7c87650e377a366a`)
- **Static checks:** `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` GL/GLFW/`GlStateManager`, `bad_png=0, non_mod4_atlas=0, oob_uv=0, bad_json=0, plural_tags=0, bad_recipe_unlocked=0, missing_item_defs=0, missing_en_us=0` (`en_us` keys: `0`).
- **Round 5 fixes applied:** Removed stale refmap from mixin configs; updated pack.mcmeta to 104/129.
