# `fantasy_weapons` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `fantasy_weapons`
- **Version**: `1.0`
- **JAR**: `fantasy_weapons-neoforge-26.4-1.0.jar` (`264068` B, SHA-256 `F50CA03CEC3B5DB013698DFA1F59902C239F427573F6803E249940D2A7D93477`)
- **Owning Suite**: `Combat-Weapons-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Fantasy Weapons (`fantasy_weapons`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Slug:** `fantasy_weapons`
- **Upstream repository:** `https://github.com/kend1e/fantasy-weapons`
- **Branch / commit:** `master` @ `1a1c1b2b2649b409e2a031c44016727d5c729138`
- **License:** `DSMSLv2` (private LAN server use, patch/docs only; do not redistribute the modified jar or its assets)
- **Mod id / version:** `fantasy_weapons` / `1.0`
- **Dependencies:** `neoforge` required `[26.4,)`, `minecraft` required `[26.4,26.5)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25` (`--release 25`, bytecode major `69`), Native Vulkan (`0` OpenGL / GLFW / `GlStateManager` references)
- **Built jar:** `fantasy_weapons-neoforge-26.4-1.0.jar` (`264068` bytes, SHA-256 `f50ca03cec3b5db013698dfa1f59902c239f427573f6803e249940d2a7d93477`)

## Changes

- Built as a standalone NeoForge 26.4 ModDevGradle `2.0.150` project under `neoforge-26.4/` (removing dependency on the external `../fantasy-build` sibling repository) reusing upstream `core/`, `minecraft/26.3/`, `loaders/neoforge/`, and `platforms/neoforge-26.3/` Java sources unchanged.
- Added `ModConstants.java` (`MOD_ID = "fantasy_weapons"`, `CREATIVE_TAB_TITLE = "itemGroup.fantasy_weapons.fw_tab"`).
- Generated `weapon_catalog.json` (1 material `blazing_stone`, 76 weapons, tab icon `weapon_eclipse_soldier_spear`), matching `definitions/content.kt` verbatim.
- Generated all 12 language files (`en_us`, `ru_ru`, `uk_ua`, `es_es`, `pt_br`, `de_de`, `fr_fr`, `pl_pl`, `ja_jp`, `zh_cn`, `tr_tr`, `ko_kr`) with 79/79 keys each from `definitions/translations.kt`.
- Generated MC 26.4 item models and `assets/fantasy_weapons/items/*.json` definitions for all 77 items (using `minecraft:select` on `minecraft:display_context` with `gui`/`ground`/`fixed`/`on_shelf` -> normal model and held fallback -> `*_large` model for the 69 large weapons).
- Generated MC 26.4 recipes under `data/fantasy_weapons/recipe/` (flat string ingredients: 1 `crafting_shaped` for `blazing_stone` and 76 `smithing_transform` weapon recipes preserving custom upgrade bases), `data/minecraft/tags/item/swords.json`, `pack.mcmeta` (`pack_format: 104, min_format: 104, max_format: 129`), and `META-INF/neoforge.mods.toml` (`loaderVersion="[5,)"`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`).
- Preserved all upstream textures (`77` normal + `69` large item PNGs + `blazing_stone.png.mcmeta` + `logo.png`), verified `0` non-mod4 textures and `0` corrupt PNGs.

## Removed or degraded

- None (all 76 weapons, `blazing_stone`, tooltips, config, creative tab, 12 languages, and large held weapon models preserved).

## Verification

- `gradle jar --no-daemon`: `BUILD SUCCESSFUL` (Gradle `9.9.4`, JDK 25 `--release 25`).
- `verify_jar.py --skip-links`: `[PASS] fantasy_weapons-neoforge-26.4-1.0.jar: 16 classes, max_major=69, errors=0, warnings=0`.
- Static check: `bad_png=0 non_mod4=0 oob_uv=0 gl_hits=0 bad_json=0`.
- Not tested in game.
