# Creating Space (`creatingspace`) MC 26.4 Port

- **Target stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Java `25` (`--release 25`, bytecode major `69`) / Vulkan (`GuiPipeline.TEXTURED`, SDL3 1-based mouse buttons)
- **Mod metadata**: `mod_id=creatingspace`, `mod_name=Creating Space`, `mod_version=1.7.23-mc26.4`, `mod_group=com.rae.creatingspace`, license `MIT`
- **Built JAR**: `out/jars/creatingspace-1.7.23-mc26.4.jar` (`2,442,808` bytes, `307` classes, `max_major=69`)
- **SHA-256**: `01D75D13CDB78648614509EC9831FA69CB40DFC1DB5C7DB86B1456D112FD201E`

## Verification
```text
[PASS] creatingspace-1.7.23-mc26.4.jar: 307 classes, max_major=69, errors=0, warnings=0
[LINK] check_jar_links.py rc=0:
  307 changed classes, 0 new problems
SUMMARY: jars=1 errors=0 warnings=0
CLASSES=307 MAX_MAJOR=69 BAD_REFS=0
```
- Bytecode scan confirmed `0` references to `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, `dev/oalgocraft/port`, or `net/minecraft/client/gui/GuiGraphics`.
- Data JSON scan confirmed `0` legacy `neoforge:false`, `neoforge:item_exists`, `recipe:` advancement keys, untyped loot `min`/`max`, or `player` array predicates.
- Worldgen schema migrated: `data/creatingspace/worldgen/configured_feature/` renamed to `worldgen/feature/`, all `minecraft:*` feature `config` blocks flattened to top-level keys, and all 11 worldgen JSONs with legacy `BlockState` `{"Name", "Properties"}` converted to string `"ns:id"` or `{"id", "properties"}`.

## Key Changes
1. **Metadata & Entry Points**
   - Restored upstream metadata in `gradle.properties` and `META-INF/neoforge.mods.toml` (`MIT`, credits, logo, URLs, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.11,)`, `creatingspace.mixins.json`).
   - Removed unused offline `content/datagen/` (21 files), bogus root `src/main/java/package-info.java`, and debug helper `PrintClassInfo.java`.
   - `CreatingSpace`: migrated `DataPackRegistryEvent.NewRegistry` -> `NewDatapackRegistryEvent#worldRegistry`, `AddReloadListenerEvent` -> `AddServerReloadListenersEvent#addListener(Identifier, ...)`, wired `FluidInit.registerFluidInteractions()` into `FMLCommonSetupEvent.enqueueWork`.
   - `CreatingSpaceClient`: `@Mod(value = CreatingSpace.MODID, dist = Dist.CLIENT)`, registered `ParticleTypeInit::registerFactories` (`ClientRegistries.PARTICLE_PROVIDER`) and `DimensionEffectInit::registerDimensionSpecialEffects` (`NeoForgeClientRegistries.Keys.CUSTOM_SKYBOX_RENDERER`).
   - `DataEventHandler`: cleared static `registryAccess` on `ServerStoppedEvent` to prevent old-world `RegistryAccess$Frozen` leaks and isolated `Minecraft.getInstance()` inside `ClientRegistryAccess` behind `Env.CLIENT.isCurrent()`.
2. **Catnip, Transfer API, Fluids & Items**
   - Bulk-remapped 27 `net.createmod.catnip.*` / networking imports (`net.createmod.catnip.api.*`, `com.simibubi.create.foundation.networking.*`, `ClientNetworkHelper.INSTANCE`, `NetworkHelper.INSTANCE`), `RecipeWrapper`, `org.jspecify.annotations.*` (`NullMarked`/`Nullable`/`NonNull`), `.location()` -> `.identifier()`, `.getNormal()` -> `.getUnitVec3i()`, `EnumProperty<Direction>`, `BlockSoundSets`, `CreateFluidTank`, `CreateItemStackHandler`, `SlotItemHandler`.
   - Removed `FluidType` usages across `FluidInit`, `CryogenicTank*`, `RocketContraptionEntity`, `RocketStorageManager`, `CreativeModeTabsInit`, and `CSMassUtil#getFluidDensity(Fluid)`.
   - Stripped offline Registrate datagen lambdas (`.recipe`, `.loot`, `.blockstate`, `.model`, `customItemModel`) from `ItemInit`/`BlockInit`, restored `.build().register()` on 24 item-bearing block entries, removed `PartialModelInit` `<clinit>` leak from `ItemInit.NICKEL_SULFATE_CATALYST` (`CatalystItem`).
   - Migrated armor/spacesuit items to `ArmorMaterial`/`ArmorType`, `CreativeModeTabsInit` `.key()` + `Env.CLIENT` (no `ItemRenderer`/`FluidHandlerItemStack` in common code), `CommandsInit` (`Permissions.COMMANDS_GAMEMASTER`, `sendSystemMessage`), `CSDamageSources` (`lookupOrThrow`/`getOrThrow`), `TagsInit`, `PaintingInit`, `EntityInit`, `RecipeInit`, `PacketInit` (`"1"`), `CarverInit` (`Registries.CARVER_TYPE` + `CraterCarver.MAP_CODEC`).
