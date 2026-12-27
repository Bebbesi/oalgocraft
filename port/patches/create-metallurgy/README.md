# Create: Metallurgy (`createmetallurgy`) — MC 26.4 Port

- **Mod ID / Version**: `createmetallurgy` `1.0.3-mc26.4` (upstream repo `1.0.4` / jar `1.0.3-1.21.1`)
- **Target Stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / JEI `32.4.0.8` / Jade `26.4.1` / Java `25` (`--release 25`, bytecode major `69`) / Vulkan + SDL3
- **Output JAR**: `i:\Desktop\oalgo 25.12.2026\out\jars\createmetallurgy-1.0.3-mc26.4.jar`
- **Size**: `2,090,398` bytes (`259` classes)
- **SHA-256**: `F0F733E52A83B26E6E277C87D1FAB4D2C8B53C9F85D4DC347EC580B86E2D0397`
- **Verification**:
  ```
  [PASS] createmetallurgy-1.0.3-mc26.4.jar: 259 classes, max_major=69, errors=0, warnings=0
  [LINK] check_jar_links.py rc=0:
    259 changed classes, 0 new problems
  SUMMARY: jars=1 errors=0 warnings=0
  ```
- **Static Bytecode Audit**: `0` OpenGL / GLFW / `GlStateManager` / `blaze3d/opengl` / `dev.oalgocraft.port` references; `0` legacy `worldgen/configured_feature` paths; `0` `neoforge:false` or `neoforge:item_exists` conditions.

## Major Changes
1. **Metadata & Resources**:
   - Real `mod_id=createmetallurgy`, `mod_version=1.0.3-mc26.4` in `gradle.properties` and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.7,)"`, optional `jei`/`jade`).
   - `pack.mcmeta` updated to `min_format=[104,0]`, `max_format=[129,0]`.
   - Merged `src/generated/resources` + `src/main/resources` into singular data dirs (`advancement/`, `loot_table/`, `recipe/`, `tags/{block,fluid,item}/`).
   - Fixed `71` `minecraft:recipe_unlocked` advancements (`"recipe"` -> `"recipes": [...]`).
   - Flattened `562` recipe ingredient objects (`{"item":...}` / `{"tag":...}` -> string / `#tag`).
   - Normalized `153` fluid recipe ingredients (`{"type":"neoforge:single","fluid":...,"amount":...}` -> `{"ingredient":...,"amount":...}`) matching Create 6.0.11.
   - Normalized `37` loot tables (`"conditions": [{"condition":...}]` -> `"condition": {"type":...}`) matching MC 26.4 / Create 6.0.11.
   - Migrated `data/createmetallurgy/worldgen/configured_feature/wolframite_ore.json` -> `worldgen/feature/wolframite_ore.json` with flattened `config` and string `state`.
   - Generated `102` `assets/createmetallurgy/items/*.json` item definitions.
   - Cleared obsolete `RecipeProvider.getName()` access transformer entry.
2. **Excluded Optional / Datagen-Only Code**:
   - Excluded `data/**` Java datagen classes (kept `CMMetals.java` & `CMMods.java`), 7 `*Generator.java` files, and 3 `worldgen/*.java` datagen bootstrap files.
   - Excluded `compat/kubejs/` and `kubejs.plugins.txt` (`kubejs_create` absent from `KubeJS-Suite-26.4.jar`).
   - Removed optional `create_heat_js` branches in `AlloyingCategory`, `FoundryBasinCategory`, and `MeltingCategory`.
