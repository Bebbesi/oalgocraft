# LatexCraft v2.0 — Minecraft 26.4 / NeoForge 26.4.0.32-beta API Reference (Java 25)

> Verified via `javap` (Temurin JDK 25) against `build/moddev/artifacts/minecraft-patched-26.4.0.32-beta-merged.jar`, `neoforge-26.4.0.32-beta-universal.jar`, and existing LatexCraft v1 sources.
>
> **Global 26.4 rule:** `net.minecraft.resources.ResourceLocation` is now **`net.minecraft.resources.Identifier`** (`Identifier.fromNamespaceAndPath(ns, path)` / `ModIds.id(path)`). Entity/BlockEntity NBT serialization uses `ValueInput` / `ValueOutput` (`net.minecraft.world.level.storage.*`).

---

## 1. Entity Registration & Spawn Eggs

### `EntityType` & `EntityType.Builder`
- Package: `net.minecraft.world.entity.EntityType`, `net.minecraft.world.entity.EntityType.Builder<T>`
- `DeferredRegister.Entities` (`net.neoforged.neoforge.registries.DeferredRegister.Entities`):
  - Already created in `ModRegistries.ENTITY_TYPES = DeferredRegister.createEntities(ModIds.MOD_ID)`.
  - Methods:
    - `<E extends Entity> DeferredHolder<EntityType<?>, EntityType<E>> registerEntityType(String name, EntityType.EntityFactory<E> factory, MobCategory category)`
    - `<E extends Entity> DeferredHolder<EntityType<?>, EntityType<E>> registerEntityType(String name, EntityType.EntityFactory<E> factory, MobCategory category, UnaryOperator<EntityType.Builder<E>> builder)`
    - `<E extends Entity> DeferredHolder<EntityType<?>, EntityType<E>> registerEntityType(String name, EntityType.EntityFactory<E> factory, MobCategory category, BiFunction<EntityType.EntityFactory<E>, MobCategory, EntityType.Builder<E>> factoryFn)`
- `EntityType.Builder<T>` key methods:
  - `Builder.of(EntityType.EntityFactory<T>, MobCategory)`
  - `sized(float width, float height)`, `eyeHeight(float)`, `spawnDimensionsScale(float)`
  - `passengerAttachments(float...)` / `passengerAttachments(Vec3...)`, `vehicleAttachment(Vec3)`, `ridingOffset(float)`, `nameTagOffset(float)`
  - `fireImmune()`, `immuneTo(TagKey<Block>)`, `noSummon()`, `noSave()`, `noLootTable()`, `notInPeaceful()`, `canSpawnFarFromPlayer()`
  - `clientTrackingRange(int)`, `updateInterval(int)`, `noUpdateInterval()`, `dontTrackDeltas()`
  - `build(ResourceKey<EntityType<?>>)` (note: `registerEntityType(...)` handles `ResourceKey` automatically).
- `EntityType.create(Level, EntitySpawnReason)` / `EntityType.spawn(ServerLevel, BlockPos, EntitySpawnReason)` (uses `net.minecraft.world.entity.EntitySpawnReason`).

### `SpawnEggItem` (BREAKING in 26.4!)
- Package: `net.minecraft.world.item.SpawnEggItem extends Item`
- **Constructor (single-arg!):**
  ```java
  public SpawnEggItem(Item.Properties properties)
  ```
- **No colors and no `EntityType` parameter in constructor!** Bind the entity type on `Item.Properties` via **`props.spawns(EntityType<?>)`**:
  ```java
  ModRegistries.ITEMS.registerItem(
      "goo_slime_stalker_spawn_egg",
      SpawnEggItem::new,
      props -> props.spawns(MY_ENTITY.get())
  );
  ```
- Useful static helpers:
  - `SpawnEggItem.spawnsEntity(ItemStack, EntityType<?>)`
  - `SpawnEggItem.byId(EntityType<?>)` → `Optional<Holder<Item>>`

---

## 2. Entity Attributes Events

