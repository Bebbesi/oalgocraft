# `polytone` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `polytone`
- **Version**: `26.4-6.9.1`
- **JAR**: `polytone-26.4-6.9.1-neoforge.jar` (`1391198` B, SHA-256 `21AE49AB415546E19C25C32F7727B36C99DBADC41EC058439D389A8799EBBF05`)
- **Owning Suite**: `ClientQoL-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Polytone (MC 26.4 / NeoForge)

- **Output JAR**: `out/jars_r5/polytone-26.4-6.9.1-neoforge.jar`
- **Size**: `1,390,359` bytes (`544` classes, `max_major=69` / Java 25)
- **SHA-256**: `24419998C36D0CA96050F74C6DC98C037313B4CF1B3241BB996338288C51D8CE`
- **Upstream**: `MehVahdJukaar/polytone` `26.3` branch (`8c126533`)
- **License**: Supplementaries Team License v.1.6 (private local/LAN use only)
- **Side**: **CLIENT-only** (`side="CLIENT"` on all dependencies)
- **Embedded JiJ**: `META-INF/jarjar/nexp-1.2.1.jar` (extracted from Modrinth `polytone-26.3-6.9.2-neoforge.jar`; `codecui` NOT duplicated because `Supplementaries-Suite-26.4.jar` provides `codecui 26.4-1.4.12`).

## Key Changes Applied
1. **Build & Dependencies**: Removed broken `:fabric` subproject (`NumberFormatException: "3-mojang"`), compiled `:common` + `:neoforge` against live MC `26.4` / NeoForge `26.4.0.32-beta` / `sodium-neoforge-0.9.4+mc26.4` / `DistantHorizons-3.4.1` / `iris-neoforge-1.12.5+mc26.4.1` / `Curios-Suite-26.4.jar` / `Supplementaries-Suite-26.4.jar` / Java 25 (`--release 25`). Added `loaderVersion = "[1,)"` to `neoforge.mods.toml` and MC 26.4 `pack.mcmeta` (`[104, 0]..[129, 0]`).
2. **Distant Horizons 3.4.1 Crash Fix**: `DistantHorizonsCompat.java` previously called `Minecraft.getInstance().delayCrash(...)` on stale/rejoined-world DH biome holders; replaced with `level.registryAccess().lookup(Registries.BIOME)` + silent `return;`. Verified DH 3.4.1 event classes (`DhApiBlockColorOverrideEvent`, `DhApiBlockStateWrapperCreatedEvent`).
3. **Sodium 0.9.4+mc26.4 Compatibility**: `Sodium-Suite-26.4.jar` marks `(,26.3-6.8.8)` incompatible; `26.4-6.9.1` passes version check and `SodiumBlockRendererMixin` target (`BlockRenderer#renderModel`) matches live `sodium-neoforge-0.9.4+mc26.4`.
4. **Native Vulkan / RenderPearl Migration**: Removed direct `com.mojang.renderpearl.backend.opengl.GlBuffer` import from `ExpressionUniformBuffers.java` (0 OpenGL/GLFW/`GlStateManager`/`backend.opengl` bytecode refs). Updated `PipelineBuilderMixin` -> `com.mojang.blaze3d.pipeline.PipelineBuilder`, `PipelineCacheMixin` -> `PipelineCache.Key`, `PolytoneRenderTypes` -> `RenderSetup.nonOitBuilder(...)` + `ColorTargetState(Optional.empty(), WRITE_NONE)` + `DefaultVertexFormat.ENTITY`, `GpuParticleHeightmap` -> native RenderPearl `GpuTexture`/`GpuTextureView`/`CommandEncoder.writeToTexture(ByteBuffer, ...)`, `GpuParticles`/`PostChainsManager` -> `RenderPassLayout.simple(...)`, `TextureHandle.textureView()`, `GuiPipeline.TEXTURED`, and `RenderPipelines` / `RenderPipeline` package moves.
5. **MC 26.4 API & UI Migration**: Migrated `SoundType` -> `BlockSoundSet`/`BlockSoundSets` (`BlockBehaviour.blockSoundSet` AT), `BlockSetType`/`WoodType` constructors & reflection lookup, `DyeColor` & `ColorLerper.Type.colors` (`ColorCollection`), `ParticleResources.SPRITE_SETS` & `ClientRegistries.{PARTICLE_PROVIDER,DEBUG_SCREEN_ENTRY}`, `FlowingFluid.getFlowing(8)`, `Level` constructor, `BiomeEffectsManager` (`level.getBiome`), `OptionInstance.ButtonFactory`, `AbstractWidget`/`AbstractButton`/`Screen`/`Renderable` `extract*` signatures (using `graphics.mouseX()`/`mouseY()`/`partialTicks()`), `SimpleSoundInstance.forUI(..., 0.25F)`, and `Screen` separator identifiers.
6. **Optional Compat Guards**: Stubbed `PackedPacksCompat`, `PolytoneNautilus`/`NautilusEnvironment`, `FluidPropertiesManagerImpl`, and removed `IClientFluidTypeExtensionsMixin` (`IClientFluidTypeExtensions` removed in NF 26.4).

## Verification
- `verify_jar.py --skip-links`: `PASS (544 classes, max_major=69, errors=0, warnings=0)`
- Static audit: `bad_png=0, non_mod4=0, bad_json=0, oob_uv=0, empty_en_us=0`
- Mixins: `97/97` common + `6/6` neoforge present, both `JAVA_25`; `104/104` target classes verified present in MC 26.4 + Sodium 0.9.4.
- Not tested in live game (recommend live Vulkan + Sodium 0.9.4 + DH 3.4.1 smoke test during QA).
