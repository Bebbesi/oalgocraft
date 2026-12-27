# `farmers_cutting_bop` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `farmers_cutting_bop`
- **Version**: `26.4-2.0.0`
- **JAR**: `farmers-cutting-biomes-o-plenty-26.4-2.0.0.jar` (`35526` B, SHA-256 `610C52265E9640FE2EF04C5B6E33A137557E90078F8F9755765EE474B89DFE1F`)
- **Owning Suite**: `R5-LowCode-Compat-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# farmers-cutting-biomes-o-plenty (Farmer's Cutting: Biomes O' Plenty) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `Joshcraft2002/farmers-cutting` (branch `1.21.5`, directory `biomesoplenty/`, license: `MIT`)
- **Artifact:** `farmers-cutting-biomes-o-plenty-26.4-2.0.0.jar` (`modId`: `farmers_cutting_bop`, `version`: `26.4-2.0.0`, `lowcodefml`)
- **GL/GLFW scan:** `0` classes (`lowcodefml` data-only mod)
- **Patch diff:** `changes.patch.txt`

## Summary of 26.4 Changes
- Built with Gradle 9.9.4 (`java` plugin, Java 25 toolchain) as a NeoForge `lowcodefml` data-only mod JAR.
- Added `META-INF/neoforge.mods.toml` declaring `farmers_cutting_bop` `26.4-2.0.0`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `farmersdelight *`, and `biomesoplenty *`.
- Updated `pack.mcmeta` to `min_format: 104`, `max_format: 129`.
- Converted `data/fcbop/recipe/*.json` from `"fabric:type": "farmersdelight:item_ability"` to `"neoforge:ingredient_type": "farmersdelight:item_ability"` to match Farmer's Delight 26.4.
- Updated renamed Biomes O' Plenty 26.4 item IDs in cutting recipes: `biomesoplenty:wildflower` -> `biomesoplenty:purple_wildflowers` and `biomesoplenty:rose` -> `biomesoplenty:origin_rose`.