- **Mod-bus events** (`implements IModBusEvent`, register via `modEventBus.addListener(...)`):
  1. **`net.neoforged.neoforge.event.entity.EntityAttributeCreationEvent`**
     - `public void put(EntityType<? extends LivingEntity> entity, AttributeSupplier supplier)`
     - Example:
       ```java
       modEventBus.addListener((EntityAttributeCreationEvent event) -> {
           event.put(GOO_SLIME_STALKER.get(), GooSlimeStalkerEntity.createAttributes().build());
       });
       ```
  2. **`net.neoforged.neoforge.event.entity.EntityAttributeModificationEvent`**
     - `public void add(EntityType<? extends LivingEntity> entityType, Holder<Attribute> attribute, double value)`
     - `public void add(EntityType<? extends LivingEntity> entityType, Holder<Attribute> attribute)`
     - `public boolean has(EntityType<? extends LivingEntity>, Holder<Attribute>)`
     - `public List<EntityType<? extends LivingEntity>> getTypes()`

---

## 3. Entity Renderers, Layer Definitions, Models & RenderLayers (BREAKING in 26.4!)

### Renderer Registration — `EntityRenderersEvent.RegisterRenderers` WAS REMOVED!
- **`EntityRenderersEvent$RegisterRenderers` DOES NOT EXIST in NeoForge 26.4.**
- Register entity renderers on `Dist.CLIENT` via **`net.neoforged.neoforge.client.registries.DependentDeferredRegister.EntityRenderers`** (as in `LatexClientSetup.java`):
  ```java
  public static final DependentDeferredRegister.EntityRenderers ENTITY_RENDERERS =
      DependentDeferredRegister.createEntityRenderers(ModIds.MOD_ID);

  public static final DeferredHolder<EntityRendererProvider<?>, EntityRendererProvider<MyEntity>> MY_RENDERER =
      ENTITY_RENDERERS.registerRenderer(MY_ENTITY_HOLDER, MyEntityRenderer::new);

  // In client init:
  ENTITY_RENDERERS.register(modEventBus);
  ```

### Layer Definitions & Adding Render Layers (`EntityRenderersEvent`)
- Package: `net.neoforged.neoforge.client.event.EntityRenderersEvent` (mod-bus event):
  - **`EntityRenderersEvent.RegisterLayerDefinitions`** (STILL EXISTS):
    - `public void registerLayerDefinition(ModelLayerLocation layerLocation, Supplier<LayerDefinition> supplier)`
  - **`EntityRenderersEvent.AddLayers`** (STILL EXISTS):
    - `getSkins()` → `Set<PlayerModelType>`
    - `getPlayerRenderer(PlayerModelType)` → `AvatarRenderer<AbstractClientPlayer>`
    - `getMannequinRenderer(PlayerModelType)` → `AvatarRenderer<ClientMannequin>`
    - `getEntityTypes()` → `Set<EntityType<?>>`
    - `getRenderer(EntityType<? extends T>)` → `R extends EntityRenderer<T, ?>`
    - `getEntityModels()` → `EntityModelSet`
    - `getContext()` → `EntityRendererProvider.Context`

### `EntityRenderer`, `LivingEntityRenderer`, `MobRenderer`
- **`EntityRenderer<T extends Entity, S extends EntityRenderState>`** (`net.minecraft.client.renderer.entity.EntityRenderer`):
  - Constructor: `protected EntityRenderer(EntityRendererProvider.Context)`
  - `public abstract S createRenderState()`
  - `public void extractRenderState(T entity, S state, float partialTick)`
  - **`public void submit(S state, PoseStack poseStack, SubmitNodeCollector collector, CameraRenderState cameraRenderState)`** (NOT `render(...)`!)
- **`LivingEntityRenderer<T extends LivingEntity, S extends LivingEntityRenderState, M extends EntityModel<? super S>>`**:
  - Constructor: `public LivingEntityRenderer(EntityRendererProvider.Context context, M model, float shadowRadius)`
  - `public abstract Identifier getTextureLocation(S state)` (takes `S`, NOT `T`, returns `Identifier`, NOT `ResourceLocation`!)
  - `public final boolean addLayer(RenderLayer<S, M>)`
  - `protected void scale(S state, PoseStack poseStack)`
  - `protected void setupRotations(S state, PoseStack poseStack, float bodyRot, float scale)`
  - `public void submit(S, PoseStack, SubmitNodeCollector, CameraRenderState)`
  - `public void extractRenderState(T, S, float)`
- **`MobRenderer<T extends Mob, S extends LivingEntityRenderState, M extends EntityModel<? super S>>`**:
  - Constructor: `public MobRenderer(EntityRendererProvider.Context context, M model, float shadowRadius)`

