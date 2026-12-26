# Create: Enchantable Machinery (`createenchantablemachinery`) — MC 26.4 Port

- **Source**: `createenchantablemachinery-3.6.0+mc1.21.1-neoforge.jar` (105 decompiled Kotlin/Java files)
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Kotlin `2.4.21` (`JvmTarget.JVM_25`, class major `69`) / KotlinForForge `6.6.0` / Create `6.0.11` (`Create-Suite-26.4.jar`) / Vulkan
- **Output JAR**: `out/jars/createenchantablemachinery-3.6.0-mc26.4.jar` (`568,866` bytes)
- **SHA-256**: `7BAF04439BD14432F73457751EF67A444D04379AC69B1A723F74AA7DC28B7B31`
- **Verification**:
  ```
  [PASS] createenchantablemachinery-3.6.0-mc26.4.jar: 139 classes, max_major=69, errors=0, warnings=0
  [LINK] check_jar_links.py rc=0:
    139 changed classes, 0 new problems
  SUMMARY: jars=1 errors=0 warnings=0
  ```

## Key Migration Changes

### Metadata & Build
- Built from `port_template_kotlin/` with Gradle `9.9.4`, ModDevGradle `2.0.150`, Kotlin `2.4.21`, Temurin JDK `25.0.5` (`--release 25`, `JvmTarget.JVM_25`, bytecode major `69`). Deleted template `dev/oalgocraft/ktport/`.
- `META-INF/neoforge.mods.toml`: `modLoader = "kotlinforforge"`, `loaderVersion = "[6,)"`, `neoforge = "[26.4.0-beta,)"`, `minecraft = "[26.4,26.5)"`, `kotlinforforge = "[6,)"`, `create = "[6.0.6,)"`, `[[mixins]] config = "createenchantablemachinery.mixins.json"`.
- `pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`.
- `createenchantablemachinery.mixins.json`: `compatibilityLevel = "JAVA_25"`, no stale refmap; moved client mixins (`ContraptionVisualMixin`, `PonderTagBuilderMixin`, `WorldSectionElementImplMixin`) into `"client"`; removed obsolete `ItemMixin`.
- `org.gradle.daemon=false` and `-Xmx3G` in `gradle.properties`.

### MC 26.4 / NeoForge 26.4 / Create 6.0.11 API Migrations
- **Enchantability (`ItemMixin` removed)**: `Item.getEnchantmentValue` / `Item.isEnchantable` were removed in MC 26.4 in favor of `DataComponents.ENCHANTABLE`. Replaced `ItemMixin.java` with a `ModifyDefaultComponentsEvent` listener in `Cem.kt` attaching `Enchantable(14)` to all 11 enchantable Create BlockItems.
- **Packages & Types**: `ResourceLocation` -> `Identifier`; `ModConfig.Type.COMMON` -> `LOCAL`; `ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`; `MultiBufferSource` -> `com.simibubi.create.foundation.render.MultiBufferSource`; `net.createmod.catnip.*` -> `.api.*` / `PlatformHelper` / `ModHooksHelper` / `FluidRenderHelper`; `net.createmod.ponder.*` -> `.api.client.*` / `.impl.client.*`; `ItemInteractionResult` -> `InteractionResult` (`PASS_TO_DEFAULT_BLOCK_INTERACTION` -> `TRY_WITH_EMPTY_HAND`); `PushReaction.BLOCK` -> `IMMOVEABLE`; `SoundType` -> `BlockSoundSet` / `BlockSoundSets`; `Mth.clamp` -> `Math.clamp`; `CriteriaTriggers` -> `net.minecraft.advancements.triggers.CriteriaTriggers`; `Items.RED_DYE`/`BLUE_DYE`/`PURPLE_DYE` -> `Items.DYE.red()`/`.blue()`/`.purple()`; `BlockPos.center` -> `util.vector().centerOf(...)`; `Inventory.placeItemBackInInventory` -> 2-arg with `Prediction.SERVER_ONLY`.
- **Rendering & Vulkan (zero GL/GLFW/GlStateManager)**:
  - `CustomRenderType.GLINT` -> `RenderTypes.itemCutoutGlint(TextureAtlas.LOCATION_BLOCKS)`.
  - `RenderType.cutoutMipped()`/`solid()` -> `RenderTypes.cutoutMovingBlock()`/`solidMovingBlock()`.
  - Removed `BlockRenderDispatcher.renderBatched` -> `CachedBuffers.block(state).light(light).renderInto(ms, consumer)`.
  - Flywheel: `BakedModelBuilder` -> `BlockModelBuilder` / `LevelModelBuilder` with `ChunkSectionLayer` and `Materials.GLINT`.
  - `EnchantableSawRenderer`: `CreateItemRenderHelper.isGui3d`/`renderStatic` replacing removed `ItemRenderer`.
  - `EnchantableSpoutRenderer`: `FluidRenderer.renderFluidBox` & `Tags.Fluids.LIGHTER_THAN_AIR`.
  - `WorldSectionElementImplMixin`: updated `renderLast` / `renderBlockEntities` signature for `SuperRenderTypeBuffer`, `SubmitNodeCollector`, `Camera`, `CameraRenderState`, `PoseStack`.
  - `PonderTagBuilderMixin`: `itemIcon` changed from `ItemStack` to `Supplier<ItemStack>`.
