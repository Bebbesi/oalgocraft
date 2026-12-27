# `visualworkbench` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `visualworkbench`
- **Version**: `26.4.0`
- **JAR**: `visualworkbench-26.4-26.4.0.jar` (`65226` B, SHA-256 `68932B8B597E8194DEAD9EF444EBF30246A45D48402BA71606482C06F2305BB7`)
- **Owning Suite**: `Fuzs-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Visual Workbench (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Upstream**: Modrinth `visual-workbench` (`kfqD1JRw`), `visualworkbench-v26.4.0-mc26.4.x+neoforge.jar` (MPL-2.0, author Fuzs)
- **Why `26.4.0` instead of `26.4.1`**: `26.4.1` references `fuzs.puzzleslib.common.api.client.core.v1.context.BuiltInClientContentContext`, which is missing from `Fuzs-Suite-26.4.jar` (`puzzleslib 26.4.1`). `26.4.0` passed **31/31** class checks and **33/33** method checks against `Fuzs-Suite-26.4.jar`.
- **Changes**:
  - Updated `META-INF/neoforge.mods.toml` `puzzleslib` `versionRange` from `[26.4.2,)` to `[26.4.1,)` to match `Fuzs-Suite-26.4.jar`.
- **Verification**: `verify_jar.py`: `PASS (23 classes, max_major=69, errors=0, warnings=0)`; `0` GL/GLFW/`GlStateManager`; `0` bad PNG / non-mod4 / bad JSON / OOB UV / empty `en_us.json`.
