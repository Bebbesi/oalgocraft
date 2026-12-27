# appliedsticks (26.4.1 -> 26.4.0.32-beta NeoForge, Java 25)

- **Mod ID**: `appliedsticks`
- **Version**: `3.0.0`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/appliedsticks/decompiled` (from `appliedsticks-26.4.1-3.0.0.jar`)
- **Output JAR**: `out/jars/appliedsticks-26.4-3.0.0.jar`
- **Dependencies**: `ae2 >= 26.4.0-homebaked` (`AE2-Suite-26.4.jar`), `constructionstick` (`QoL-Bundle-26.4.jar`)
- **Self-check**: `PASS` — 12 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- Recompiled cleanly against MC `26.4` + NeoForge `26.4.0.32-beta` (original JAR pinned `neoforge [26.4.1.3-beta,)` and `minecraft [26.4.1]`).
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, explicit `ae2` and `constructionstick` deps) and added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).

## Bug Fixes & Java 25 Optimizations
- `ClientEvents`: fixed **client disconnect leak** by adding `ClientPlayerNetworkEvent.LoggingOut` handler clearing static `stickJob`, `lastLinkedTarget`, `undoBlocks`, and `ClientStickJobHandler`.
- `ClientEvents`: cached `CONSTRUCTION_STICKS_TAG` (`TagKey<Item>`) as `static final` instead of recreating `TagKey.create(Registries.ITEM, Identifier.parse(...))` on every tooltip frame.
- `ClientEvents.PreviewRender`: hoisted `ARGB.colorFromFloat(...)` and `renderState.isTranslucent()` out of the per-block outline submission loop.
