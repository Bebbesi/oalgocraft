# create-aeronautics-mekanism-compatibility (MC 26.4 Port)

- **Source / Workdir**: `work/aero-ba-create-aeronautics-mekanism-compatibility`
- **Built JAR**: `out/jars/create_mekanism_compat-0.1.21.jar` (`130,578` bytes, `62` classes, `max_major=69` / Java 25)
- **SHA-256**: `2D89A5ED4F7E80B7DF3486F91167697C3638C19B26C7D4CAD71E531FD2CE78CA`
- **Target Stack**: MC `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Sable `2.0.7` / Mekanism `10.8.0` / Java 25 (`--release 25`) / Vulkan

## Verification Summary
- `gradlew.bat build --no-daemon --console=plain`: **BUILD SUCCESSFUL** (0 errors, 0 warnings)
- `verify_jar.py --base-mods C:\oalgo_v3_test\game\mods`:
  - `62 classes, max_major=69, errors=0, warnings=0`
  - Link audit: `64` missing-class refs, **ALL 64** in `dev/ryanhcode/sable/*` (0 non-Sable link errors, 0 missing methods/fields/bad descriptors)
- Static GL/GLFW/GlStateManager scan on compiled JAR: **0 hits**
- Static `ClientLevel` field leak scan: **0 leaks**
- Mixin config: `JAVA_25`, no refmap, `30` active mixins (`21` common + `9` client)
- Static bytecode audit of all `30` active mixins against `Mekanism-Suite-26.4.jar` and `sable-neoforge-26.4-2.0.7.jar`: **30/30 verified** (`TileEntityTransmitterMixin` descriptor `getSideLookingAt(Lnet/minecraft/world/entity/player/Player;)Lnet/minecraft/core/Direction;` confirmed via `javap -p -s`)
- `pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`

## Caveats
- 6 legacy 1.21.1 render mixins were removed because their target methods/types were deleted in MC 26.4 / Mekanism 10.8.0 (`RenderType`, `MultiBufferSource`, `MekanismRenderer.Model3D`, `render(...)` methods on BERs):
  - `MekanismRendererMixin` (`MekanismRenderer.renderObject` / `Model3D` removed)
  - `RenderEnergyCubeMixin` (`RenderEnergyCube.submit` no longer calls `BlockPos.getCenter()`)
  - `RenderLogisticalTransporterMixin`, `RenderMechanicalPipeMixin`, `RenderThermodynamicConductorMixin`, `RenderUniversalCableMixin` (previous mixins only redirected `Sheets.translucentCullBlockSheet()` to an identical helper; Mekanism 10.8.0 now uses `extractRenderState` + `submit` with `Sheets.translucentBlockItemSheet()`)
- `LaserParticleMixin` retains `ParticleSubLevelKickable` (extending `Particle` instead of removed `TextureSheetParticle`); laser rendering moved to `LaserParticleGroup` / `LaserFeatureRenderer` in Mekanism 10.8.0.
- `CmcMixinPlugin.onLoad` retains `LoadingModList.get()` with `@SuppressWarnings("removal")` (standard early bootstrap API in FML 13).