### Render States
- **`EntityRenderState`** (`net.minecraft.client.renderer.entity.state.EntityRenderState extends BaseRenderState`):
  - Public fields: `entityType`, `x`, `y`, `z`, `ageInTicks`, `boundingBoxWidth`, `boundingBoxHeight`, `eyeHeight`, `distanceToCameraSq`, `isInvisible`, `isDiscrete`, `displayFireAnimation`, `lightCoords`, `outlineColor`, `passengerOffset`, `nameTag`, `scoreText`, `nameTagAttachment`, `leashStates`, `shadowRadius`, `shadowPieces`, `partialTick`.
- **`LivingEntityRenderState`** (`net.minecraft.client.renderer.entity.state.LivingEntityRenderState extends EntityRenderState`):
  - Public fields: `bodyRot`, `yRot`, `xRot`, `deathTime`, `walkAnimationPos`, `walkAnimationSpeed`, `scale`, `ageScale`, `ticksSinceKineticHitFeedback`, `isUpsideDown`, `isFullyFrozen`, `isBaby`, `isInWater`, `isAutoSpinAttack`, `hasRedOverlay`, `isInvisibleToPlayer`, `bedOrientation`, `pose`, `headItem`, `wornHeadAnimationPos`, `wornHeadType`, `wornHeadProfile`.

### Models & Geometry
- **`ModelLayerLocation`** (`net.minecraft.client.model.geom.ModelLayerLocation`, `record`):
  - `new ModelLayerLocation(Identifier model, String layer)` (e.g. `new ModelLayerLocation(ModIds.id("latex_drone"), "main")`)
- **`CubeDeformation`** (`net.minecraft.client.model.geom.builders.CubeDeformation`):
  - `CubeDeformation.NONE`, `new CubeDeformation(float)`, `new CubeDeformation(float, float, float)`, `extend(...)`
- **`LayerDefinition`** (`net.minecraft.client.model.geom.builders.LayerDefinition`):
  - `LayerDefinition.create(MeshDefinition mesh, int texWidth, int texHeight)`
  - `apply(MeshTransformer)`, `bakeRoot()` → `ModelPart`
- **`EntityModel<T extends EntityRenderState>`** (`net.minecraft.client.model.EntityModel extends Model<T>`):
  - Constructors:
    - `protected EntityModel(ModelPart root)`
    - `protected EntityModel(ModelPart root, Function<Identifier, RenderType> renderType)`
  - Inherited from `Model<S>`:
    - `public void setupAnim(S state)` (takes ONLY the render state `S`! Call `this.resetPose()` first if mutating poses.)
    - `public final ModelPart root()`, `public final List<ModelPart> allParts()`, `public final void resetPose()`
    - `public final void renderToBuffer(PoseStack, VertexConsumer, int packedLight, int packedOverlay, int color)`
- **`RenderLayer<S extends EntityRenderState, M extends EntityModel<? super S>>`** (`net.minecraft.client.renderer.entity.layers.RenderLayer`):
  - Constructor: `public RenderLayer(RenderLayerParent<S, M>)`
  - **`public abstract void submit(PoseStack poseStack, SubmitNodeCollector collector, int packedLight, S state, float yRot, float xRot)`** (NOT `render(...)`!)

---

## 4. `BlockEntityRenderer` & `BlockEntityRendererProvider` (BREAKING in 26.4!)

- Registration via **`DependentDeferredRegister.BlockEntityRenderers`** (NOT `EntityRenderersEvent.RegisterRenderers`!):
  ```java
  public static final DependentDeferredRegister.BlockEntityRenderers BLOCK_ENTITY_RENDERERS =
      DependentDeferredRegister.createBlockEntityRenderers(ModIds.MOD_ID);

  BLOCK_ENTITY_RENDERERS.registerRenderer(MY_BE_TYPE, MyBlockEntityRenderer::new);
  // In client init:
  BLOCK_ENTITY_RENDERERS.register(modEventBus);
  ```
