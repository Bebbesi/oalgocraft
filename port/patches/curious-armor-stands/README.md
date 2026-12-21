# curious-armor-stands (Curious Armor Stands)

- **Upstream**: https://github.com/ochotonida/curious-armor-stands (branch `1.21.x`, commit `f3fa0b73761ba116458e6cb575f6e5a3c79eae12`)
- **Base**: `8.0.0` (ModDevGradle `1.21.x` branch)
- **License**: `MIT`
- **Status**: `PASS` (`BUILD SUCCESSFUL`, GL scan `0/0/0/0/0 GL11=0`, `VerifyJars: classes=4 methods=25 fail=0`, isolated NF `26.4.0.32-beta` server boot with `curios-neoforge-18.0.0-beta.2+26.4.jar`: `Done (6.244s)!`, 0 errors)
- **Built jar**: `curiousarmorstands-8.0.0.jar` (`SHA256: 28f88f1de418930d53e94f4cd56b4f3e525022d4058ba3c6014f3db2090e3de7`)
- **Toolchain**: JDK 25, Gradle `9.4.1`, ModDevGradle `2.0.150`, NeoForge `26.4.0.32-beta`, Curios `18.0.0-beta.2+26.4`
- **Diff patch**: [changes.patch.txt](changes.patch.txt) (UTF-8 no BOM, LF, relative paths)

## Patches applied (1.21.x -> MC 26.4 / NeoForge 26.4)
- `build.gradle`, `gradle.properties`, `gradle/wrapper/gradle-wrapper.properties`: upgraded to Gradle `9.4.1`, ModDevGradle `2.0.150`, JDK 25, NeoForge `26.4.0.32-beta`, Minecraft `[26.4,26.5)`, loader `[4,)`, compiling against `curios-neoforge-18.0.0-beta.2+26.4.jar` via `-PcuriosJar`.
- `CuriousArmorStands.java`: migrated `ResourceLocation` -> `Identifier`, `EntityType.ARMOR_STAND` -> `EntityTypes.ARMOR_STAND`, removed obsolete `EventBusSubscriber.Bus.MOD` parameter (added `modid`), migrated `PlayerInteractEvent.EntityInteractSpecific` -> `PlayerInteractEvent.EntityInteract` (`event.getLocation()`).
- `ArmorStandCuriosDisplayLayer.java`: migrated `RenderLayer.render(..., MultiBufferSource, ...)` -> `RenderLayer.submit(..., SubmitNodeCollector, ...)`, `PoseStack.mulPose(Axis.*.rotationDegrees(...))` -> `PoseStack.rotateDegrees(Axis.*, ...)`, and `ItemRenderer.renderStatic` -> `ItemModelResolver.updateForTopItem` + `ItemStackRenderState.submit`.
