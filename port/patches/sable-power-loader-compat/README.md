# sable-power-loader-compat (MC 26.4 Port)

- **Output JAR**: `out/jars/sablepowerloadercompat-1.0.1.jar`
- **Size**: `15,528` bytes
- **Classes**: `7` (`max_major=69`, `--release 25`)
- **SHA-256**: `E37E47B7EC29ACE19C51307337FD1FFEB8E3F4C43CBCDABF1DCCB330E76E2D0B`

## Summary of Changes
- Ported from MC 1.21.1 / NeoForge 21.1.248 to MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (major 69).
- Updated `sablepowerloadercompat.mixins.json` compatibilityLevel to `JAVA_25` (no stale refmap).
- Audited all 3 mixin targets (`AbstractChunkLoaderBlockEntity`, `BrassChunkLoaderBlockEntity`, `ScrollOptionBehaviour`) via `javap` against `Create-Suite-26.4.jar`.
- Fixed decompiled mixin `this` casts (`(Object)this`) and migrated `CompoundTag.getList(key, 8)`/`Tag.getAsString()` to `getListOrEmpty(key)`/`asString().orElse("")`.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`) and added `pack.mcmeta` (`[104,0]..[129,0]`).

## Verification
- `verify_jar.py`: 0 errors, 0 warnings (only expected `sable`/`aeronautics` link refs missing from base `check_jar_links.py` classpath).
- Zero GL/GLFW/GlStateManager calls.
