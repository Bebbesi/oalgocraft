# create-stuff-additions — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `create_sa`
- **Display Name**: `Create Stuff 'N Additions`
- **Version**: `2.1.5a-mc26.4`
- **Output JAR**: `out/jars/create_sa-2.1.5a-mc26.4.jar`
- **Size**: `987,999` bytes
- **Classes**: `205` (strictly bytecode major `69`, `--release 25`)
- **SHA-256**: `8b5224acd9b6f37cf44bf502fda12b764c88410f10f498806167f8eb7d060345`
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, optional Curios (`Curios-Suite-26.4.jar`), Java `25`, Vulkan / SDL3

## Key Changes
- **Metadata & Packaging**:
  - Updated `gradle.properties` and `META-INF/neoforge.mods.toml` to real mod metadata (`modId="create_sa"`, `version="2.1.5a-mc26.4"`, `displayName="Create Stuff 'N Additions"`), `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.0,)"`, optional `curios="[0,)"`, and `[[mixins]] config="mixins.create_sa.json"`.
  - Updated `mixins.create_sa.json` to `compatibilityLevel: "JAVA_25"` and moved `AbstractClientPlayerMixin` from `"mixins"` to `"client"` (prevents dedicated server crashes).
  - Removed bundled legacy 1.21.1 `META-INF/jarjar/sable-companion-common-1.21.1-1.6.0.jar` and replaced `compat/sable/SubLevels.java` with a plain vanilla no-op stub (zero `dev.ryanhcode.sable` references).
- **Zero OpenGL / GLFW / GlStateManager / Sable / oalgocraft**:
  - Migrated `CreateSaModKeyMappings.java` from `org.lwjgl.glfw.GLFW` to `com.mojang.blaze3d.platform.InputConstants` + `KeyMapping.Category`.
  - Removed legacy `RenderSystem` / GL calls from `BrassDroneGUIScreen`, `VaultModuleGUIScreen`, and `GrapplinChainRenderer`.
- **Gate 3 Server Safety & Registration IDs**:
  - Migrated `CreateSaModBlocks` (`registerBlock` + `BlockSoundSets.METAL`), `CreateSaModItems` (`registerItem`/`registerSimpleItem`/`registerSimpleBlockItem` — sets `Item.Properties.setId` on all 83 items), and `CreateSaModEntities` (`ResourceKey.create(Registries.ENTITY_TYPE, ...)`).
  - Migrated client registries (`CreateSaModEntityRenderers`, `CreateSaModScreens`, `CreateSaModParticles`) to NeoForge 26.4 `DependentDeferredRegister` registered inside `CreateSaClient` (`Dist.CLIENT`).
  - Guarded `ShiftTooltip` and `ChestplateTooltip` behind `FMLEnvironment.getDist().isClient()` + nested `ClientOnly` class; zero `net/minecraft/client/` refs in common classes.
  - Replaced all `@EventBusSubscriber(bus = EventBusSubscriber.Bus.MOD)` with explicit `@EventBusSubscriber(modid = "create_sa")`.
  - Fixed `CreateSaModTabs` to use `EnchantmentHelper.createBook(...)`.
  - Fixed `CreateSaMod` to remove `net.minecraft.util.Tuple` and use `RegistryFriendlyByteBuf`.
