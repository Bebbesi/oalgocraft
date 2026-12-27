# `simply_traps` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `simply_traps`
- **Version**: `1.9`
- **JAR**: `simply_traps-26.4-1.9.jar` (`170164` B, SHA-256 `29A24AD0DB3B48E5B3DBB212A89CD5B27CEB16DEA244D45C228763ECC5D72EDA`)
- **Owning Suite**: `Security-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Simply Traps (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Upstream**: Modrinth `simply-traps` (`5ukyHy1P`), `simply_traps-1.9-neoforge-26.3.jar` (All Rights Reserved, talhakayaadam)
- **Changes**:
  - `TrapRegistry.java`: migrated `SoundType` -> `ResourceKey<BlockSoundSet>` / `BlockSoundSets.*` (MC 26.4 rename).
  - `WaterloggableTrapBlock.java`: `Fluids.WATER.getSource(false)` -> `Fluids.WATER.getSource()`.
  - `META-INF/neoforge.mods.toml`: bumped `minecraft` versionRange `[26.3,26.4)` -> `[26.4,26.5)`.
  - Added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
  - Rebuilt cleanly from `port_template` with Gradle 9.9.4 + ModDevGradle 2.0.150 + Java 25 (`--release 25`).
- **Verification**: `verify_jar.py`: full bytecode link check (`check_jar_links.py`), `max_major=69`, `errors=0`, `warnings=0`; `0` GL/GLFW/`GlStateManager`; `0` bad PNG / non-mod4 / bad JSON / OOB UV / empty `en_us.json`.
