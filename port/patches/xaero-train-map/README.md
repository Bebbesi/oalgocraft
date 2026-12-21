# Xaero Train Map (`xaerotrainmap`) — MC 26.4 NeoForge Port

- **Modrinth slug:** `xaero-train-map`
- **Mod ID:** `xaerotrainmap`
- **License:** MIT
- **Upstream repository:** `https://github.com/1foxy2/xaero-train-map`
- **Upstream base commit:** `5244a63` (1.21.1 NeoForge `1.0.0`)
- **Target version:** `1.0.0-26.4` for Minecraft `26.4` / NeoForge `26.4.0.32-beta` / JDK 25
- **Side:** Client-only (`@Mod(dist = Dist.CLIENT)`, client-only mixins in `xaerotrainmap.mixins.json`)

## Summary of Changes

- Updated `gradle-wrapper.properties` (Gradle `9.9.3`), `build.gradle` (`net.neoforged.moddev` `2.0.150`, Java 25, removed Parchment, resolved Create 26.4 + `Xaero-Suite-26.4.jar` + its nested `xaerolib` via `OALGO_PORT_JARS` env var), and `gradle.properties` (`26.4` / `26.4.0.32-beta` / `1.0.0-26.4`).
- Updated `xaerotrainmap.mixins.json` `compatibilityLevel` to `JAVA_25`.
- Updated `GuiMapMixin` to target Xaero World Map 26.4 `GuiMap.extractRenderState(GuiGraphicsExtractor)` (`@At("TAIL")`, matching all 5 `@Shadow` fields `scale`, `cameraX`, `cameraZ`, `mouseBlockPosX`, `mouseBlockPosZ`).
- Updated `TrainMap` to MC 26.4 GUI/input APIs (`GuiGraphicsExtractor`, `Matrix3x2fStack.pushMatrix/popMatrix/translate/scale`, `mc.gui.screen()`, `mc.mouseHandler.getScaledXPos/getScaledYPos(window)`).
- Cleaned unused imports in `StationScreenMixin` (`StationScreen.mapModsPresent()` verified unchanged in Create 26.4).

## Verification

- Bytecode scan: `0/0/0/0/0 GL11=0` (zero OpenGL/GLFW/GlStateManager/blaze3d.opengl references).
- ASM `VerifyJars`: `5` classes, `15` methods, `fail=0`, `testzip=None`, `sigs=0`.
- Dedicated-server safety boot test (NeoForge `26.4.0.32-beta`): `Done (0.178s)!`, 0 mod errors, 0 registered items (0 `ages.json` impact).
