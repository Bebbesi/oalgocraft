# `medieval_buildings` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `medieval_buildings`
- **Version**: `26.4-1.1.0`
- **JAR**: `medieval_buildings-neoforge-26.4-26.4-1.1.0.jar` (`204113` B, SHA-256 `970351CDFEDDDFBA8E9254E3A8E3937289228B0EA339B1285DCF78E84D8F176F`)
- **Owning Suite**: `Biomes-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Medieval Buildings (`medieval_buildings`) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `https://github.com/Craft1x/MedievalBuildings` (branch `1.21`)
- **License:** `All Rights Reserved` — private LAN server use / patch-only documentation; do not redistribute modified JAR/assets.
- **Target Stack:** Minecraft `26.4` (`world_version: 5136`), NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Java `25` (`--release 25`, class major `69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`).
- **Mod ID & Version:** `medieval_buildings` `26.4-1.1.0`
- **Artifact:** `out/jars_r5/medieval_buildings-neoforge-26.4-26.4-1.1.0.jar`

## Summary of Changes

1. **Build & Metadata (`neoforge/`):**
   - Migrated Gradle wrapper to `9.9.4` and ModDevGradle to `2.0.150` targeting NeoForge `26.4.0.32-beta` and `--release 25`.
   - Replaced broken Unix symlinks in `neoforge/src/main/resources` with real copied `data/medieval_buildings/` and `logo.png` resources.
   - Removed residual `META-INF/mods.toml` and unused leftover `*_ender_chest` template assets; kept clean `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`) and `pack.mcmeta` (`min_format: 104`, `max_format: 129`).
   - Cleaned `MainEntrypointNeoforge.java` (1 class, `@Mod("medieval_buildings")`, 0 mixins — safe with Terralith/Tectonic/BoP/OTBWG/DH SeedGen).
2. **Datapack & Structure NBT Migration:**
   - Stripped invalid `//` comments from `data/medieval_buildings/worldgen/structure_set/houses.json` and `ship.json` so all 26 JSON files parse cleanly under strict MC 26.4 JSON parsing.
   - Upgraded all 5 structure `.nbt` templates (`fort.nbt`, `house_1.nbt`, `house_2.nbt`, `ship.nbt`, `tower.nbt`) to MC 26.4 `DataVersion: 5136` via `DataFixTypes.STRUCTURE` (`upgrade_structure_templates_26_4.py`), preventing runtime DataFixer stalls on Distant Horizons SeedGen threads.

## Verification

- `python toolchain/verify_jar.py`: **PASS** — `1` class, `max_major=69`, `0` errors, `0` warnings, `0` GL/GLFW/`GlStateManager`, `check_jar_links.py rc=0` (`0 new problems`).
- Asset & JSON audit: `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `en_us.json` valid (`{}`).
- Structure NBT audit: `5/5` templates at MC 26.4 `DataVersion: 5136`.
