# `farmers_cutting_bwg` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `farmers_cutting_bwg`
- **Version**: `26.4-2.1`
- **JAR**: `farmers-cutting-oh-the-biomes-weve-gone-26.4-2.1.jar` (`69491` B, SHA-256 `3236179B8A712F0367CEE87324F5FD00EF104D6D00A984EFE4D02B902651645C`)
- **Owning Suite**: `R5-LowCode-Compat-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Farmer's Cutting: Oh The Biomes We've Gone: MC 26.4 port

- **Slug:** `farmers-cutting-oh-the-biomes-weve-gone`
- **Upstream repository:** `https://github.com/Joshcraft2002/farmers-cutting` (directory `biomeswevegone/`)
- **Branch / commit:** `main` @ `7cfb6adcfe5f9b0b4a53bbcadef319c32c7434fe`
- **Licence:** MIT per Modrinth (`farmers-cutting-oh-the-biomes-weve-gone`); note: the upstream GitHub repository has no `LICENSE` file.
- **Mod id / version:** `farmers_cutting_bwg` / `26.4-2.1` (`lowcodefml` data-only mod, 0 classes)
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `farmersdelight` `[1.3.0,)`, `biomeswevegone` `[0,)`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java 25
- **Built jar:** `farmers-cutting-oh-the-biomes-weve-gone-26.4-2.1.jar` (`0 classes, max major 0, 173 entries`)

## Changes

- Added a NeoForge 26.4 `lowcodefml` Gradle project (`biomeswevegone/neoforge/{build.gradle,settings.gradle}` with Java 25 toolchain; `processResources` pulls the existing upstream `biomeswevegone/neoforge/pack.png`, no binary added to patch).
- Added `META-INF/neoforge.mods.toml` declaring `farmers_cutting_bwg` `26.4-2.1`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`, `farmersdelight [1.3.0,)`, and `biomeswevegone [0,)`.
- Added `pack.mcmeta` with `min_format: 104`, `max_format: 129`.
- Included all 165 cutting recipes under `biomeswevegone/neoforge/src/main/resources/data/fcbwg/recipe/*.json`, migrated from `biomeswevegone/fabric/data/fcbwg/recipe/*.json` to the exact Farmer's Delight 26.4 NeoForge `farmersdelight:cutting` tool format (`neoforge:ingredient_type: "neoforge:compound"` wrapping `farmersdelight:item_ability` + `#minecraft:axes` for `axe_dig`/`axe_strip`, and `farmersdelight:item_ability` `knife_dig` + `#c:tools/knife` for dye recipes).
- Cross-checked all 229 `biomeswevegone:*` item/block IDs and all 13 `#biomeswevegone:dye/makes_*` item tags against the Oh The Biomes We've Gone 26.4 port source (0 missing), and verified `farmersdelight:tree_bark` in Farmer's Delight 26.4.

## Removed or degraded

None.

## Build and checks

- Packaged with JDK 25 `jar` from `biomeswevegone/neoforge/src/main/resources` plus upstream `biomeswevegone/neoforge/pack.png` (data-only mod, 0 Java classes).
- `check_jar.py`: OK (`0 classes, max major 0, 173 entries`).
- No mixins, no access transformer, no OpenGL/GLFW/GlStateManager/Fabric API references.
- Not tested in game.
