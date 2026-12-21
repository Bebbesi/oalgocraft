# Visuality: Reforged (`visuality-forge`)

- **Upstream MC:** `26.3` (`DragonsPlusMinecraft/VisualityReforged`, branch `26.3`)
- **Target MC:** `26.4` / NeoForge `26.4.0.32-beta` / JDK 25 / Gradle `9.9.4` / ModDevGradle `2.0.150`
- **License:** `MIT`
- **Built jar:** `visuality-3.0.0.jar` (134,431 bytes, SHA256 `f8a3f05317564361266999ad357b81653e975391288dfadad0b74fb59362a640`, client-only)
- **Bytecode GL/GLFW scan:** 56 classes, **0 hits** (`0/0/0/0/0 GL11=0`, `VerifyJars 56 cls / 332 mth / fail=0`) (**PASS**)
- **Status:** **BUILT**

## Changes (`changes.patch.txt`)
- Bumped `minecraft_version=26.4`, `minecraft_version_range=[26.4]`, `neo_version=26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`.
- `VisualityParticles.java`: switched unused `RegisterParticleProvidersEvent` parameter (removed in NeoForge 26.4) to `RegisterParticleGroupsEvent`.
- `VisualityRegistries.java`: replaced removed `DeferredRegister.makeRegistry(...)` with `new RegistryBuilder<>(PARTICLE_TYPES_KEY).sync(false).create()` registered via `NewRegistryEvent`.
- `EntityHitParticleConfig.java`: replaced removed `Mth.clamp(int, int, int)` with JDK `Math.clamp(int, int, int)`.
- `ParticleResourcesMixin.java`: updated `@Shadow` fields to MC 26.4 `ParticleResources` (`private static final Map<ResourceKey<ParticleProvider<?>>, MutableSpriteSet> SPRITE_SETS` keyed via `ResourceKey.create(ClientRegistries.PARTICLE_PROVIDER, type.getId())`, and `private final Map<ParticleType<?>, ParticleProvider<?>> providers` keyed by `type.get()` instead of `Identifier`).
- `ParticleEngineMixin.java`: removed obsolete `@ModifyExpressionValue` `visuality$particleAlias` targeting removed `Registry.getKey` inside `ParticleEngine.makeParticle` (MC 26.4 looks up providers directly by `ParticleType<?>` in `ParticleResources.getProvider`).