- **`BlockEntityRenderer<T extends BlockEntity, S extends BlockEntityRenderState>`** (`net.minecraft.client.renderer.blockentity.BlockEntityRenderer`):
  - **2 type parameters `<T, S>`!**
  - `S createRenderState()`
  - `default void extractRenderState(T blockEntity, S state, float partialTick, Vec3 cameraPos, @Nullable ModelFeatureRenderer.CrumblingOverlay breakProgress)`
    - Always call `BlockEntityRenderState.extractBase(blockEntity, state, breakProgress)` or `BlockEntityRenderer.super.extractRenderState(...)`!
  - **`void submit(S state, PoseStack poseStack, SubmitNodeCollector collector, CameraRenderState cameraRenderState)`** (NOT `render(...)`!)
  - `default boolean shouldRenderOffScreen()`, `default int getViewDistance()`, `default boolean shouldRender(T, Vec3)`
- **`BlockEntityRendererProvider<T extends BlockEntity, S extends BlockEntityRenderState>`**:
  - `BlockEntityRenderer<T, S> create(BlockEntityRendererProvider.Context context)`
- **`BlockEntityRenderState`** (`net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState`):
  - Public fields: `BlockPos blockPos`, `BlockEntityType<?> blockEntityType`, `int lightCoords`, `ModelFeatureRenderer.CrumblingOverlay breakProgress`.

---

## 5. `MobEffect`, `MobEffectInstance` & `MobEffectCategory`

- Register via `DeferredRegister<MobEffect> = DeferredRegister.create(Registries.MOB_EFFECT, ModIds.MOD_ID)`.
- **`MobEffect`** (`net.minecraft.world.effect.MobEffect implements FeatureElement, IMobEffectExtension`):
  - Constructors:
    - `protected MobEffect(MobEffectCategory category, int colorRgb)`
    - `protected MobEffect(MobEffectCategory category, int colorRgb, ParticleOptions particle)`
    - `protected MobEffect(MobEffectCategory category, int colorRgb, Function<MobEffectInstance, ParticleOptions> particleFactory)`
  - **Exact tick & hook signatures in 26.4:**
    - `public boolean applyEffectTick(ServerLevel level, LivingEntity entity, int amplifier)` (takes **`ServerLevel`** as 1st arg! Returns `boolean` — return `true` to keep effect active, `false` to remove it.)
    - `public boolean shouldApplyEffectTickThisTick(int duration, int amplifier)`
    - `public void onEffectStarted(LivingEntity entity, int amplifier)`
    - `public void onEffectAdded(LivingEntity entity, int amplifier)`
    - `public void onMobRemoved(ServerLevel level, LivingEntity entity, int amplifier, Entity.RemovalReason reason)`
    - `public void onMobHurt(ServerLevel level, LivingEntity entity, int amplifier, DamageSource source, float amount)`
    - `public MobEffect addAttributeModifier(Holder<Attribute>, Identifier id, double amount, AttributeModifier.Operation op)` (uses `Identifier`, NOT `ResourceLocation`!)
    - `public MobEffect withSoundOnAdded(SoundEvent)`
- **`MobEffectCategory`** (`net.minecraft.world.effect.MobEffectCategory`): `BENEFICIAL`, `HARMFUL`, `NEUTRAL`.
- **`MobEffectInstance`** (`net.minecraft.world.effect.MobEffectInstance`):
  - Takes `Holder<MobEffect>` (e.g. `DeferredHolder<MobEffect, ...>`):
    - `new MobEffectInstance(Holder<MobEffect> effect, int duration, int amplifier)`
    - `new MobEffectInstance(Holder<MobEffect> effect, int duration, int amplifier, boolean ambient, boolean visible, boolean showIcon)`
  - `LivingEntity` methods: `addEffect(MobEffectInstance)`, `addEffect(MobEffectInstance, @Nullable Entity)`, `hasEffect(Holder<MobEffect>)`, `getEffect(Holder<MobEffect>)`, `removeEffect(Holder<MobEffect>)`.

---

## 6. Fluids: `BaseFlowingFluid`, `Fluid.Properties`, `IClientFluidExtensions`, `RegisterFluidModelsEvent`

- **`FluidType` and `NeoForgeRegistries.FLUID_TYPES` WERE REMOVED in NeoForge 26.4!**
- **`BaseFlowingFluid`** (`net.neoforged.neoforge.fluids.BaseFlowingFluid extends FlowingFluid`):
  - Single class carries both source & flowing states via `SOURCE` and `LEVEL` state properties!
  - Constructor:
    ```java
    public BaseFlowingFluid(Fluid.Properties properties, @Nullable Supplier<? extends LiquidBlock> block)
    ```
  - Key overrides: `canConvertToSource(ServerLevel)`, `getSlopeFindDistance(LevelReader)`, `getDropOff(LevelReader)`, `getTickDelay(LevelReader)`, `getFlowScale(Level)`, `move(LivingEntity, Vec3, double)` (from `IFluidExtension`), `animateTick(Level, BlockPos, FluidState, RandomSource)`.