- **Registries, Capabilities & Persistence**:
  - `BlockRegistration`: removed legacy datagen `.blockstate(...)` and `.addLayer(...)` (all blockstate/model JSONs bundled in resources).
  - `BlockEntityRegistration`: explicit `NonNullFunction` renderer factories and clean `Factory(...)` visual factories.
  - Transfer API: `Capabilities.Item.BLOCK` / `Capabilities.Fluid.BLOCK` returning `ResourceHandler` (`EnchantableSawBlockEntity`, `EnchantableCrushingWheelControllerBlockEntity`, `EnchantableMillstoneBlockEntity`, `EnchantableSpoutBlockEntity`).
  - `EnchantableHarvesterBlockEntity`: `loadAdditional(ValueInput)` / `saveAdditional(ValueOutput)`.
  - `BlockBehaviour.getDescriptionId()` is `final` in MC 26.4 -> removed overrides (kept `getName()`).
  - `useItemOn` declared `public override` in `EnchantableDrillBlock`, `EnchantableRollerBlock`, `EnchantableSawBlock` so the Java block mixins can invoke them.
  - `PlacementHelpers.register(...)` returns `IPlacementHelper` directly in Catnip 26.4.
  - Scoped `@EventBusSubscriber(modid = Cem.MOD_ID)` on `Cem`, `ModConfigs`, and `EnchantedItemFactoryEvents` (clearing `EnchantedItemFactory` caches on `ServerStoppedEvent`, client logout, and `TagsUpdatedEvent`).
  - Note: this mod registers 0 custom items (only 12 enchantable variants of existing Create blocks), so `assets/createenchantablemachinery/items/` is not applicable.
- **Vineflower Recovery**: Cleanly rewrote all 90 Kotlin files against original 1.21.1 bytecode (`javap -c -p`), restoring dropped lambdas (`Entity::discard` in Ponder scenes, `onlyInsertWhen`, `AllBlocks.MECHANICAL_ROLLER::has`, `CemClient` ponder plugin registration, `CemCommonConfig`/`CemKinetics` `nested(...)` configs), fixing Vineflower loop off-by-ones (`repeat(9)` -> `repeat(10)` in Ponder scenes), `EnchantableCrushingWheelBlock.updateControllers` (`ownLevel + otherLevel`), and dropped local variables (`squeeze`/`top`/`min`/`max`/`yOffset` in `EnchantableSpoutRenderer`, `renderedHeadOffset` in `EnchantableMechanicalPressRenderer`, `consumer`/`state` in `EnchantableDrillRenderer`/`EnchantablePloughRenderer`).

## Caveats
- Verify `CustomRenderType.GLINT` (`RenderTypes.itemCutoutGlint(TextureAtlas.LOCATION_BLOCKS)`) visually under Vulkan in Gate 4 (deprecation warning on `TextureAtlas.LOCATION_BLOCKS` is harmless).
- `EnchantableMillstonePonderScene` preserves the original author's typo in the scene title (`"Enchanting to Mechanical Harvester"`).
- `EnchantableCrushingWheelControllerBlockEntity` / `EnchantableSpoutBlockEntity` emit standard Kotlin warnings on `this as *Mixin` casts (expected for Sponge Mixin accessor interfaces).
- `EnchantableDrillBlock`, `EnchantableRollerBlock`, `EnchantableSawBlock` override deprecated `getCloneItemStack` / `BlockStateBase` members (same as Create 6.0.11).
- `EnchantableSawRenderer` / `EnchantableCrushingWheelControllerBlockEntity` / `EnchantableFanVisual` should be sanity-checked in Gate 3/4 runtime (dedicated server + Vulkan client).
