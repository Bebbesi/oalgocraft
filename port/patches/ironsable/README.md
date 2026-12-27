# Ironsable — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `ironsable`
- **Version**: `1.3.2`
- **JAR**: `out/jars/ironsable-neoforge-26.4-1.3.2.jar`
- **Size**: `280,599` bytes
- **Classes**: `126` (`max_major=69`, compiled with `--release 25` / Java 25)
- **SHA-256**: `02CB6E880B8D8512084CE3DAEA06B438148FADD426BB1F5B01B411B242963271`
- **Upstream Source**: `sources/ironsable/decompiled/` (`ironsable-1.3.2.jar`)

## Target Stack & Dependencies
- Minecraft `26.4` / NeoForge `26.4.0.32-beta` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`)
- `sable` `[2.0.3,)` (`sable-neoforge-26.4-2.0.7.jar`)
- `irons_spellbooks` `[26.4-3.16.2,26.4-3.17)` (`IronsSpellbooks-Suite-26.4.jar`, ships `irons_spellbooks 26.4-3.16.4`)
- Optional: `aeronautics` `[1.3.0,)` (`aeronautics-neoforge-26.4-1.3.2.jar`)

## Key Changes
- **Metadata & Pack**: Added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`), normalized `META-INF/neoforge.mods.toml`, bumped `ironsable.mixins.json` `compatibilityLevel` to `JAVA_25` (no refmap; 21 common + 1 client `TargetAreaRendererMixin`).
- **Identifiers & Math**: Renamed `ResourceLocation` → `Identifier` (26 files), `Direction.getNearest` → `Direction.getApproximateNearest`, `ChunkPos.asLong`/`toLong` → `ChunkPos.pack`, `Mth.clamp` → `Math.clamp`.
- **Vulkan / MC 26.4 Rendering**: Ported `BarrierRenderer`, `ChainRenderer`, `GlueRenderer`, and `GraspRenderer` from `RenderLevelStageEvent` + `MultiBufferSource.BufferSource` + `RenderType` to `SubmitCustomGeometryEvent` + `SubmitNodeCollector.submitCustomGeometry(...)` + `RenderTypes` (`debugQuads`, `lines` with explicit `.setLineWidth(1.0F)`, `entityCutout(TextureAtlas.LOCATION_BLOCKS)`, `energySwirl`). Switched `ChainRenderer` to `AtlasIds.BLOCKS` via `AtlasManager` and `LightCoordsUtil.getLightCoords`. Zero GL/GLFW/`GlStateManager` references.
- **Networking & Input**: Replaced `PacketDistributor.sendToServer` with `ClientPacketDistributor.sendToServer`; migrated `ChainInput` to `ClientInput` + `net.minecraft.world.entity.player.Input` (`Input.EMPTY`).
- **Core / Server APIs**: `ModConfig.Type.SERVER` → `Type.SYNCED`; `AddServerReloadListenersEvent` with `Identifier` key; `SimpleJsonResourceReloadListener<JsonElement>` using `ExtraCodecs.JSON` + `FileToIdConverter.json(...)`; `EntityType.builtInRegistryHolder().is(...)`; `ServerLevel.sendParticles` 12-arg overload; 6-arg `Block.getDrops`; `SoundEvents.CHAIN.{place,break,hit}Sound().orElseThrow().value()`; `player.sendOverlayMessage`; `entity.syncVelocity = true`; `entity.hurtServer`; `lookupOrThrow(Registries.DAMAGE_TYPE).getOrThrow(...)`; `GameProfile.name()`; `BuiltInRegistries.ITEM.getValue(...)`.
- **Mixins (23/23 audited — 47 targets / 48 checks)**: Fixed CFR `(Target)(Object)this` casts in `MagicProjectileShootMixin`, `ProjectileShootFromRotationMixin`, and `TargetAreaCenterMixin`; retargeted `TargetAreaRendererMixin` from removed `render(...)` to `extractRenderState(TargetedAreaEntity, TargetAreaRenderState, float)` with `@Local(argsOnly = true) float partialTick`. **v2 Gate 4 fix (#591)**: split `VoltStrikeEffect` out of `ShipFreeSpaceMixin` into `VoltStrikeFreeSpaceMixin` because MC 26.4 `MobEffect.applyEffectTick` changed parameter type to `ServerLevel`, so `VoltStrikeEffect.applyEffectTick` invokes `ServerLevel.noCollision(AABB)Z` instead of `Level.noCollision(AABB)Z`. Verified all 47 targets / 48 invoke+accessor descriptors against live `IronsSpellbooks-Suite-26.4.jar` and MC 26.4 via `javap -c -p` (`0` mismatches remaining).

## Verification
- `verify_jar.py`: `PASS` (`126 classes, max_major=69, errors=0, warnings=0`).
- `check_jar_links.py`: `148` expected missing-classpath notices for `sable`/`aeronautics`/`simulated`; **`0` non-aero link errors**.
- Zero GL/GLFW/`GlStateManager` references; zero static `ClientLevel` leaks (all client state maps clear on `LoggingOut`).

## Caveats
- `ChainInput` clears `input.keyPresses = Input.EMPTY`; `ClientInput.moveVector` is `protected` and computed in `KeyboardInput.tick()` before `MovementInputUpdateEvent`, so live playtesting should verify chained-player movement suppression feels right.
- Not yet live-booted inside the full MC 26.4 pack.
