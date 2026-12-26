# Create: Power Grid (`powergrid`) — MC 26.4 Port

- **Mod ID**: `powergrid` (fixed from staged placeholder `power_grid`)
- **Display Name**: `Create: Power Grid`
- **Version**: `0.6.2-mc26.4` (upstream `0.6.2`, `powergrid-mc1.21.1-0.6.2.jar`)
- **Authors**: `patryk3211, Da-Negy, rvndm, casvara`
- **License**: `Apache-2.0`
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11` (`Create-Suite-26.4.jar`), Architectury `23.2.3` (`SharedLibs-Suite-26.4.jar`), JEI `32.4` (`JEI-Suite-26.4.jar`), Java 25 (`--release 25`, bytecode major `69`), Vulkan (`GuiPipeline.TEXTURED`, zero GL/GLFW/GlStateManager/RenderSystem).
- **Output JAR**: `i:\Desktop\oalgo 25.12.2026\out\jars\powergrid-0.6.2-mc26.4.jar`
- **Size**: `5,241,034` bytes
- **SHA-256**: `C87F3644922401C6E91EA73DB7505A42B6761A3D675E330820B436D8AB5FFB2B`

## Build & Verify
- `.\gradlew.bat --no-daemon build`: **BUILD SUCCESSFUL**
- `python "i:\Desktop\oalgo 25.12.2026\toolchain\verify_jar.py" out\jars\powergrid-0.6.2-mc26.4.jar`:
  - `[PASS] powergrid-0.6.2-mc26.4.jar: 1407 classes, max_major=69, errors=0, warnings=0`
  - `[LINK] check_jar_links.py`: **0 link errors in any `powergrid` class**; the only 7 reported entries are optional third-party Matlab adapter references (`us/hebi/matlab/mat/*`) inside nested upstream `META-INF/jars/ejml-core-0.44.0.jar` (`org/ejml/ops/MatrixIO$MflAccess$IO`), which PowerGrid never calls.
- All 3 mixin configs (`powergrid.mixins.json`, `powergrid.client.mixins.json`, `powergrid-forge.mixins.json`) audited against live `Create-Suite-26.4.jar` and `minecraft-patched-26.4.0.32-beta.jar` (`compatibilityLevel: "JAVA_25"`, no refmap, zero interface targets, client mixins under `"client"`).
- All 74 `data/powergrid/loot_table/blocks/*.json` migrated to MC 26.4 schema (`condition.type`, `minecraft:match_block`, `modifier`, `minecraft:copy_custom_data`).

## Caveats / Optional Integrations Disabled
- Optional compat removed/disabled for absent mods (`tfmg`, `cold_sweat`, `tis3d`, `computercraft`, `farmersdelight` `HeatableBlockEntityMixin` interface mixin, `sable` `SubLevelAssemblerMixin` / `SableProxyImpl` / `ElectricFanPropellerBlockEntity`, `simulated` `GimbalSensorScrollMixin` / `SimulatedBridge`).
- Stale `META-INF/jars/mixinextras-neoforge-0.3.5.jar` and unused `META-INF/jars/ejml-simple-0.44.0.jar` removed from JiJ bundling.
- Removed obsolete `RenderBuffersMixin` (MC 26.4 Vulkan `RenderBuffers` replaced `MultiBufferSource.immediateWithBuffers` with `StagedVertexBuffer`).
- Removed unused legacy 1.21.1 `BakedModel`/`IGeometryLoader` `CircuitBoardModel*` files and unused datagen-only `data/` + `DataProviderUtilityImpl` + `Component/WireItemEntryProviderImpl` classes (pre-generated assets/data remain in `src/main/resources/`).
- `ModdedParticlesImpl` factory registration and `ZapParticle` custom line rendering are currently stubbed/`NO_RENDER` pending MC 26.4 `ParticleGroup`/custom particle render state port.
- Benign Gradle deprecation/removal warnings remain (`VecHelper`, JEI legacy `RecipeType` / `addItemLike` / `addIngredients`).
