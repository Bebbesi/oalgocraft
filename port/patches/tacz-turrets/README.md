# `tacz_turrets` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `tacz_turrets`
- **Version**: `4.7.0`
- **JAR**: `tacz_turrets-neoforge-4.7.0-26.4.jar` (`762122` B, SHA-256 `98FF3A1AC8222230ADDD0ED6F10338DA00AEA80B0F74F837EBCD49EB1FD9BF82`)
- **Owning Suite**: `TaCZ-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# tacz-turrets — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port Patch

## Metadata
- **Slug**: `tacz-turrets`
- **Mod ID / Version**: `tacz_turrets` `4.7.0`
- **Upstream repository**: `https://github.com/Entropy159/TACZ-Turrets`
- **Base commit**: `8c97b0107c2f3d4c3be5d96216ce5a98a884dc0b` (`v4.7.0`, `main`)
- **License**: `MIT` (from upstream `LICENSE`, Copyright (c) 2026 Entropy159)
- **Target**: Minecraft `26.4` (`[26.4,26.5)`), NeoForge `26.4.0.32-beta` (`[26.4,)`), ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25` (Vulkan native; 0 OpenGL/GLFW/`GlStateManager`/Fabric references)
- **Dependencies**:
  - Required: `tacz` (`[1.2.0,)`), `smartbrainlib` (`[2.0.0,)`), `geckolib` (`[5.0,)`)
  - Optional: `ftbteams` (`[0,)`), `openpartiesandclaims` (`[0,)`); compile-only compat: `create` / `catnip` / `flywheel`, `jei`
  - Build parameter: pass `-PpackModsDir=<pack_mods_dir>` or set `OALGO_MODS_DIR` pointing at the MC 26.4 pack dependency jars (automatically extracts TaCZ's nested `simplebedrockmodel` JarJar into `build/tacz-jarjar/`).
- **Built jar**: `tacz_turrets-neoforge-4.7.0-26.4.jar` (`760070` bytes, SHA-256 `77fca661827d6bd271f9224ed23b4b8425e463a4111cba98e45525d2df9bba0f`)
- **`check_jar.py`**: `97 classes, max major 69, 542 entries` -> `OK`

## Summary of Changes
- Collapsed the multi-version Stonecutter (`forge` 1.20.1 + `neoforge` 1.21.1) build into a single plain NeoForge ModDevGradle `2.0.150` / Gradle `9.9.4` / Java `25` project (`build.gradle`, `settings.gradle`, `gradle.properties`, `gradle/wrapper/gradle-wrapper.properties`, `META-INF/neoforge.mods.toml`, `pack.mcmeta` `104..129`, `mixins.tacz_turrets.json` `JAVA_25`).
- Stripped all Stonecutter directives for the NeoForge branch and removed Forge-only `RecruitsCompat.java` and `META-INF/mods.toml`.
- Renamed `ResourceLocation` -> `Identifier`, `Mth.clamp` -> `Math.clamp`, `ModConfig.Type.SERVER/COMMON` -> `SYNCED/LOCAL`, `EventBusSubscriber.Bus.MOD` removed, `GameRules.RULE_SHOWDEATHMESSAGES` -> `SHOW_DEATH_MESSAGES`, `EntitySpawnReason`, `ValueInput`/`ValueOutput` + `ItemStack.OPTIONAL_CODEC`, `SavedDataType` + `Codec` (`TurretAllies`, `PlacedTurrets`), `AddServerReloadListenersEvent`/`AddClientReloadListenersEvent`, `SimpleJsonResourceReloadListener<JsonElement>` (`ExtraCodecs.JSON`, `FileToIdConverter`), `Item.Properties.setId`, `EntityType.Builder.build(ResourceKey)`, `NameAndId`, `Permissions.COMMANDS_GAMEMASTER`, `hurtServer`, `isInvulnerableTo(ServerLevel, DamageSource)`, `knockback(..., DamageSource, float, boolean)`, `sendOverlayMessage`, `ItemTags.AXES`, `hand.asEquipmentSlot()`, `SoundEvents.AXE_SCRAPE.value()`, `ClientPacketDistributor.sendToServer`, `Slot.Section`, `IMenuProviderExtension#writeClientSideData`, `StandardLookControl`, `EntityDataSerializers.STRING`, `BuiltInRegistries.*.getValue`, `Item.getDefaultInstance().getHoverName()`, `BlockSoundSets.METAL`, `SpawnEggItem` with `DataComponents.ENTITY_DATA`, `DependentDeferredRegister.EntityRenderers`/`MenuScreen`, `ConditionalItemModelProperty` (`tacz_turrets:pressed`).
- Ported inventory & energy capabilities to NeoForge 26.4 Transfer API (`TurretItemHandler extends ItemStacksResourceHandler`, `TurretEnergyStorage extends SimpleEnergyHandler`, `Capabilities.Item.BLOCK/ENTITY`, `Capabilities.Energy.BLOCK/ENTITY`).
- Ported SmartBrainLib 1.x -> 2.0.3 (`SmartBrainBuilder` methods `getAlwaysRunningBehaviours` / `getIdleBehaviours` / `getFightingBehaviours` / `getSensors(self)`, `BrainUtil`, `MemoryTest`, `ExactPositionTracker`, reversed `PredicateSensor.setPredicate` args, explicit `Brain.tick(level, this)` in `TurretEntity.customServerAiStep`).
- Ported GeckoLib 4.x -> 5.6-alpha-1 (`com.geckolib.*`, `TurretModel` using `DataTicket` state transfer, `TurretRenderer extends GeoEntityRenderer<TurretEntity, RenderState>`, `TurretPaintLayer` and `TurretGlowLayer` using `submitCustomGeometry` + `CuboidGeoBone` + `TurretDynamicTextures` Vulkan `TextureProvider<TextureContents, TextureResources>` + `RenderTypes.entityCutout`/`entityTranslucentEmissive`, `TurretItemRenderer extends GeoItemRenderer<TurretItem>` wired via dist-safe `GeoRenderProvider` factory).
- Ported UI & client rendering to MC 26.4 Vulkan (`GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, `PlayerFaceExtractor`, `Matrix3x2fStack`, `MouseButtonEvent`, `SubmitCustomGeometryEvent` + `simplebedrockmodel` `MultiBufferSource.wrapping`, `HumanoidRenderState` item stacks, `AnimationTickHolder.getRenderTime()`).
- Fixed all 13 remaining mixin targets (`AmmoCheckMixin`, `BulletProtectionMixin`, `ChunkGeneratorMixin`, `CreativeModeTabsAccessor`, `DeathMessageMixin`, `FireRateMixin`, `InaccuracyMixin`, `ReloadSpeedMixin`, `ShootSoundMixin`, `StructureStartMixin`, `TurretWorkbenchBlockMixin`, `GunSmithTableScreenMixin`, `HumanoidModelMixin`) and verified them against MC 26.4 / TaCZ 26.4 bytecode.
- Migrated resources & data: expanded `${loader}`/`${version}`/`${license}`/`${authors}` placeholders in `gunpack_info.json` and `models/item/*.json`, removed legacy `overrides` from `laser_designator.json`, generated 32 `assets/tacz_turrets/items/*.json` definitions (with `tacz_turrets:pressed` condition for `laser_designator`), removed duplicate 1.20.1 `data/tacz_turrets/{recipes,loot_tables,tags/entity_types}/`, migrated 41 `tacz:gun_smith_table_crafting` recipes and `turret_workbench.json` (`minecraft:crafting_shaped`) to MC 26.4 flat string `Ingredient` format (`minecraft:custom_data` object component).

## Deferred / Removed Items
- `BlockModelShaperMixin` (custom breaking/step particle override for turret workbenches): removed because MC 26.4 replaced `BlockModelShaper.getTexture(BlockState, Level, BlockPos)` with position-less `BlockStateModelSet.getParticleMaterial(BlockState)`. Turret workbenches fall back to TaCZ's default gunsmith table particle sprite.
- `RecruitsCompat.java`: removed (strictly Forge-only upstream, never enabled on NeoForge).
- `TurretRenderer` laser bone transform uses the model render matrix + bone pivot rather than legacy GeckoLib 4 `getLocalSpaceMatrix()`.
- `TurretPaintLayer` maps the 16 `DyeColor` values to vanilla diffuse RGB values and reads `DataComponents.DYE` / banner item IDs because `DyeItem.getDyeColor()` and `DyeColor.getTextureDiffuseColor()` were removed in MC 26.4.
- **Note**: Binary `gradle/wrapper/gradle-wrapper.jar` is excluded from this text patch; use Gradle `9.9.4` when rebuilding from source.

## Testing
- **Build & structural verification**: `./gradlew build --no-daemon` (via `gradle_gate.py`) -> `BUILD SUCCESSFUL`; `check_jar.py` -> `OK`.
- **Mixin target check**: all 13 active mixin targets verified against MC 26.4 and TaCZ 26.4 bytecode via `javap`.
- **Not tested in game.**
