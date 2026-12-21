# Visuality: Reforged (`visuality-forge`)

- **Upstream MC:** `26.3` (`DragonsPlusMinecraft/VisualityReforged`, branch `26.3`)
- **Target MC:** `26.4` / NeoForge `26.4.0.32-beta` / JDK 25 / Gradle `9.9.4` / ModDevGradle `2.0.150`
- **License:** `MIT`
- **Built jar:** `visuality-3.0.0.jar` (134,469 bytes, SHA256 `c2fbe78996ec42b62aff0fbf4c4b9a645ec0e86a71f208466c910460998b5e03`, client-only)
- **Bytecode GL/GLFW scan:** 56 classes, **0 hits** (`0/0/0/0/0 GL11=0`, `VerifyJars 56 cls / 333 mth / fail=0`) (**PASS**)
- **Status:** **BUILT**

## Changes (`changes.patch.txt`)
- Bumped `minecraft_version=26.4`, `minecraft_version_range=[26.4]`, `neo_version=26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`.
- `Visuality.java`, `VisualityParticles.java`, `ParticleResourcesMixin.java`: removed broken `RegisterParticleGroupsEvent` listener (which dereferenced `Minecraft.getInstance().particleEngine` while `Minecraft.<init>()` had not assigned it yet, causing a guaranteed client boot NPE) and instead invoke `VisualityParticles.registerProviders(this)` from `ParticleResourcesMixin.<init>` `@At("RETURN")` directly on `VisualityParticleResources` (with `SPARKLE.isBound()` guard), populating `SPRITE_SETS` (`ResourceKey.create(ClientRegistries.PARTICLE_PROVIDER, type.getId())`) and `providers` (`type.get()`) cleanly before `ParticleResources.reload()`.
- `VisualityRegistries.java`: replaced removed `DeferredRegister.makeRegistry(...)` with `new RegistryBuilder<>(PARTICLE_TYPES_KEY).sync(false).create()` registered via `NewRegistryEvent`.
- `EntityHitParticleConfig.java`: replaced removed `Mth.clamp(int, int, int)` with JDK `Math.clamp(int, int, int)`.
- `ParticleResourcesMixin.java`: updated `@Shadow` fields to MC 26.4 `ParticleResources` (`private static final Map<ResourceKey<ParticleProvider<?>>, MutableSpriteSet> SPRITE_SETS` keyed via `ResourceKey.create(ClientRegistries.PARTICLE_PROVIDER, type.getId())`, and `private final Map<ParticleType<?>, ParticleProvider<?>> providers` keyed by `type.get()` instead of `Identifier`).
- `ParticleEngineMixin.java`: removed obsolete `@ModifyExpressionValue` `visuality$particleAlias` targeting removed `Registry.getKey` inside `ParticleEngine.makeParticle` (MC 26.4 looks up providers directly by `ParticleType<?>` in `ParticleResources.getProvider`).
