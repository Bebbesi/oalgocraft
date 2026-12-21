# Create: Smart Bounds (`create-smart-bounds`)

- **Upstream:** https://github.com/LIUKRAST/SmartBounds (branch `main`)
- **License:** `MIT`
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, JDK 25, Gradle `9.4.1`, ModDevGradle `2.0.150`
- **Side:** Client-only (`smart_bounds.mixins.json` puts all 11 mixins in `"client"`)
- **Dependencies:** `create` (`[6.0.10,)`)
- **Staged jar:** `smart_bounds-1.1.0-26.4.jar` (`132,918 B`)
- **SHA256:** `8f3fc6c465902ed064212c09713d6e2ad1f316d16ad3a563fa447472c26b512e`
- **Verification:** `0/0/0/0/0 GL11=0` (`16` classes), `VerifyJars: classes=16 methods=45 fail=0`, `testzip=None`, `sigs=0`, isolated NeoForge `26.4.0.32-beta` server boot with live `create-26.4-6.0.11.jar`: PASS (`0` errors).
- **Patch:** `changes.patch.txt` (UTF-8 no-BOM, LF, relative paths only, 0 leaked local paths)

## Summary of MC 26.4 Changes
- Updated Gradle toolchain to Java 25, ModDevGradle `2.0.150`, NeoForge `26.4.0.32-beta`, compiling against local Create 26.4 jars via `OALGO_PORT_JARS` (dropped unused `bench` sourceSet).
- Updated `FactoryPanelRendererMixin.java` from removed `net.minecraft.client.renderer.MultiBufferSource` to Create 26.4 `com.simibubi.create.foundation.render.MultiBufferSource` (matching `FactoryPanelRenderer.renderSafe`/`renderPath` exact descriptors).
- Updated `Direction.getNormal()` -> `Direction.getUnitVec3i()` in `BeltBlockEntityMixin`, `PSIAndDeployerBlockEntitiesMixin`, and `RollerBlockEntityMixin`.
- Updated `level.isClientSide` -> `level.isClientSide()` in `ChainConveyorBlockEntityMixin` and `FactoryPanelBlockEntityMixin`.
