# betterf3 (BetterF3)

- **Upstream**: https://github.com/TreyRuffy/BetterF3 (moved from `cominixo/BetterF3`)
- **Branch/Base**: `architectury/26.3`
- **License**: `MIT` (verified in repo `LICENSE.txt`)
- **Status**: `PASS` (`BUILD SUCCESSFUL in 35s`, 0 errors, 1 deprecation note in `ModConfigFile.java`)
- **Built jar**: `_build/port-26-jars/BetterF3-NeoForge-26.4-20.0.0+mc26.4.jar` (492,650 bytes, SHA256 `2c6782ecc1dc3969883fce8d92980792966d1348bdc67beb90b89037dbf65e8d`, `0/0/0/0/0 GL11=0`, `VerifyJars 62 cls / 280 mth / fail=0`)
- **Standalone project**: `_build/port-src/betterf3-nf26.4/`
- **Toolchain**: JDK 25 (`Temurin 25.0.5.1`), Gradle `9.2.1`, ModDevGradle `2.0.150`, NeoForge `26.4.0.32-beta`
- **Local dep**: `_build/port-26-bump-jars/cloth-config-neoforge-26.4.173.jar`
- **Diff patch**: [changes.patch.txt](changes.patch.txt) (UTF-8 no BOM, relative paths)

## Patches applied (26.3 -> MC 26.4 / NeoForge 26.4)
- `neoforge/src/main/resources/META-INF/neoforge.mods.toml`: bumped version ranges to `[26.4,)` and `[26.4.0,)`.
- `ModConfigScreen.java`, `ModulesScreen.java`: `extractRenderState(GuiGraphicsExtractor)` (dropped `mouseX, mouseY, delta`).
- `ModuleListWidget.java`: `RenderPipelines.GUI_TEXTURED` -> `GuiPipeline.TEXTURED`; `extractContent(GuiGraphicsExtractor, boolean)` using `mouseHandler.getScaledXPos/YPos`.
- `KeyboardMixin.java`: `Mth.clamp(...)` -> `Math.clamp(...)`.
- `SoundModule.java`: removed `SoundManager.getChannelDebugString()` call (placeholder `"0"/"0"` arrays).
- `DebugMixin.java`: `Collection<ResourceKey<DebugScreenEntry>>` and empty `BETTERF3_LIST` (removed `DebugScreenEntries.register`); retargeted `renderAnimation` from `ProfilerFiller.push` (unreachable after early `clearColumnCache()` return) to `DebugScreenOverlay.clearColumnCache()V` (`ordinal = 0`, `shift = At.Shift.BEFORE`) with `isOverlayVisible()` guard, `xPos < 0` clamp, and `!enableAnimations` reset (`xPos = 0`, `closingAnimation = false`); changed `renderAfter` to `@At("RETURN")`.
- `NeoForgeDebugMixin.java`: retargeted removed `DebugScreenOverlay.extractLines` injection to MC 26.4 `DebugScreenOverlay.extractRenderState` at `INVOKE DebugScreenOverlay.clearColumnCache()V` (`ordinal = 0`, `shift = At.Shift.AFTER`), calling `graphics.nextStratum()` before drawing BetterF3 left and right columns so they layer cleanly above HUD/minimap elements.
- `ScoreboardMixin.java`: updated `Hud.displayScoreboardSidebar` `@Inject` signature to match MC 26.4 `(GuiGraphicsExtractor, Objective, CallbackInfo)`.
