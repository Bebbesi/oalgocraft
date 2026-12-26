# kubejsable (MC 26.4 Port)

- **Output JAR**: `out/jars/kubejsable-1.1.0.jar`
- **Size**: `91,524` bytes
- **Classes**: `16` (`max_major=69`, `--release 25`)
- **SHA-256**: `03A2D6600BB4797DBB84FE5279EEE0DCBB60CBDA85590F43C0BE26D482938BA0`

## Summary of Changes
- Ported from MC 1.21.1 / NeoForge 21.1.228 to MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (major 69).
- Compiled against `KubeJS-Suite-26.4.jar` and `work/aero-deps/*.jar` (no Java source changes required).
- Updated `META-INF/neoforge.mods.toml` (UTF-8 no BOM, `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`) and added `pack.mcmeta` (`[104,0]..[129,0]`).

## Verification
- `verify_jar.py`: 0 errors, 0 warnings (only expected `sable`/`aeronautics` link refs missing from base `check_jar_links.py` classpath).
- Zero GL/GLFW/GlStateManager calls.