- **`Fluid.Properties`** (`net.minecraft.world.level.material.Fluid.Properties implements FluidPropertiesExtension`):
  - Start with `Fluid.Properties.of()`.
  - Vanilla methods: `bucketItem(ResourceKey<Item>)`, `soundEvent(SoundEvent)`, `dripParticle(ParticleOptions)`, `explosionResistance(float)`, `randomTicking()`, `drag(float)`, `fogType(FogType)`, `useCameraPositionForFogDetection()`, `fallDistanceMultiplier(float)`, `pathfindable()`.
  - NeoForge `FluidPropertiesExtension` methods: `descriptionId(String)`, `canPushEntity(boolean)`, `canDrown(boolean)`, `canExtinguish(boolean)`, `supportsBoating(boolean)`, `itemMovementMultiplier(double)`, `pathType(PathType)`, `adjacentPathType(PathType)`, `canHydrate(boolean)`, `lightEmission(int)`, `rarity(Rarity)`, `sound(SoundAction, SoundEvent|Holder<SoundEvent>)`, `applyExtendedWaterProperties()`, `applyExtendedLavaProperties()`.
- **Client-only fluid visuals (`Dist.CLIENT`, mod-bus):**
  1. `RegisterClientExtensionsEvent`:
     - `event.registerFluid(IClientFluidExtensions ext, Fluid... fluids)`
     - `IClientFluidExtensions` methods:
       - `getRenderOverlayTexture(Minecraft)` → `Identifier`
       - `extractOverlay(Minecraft, LocalPlayer, PlayerRenderState, BlockPos, float)`
       - `modifyFogColor(Camera, float partialTick, ClientLevel, int renderDistance, float darkenWorldAmount, Vector4f fluidFogColor)`
       - `modifyFogRender(Camera, @Nullable FogEnvironment, float renderDistance, float partialTick, FogData)`
  2. `RegisterFluidModelsEvent`:
     - `event.register(Supplier<? extends Fluid> fluid, FluidModel.Unbaked model)` (or `Fluid` directly)
     - `new FluidModel.Unbaked(new Material(stillTexId), new Material(flowTexId), null, FluidTintSources.constant(argb))`
     - Reference implementation: `LiquidLatexFluid.java`, `FluidRegistry.java`, `LiquidLatexFluidClient.java`.

---

## 7. `TreeGrower`, `Feature`, `PlacedFeature` & `SaplingBlock` (BREAKING in 26.4!)

- **`ConfiguredFeature` WAS REMOVED in MC 26.4!**
  - Features are now unified under **`net.minecraft.world.level.levelgen.feature.Feature`** (`Registries.FEATURE`, data pack folder `data/<ns>/worldgen/feature/*.json` — NOT `worldgen/configured_feature`!).
  - `PlacedFeature` (`net.minecraft.world.level.levelgen.placement.PlacedFeature`) now takes `Holder<Feature>` (not `Holder<ConfiguredFeature<?, ?>>`).
- **`TreeGrower`** (`net.minecraft.world.level.block.grower.TreeGrower`) — **NEW 4-arg constructor:**
  ```java
  public TreeGrower(
      WeightedList<ResourceKey<Feature>> megaTrees,
      WeightedList<ResourceKey<Feature>> trees,
      WeightedList<ResourceKey<Feature>> flowerTrees,
      @Nullable ResourceKey<Feature> secondaryMegaTree // or secondary tree key
  )
  ```
  - Use `WeightedList.empty()` / `WeightedList.of(ResourceKey<Feature>)` (`net.minecraft.util.random.WeightedList`).
  - Methods: `growTree(ServerLevel, ChunkGenerator, BlockPos, BlockState, RandomSource)`, `getMinimumHeight(ServerLevel)`, `canGrow(ServerLevel, BlockPos, BlockState)`.