- **NeoForge 26.4 Transfer API & Menus**:
  - Migrated `CustomFluidHandlerItemStack` to extend `ItemAccessResourceHandler<FluidResource>`, registered under `Capabilities.Fluid.ITEM` in `ModCapabilities`, with `ItemStack.isEmpty()`-safe `FuelStorage.TankView`.
  - Migrated `DrillModuleEntity`, `FanModuleEntity`, `MagnetModuleEntity`, and `VaultModuleEntity` to `ItemStacksResourceHandler` (`Capabilities.Item.ENTITY`), `ValueInput`/`ValueOutput` serialization, `hurtServer`, `dropEquipment(ServerLevel)`, `spawnAtLocation(ServerLevel, ItemStack)`, and `IMenuProviderExtension#writeClientSideData` (removed 2-arg `openMenu`).
  - Migrated `BrassDroneGUIMenu` and `VaultModuleGUIMenu` to `ResourceHandler<ItemResource>` + `ResourceHandlerSlot` + `Slot.Section`.
  - Migrated `BrassDroneGUIScreen` and `VaultModuleGUIScreen` to `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `0xFF` alpha text colors, and `KeyEvent`.
- **MC 26.4 Core APIs & Assets**:
  - Migrated all 17 `client/model/Model*.java` classes to `EntityModel<EntityRenderState>`.
  - Migrated all 7 entity renderers (`BrassDroneRenderer`, `BrassCubeRRenderer`, `DrillModuleRenderer`, `FanModuleRenderer`, `MagnetModuleRenderer`, `VaultModuleRenderer`, `LiftedBlockRenderer`) to render-state `MobRenderer`/`HumanoidMobRenderer`.
  - Migrated armor materials/items (`CSAArmorMaterials`, `CSAArmorItem`, `FuelableChestplateItem`, `ExoskeletonItem`, `JetpackItem`, and subclasses) to `net.minecraft.world.item.equipment.ArmorMaterial`/`ArmorType` and added `assets/create_sa/equipment/{brass,copper,zinc,slime,invisible}.json` + `textures/entity/equipment/{humanoid,humanoid_leggings}/*.png`.
  - Migrated tools (`CSAToolTier`, `CSATools`, `PortableDrillItem`) to `ToolMaterial` + `Item.Properties.pickaxe/axe/shovel/hoe/sword`.
  - Migrated `SteamBarDecorator` to `IItemDecorator.extractMainDecorations` + `GuiPipeline.DEFAULT`.
  - Migrated `SteamCloudParticle` / `WaterCloudParticle` to `SingleQuadParticle` + `SingleQuadParticle.Layer.TRANSLUCENT` + `RandomSource` provider signature.
  - Migrated `CuriosCompat` / `CuriosClientCompat` to live `Curios-Suite-26.4.jar` (`ICurioRenderer.register`, render-state `render(...)`, `Prediction.SERVER_ONLY`, `sendOverlayMessage`).
  - Migrated `CreateSaModVariables` to `SavedDataType` + `CompoundTag.CODEC`.
  - Updated `mixins/NetheriteFireImuneMixin` (`Optional<Boolean>.orElse(false)`) and `mixins/AbstractClientPlayerMixin` (`PlayerSkin` with `ClientAsset.ResourceTexture`, `GameProfile.name()`).
  - Updated `org.jetbrains.annotations.Nullable` / `javax.annotation.Nullable` to `org.jspecify.annotations.Nullable` and removed `@NotNull`.
  - Fixed `CompoundTag` `Optional<T>` getters, `BuiltInRegistries.*.getValue`, `MobSpawnType` -> `EntitySpawnReason`, `UseAnim` -> `ItemUseAnimation`, `AbstractArrow`/`Arrow` package moves, `PoseStack.rotate`, `Math.clamp`, `LivingEntity.swing(..., SwingAnimation.DEFAULT, true)`, `Player.drop(..., Prediction.SERVER_ONLY)`, `ServerLevel.recipeAccess()`, `GameRules.MOB_GRIEFING`, `BubbleColumnUpParticleOptions.HALF_POP`, `ClientPacketDistributor.sendToServer`.

## Caveats / Follow-ups
- `GrapplinChainRenderer` is currently a clean no-op stub (MC 26.4 Vulkan removed `RenderSystem`/GL calls in `RenderLevelStageEvent`).
- `FuelableChestplateLayer.submit(...)` no longer directly renders Flywheel `PartialModel`s until ported to `SubmitNodeCollector` custom geometry (armor models still render via `ArmorModelCache`).
- `FuelRefuel.estimateBurnTime(...)` uses a static fallback table (lava bucket, coal block, blaze rod, coal/charcoal, logs/planks, sticks/saplings) since `FuelValues` is absent in this MC 26.4 build.
- `LiftedBlockRenderer.BlocksLayer.submit(...)` submits an empty `MovingBlockRenderState` placeholder (populate block state / model data if visual rendering of held blocks needs polishing).
- `DevPlayerDrops` resolves `minecraft:pink_wool` via `BuiltInRegistries.ITEM.getValue(...)` since `Blocks.PINK_WOOL` was renamed/removed in MC 26.4.
- `CreateSaModItems.PORTABLE_DRILL` uses `properties.pickaxe(ToolMaterial.IRON, 4f, -2.8f)` (if unlimited durability is desired, strip `DataComponents.MAX_DAMAGE`).
- `AbstractClientPlayerMixin` references `create_sa:capes/*` textures; cape paths follow `ClientAsset.ResourceTexture`.
