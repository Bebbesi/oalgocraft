# jade-sable-compat (MC 26.4 Port)

- **Output JAR**: `out/jars/sablejade-1.3.0.jar`
- **Size**: `301,455` bytes
- **Classes**: `15` (`max_major=69`, `--release 25`)
- **SHA-256**: `060B352BFF5102AD4E13FE4DD118C35EF67B136EDA53C9525F12A37F414DC425`

## Summary of Changes
- Ported from MC 1.21.1 / NeoForge 21.1.228 to MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (major 69).
- Compiled against `Jade-mc26.4-NeoForge-26.4.1.jar`, `Create-Suite-26.4.jar`, and `work/aero-deps/*.jar`.
- Migrated `ResourceLocation` -> `Identifier` across 5 files and stripped UTF-8 BOMs.
- Updated `SubLevelAccessorRemapper` for MC 26.4: `getMainCamera()` -> `mainCamera()`, `getTimer()` -> `getDeltaTracker()`, `camera.getPosition()` -> `camera.position()`, `camera.getLookVector()` -> `camera.forwardVector()`.
- Updated `META-INF/neoforge.mods.toml` and added `pack.mcmeta` (`[104,0]..[129,0]`).

## Verification
- `verify_jar.py`: 0 errors, 0 warnings (only expected `sable`/`aeronautics` link refs missing from base `check_jar_links.py` classpath).
- Zero GL/GLFW/GlStateManager calls.