- **`SaplingBlock`** (`net.minecraft.world.level.block.SaplingBlock extends VegetationBlock implements BonemealableBlock`):
  - Constructor: `public SaplingBlock(TreeGrower treeGrower, BlockBehaviour.Properties properties)`
  - Note: `BonemealableBlock` methods now take a trailing **`BonemealSource`** parameter:
    - `isValidBonemealTarget(LevelReader, BlockPos, BlockState, BonemealSource)`
    - `isBonemealSuccess(Level, RandomSource, BlockPos, BlockState, BonemealSource)`
    - `performBonemeal(ServerLevel, RandomSource, BlockPos, BlockState, BonemealSource)`

---

## 8. Custom Dimension Teleport & `Portal` Interface

- **`DimensionTransition` DOES NOT EXIST — it is `TeleportTransition`!**
- **`TeleportTransition`** (`net.minecraft.world.level.portal.TeleportTransition`, `record`):
  - Static post-transitions (`TeleportTransition.PostTeleportTransition`):
    - `TeleportTransition.DO_NOTHING`
    - `TeleportTransition.PLAY_PORTAL_SOUND`
    - `TeleportTransition.PLACE_PORTAL_TICKET`
  - Constructors:
    - `new TeleportTransition(ServerLevel newLevel, Vec3 pos, Vec3 deltaMovement, float yRot, float xRot, PostTeleportTransition post)`
    - `new TeleportTransition(ServerLevel newLevel, Vec3 pos, Vec3 deltaMovement, float yRot, float xRot, Set<Relative> relatives, PostTeleportTransition post)`
    - `new TeleportTransition(ServerLevel newLevel, Vec3 pos, Vec3 deltaMovement, float yRot, float xRot, boolean missingRespawnBlock, boolean asPassenger, Set<Relative> relatives, PostTeleportTransition post)`
- **Teleporting an `Entity` / `ServerPlayer` across dimensions:**
  - Preferred: `entity.teleport(TeleportTransition)` (returns `Entity`; on `ServerPlayer` returns `ServerPlayer`).
  - Direct cross-dimension overload:
    `entity.teleportTo(ServerLevel level, double x, double y, double z, Set<Relative> relatives, float yRot, float xRot, boolean resetCamera)` → `boolean`
  - Note `Entity.setAsInsidePortal(Portal, BlockPos)` triggers vanilla portal transition tick loop.
- **`Portal`** (`net.minecraft.world.level.block.Portal`):
  - `default int getPortalTransitionTime(ServerLevel level, Entity entity)`
  - `@Nullable TeleportTransition getPortalDestination(ServerLevel level, Entity entity, BlockPos pos)`
  - `default Portal.Transition getLocalTransition()` (`Portal.Transition.CONFUSION` or `Portal.Transition.NONE`)

---

## 9. `BossEvent` & `ServerBossEvent` (BREAKING in 26.4!)

- **`ServerBossEvent`** (`net.minecraft.server.level.ServerBossEvent extends BossEvent`):
  - **Constructor now requires a `UUID` first argument!**
    ```java
    public ServerBossEvent(UUID id, Component name, BossEvent.BossBarColor color, BossEvent.BossBarOverlay overlay)
    ```
    (In older versions it was 3 args without `UUID`; pass `Mth.createInsecureUUID()` or `UUID.randomUUID()`.)
  - Key methods: `setProgress(float)`, `setName(Component)`, `setColor(BossBarColor)`, `setOverlay(BossBarOverlay)`, `setDarkenScreen(boolean)`, `setPlayBossMusic(boolean)`, `setCreateWorldFog(boolean)`, `setVisible(boolean)`, `addPlayer(ServerPlayer)`, `removePlayer(ServerPlayer)`, `removeAllPlayers()`, `getPlayers()`.

---

## 10. Core Gameplay APIs (`Item.Properties`, `BlockBehaviour.Properties`, `SoundEvent`, `Projectile`, Mobs, `Player`)

- **`Item.Properties`** (`net.minecraft.world.item.Item.Properties`):
  - `setId(ResourceKey<Item>)` (handled automatically by `ModRegistries.ITEMS.registerItem(...)`), `stacksTo(int)`, `durability(int)`, `rarity(Rarity)`, `fireResistant()`, `craftRemainder(Item)`, `useCooldown(float)`, `food(FoodProperties)` / `food(FoodProperties, Consumable)`, `spawns(EntityType<?>)`, `equippable(EquipmentSlot)`, `humanoidArmor(ArmorMaterial, ArmorType)`, `sword/pickaxe/axe/shovel/hoe(ToolMaterial, float, float)`, `component(DataComponentType<T>, T)`.
