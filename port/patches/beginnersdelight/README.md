# `beginnersdelight` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `beginnersdelight`
- **Version**: `0.8.1`
- **JAR**: `beginnersdelight-neoforge-26.4-0.8.1.jar` (`147219` B, SHA-256 `1B340534C5FA112FD8B187771F1922F8493653AAEF9C90A56F605220A43018AD`)
- **Owning Suite**: `FarmersDelight-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# beginnersdelight — MC 26.4 / NeoForge 26.4.0.32-beta

- **Modrinth slug:** `beginners-delight`
- **Mod ID:** `beginnersdelight`
- **Version:** `0.8.1`
- **License:** `LGPL-3.0-only`
- **Upstream repo:** `https://github.com/ksoichiro/BeginnersDelight`
- **Base commit:** `ab64c43` (`main`)
- **Outcome:** `PASS` (`.\gradlew.bat build --no-daemon`, `BUILD SUCCESSFUL`)
- **Built JAR:** `<USER_HOME>\Desktop\oalgo\oalgocraft\_build\port-26-4-extra\ported\beginnersdelight-neoforge-26.4-0.8.1.jar`
- **Verification:**
  - `zipfile.testzip() == None`: PASS
  - `META-INF/neoforge.mods.toml`: `modLoader="javafml"`, `modId="beginnersdelight"`, `version="0.8.1"`, deps `neoforge="[26.4.0.32-beta,)"`, `minecraft="[26.4,26.5)"`
  - Bytecode scan: 38 classes, max class major 69 (Java 25), 0 GL/GLFW/GlStateManager refs
- **Changes:**
  - Replaced Architectury Loom `1.17.491` (which fails on MC 26.4 `"3-mojang"`) with a standalone `net.neoforged.moddev 2.0.150` build in `build.gradle` / `settings.gradle` compiling `common/26.4`, `neoforge/26.4`, and `neoforge/gamerule-modern`.
  - Updated `neoforge/26.4/src/main/resources/META-INF/neoforge.mods.toml` (`modLoader="javafml"`, `loaderVersion="[4,)"`, `neoforge="[26.4.0.32-beta,)"`, `minecraft="[26.4,26.5)"`).
  - Updated `VillageCommand.java` (`Commands.LEVEL_GAMEMASTERS` -> `new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER)`).
  - Updated `VillageConfigScreen.java` (`Screen.extractRenderState(GuiGraphicsExtractor)`, `AbstractWidget.extractRenderState(GuiGraphicsExtractor)`, `Entry.extractContent(GuiGraphicsExtractor, boolean)`).

## Round 5 Build & Audit Verification
- **Staged JAR:** `out/jars_r5/beginnersdelight-neoforge-26.4-0.8.1.jar` (`147219` B, `38` classes, `max_major=69`, SHA-256 `1b340534c5fa112fd8b187771f1922f8493653aaef9c90a56f605220a43018ad`)
- **Static checks:** `verify_jar.py --skip-links` PASS (`errors=0, warnings=0`), `0` GL/GLFW/`GlStateManager`, `bad_png=0, non_mod4_atlas=0, oob_uv=0, bad_json=0, plural_tags=0, bad_recipe_unlocked=0, missing_item_defs=0, missing_en_us=0` (`en_us` keys: `21`).
- **Round 5 fixes applied:** Reconstructed common/26.4 + neoforge/26.4 from 26.3 + PR changes (PermissionCheck.Require, GuiGraphicsExtractor 1-arg/2-arg, neoforge.mods.toml, pack.mcmeta 104/129).
