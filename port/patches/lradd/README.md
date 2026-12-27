# `lradd` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `lradd`
- **Version**: `0.3.0`
- **JAR**: `lradd-neoforge-26.4-0.3.0.jar` (`42417809` B, SHA-256 `FDA6419479B2FA81A8170A4DAC84A1E2CC30CD35E3CC4F99E371DBE49FFF9D41`)
- **Owning Suite**: `TaCZ-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# lradd — MC 26.4 / NeoForge 26.4.0.32-beta Port

Private LAN server use, patch only: do not redistribute the modified jar or its assets.

- **Slug:** `lradd`
- **Upstream repository:** `https://github.com/LesRaisins-Studios/TaC-Test-addon`
- **Branch / commit:** `1.20.1` @ `c21f1f39fc8a5d03118cdabb1cdb49f1441896a5`
- **License:** `All-Rights-Reserved` (verified from upstream `LICENSE`: `Copyright (c) 2024 LesRaisins Studio. All rights reserved.`)
- **Mod id / version:** `lradd` / `0.3.0`
- **Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / ModDevGradle `2.0.150` / Gradle `9.4.1` / Java `25` (native Vulkan renderer)
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `tacz` `[1.2.0,)` (pass `-PpackModsDir=<mods_dir>` or env `OALGO_MODS_DIR`). Note: despite being grouped with `lr-tactical`, `lradd` has zero Java or JSON references to `lrtactical` and only depends on `tacz`.
- **Built jar:** `lradd-neoforge-26.4-0.3.0.jar` (`42436599` bytes, `1` class, `1449` entries, max major `69`, sha256 `d6334ddb4a46d62bbd50c103c77c1cca2fcf7ccd3198b5e7f9a8908ed76b86eb`)
- **verify_jar.py (`--skip-links`):** `PASS` (`1` class, `max_major=69`, `errors=0`, `warnings=0`; 0 OpenGL / GLFW / `GlStateManager` / `blaze3d/opengl/` references)
- **Static checks:** `bad_png=0, non_mod4=2, oob_uv=0, gl_hits=0`
  - The 2 non-mod4 PNGs live inside the exported TaCZ custom gun pack (outside MC's mipmapped block/item atlas) and were left untouched to preserve ARR assets and Bedrock UVs:
    - `assets/lradd/custom/lradd_default_gun/assets/lradd/textures/gun/hud/background_gun.png` (`202x74`)
    - `assets/lradd/custom/lradd_default_gun/assets/lrl/textures/gun/uv/mdr_223_pity.png` (`514x579`)

## Summary of Changes
1. **Build & Loader Migration (Forge 1.20.1 -> NeoForge 26.4):**
   - Replaced ForgeGradle / MixinGradle (`Java 17`) with ModDevGradle `2.0.150` (`Java 25`), bumped `gradle-wrapper.properties` to `gradle-9.4.1-bin.zip`, `minecraft_version_range=[26.4,26.5)`, `neo_version_range=[26.4,)`, `tacz_version_range=[1.2.0,)`.
   - Replaced `META-INF/mods.toml` with `META-INF/neoforge.mods.toml`, removed empty unused `lradd.mixins.json`, and updated `pack.mcmeta` (`min_format: 104`, `max_format: [129, 0]`).
   - Updated `LesRaisinsAddon.java` (`@Mod("lradd")`) from Forge's `FMLJavaModLoadingContext` constructor to NeoForge's `LesRaisinsAddon(IEventBus modEventBus)` constructor, preserving `ResourceManager.registerExportResource(LesRaisinsAddon.class, "/assets/lradd/custom/lradd_default_gun")`.
2. **Data & JSON Cleanup:**
   - Moved all 46 gunsmith recipes from `data/lradd/recipes/` to `data/lradd/recipe/`, converted object ingredients to MC 26.4 string format, and migrated all `#forge:*` tags to NeoForge 26.4 `#c:*` tags (incl. `#c:leather` -> `#c:leathers`, `#c:gunpowder` -> `#c:gunpowders`, `#c:glass` -> `#c:glass_blocks`; 16/16 `c:` tags verified against NeoForge 26.4).
   - Stripped JSONC `//` comments and trailing commas from 120 JSON files inside `assets/lradd/custom/lradd_default_gun/` so every `.json`/`.mcmeta` file parses strictly.
   - Text-only patch: zero PNG/OGG/binary or copied ARR assets are included in `changes.patch.txt`.

## Removed or Degraded
- Empty unused `lradd.mixins.json` removed.
- No gameplay features, weapons, attachments, or ammo removed.

## Checks
- `verify_jar.py --skip-links`: `PASS, errors=0, warnings=0, max_major=69`.
- Static checks: `bad_png=0, non_mod4=2` (TaCZ custom gun pack, see above), `oob_uv=0, gl_hits=0`.
- **Not tested in game.**