- **`BlockBehaviour.Properties`** (`net.minecraft.world.level.block.state.BlockBehaviour.Properties`):
  - `setId(ResourceKey<Block>)` (handled automatically by `ModRegistries.BLOCKS.registerBlock(...)`), `mapColor(MapColor)`, `strength(float)` / `strength(float, float)`, `sound(BlockSoundSets.*)` (NOTE: `BlockSoundSets` in `net.minecraft.world.level.block.sounds.BlockSoundSets`!), `noOcclusion()`, `noCollision()`, `replaceable()`, `liquid()`, `lightLevel(ToIntFunction<BlockState>)`, `requiresCorrectToolForDrops()`, `randomTicks()`, `pushReaction(PushReaction)`, `noLootTable()`.
- **`SoundEvent`** (`net.minecraft.sounds.SoundEvent`, `record`):
  - `SoundEvent.createVariableRangeEvent(Identifier location)`
  - `SoundEvent.createFixedRangeEvent(Identifier location, float range)`
- **`Projectile` & `ThrowableItemProjectile`**:
  - `net.minecraft.world.entity.projectile.Projectile`
  - **Moved subpackage:** `net.minecraft.world.entity.projectile.throwableitemprojectile.ThrowableItemProjectile` (NOT `net.minecraft.world.entity.projectile.ThrowableItemProjectile`!)
  - Constructors: `(EntityType<? extends ThrowableItemProjectile>, Level)`, `(EntityType, LivingEntity owner, Level, ItemStack)`, `(EntityType, double x, double y, double z, Level, ItemStack)`.
  - Serialization: `addAdditionalSaveData(ValueOutput)` / `readAdditionalSaveData(ValueInput)` (see `LatexGooProjectileEntity.java`).
  - Damage: `target.hurtServer(ServerLevel, DamageSource, float)`.
- **Mobs & AI Goals**:
  - `net.minecraft.world.entity.PathfinderMob`
  - `net.minecraft.world.entity.monster.Monster` (`Monster.createMonsterAttributes()`, `Monster.checkMonsterSpawnRules(...)`)
  - `net.minecraft.world.entity.monster.RangedAttackMob` (`void performRangedAttack(LivingEntity target, float velocity)`, `default float rangedAttackUncertainty(Level)`)
  - `net.minecraft.world.entity.ai.goal.Goal` (`canUse()`, `canContinueToUse()`, `start()`, `stop()`, `tick()`, `setFlags(EnumSet<Goal.Flag>)`, `getServerLevel(Entity|Level)`).
- **`Player` Riding / Pose / Food / Heal**:
  - Riding (`Entity`): `startRiding(Entity)`, `startRiding(Entity, boolean force, boolean sendGameEvent)` (3-arg!), `stopRiding()`, `getVehicle()`, `getPassengers()`, `getVehicleAttachmentPoint(Entity)`.
  - Pose (`Entity` / `Player`): `setPose(Pose)`, `getPose()`, `player.setForcedPose(@Nullable Pose)`, `player.getForcedPose()`.
  - Food (`Player` / `FoodData`): `player.getFoodData()` → `eat(int nutrition, float saturation)`, `setFoodLevel(int)`, `setSaturation(float)`, `getFoodLevel()`, `getSaturationLevel()`, `needsFood()`, `addExhaustion(float)`.
  - Heal (`LivingEntity`): `living.heal(float amount)`.

---

## 11. Resource & Data Pack JSON Schemas in MC 26.4

- **Pack Format Versions** (`SharedConstants`):
  - `WORLD_VERSION` (DataVersion for `.nbt` structures!): **`5136`**
  - `RESOURCE_PACK_FORMAT`: major **`104`**, minor **`0`** (`[104, 0]`)
  - `DATA_PACK_FORMAT`: major **`129`**, minor **`0`** (`[129, 0]`)
- **Client Item Definitions** (`assets/<ns>/items/<id>.json` — REQUIRED for every item in 26.4!):
  ```json
  {
    "model": {
      "type": "minecraft:model",
      "model": "latexcraft:item/<id>"
    }
  }
  ```
