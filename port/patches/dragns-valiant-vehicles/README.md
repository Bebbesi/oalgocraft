# dragns-valiant-vehicles (MC 26.4 / NeoForge 26.4.0.32-beta / GeckoLib 5.6 / Vulkan / Java 25)

- **Source**: `DragNs_Vehicles-1.20.1-1.5.jar` (1.20.1 Forge + GeckoLib 4, decompiled with Vineflower 1.12.0 — note git `repo/` held older 1.18/1.19 source without trailers/GeckoLib)
- **Output**: `out/jars/dragnvehicles-26.4.0-1.5.jar`
- **Mod ID**: `dragnvehicles`
- **Dependencies**: `geckolib` 5.6 (`GeckoLib-Suite-26.4.jar`)
- **Verification**: `verify_jar.py` PASS — 36 classes, `max_major=69`, 0 errors, 0 warnings, 0 new link problems (including strict JSON & advancement validation).

## Changes
- Full standalone port from **1.20.1 Forge** -> **MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`) / Vulkan**.
- Migrated all 8 vehicle & trailer entities (`car`, `classic`, `truck`, `suv`, `sport_car`, `motorcycle`, `livestock_trailer`, `horse_trailer`) to:
  - `ResourceKey<EntityType<?>>` registrations + `DeferredRegister.Items` (`setId` safe).
  - **GeckoLib 5.6**: `GeoEntity`, `AnimatableManager.ControllerRegistrar`, `AnimationController<>("movement", 0, ...)`, `DefaultedEntityGeoModel` with `DataTicket`-based texture cache (`EnumMap<DyeColor, Identifier>`), `GeoEntityRenderer<T, R>` with `Matrix4f` pitch/yaw pose in `adjustRenderPose`.
  - MC 26.4 `ValueInput` / `ValueOutput` serialization (replaced `CompoundTag`), `SynchedEntityData.Builder`, 3-arg `interact(Player, InteractionHand, Vec3)`, `DataComponents.DYE` dye recoloring, `hurtServer(ServerLevel, DamageSource, float)`, `GameRules.ENTITY_DROPS`, `EntitySpawnReason.SPAWN_ITEM_USE`, `Entity.getInterpolation()`.
  - Removed obsolete 1.20.1 `LazyOptional`/`ForgeCapabilities`/`ContainerListener`/`NetworkHooks`/`SimpleChannel`.
- Migrated networking to NeoForge 26.4 `CustomPacketPayload` (`VehicleControlPacket`) via `RegisterPayloadHandlersEvent` + `ClientPacketDistributor.sendToServer(...)`.
- Migrated trailer GUI to `IMenuProviderExtension#writeClientSideData`, `Slot.Section.{CONTAINER, HOTBAR, INVENTORY}`, `DependentDeferredRegister.createMenuScreens`, `DependentDeferredRegister.createEntityRenderers`, and `GuiGraphicsExtractor.blit(...)` (zero GL/GLFW).
- Replaced 8 removed `minecraft:builtin/entity` item models with `minecraft:item/generated` using existing vehicle textures; generated all 19 `assets/dragnvehicles/items/*.json` definitions.
- Migrated `data/dragnvehicles/recipes/` -> `recipe/` (19 MC 26.4 flat string recipes), `advancements/` -> `advancement/` (19 `minecraft:recipe_unlocked` `"recipes": [...]` arrays), `tags/entity_types/` -> `tags/entity_type/`.
- Hot-path Java 25 optimizations: `EnumMap` texture cache, indexed hitch search & dismount loops (zero Streams), `Math.clamp`, cached `ModConfig.Type.SYNCED` config.
- Updated `META-INF/neoforge.mods.toml` and `pack.mcmeta` (`min_format: 104, max_format: 129`).
