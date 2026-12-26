# Create: Aeronautics / Simulated / Offroad 1.3.2 — MC 26.4 / NeoForge 26.4.0.32-beta / Native Vulkan Port

Adapted `Simulated-Project` (`aeronautics` + `offroad` + `simulated` bundled in `create-aeronautics-bundled-26.4-1.3.2.jar`) from the pre-ported MC 26.4 / RenderPearl Vulkan bundle (`sources/aero-sable-26.4-bundle/`) to compile and run directly against live `C:\oalgo_v3_test\game\mods\Create-Suite-26.4.jar` (NO standalone `create-26.4-6.0.11.jar` shipped!) and our zero-GL `sable-neoforge-26.4-2.0.7.jar`.

## Artifact
- **JAR**: `out\jars\create-aeronautics-bundled-26.4-1.3.2.jar` (33,121,550 B, 1,099 inner classes, bytecode major 69 / Java 25)
- **SHA-256**: `2F83BA67A7A6082C3DBCCD1560064DEFE83C1EDEBC53613DFEF5560A48D02B84`
- **Embedded JiJ JARs** (also staged individually in `work\aero-deps\` for addon compilation):
  - `aeronautics-neoforge-26.4-1.3.2.jar` (25,600,051 B)
  - `offroad-neoforge-26.4-1.3.2.jar` (828,708 B)
  - `simulated-neoforge-26.4-1.3.2.jar` (6,344,122 B)
- **OpenGL/GLFW/GlStateManager scan**: **0** hits across all 1,099 classes.
- **`imguimc`**: NOT bundled or required (optional client debug overlay only; Veil guards `Veil.IMGUIMC`).

## Key Adaptations to `Create-Suite-26.4.jar`
1. **Build wiring**: Replaced bundle's standalone `create`/`ponder`/`catnip`/`flywheel` deps in `buildSrc` with `compileOnly files('C:/oalgo_v3_test/game/mods/Create-Suite-26.4.jar')` + `toolchain\nested_libs\Registrate-MC26.4-1.6.0+nknown.jar`, pointed `local-maven` to `work\aero-core\local-maven` (containing zero-GL `Veil` + `Create-Suite`-compatible `sable`), and pointed `all-neoforge` `javaExecutable` to Temurin JDK 25.
2. **Bulk Catnip/Create remaps**:
   - `net.createmod.catnip.api.config.ConfigBase*` → `com.simibubi.create.infrastructure.config.ConfigBase*` (23 files)
   - `net.createmod.catnip.api.data.WorldAttached` → `net.createmod.catnip.api.data.LevelAttached` (4 files)
   - `CachedBufferer` → `CachedBuffers` (38 files)
   - `NbtValueIO` / `RegistryNbt` → local `SimNbtValueIO` / `SimRegistryNbt` in `dev.simulated_team.simulated.util` (no split package with `Create-Suite-26.4.jar`!)
   - `NBTHelper.writeEnum`/`readEnum` → `CreateNbtHelper.writeEnum`/`readEnum`
   - `PonderScene.getWorld()` → `getLevel()`, `AnimationTickHolder.getPartialTicks/getRenderTime/getTicks` → 0-arg
   - `{Sim,Aero,Offroad}Lang` → `CreateLang.CreateLangBuilder` (adds `.forGoggles(...)`)
3. **Classic Create 6.0.11 `renderSafe` renderer migration (39 renderers)**:
   - Converted all `simulated`, `aeronautics`, and `offroad` BlockEntityRenderers from bundle Create's 2-type-arg `RenderState` (`extractSafe`/`submitSafe`/`SuperByteBufferRenderState`) to `Create-Suite-26.4.jar`'s 1-type-arg `renderSafe(T, float, PoseStack, com.simibubi.create.foundation.render.MultiBufferSource, int, int)` using `CachedBuffers` / `CreateSuperByteBuffer` / `FilteringRenderer.renderOnBlockEntity` / `buffer.getCollector()`.
   - Updated `DiagramEntityRenderer`, `LaunchedPlungerEntityRenderer`, `RopeStrandElement`, `LerpedLineOutline`, `PlungerLauncherItemRenderer`, `PhysicsStaffItemRenderer`, and `SimCustomItemRenderers`.
4. **Screens, Menus, Flywheel & Minor Fixes**:
   - `DiagramScreen`, `AltitudeSensorScreen`, `ModulatingLinkedReceiverScreen` → `CreateAbstractSimiScreen` (`0xFF` alpha text colors, `CreateGuiGameElement.of(PartialModel)`).
   - `NameplateScreen` → embedded `TextFieldHelper`, `InputConstants.KEY_*` (SDL3-safe, no raw GLFW codes).
   - `SteeringWheelVisual` → Flywheel `BlockModelBuilder`.
   - `SimKeys` → dropped unused `ConflictSafeKeyMapping`.
   - `LinkedTypewriterMenuImpl` → `com.simibubi.create.foundation.transfer.CreateItemStackHandler`.
   - `NeoForgeSimMenuService` → `IMenuProviderExtension#writeClientSideData` wrapper (MC/NF 26.4 1-arg `openMenu`).
   - `AviatorsGogglesItem` → 4-arg `BaseArmorItem` with explicit `Identifier`.
   - Excluded 3 obsolete datagen classes (`DirectionalGearshiftGenerator`, `RedstoneAccumulatorBlockStateGen`, `SteeringWheelGenerator`) and no-op'd datagen-only `ModelSlots` / `BlockStateGen` / `NeoForgeSimBlockStateService` / `SimulatedGameTests` stubs (all generated assets/data remain packaged).
   - Scoped `@EventBusSubscriber(modid = Simulated.MOD_ID)` in `SimulatedGameTests`.

## Caveats
- Contraption `ActorClients` registrations (`AltitudeSensorActorClient`, `RockCuttingWheelActorClient`) and `PLUNGER_LAUNCHER` custom arm pose extension are commented out because those 2 helper classes are absent in `Create-Suite-26.4.jar` (blocks/BEs still render and operate normally; can be re-attached as `ActorVisual`/`IClientItemExtensions` if needed).
- `sable` declares `scalablelux` `incompatible` and overlaps 44 Mixin targets with `VS2-Suite-26.4.jar` — test in **Profile A** (without `VS2-Suite` & `ScalableLux`).