- **Data Pack Directory Names (ALL SINGULAR, plus 26.4 moves!):**
  - `data/<ns>/recipe/*.json` (singular!)
  - `data/<ns>/loot_table/**/*.json` (singular!)
  - `data/<ns>/advancement/**/*.json` (singular!)
  - `data/<ns>/structure/*.nbt` (singular!)
  - `data/<ns>/dimension/<id>.json` (**NOT** `worldgen/dimension/`!)
  - `data/<ns>/dimension_type/<id>.json` (uses `"attributes": { "minecraft:visual/sky_color": ..., "minecraft:visual/fog_color": ..., "minecraft:gameplay/bed_rule": ... }`, `"default_clock"`, `"has_ender_dragon_fight"`, `"timelines"` — see `data/minecraft/dimension_type/overworld.json`!)
  - `data/<ns>/worldgen/feature/<id>.json` (**NOT** `worldgen/configured_feature/`! **No `"config": {}` wrapper** — fields like `trunk_placer`, `foliage_placer`, `trunk_provider`, `foliage_provider`, `minimum_size`, `decorators` sit directly at top-level alongside `"type": "minecraft:tree"`!)
  - `data/<ns>/worldgen/placed_feature/<id>.json`
  - `data/<ns>/worldgen/biome/<id>.json`
  - `data/<ns>/worldgen/structure/<id>.json`
  - `data/<ns>/worldgen/structure_set/<id>.json`
  - `data/<ns>/worldgen/template_pool/<id>.json`

---

## 12. `MenuType`, Extensions & HUD Overlay Hook

- **`MenuType`** (`net.minecraft.world.inventory.MenuType<T>`):
  - Standard: `new MenuType<>(MyMenu::new, FeatureFlags.VANILLA_SET)`
  - Extended (with `RegistryFriendlyByteBuf` extra data): `IMenuTypeExtension.create((windowId, inv, buf) -> new MyMenu(windowId, inv, buf))` (`net.neoforged.neoforge.common.extensions.IMenuTypeExtension`).
  - Client screen registration via **`DependentDeferredRegister.MenuScreen`**:
    ```java
    public static final DependentDeferredRegister.MenuScreen MENU_SCREENS =
        DependentDeferredRegister.createMenuScreens(ModIds.MOD_ID);
    MENU_SCREENS.registerScreen(MY_MENU, MyScreen::new);
    ```
  - Note `Slot` in 26.4 supports `Slot.Section` (see `VulcanizerMenu.java`).
- **Common & Client Extensions**:
  - `net.neoforged.neoforge.common.extensions.IBlockExtension` (implemented by `Block` — includes `getBounceRestitution`, `getToolModifiedState`, `getModelData`, `canEntityDestroy`, etc.).
  - Client extensions (`RegisterClientExtensionsEvent`, mod-bus):
    - `registerBlock(IClientBlockExtensions, Block...)`
    - `registerItem(IClientItemExtensions, Item...)`
    - `registerFluid(IClientFluidExtensions, Fluid...)`
    - `registerMobEffect(IClientMobEffectExtensions, MobEffect...)`
- **HUD Overlays (`RegisterGuiLayersEvent` WAS RENAMED!)**:
  - Event: **`net.neoforged.neoforge.client.event.RegisterHudLayersEvent`** (mod-bus)
    - `registerBelowAll(Identifier, HudLayer)`, `registerAboveAll(Identifier, HudLayer)`
    - `registerAbove(Identifier target, Identifier id, HudLayer)`
    - `registerBelow(Identifier target, Identifier id, HudLayer)`
    - `replaceLayer(Identifier, HudLayer)`, `wrapLayer(Identifier, UnaryOperator<HudLayer>)`
  - Layer interface: **`net.neoforged.neoforge.client.gui.HudLayer`**
    - `void render(GuiGraphicsExtractor guiGraphics)` (uses **`GuiGraphicsExtractor`** + **`GuiPipeline.TEXTURED`**, NOT `GuiGraphics`!)
  - Vanilla anchors: **`net.neoforged.neoforge.client.gui.VanillaHudLayers`** (`CAMERA_OVERLAYS`, `CROSSHAIR`, `HOTBAR`, `PLAYER_HEALTH`, `EFFECTS`, `BOSS_OVERLAY`, etc.)
  - Reference implementation: `GasMaskHudOverlay.java`.
