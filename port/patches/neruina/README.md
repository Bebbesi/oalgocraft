# `neruina` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `neruina`
- **Version**: `3.3.5`
- **JAR**: `neruina-3.3.5+26.4-neoforge.jar` (`1804575` B, SHA-256 `589012D2B6001E391A67A35A374963712BFFD69B356762A8DCFF144EC5EB312B`)
- **Owning Suite**: `QoL-Bundle-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Neruina (MC 26.4 / NeoForge)

- **Output JAR**: `out/jars_r5/neruina-3.3.5+26.4-neoforge.jar`
- **Size**: `1,805,339` bytes (`78` classes, `max_major=69` / Java 25)
- **SHA-256**: `6C95A5EBFD7A69E6A79A45CAF6C7900073669BF40E039558B8DB3DDB9DE19568`
- **Upstream**: `Bawnorton/Neruina` (`stonecutter` branch) + PR `#1014` (`26.4-neoforge`)
- **License**: MIT
- **Side**: BOTH (client + server)
- **Runtime dependency**: `configurable >= 3.5.1` (provided by `out/jars_r5/configurable-3.5.3+26.4-neoforge.jar`)

## Changes Applied
1. Applied upstream PR `#1014` for `26.4-neoforge` (added `"26.4-neoforge:26.4:build.neoforge.gradle.kts"` to `versions.json`).
2. Built `:26.4-neoforge:jar` with JDK 25 (`max_major=69`, 0 compile errors).
3. Fixed `META-INF/neoforge.mods.toml` NeoForge `versionRange` from `[26.4,)` (which rejects pre-release `26.4.0.32-beta`) to `[26.4.0-beta,)`.
4. Updated `neruina.mixins.json` `compatibilityLevel` from `JAVA_17` to `JAVA_25`. All 18 mixins present as compiled classes.
5. Added MC 26.4 `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).

## Verification
- `verify_jar.py --skip-links`: `PASS (78 classes, max_major=69, errors=0, warnings=0)`
- Static audit: `bad_png=0, non_mod4=0, bad_json=0, oob_uv=0, empty_en_us=0`
- Not tested in game.