3. **MC 26.4 / NeoForge 26.4 / Create 6.0.11 / Vulkan / SDL3 Migration**:
   - Migrated `ResourceLocation` -> `Identifier`, `GuiGraphics` -> `GuiGraphicsExtractor`, `RenderType` -> `rendertype.RenderType` / Create `RenderTypes`, `PoseStack.mulPose` -> `PoseStack.rotate`, `Direction.getNormal()` -> `getUnitVec3i()`, `isClientSide` -> `isClientSide()`, `BlockSoundSets`, `ItemInteractionResult`/`InteractionResultHolder` -> `InteractionResult`, `DirectionProperty` -> `EnumProperty<Direction>`, `onRemove` -> `affectNeighborsAfterRemoval`, 8-arg `updateShape`, 6-arg `neighborChanged(Orientation)`, 4-arg `getAnalogOutputSignal`, `fallOn(double)`, `Mth.clamp` -> `Math.clamp`, `ModConfig.Type.SERVER` -> `SYNCED`, `joptsimple.internal.Strings.repeat` -> `String.repeat`.
   - Migrated Catnip/Ponder splits (`net.createmod.catnip.api.*`, `net.createmod.ponder.api.client.*`, `com.simibubi.create.foundation.networking.*`, `ConfigBase`, `RecipeWrapper`, `MultiBufferSource`, `CreateLang.CreateLangBuilder`).
   - Migrated Transfer API (`ResourceHandler<ItemResource/FluidResource>`, `Capabilities.{Item,Fluid}.{BLOCK,ITEM,ENTITY}`, `CreateFluidTank`, `CreateItemStackHandler`, `CombinedResourceHandler`, `ItemAccessFluidHandler`, `BucketResourceHandler`, `ResourceHandlerSlot`, `SnapshotJournal`, `FluidUtil`).
   - Removed `FluidType`/`TintedFluidType`/`IClientFluidTypeExtensions` in favor of `ExtendedFluidProperties` + Create `FluidRenderer` + `MoltenFluidType` static helpers.
   - Migrated `CMParticleTypes` to `ClientRegistries.PARTICLE_PROVIDER` + `RegisterEvent`.
   - Removed `org.lwjgl.glfw.GLFW` / `RenderSystem` / `GameRenderer` from `FluidKeeperRequestScreen` and `LadleFilterScreen`; migrated to `GuiPipeline.TEXTURED`, `Matrix3x2fStack`, `0xFF` alpha text colors, `InputConstants`, `MouseButtonEvent`/`KeyEvent`/`CharacterEvent`, `SDLMouse`.
   - Migrated `LadleRenderer` to render-state `EntityRenderer<LadleEntity, LadleRenderState>`; `BeltGrinderRenderer`, `FoundryMixerRenderer`, `LabelingStationRenderer`, `LightBulbRenderer`, `FaucetRenderer`, `TundishRenderer`, `CrucibleRenderer`, `CastingBlockRenderer` to `SafeBlockEntityRenderer`/`SmartBlockEntityRenderer` + Create `RenderTypes`.
   - Migrated `StandardProcessingRecipe.Serializer`, `StandardFoundryRecipe.Serializer`, `MobMeltingRecipe.Serializer`, `CastingRecipeSerializer` to `.toVanilla()`.
   - Migrated `FluidTickerInteractionHandler` and `LadleFilterItem` to `IMenuProviderExtension#writeClientSideData` (removed 2-arg `openMenu`).
   - Fixed upstream swapped BE type registrations in `CastingBasinBlockEntity` (`CASTING_BASIN`) and `CastingTableBlockEntity` (`CASTING_TABLE`).
   - Isolated client tooltip setup in `CreateMetallurgy.ClientTooltipInit` (`Dist.CLIENT`), removed `AnimationTickHolder` from common `BeltGrinderBlock`, removed `LadleFilterScreen` ref from common `LadleFilterItem`, removed `initializeClient` from `LadleItem`.
   - Scoped `@EventBusSubscriber(modid = "createmetallurgy")` on `CMConfig`, `CMCommonEvents`, `FluidTickerInteractionHandler`.
4. **Mixin Audit (`createmetallurgy.mixins.json`)**:
   - `compatibilityLevel: "JAVA_25"`, removed `refmap`.
   - Moved `LadleRendererChainConveyorMixin` and `LadleVisualChainConveyorMixin` to `"client"`.
   - Verified all 8 target classes/methods/fields against live `Create-Suite-26.4.jar` (`javap -p -s/-c`).
   - Updated `PackagerBlockEntityMixin` to `Capabilities.Item.BLOCK` + `Transaction`.
   - Updated `LadleChainConveyorBEMixin` to `LadleItem.getFluidContained`.
   - Updated `LadleRendererChainConveyorMixin` target to `CreateSuperByteBuffer;renderInto(...)` and verified `LocalVariableTable` slots.
   - Updated `LadleVisualChainConveyorMixin` to `LadleItem.getFluidContained` and verified `setupBoxVisual` bytecode.

## Caveats
- `compat/kubejs/` and `kubejs.plugins.txt` omitted (`kubejs_create` not present in MC 26.4 suite).
- `create_heat_js` optional JEI integration branches removed.
- `LabelingStationRenderer` and `BeltGrinderRenderer` omit in-world static item rendering (old `ItemRenderer.renderStatic` removed in MC 26.4); tray/belt/shaft rendering intact.
- `TundishRenderer` keeps trapezoid fluid & stream rendering; held-item tilt rendering omitted pending `ItemStackRenderState` migration.
- `LadleItem` custom fluid-overlay item renderer (`initializeClient`) removed from common class; entity & chain-conveyor ladle fluid visuals remain intact.
- `FluidKeeperRequestScreen` / `EntityIngredientRenderer` `graphics.entity(...)` transforms and `CastingFluidTank` dynamic capacity sizing should be spot-checked in-game.
- `CMBlocks` uses `CreateRegistrate.blockModel(() -> CrucibleModel::new)` supplier indirection (clean on signatures; verify on dedicated server Gate 3).
- `CMClientEvents` uses `@EventBusSubscriber(Dist.CLIENT)` (consider adding explicit `modid` if ever fused into a multi-mod JAR).
- Not yet live-booted in Gate 3/4.
