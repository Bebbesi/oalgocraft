# `ftbjeiextras` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `ftbjeiextras`
- **Version**: `26.4.0-mc26.4`
- **JAR**: `ftbjeiextras-26.4-26.4.0.jar` (`3784` B, SHA-256 `F465A08BA69E9899F88D4FCDDB1C5B5511F4A7F06317C3B331C415704AF866C2`)
- **Owning Suite**: `FTB-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# FTB JEI Extras (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Upstream**: GitHub `FTBTeam/FTB-JEI-Extras` (`main`, `21.1.7`, All Rights Reserved)
- **Changes (MC 26.4 / JEI 32.4)**:
  - `ExtendedAE` inside `AE2-Suite-26.4.jar` already ships its own native JEI plugin (`com.glodblock.github.extendedae.xmod.jei.JEIPlugin`: `CircuitCutterCategory`, `CrystalAssemblerCategory`, `CrystalFixerCategory`). Registering `FTB-JEI-Extras`'s legacy `ExtendedAePlugin` categories would duplicate those JEI `IRecipeType`s.
  - `GeneticsResequenced` is not present in this modpack.
  - Built a clean minimal `ftbjeiextras` (`26.4.0-mc26.4`) stand-in against `JEI-Suite-26.4.jar` (`Identifier`, `IModPlugin`, `--release 25`, `max_major=69`) that preserves the `ftbjeiextras` modId and `@JeiPlugin` cleanly with zero duplicate categories or GL calls.
- **Verification**: `verify_jar.py --base-mods <QA_DIR> `PASS (2 classes, max_major=69, errors=0, warnings=0, check_jar_links.py rc=0)`.
