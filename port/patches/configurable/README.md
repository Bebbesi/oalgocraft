# `configurable` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `configurable`
- **Version**: `3.5.3`
- **JAR**: `configurable-3.5.3+26.4-neoforge.jar` (`159455` B, SHA-256 `276E0BF8CBE6CE2153E446B6D02B2698C4D2129A1AFF2E138C5E74553AD2A6C4`)
- **Owning Suite**: `QoL-Bundle-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Configurable — MC 26.4 Port

- **Slug:** `configurable`
- **Upstream repo:** `https://github.com/Bawnorton/Configurable`
- **Branch / Commit:** `rewrite` @ `8502623c65`
- **License:** MIT (`LICENSE` at that commit).
- **Mod id / version:** `configurable` `3.5.3`
- **Dependencies:** minecraft `[26.4,26.5)`, neoforge `[26.4,)`
- **Outcome:** Built. Not tested in game.
- **Built jar:** `configurable-3.5.3+26.4-neoforge.jar` (159,455 bytes, SHA-256 `276e0bf8cbe6ce2153e446b6d02b2698c4d2129a1aff2e138c5e74553ad2a6c4`)
- **Build environment:** Temurin JDK 25, Gradle wrapper with Stonecutter, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`. Built with `--configure-on-demand :26.4-neoforge:build` and `JDK_JAVA_OPTIONS=-XX:+IgnoreUnrecognizedVMOptions`, because the upstream run configuration passes a JetBrains Runtime option.
- **Result:** `BUILD SUCCESSFUL`, unit tests passed (the expected TOML fixtures need CRLF line endings on Windows). `check_jar.py`: OK (70 classes, class major 69, no OpenGL/GLFW/`GlStateManager`/Fabric references). Its mixin target resolves against the patched 26.4 jar, and a headless NeoForge game test server starts with the mod loaded.
- **Summary of changes:**
  1. `versions.json`, `stonecutter.properties.toml`: new `26.4-neoforge` variant; the existing variants are unchanged.
  2. `stonecutter.gradle.kts`: ModDevGradle `2.0.150`.
  3. `neoforge.mods.toml`, `configurable.common.gradle.kts`: the neoforge dependency has a version range (`[26.4,)` for 26.4, `[0,)` for the other variants).
  4. `ConfigurableDataGen.java`: the vanilla pack generator takes a provider factory in 26.4.
  5. `ConfigurableTestHelper.java`: 26.4 case for the test version.

## Removed or degraded

None known.
