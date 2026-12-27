# Create: The Factory Must Grow - Community Edition (`tfmg`) — MC 26.4 Port

- **Source**: `sources/tfmg-community-edition/repo/` (ref: `tfmg-1.21.1-1.3.3a-community.jar`)
- **Output JAR**: `out/jars/tfmg-1.3.3a-community-mc26.4.jar`
- **Size**: `5,422,105` bytes
- **SHA-256**: `0982BD00761E827C4EB3AE7DE09C4A8D9BB031E628122D24E9BBEAF437BA9E21`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` (`Create-Suite-26.4.jar`) / Java `25` (`--release 25`, bytecode major `69`) / Vulkan
- **Verification**: `toolchain/verify_jar.py` → **`PASS`** (`701 classes, max_major=69, errors=0, warnings=0`, `check_jar_links.py rc=0: 701 changed classes, 0 new problems`)

## Key Changes
1. **Build & Metadata**
   - Migrated to Gradle 9.9.4 + MDG `2.0.150` + Java 25 (`--release 25`).
   - Updated `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.11,)"`, fixed `jei="[32.4,)"`, optional `curios`, `createbigcannons`, `tfmgtweaks`).
   - Excluded dead datagen packages, bootstrap worldgen classes, and 20 datagen-only `*Generator.java` files (retained `content/engines/upgrades/base/EngineGenerator.java`).
   - Removed unused `dev/oalgocraft/port` template package.
