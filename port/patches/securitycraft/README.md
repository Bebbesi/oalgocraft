# `securitycraft` (R4 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `securitycraft`
- **Version**: `1.10.2.1-beta1`
- **JAR**: `securitycraft-26.4-1.10.2.1-beta1.jar` (`5659379` B, SHA-256 `69E49818862C49CEE036B991AD88B45F39EA39967D502460A8AF09D0E93881A9`)
- **Owning Suite**: `Security-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# SecurityCraft (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Upstream**: Modrinth `security-craft` (`v8jzRtAt`), `[26.4.1] SecurityCraft v1.10.2.1-beta1.jar` (MIT, Geforce/bl4ckscor3/Redstone_Dubstep/ChainmailPickaxe)
- **Changes**:
  - Added missing `modLoader="javafml"` and `loaderVersion="[1,)"` to `META-INF/neoforge.mods.toml` (required by FML 13 / `verify_jar.py`).
  - Added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
- **Verification**: `verify_jar.py --skip-links`: `PASS (816 classes, max_major=69, errors=0, warnings=0)`; MC 26.4 link check shows only 18 optional `waila`/`embeddium` compat refs (`0` MC/NF broken refs); `0` GL/GLFW/`GlStateManager` across all camera/BER classes; `securitycraft.mixins.json` is `JAVA_25` with cleanly split `client`/`mixins`; `0` bad PNG / non-mod4 / bad JSON / OOB UV / empty `en_us.json`.
