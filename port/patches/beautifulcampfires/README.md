# `beautifulcampfires` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `beautifulcampfires`
- **Version**: `1.0.2-mc26.4`
- **JAR**: `beautifulcampfires-26.4-1.0.2.jar` (`102890` B, SHA-256 `60070AA318CFB750C7B5A727F1AED2C34939F98F05A32E12827BD1CE92668C5B`)
- **Owning Suite**: `QoL-Bundle-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Beautiful Campfires (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Upstream**: Modrinth `beautiful-campfires` (`5rSUyK0f`), `beautifulcampfires-neoforge-1.21.1-1.0.2.jar` (All Rights Reserved, Shoqapik)
- **Changes**:
  - Removed client-only `ItemBlockRenderTypes.setRenderLayer` crash from mod constructor (all 40 block models already declare `"render_type": "minecraft:cutout"`).
  - Replaced `BlockEntityTypeMixin` with NeoForge `BlockEntityTypeAddBlocksEvent` (`BlockEntityTypes.CAMPFIRE`).
  - Removed unused MDK `Config.java`.
  - Migrated `SoundType.*` -> `BlockSoundSets.*` and added required MC 26.4 `.setId(...)` / `.useBlockDescriptionPrefix()` on all 20 blocks/items.
  - Added 20 `assets/beautifulcampfires/items/*.json` item definitions, flattened all 20 recipe ingredients, added `itemGroup.beautifulcampfires` to `en_us.json`, updated `pack.mcmeta` (`[104,0]..[129,0]`) and `neoforge.mods.toml`.
  - Rebuilt cleanly with Gradle 9.9.4 + ModDevGradle 2.0.150 + Java 25 (`--release 25`).
- **Verification**: `verify_jar.py` (`check_jar_links.py`), `max_major=69`, `errors=0`, `warnings=0`; `0` GL/GLFW/`GlStateManager`; `0` bad PNG / non-mod4 / bad JSON / OOB UV / empty `en_us.json`.
