# Create Simulated Thrusters (`create_simulated_thrusters` `1.0.1`) — MC 26.4 Port

- **JAR**: `out\jars\create_simulated_thrusters-26.4-1.0.1.jar`
- **Size**: `206,677` bytes
- **Classes**: `22` (`max_major=69`, Java 25 `--release 25`)
- **SHA-256**: `ED7BBCDCE5D9F3F6BD6D6B9D1E4E165D013B39217AD06C158323DE5CB15843F8`
- **Verification**: `verify_jar.py`: `PASS`, `errors=0, warnings=0`, `0` GL/GLFW/GlStateManager, `0` non-`sable`/`veil` link errors (the 10 `check_jar_links.py` items are strictly `dev/ryanhcode/sable/*` and `foundry/veil/platform/registry/RegistryObject` provided by `sable-neoforge-26.4-2.0.7.jar`).

## Changes
1. **Metadata & Resources**:
   - Normalized `META-INF/neoforge.mods.toml` (`modLoader="javafml"`, `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `sable="[2.0,)"`, `simulated="[1.3,)"`, `aeronautics="[1.3,)"`).
   - Updated `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
   - Mixin config `create_simulated_thrusters.mixins.json`: `compatibilityLevel: "JAVA_25"`, refmap removed (no mixins).
   - Generated `assets/create_simulated_thrusters/items/{blaze_thruster,redstone_thruster}.json`.
   - Flattened 7 recipe ingredients in `data/create_simulated_thrusters/recipe/*.json`.
2. **MC 26.4 / NeoForge 26.4 / Create-Suite-26.4 API Migration**:
   - `CreateSimulatedThrusters`: `ResourceLocation` -> `Identifier`, `SoundType.METAL` -> `BlockSoundSets.METAL`, `ModConfig.Type.COMMON` -> `Type.LOCAL`, removed obsolete datagen `.blockstate(...)`/`.model(...)` lambdas, added creative tab `displayItems`.
   - `Config`: removed `EventBusSubscriber.Bus`.
   - `BlazeThrusterBlock` / `BlazeThrusterBlockEntity`: removed `CODEC`, `ItemInteractionResult` -> `InteractionResult` (`TRY_WITH_EMPTY_HAND`), `level.isClientSide()`, `stack.typeHolder()` (`CreateDataMaps`), `getDoubleOr`/`getIntOr`/`getBooleanOr`, `Math.clamp`.
   - `ThrusterParticleEmitter`: 12-arg `ServerLevel.sendParticles(player, data, true, false, ...)`, added `ThrusterPlumeParticleData` import.
   - `ThrusterPlumeParticleData`: wrapped `ByteBufCodecs.VECTOR3F` (`Vector3fc`) via `.map(Vector3f::new, v -> v)`.
   - `ThrusterPlumeParticle`: `Math.clamp`, `getLayer()` -> `SingleQuadParticle.Layer.TRANSLUCENT_TERRAIN`, 9-arg `ParticleProvider.createParticle(..., RandomSource)`.
   - `ClientModEvents`: `@Mod(value = ..., dist = Dist.CLIENT)` using `DependentDeferredRegister.ParticleProviders` & `BlockEntityRenderers` with `DeferredHolder.create(Registries.BLOCK_ENTITY_TYPE, ...)`.
   - `BlazeThrusterRenderer` / `RedstoneThrusterRenderer`: migrated to `SafeBlockEntityRenderer` / `KineticBlockEntityRenderer` classic `renderSafe(..., com.simibubi.create.foundation.render.MultiBufferSource, ...)` + `CachedBuffers` + `AtlasManager.getAtlasOrThrow(TextureAtlas.LOCATION_BLOCKS).getSprite(...)` + `RenderTypes.cutoutMovingBlock()`.

## Caveats
- `BlazeThrusterBlockEntity.resolveFuel` uses `CreateDataMaps.{SUPERHEATED,REGULAR}_BLAZE_BURNER_FUELS` and `AllItems.CREATIVE_BLAZE_CAKE` (removed legacy `stack.getBurnTime(null)` fallback and deprecated `AllItemTags.BLAZE_BURNER_FUEL_*`).
- `RedstoneThrusterRenderer` / `BlazeThrusterRenderer` pass `light` directly / `0x00F000F0` full-bright for plumes.