3. **GUI, Rendering, Particles & JEI (Vulkan / SDL3)**
   - Replaced all `GL11`/`GL30`/`RenderSystem` stencil/texture calls in `ScheduleMakingScreen`, `GuiTexturesInit`, `Orbit`, `TallIconButton`, `VerticalDialWidget`, `InputBoxWidget`, `RocketAssembleScreen`, `EngineerTableScreen` with `GuiGraphicsExtractor`, `Matrix3x2fStack`, `GuiPipeline.TEXTURED`, `enableScissor`/`disableScissor`, `0xFF` alpha text colors, `setVisible(...)`, and SDL3 1-based mouse buttons (`click == 1` / `click == 3`).
   - Migrated `RemainingO2Overlay` to `net.neoforged.neoforge.client.gui.HudLayer` and `CSClientEvent` to `RegisterHudLayersEvent`/`VanillaHudLayers`.
   - Rewrote `CustomDimensionEffects` to implement `CustomSkyboxRenderer` (safe Vulkan fallback returning `false`), `CSRenderTypes` to `RenderTypes`, all block entity/armor/first-person renderers to Create 6.0.11 `CachedBuffers`/`CreateSuperByteBuffer`/`RenderTypes.*MovingBlock()`/`LightCoordsUtil`, `PlumeParticle`/`RocketPlumeParticleData` to `ParticleResources.SpriteParticleRegistration`, and JEI animations (`AnimatedKinetics` + `Matrix3x2fStack` + `.submit(graphics)`).
4. **Mixin Audit (`creatingspace.mixins.json`, `JAVA_25`, no refmap)**
   - `WindowResizeMixin`: retargeted `Minecraft.resizeDisplay` -> `resizeGui`; removed unused `UIRenderHelper` import and `Window` shadow.
   - `entity.EntityMixin`: unwrapped `Optional<Boolean>` from `getPersistentData().getBoolean(...)`.
   - `entity.gravity.BoatMixin`: retargeted `Boat` -> `net.minecraft.world.entity.vehicle.boat.AbstractBoat`.
   - `entity.gravity.MinecartMixin`: moved `AbstractMinecart` import to `net.minecraft.world.entity.vehicle.minecart.AbstractMinecart`.
   - `entity.gravity.LivingEntityMixin`: updated `calculateFallDamage` `@ModifyVariable` from `float` to `double`.
   - `recipe.ItemApplicationMixin`: descriptor updated to `com.simibubi.create.foundation.transfer.RecipeWrapper`.
   - `recipe.DataComponentIngredientMixin`: migrated to `componentsExhaustive()`, `itemSet().contains(stack.typeHolder())`, `components().split().added()`, `keySet()`, `floatValue()`.
   - `recipe.ProcessingRecipeParamsMixin`: replaced removed `writeCollection`/`readCollection` with `writeVarInt`/`writeUtf`/`readVarInt`/`readUtf`.
   - `recipe.SequencedAssemblyRecipeSerializerMixin`: `ByteBufCodecs.fromCodec(...)` -> `ByteBufCodecs.STRING_UTF8.apply(ByteBufCodecs.list())`.
   - Removed `fluid.FluidInteractionRegistryMixin` (unsafe `<clinit>` referencing `FluidType` and deferred fluids; moved interactions to `FMLCommonSetupEvent.enqueueWork`) and unregistered dead mixins `ContraptionMixin.java` and `RecipeApplierMixin.java`.

## Caveats
- `CustomDimensionEffects` currently implements `CustomSkyboxRenderer` returning `false` (vanilla/Vulkan sky fallback) instead of legacy GL11 textured skybox quads.
- `SPACE_FOOD` dropped removed `FoodProperties.Builder#effect(...)` (night vision effect moved to `DataComponents.CONSUMABLE` in MC 1.21.2+).
- `FuelItem#getBurnTime` no longer overrides `IItemExtension` (use NeoForge fuel data map if custom burn time is needed).
- `FluidInteractionRegistry` default lava+water cobblestone override is no longer replaced in `<clinit>`; Moon/Mars interactions register in `FMLCommonSetupEvent`.
- `data/creatingspace/worldgen/configured_carver/` retains upstream directory name; verify during live Gate 3 `RegistryDataLoader` boot.
- Build emits 53 benign deprecation/removal warnings (mostly `AllTags.commonItemTag`/`optionalTag` and `DeferredRegister.create(Registry, String)`).

## Packet and Fluid Fix (2026-12-30)
- `EngineerTableCraft`, `RocketEngineerTableSync`, `RocketAssemblePacket`: implement `SelfHandlingPayload`; before, the server threw a `ClassCastException` for each of them. `EngineerTableCraft` accepts only a single `EngineFabricationBlueprint` from the client.
- `AirLiquefierBlockEntity`, `RoomPressuriserBlockEntity`: `getFluidInvCapability(null)` returns the tank.
- Applied to `Create-Suite-26.4.jar` by `port/tools/patch_creatingspace_packets_fluid_26_4.py`.
