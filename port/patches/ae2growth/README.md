# ae2growth (26.1.2 -> 26.4 NeoForge, Java 25)

- **Mod ID**: `ae2growthtiers`
- **Version**: `2.3.0`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/ae2growth/decompiled` (from `AE2Growth Neo26.1.2 2.3.0.jar`)
- **Output JAR**: `out/jars/ae2growthtiers-26.4-2.3.0.jar`
- **Dependencies**: `ae2 >= 26.4.0-homebaked` (`AE2-Suite-26.4.jar`), `jade` (optional)
- **Self-check**: `PASS` — 24 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- `GrowthAcceleratorTiers`: migrated `RegisterMenuScreensEvent` to `DependentDeferredRegister.createMenuScreens(MOD_ID)`; `ModConfig.Type.SERVER` -> `ModConfig.Type.SYNCED`.
- `GrowthAcceleratorMenu`: `BlockPos.getCenter()` -> `Vec3.atCenterOf(...)`.
- `GrowthAcceleratorScreen`: **fixed SDL3 1-based mouse click bug** (`button == 0` -> `logical.buttonInfo().isLeftMouse()`); replaced protected `.visible` field access with `.isVisible()`/`.setVisible(...)`; updated `extractBackground` & `extractRenderState` to 1-arg MC 26.4 signatures.
- `ThemedButton`: updated `extractContents` to 1-arg MC 26.4 signature.
- `AgaJadeClient`: `RenderPipelines.GUI_TEXTURED` -> `GuiPipeline.TEXTURED`.
- `TieredEffects`: fixed Vineflower raw `Enum.valueOf` cast for optional Iris pipeline lookup.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`) and `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
