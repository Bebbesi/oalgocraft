# `legendary_monsters` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `legendary_monsters`
- **Version**: `26.4-2.1.15`
- **JAR**: `legendary_monsters-neoforge-26.4-26.4-2.1.15.jar` (`44756487` B, SHA-256 `9AF86B84209CB0B4984DEEE5E3019E39D0F5E214F4BA53549E2771BCBF72AEC7`)
- **Owning Suite**: `MobOverhaul-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Legendary Monsters — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

> **License / Usage Notice**: All Rights Reserved (ARR) upstream mod. This port and patchset are strictly for **private LAN use only** — do not redistribute binaries.
>
> **Testing Notice**: Both static verification and `verify_jar.py --skip-links` pass (`errors=0, warnings=0, max_major=69`), but this JAR has **not** been tested in a live Minecraft 26.4 client.

## Build Target
- **Minecraft**: `26.4`
- **NeoForge**: `26.4.0.32-beta` (`loader_version_range=[13,)`)
- **Gradle / MDG**: Gradle `9.9.4` / ModDevGradle `2.0.150`
- **JDK**: Temurin `25.0.5.1+2-LTS` (`--release 25`, bytecode major `69`)
- **Renderer**: Native Vulkan (`0` OpenGL / GLFW / `GlStateManager` / `RenderSystem` class references)
- **External mod dependencies**: None (`0`)
- **Deliverable JAR**: `out/jars_r5/legendary_monsters-neoforge-26.4-26.4-2.1.15.jar`

## Summary of Port Changes
1. **Build & Metadata**:
   - Upgraded `gradle-wrapper.properties` to `9.9.4`, `build.gradle` to MDG `2.0.150` + Java `25` (`--release 25`), excluding `**/datagen/**` and legacy 1.21.1 `ModConfiguredFeatures`/`ModPlacedFeatures`/`ModBiomeModifiers`.
   - Updated `pack.mcmeta` (`104/129`), `META-INF/neoforge.mods.toml`, and `legendary_monsters.mixins.json` (`JAVA_25`).
2. **MC 26.4 Registration & Runtime Safety**:
   - Added explicit `.setId(ResourceKey.create(Registries.BLOCK/ITEM, ...))` to all 46 blocks, 46 block-items, 134 inline items (incl. `axe_of_lightning`), and 11 zero-argument item constructors (preventing MC 26.4 startup `NPE: Block/Item id not set`).
   - Migrated `ModEntities` (`EntityType.Builder.build(ResourceKey)`, `.clientTrackingRange`, `.updateInterval`, lowercased `tornado` ResourceKey, `RESURRECTED_JAVELIN` `MobCategory.MONSTER` -> `MISC`), `ModBlockEntity` (`new BlockEntityType<>(..., Set.of(...))`), `ModItems` (`props.spawns(...)`), `ModProcessors` (`DeferredRegister<MapCodec<? extends StructureProcessor>>`).
   - Migrated client registries (`LegendaryMonsters`, `ModParticleFactiories`, `ModEventBusClientEvents`) from removed `EntityRenderersEvent.RegisterRenderers` / `RegisterParticleProvidersEvent` to `RegisterEvent` + `ClientRegistries.*` + `ParticleResources.instantiateSpriteParticleRegistration`.
   - Added `LMCompat`, `LMNbtUtil`, `LMRenderTypes`, `LMArmorItem`, `LMSwordItem`, `LMAxeItem`, and `ModSavedData` (`SavedDataType` + `Codec`).
3. **Native Vulkan Rendering Compatibility Layer (`entity/client/compat/`)**:
   - Added `LMRenderState<T>` (`WeakReference<T>`), `LMHierarchicalModel<T>`, `LMMobRenderer`, `LMEntityRenderer`, `LMRenderLayer`, `LMEyesLayer`, `LMBlockEntityRenderer`, `LMBERenderState`, and `LMBufferSource` (captures legacy `VertexConsumer` draw calls per `RenderType` and replays verbatim through `SubmitNodeCollector.submitCustomGeometry`).
   - Migrated `CustomBossBar` (`GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`), `ClientEvent` (`CustomizeHudOverlayEvent.BossEventProgress`, `CalculateDetachedCameraDistanceEvent`), `ModKeybinds` (`KeyMapping.Category.register`), `LMFallingBlockRenderer` (`MovingBlockRenderState` + `submitMovingBlock`), and removed `org.lwjgl.glfw.GLFW` import from `ShulkerHelmetItem`.
   - Migrated all 52 models, 35 mob renderers, 27 layers, 6 glow layers, 17 projectile renderers, 27 other entity renderers, 4 BE renderers, and 26+ custom particles (`ParticleRenderType.NO_RENDER` for legacy trail/lightning particles that previously called `renderBuffers().bufferSource()`).
4. **Gameplay, Block, Entity, Structure & Mixin API Updates**:
   - Migrated `SoundType` -> `BlockSoundSet`/`BlockSoundSets`, `PushReaction` (`BLOCK` -> `IMMOVEABLE`), `MobEffects.MOVEMENT_SLOWDOWN` -> `SLOWNESS`, `EnderMan` -> `Enderman`, `Mth.clamp` -> `Math.clamp`, `FastColor.ARGB32` -> `ARGB`, `ResourceLocation` -> `Identifier`, `ModConfig.Type.COMMON` -> `LOCAL`, `ClientPacketDistributor.sendToServer`.
   - Migrated `BaseEntityBlock` (removed `CODEC`/`codec()`), `updateShape` (with `ScheduledTickAccess`/`RandomSource`), `entityInside` (with `InsideBlockEffectApplier, boolean`), `playerDestroy` (`ServerLevel`/`ServerPlayer`), `EnderAnchorBlock` (`ServerPlayer.RespawnConfig`/`LevelData.RespawnData`), `SomberTrapdoorBlock` (`getOcclusionShape(BlockState)`, `updateNeighborsAt`).
   - Migrated `Entity`/`LivingEntity` (`hurtServer`, `isInvulnerableToBase`, `snapTo`/`absSnapTo`, `applyEffectsFromBlocks`, `isWithinHome`, `EntityReference`, `startRiding(..., true)`, `knockback` 5-arg, `canBeCollidedWith(@Nullable Entity)`, `causeFallDamage(double, ...)`, `killedEntity` 3-arg, `isAlliedTo(Entity)` renamed to `isLMAlliedTo` because `Entity.isAlliedTo` is `final` in MC 26.4).
   - Migrated `StructureProcessor` (now interface with `codec()`), `JigsawBlockInfo`, `VerticalAnchor.Context.from(...)`, `RandomState.createClimateSampler(SamplerContext.EMPTY_UNCACHED)`, `JigsawStructure.MaxDistance`, `ModPathfinder` (`Path` is `final`).
   - Verified and updated `legendary_monsters.mixins.json`: updated `PlayerMixin` target `hurt` -> `hurtServer`, updated `StructureTemplateMixin` to `processor.codec() == ModProcessors.NO_WATER_PROCESSOR.get()`, moved `CameraInvoker` to `"client"` (targets `net.minecraft.client.Camera`), removed dead `StructureProcessorAccessor` and `IForgeItemMixin` (`IItemExtension.isEnderMask` removed in NF 26.4).
5. **Data & Assets**:
   - Migrated 156 recipes (`data/legendary_monsters/recipe/`), 76 loot tables (`data/legendary_monsters/loot_table/`), generated 277 `assets/legendary_monsters/items/*.json`, removed stale `data/legendary_monsters/forge/` and misplaced `assets/legendary_monsters/loot_tables/`.
   - Renamed `data/legendary_monsters/worldgen/configured_feature/` -> `worldgen/feature/`, flattened `enderitium_ore.json` and `enderstone_deposit.json` (removed `"config"` wrapper) with MC 26.4 string BlockState IDs, and updated `ruined_pyramid.json` + `neoforge/biome_modifier/chorusling.json` spawners from `minCount`/`maxCount` to `count: 1`.

## Known Limitations / Notes
- Legacy `EntityRenderDispatcher.render(...)` calls in 5 grab layers and 2 thrown-entity renderers are stubbed out pending conversion to MC 26.4's `SubmitNodeCollector` pipeline.
- Legacy direct-`BufferSource` trail particles (`AbstractNotGlowingTrailParticle`, `AbstractTrailParticle`, `LightningParticle`) return `ParticleRenderType.NO_RENDER` (custom trail geometry disabled under Vulkan particle pipeline).
- `IForgeItemMixin` (`isEnderMask` for `annihilator_helmet`) was dropped because `IItemExtension.isEnderMask` no longer exists in NeoForge 26.4.
- `en_us.json` has 1 intentionally blank tooltip spacer key: `item.legendary_monsters.soul_great_sword4`.
- Non-mod4 PNGs remain only in `textures/mob_effect/` (6, standard 18x18 icons), `textures/particle/` (43), `textures/gui/PatreonFIle.png` (1), and unused root `textures/skeletosaurus.png` (1). None in `block/`, `item/`, or `entity/`.
- Not tested in a live Minecraft 26.4 client.