2. **Rendering / Input / Vulkan Compliance**
   - Zero `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `RenderSystem.setShader*` calls.
   - Migrated `TFMGKeys` off GLFW to `InputConstants` + `org.lwjgl.sdl.SDLMouse`.
   - Migrated `TFMGIcons` / `TFMGGuiTextures` to `GuiPipeline.TEXTURED` and `GuiGraphicsExtractor`.
   - Ported `SparkRenderer` to `EntityRenderer<Spark, SparkRenderer.SparkRenderState>` + `SubmitNodeCollector.submitCustomGeometry`.
   - Replaced removed NeoForge `FluidType` / `IClientFluidTypeExtensions` fog shader classes with marker classes using Registrate `1.6.0` `standardFluid`/`virtualFluid`.
   - Migrated `TFMGClientEvents` to `RegisterHudLayersEvent` + `VanillaHudLayers.HOTBAR`.
   - Moved particle provider registration (`ClientRegistries.PARTICLE_PROVIDER`) into client-only `TFMGClient.java` so `TFMGParticleTypes` stays server-safe.
3. **MC 26.4 / NeoForge 26.4 / Create 6.0.11 API Migration**
   - Migrated `ResourceLocation` → `Identifier`, Catnip/Ponder `.api.*` / `.api.client.*`, `SoundType` → `BlockSoundSet`/`BlockSoundSets`, `UseAnim` → `ItemUseAnimation`, `ToolMaterial`/`ArmorMaterial` records, `CreateLang.CreateLangBuilder`, `NetworkHelper.INSTANCE`, and `WeatheringCopperCollection.weathering().unaffected()`.
   - Ported fluid/item handling (`ForceableFluidTank`, `InputOutputTankWrapper`, etc.) to NeoForge 26.4 Transfer API (`ResourceHandler<FluidResource>`, `boolean simulate`) and Create `CreateFluidTank`/`CreateItemStackHandler`.
   - Ported `TFMGDataAttachments` to `MapCodec` serializers (`CODEC.fieldOf(...)`).
   - Ported `TFMGEntityTypes` (`clientTrackingRange`/`updateInterval`), `TFMGRegistriesImpl` (`NewDatapackRegistryEvent.worldRegistry`), `TFMGFeatures`/`OilDepositFeature`/`OilWellFeature`, and `BaseTFMGFireBlock` / `BlueFireBlock` / `GreenFireBlock` / `LithiumFireBlock`.
   - Replaced `joptsimple.internal.Strings.repeat` in `VatBlockEntity.bars` with Java `String.repeat`.
   - Fixed `AbstractSmallEngineBlockEntity` lambda capture and `TFMGEngineTypes` `Optional<Holder.Reference<EngineType>>` unwrap.
   - Added `ServerStoppedEvent` cache cleanup in `TFMGCommonEvents`; guarded `TransformerBlockEntity.tickOutliner` / `CableConnectorBlockEntity.tickOutliner` against null `ClientLevel`/`player`.
4. **Mixins (`tfmg.mixins.json`)**
   - Updated to `compatibilityLevel: "JAVA_25"`, removed stale `refmap`, dropped removed `ModelBuilderMixin`, `UtilMixin`, `ItemMixin`, and datagen-only `ShapedRecipeBuilderAccessor` / `ShapelessRecipeBuilderAccessor`.
   - Audited and updated all 10 remaining mixins against live MC 26.4 and `Create-Suite-26.4.jar` (`DeployerBlockEntityMixin`, `FluidPipeBlockEntityMixin`, `FluidPipeBlockMixin`, `ItemStackMixin`, `MobEffectInstanceMixin`, `ChunkMapAccessor`, `FluidTankBlockEntityAccessor`, `FlywheelBlockEntityMixin`, `SlidingDoorBlockEntityAccessor`, `TankSegmentAccessor`).
5. **Assets & Data**
   - Generated 612 MC 26.4 item definitions under `assets/tfmg/items/*.json`.
   - Converted 673 recipe JSONs (plus 6 `melting/*.json` CBC-guarded recipes) to flat string ingredients and `neoforge:registered`.
   - Updated 540 advancement JSONs (`recipe_unlocked` `"recipes": [...]` array).
   - Validated strict JSON/no-BOM across all resources and singular data folders.

## Optional Dependencies & Caveats
- `jei` (`JEI-Suite-26.4.jar`): plugin compiles and registers all categories; `TFMGJei.consumeAllRecipes`/`consumeTypedRecipes`/`doInputsMatch`/`doOutputsMatch` are safe no-ops because MC 26.4 clients no longer hold the full `RecipeMap` (Create's categories load recipes via sync maps).
- `curios` (`Curios-Suite-26.4.jar`): `MultimeterCurios.getHeldByPlayer` uses Curios API; `registerRenderer` is a no-op since `CuriosRendererRegistry` was removed in Curios 26.4.
- `createbigcannons`: optional; all 6 `melting/*.json` recipes are guarded with `neoforge:mod_loaded`.
- `rutile`: unused datagen/JEI imports removed (zero runtime dependency).
- `TFMGFluids`: `LIQUID_CONCRETE` and `LIQUID_ASPHALT` use `Registrate.standardFluid(...)` (solidification randomTick in standalone `ConcreteFluid`/`AsphaltFluid` classes is ported and compiled, not wired into `Registrate.standardFluid`).

## v4 Fixes (#337 + #349)
- SHA-256: `EA79264995A45C8C377DCBF24A5A0B5B2AFFDAF86FDBBE3386476F02D8DAC4C0` (`5,428,874` B, `704` classes, `max_major=69`)
- Isolated `IHaveMultimeterInformation.addToGoggleTooltip` (exact #337 `TFMGBlockEntities.<clinit>:152` -> `ElectricPumpBlockEntity` -> `IElectric` -> `IHaveMultimeterInformation` -> `LocalPlayer` crash) into `MultimeterTooltipClientHelper` guarded by `FMLEnvironment.getDist() == Dist.CLIENT`.
- Proactively isolated 6 more common-class client refs (`CableConnectorBlockEntity.tickOutliner`, `TransformerBlockEntity.tickOutliner`, `ScrewdriverItem.clientTick`, `QuadPotatoCannonItem.appendHoverText` -> `TFMGClientTooltipsAndOutliners`; `FireExtinguisherFuel`/`FlamethrowerFuel` -> `TooltipContext.registries()`; removed unused `BlockAndTintGetter` from `ElectricPumpBlockEntity` and dead `Screen`/`MenuAccess` helper from `TFMGMenuTypes`).
- Migrated all 12 `data/tfmg/worldgen/configured_feature/*.json` -> `worldgen/feature/` and flattened legacy `Name`/`Properties` BlockState objects (synced to `work\create-tfmg-community-edition\`).
- `verify_jar.py` (#349): `PASS (704 classes, max_major=69, errors=0, warnings=0, 0 new problems)`.
