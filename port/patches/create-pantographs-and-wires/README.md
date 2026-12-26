# Create: Pantographs & Wires (`pantographsandwires`) — MC 26.4 Port

- **Artifact**: `out/jars/pantographsandwires-0.2.3-C6-mc26.4.jar`
- **Version**: `0.2.3-C6-mc26.4`
- **Size**: `1,393,944` bytes
- **Classes**: `313`
- **Bytecode**: Java 25 (`--release 25`, `max_major=69`)
- **SHA-256**: `8F16CEBEB1136E4F6AD7B11D02ACFAC700CCF502C071AB3374A380C68DE5AC7D`
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, DragonLib `26.4` (`Create-Suite-26.4.jar`), GeckoLib `5.6` (`GeckoLib-Suite-26.4.jar`), Sodium `0.9.4+mc26.4` (`libs/sodium-neoforge-0.9.4+mc26.4-mod.jar`, compileOnly), Vulkan/RenderPearl + SDL3
- **Verification**: `verify_jar.py` **PASS** (`errors=0, warnings=0`), `check_jar_links.py rc=0` (`313 changed classes, 0 new problems`).

## Summary of Changes

1. **Removed Architectury completely** (0 `dev.architectury.*` imports):
   - Replaced `@ExpectPlatform` in `CrossPlatform`, `DataGen`, and `PantographItem` with direct NeoForge calls / no-op stubs (resources/models/recipes/tags are pre-generated).
   - Replaced `Platform`/`Env`/`EnvExecutor` with `FMLEnvironment.getDist()` / `FMLEnvironment.isProduction()`.
   - Replaced Architectury `DeferredRegister`/`RegistrySupplier` with NeoForge `DeferredRegister`/`DeferredHolder` in `ModDataComponents` and `ModRecipes`, wired to `IEventBus` in `PantographsAndWiresNeoForge`.
   - Replaced `FuelRegistry` in `FuelItem` / `FuelBlockItem` (removed legacy `FuelValues` hook).
   - Replaced Architectury events in `ModCommonEvents` (`LevelEvent.Load`, `ServerStoppedEvent`, `BreakBlockEvent`, `PlayerInteractEvent.RightClickBlock`), `ModClientEvents` (`ClientPlayerNetworkEvent.LoggingOut`, `ClientTickEvent.Post`, `RenderHudEvent.Post`), and `WiresApi` (`LevelTickEvent.Pre`).

2. **Migrated GeckoLib 4 -> GeckoLib 5.6 (`com.geckolib.*`)**:
   - Updated `PantographBlockEntity`, `PantographBlockModel`, `PantographBlockRenderer`, `PantographItem`, and `PantographItemImpl`.
   - Removed stale nested 1.21.1 JiJ JARs (`src/main/resources/META-INF/jars/geckolib-neoforge-1.21.1-4.8.4.jar` and `mclib-20.jar`) that bundled legacy `GlStateManager` / `ResourceLocation` classes.
   - Switched `PantographBlockRenderer` to `GeoBlockRenderer<PantographBlockEntity, PantographBlockRenderer.State>` with `extractRenderState` / `submit` + `SubmitNodeCollector`.
   - Switched `MathParser.setVariable` lambdas to `ToDoubleFunction<ControllerState>` backed by `DataTicket<Double>` (`HEIGHT_PERCENTAGE_TICKET`).
   - Removed `IClientItemExtensions.getCustomRenderer()` from `PantographItemImpl`.

3. **Removed GLFW / OpenGL / Legacy Rendering**:
   - Replaced `org.lwjgl.glfw.GLFW` in `ClientWrapper` and `CantileverSettingsScreen` with `InputConstants.KEY_ESCAPE` and 4-arg `KeyEvent`.
   - Removed all `RenderSystem.*`, `Tesselator`, `BufferBuilder`, `GameRenderer`, and `Lighting` calls from `CantileverBlockRenderer`, `CantileverSettingsScreen`, `CreateDynamicWidgets`, and `ModGuiIcons`.
   - Replaced `LightTexture` -> `LightCoordsUtil`, `InventoryMenu.BLOCK_ATLAS` -> `AtlasIds.BLOCKS`, `ModelManager#getAtlas` -> `Minecraft#getAtlasManager().getAtlasOrThrow`, `RenderType.lines()` -> `RenderTypes.linesTranslucent()`, `RenderType.cutout()` -> `RenderTypes.cutoutMovingBlock()`.
   - Migrated `PoseStack#mulPose(Quaternionf)` -> `rotate`/`rotateDegrees`, `BakedModelExtension` & `RotatedBlockModel` -> MC 26.4 `BlockStateModel`/`BlockStateModelPart`/`BakedQuad` record, `BasicRotatableBlockModel`/`OxidizedBlockModel` -> `BasicMesh.fromBlock`.
   - Removed `BlockAndTintGetter` from 11 common classes (replaced with `BlockGetter`).

4. **MC 26.4 / NeoForge 26.4 / Create 6.0.11 / Catnip API Migration**:
   - Updated Catnip imports to `net.createmod.catnip.api.*`.
   - Removed `net.fabricmc.api.{EnvType,Environment}`, `com.eliotlash.mclib.*` (`MathUtils.clamp` -> `Math.clamp`).
   - Migrated `DirectionProperty` -> `EnumProperty<Direction>`, `InteractionResultHolder<ItemStack>` -> `InteractionResult`, `InteractionResult.sidedSuccess` -> `InteractionResult.SUCCESS`, `displayClientMessage` -> `sendOverlayMessage`/`sendSystemMessage`, `CompoundTag` getters to `*Or`/`getCompoundOrEmpty`/`getListOrEmpty`/`keySet`, `CreateNbtHelper` for UUIDs, `ChunkPos` record (`ChunkPos.containing`, `x()`, `z()`), `SavedDataType` in `WireGraphManager`, `ValueInput`/`ValueOutput` in `WireConnectorBlockEntity`/`MultiblockWireConnectorBlockEntity`/`CantileverBlockEntity`, `TypedEntityData` for `BLOCK_ENTITY_DATA`, `ItemStack.CODEC` with `NbtOps.INSTANCE`, `CustomRecipe` `MAP_CODEC`/`STREAM_CODEC` in `CombineWireRecipe`, 8-arg `updateShape`, 4-arg `getCloneItemStack`, 5-arg `appendHoverText`, `Inventory#getNonEquipmentItems` / 4-arg `clearOrCountMatchingItems`, `noCollision()`, `RenderShape.INVISIBLE`, `Dimension.identifier()`, `ModCreativeModeTab.MAIN_TAB_KEY`.
   - Replaced `AxeItemMixin` and `HoneycombItemMixin` with a `PlayerInteractEvent.RightClickBlock` listener using `ItemTags.AXES` / `Items.HONEYCOMB` in `ModCommonEvents`.
   - Removed unused Registrate datagen `.blockstate(...)`/`.model(...)`/`.loot(...)`/`.addLayer(...)` calls (all JSON assets/recipes/tags/loot tables are pre-generated).

5. **Mixin Audit (`pantographsandwires.mixins.json`)**:
   - `compatibilityLevel: "JAVA_25"`, no refmap.
   - **Active common (`mixins`, 9)**: `AbstractBlockStateMixin` (updated `entityInside` to 5 args), `BlockItemMixin`, `BlockPlaceContextMixin`, `BlockStateBaseMixin` (8-arg `updateShape`), `ChunkMapMixin` (`player.level()`), `ContraptionAccessor`, `HitResultTypesMixin`, `LevelMixin` (3-arg `updateNeighborsAt` / `neighborChanged` with `Orientation`), `ServerLevelMixin` (`@At("TAIL")`).
   - **Active client (`client`, 5)**: `client.CompiledSectionMixin` (retargeted to `CompiledSectionMesh#hasRenderableLayers`), `client.MinecraftMixin` (3-arg `swing`), `client.MultiPlayerGameModeMixin`, `sodium.RenderSectionManagerMixin` (moved to `client`, gated by `MixinPlugin`, verified vs Sodium `0.9.4+mc26.4`), `sodium.WorldSliceMixin` (moved to `client`, gated by `MixinPlugin`, verified vs Sodium `0.9.4+mc26.4`).
   - **Dropped (10)**: `AxeItemMixin` & `HoneycombItemMixin` (replaced by `PlayerInteractEvent.RightClickBlock`), `DimensionDataStorageAccessor` & `datafixer.ChunkSerializerMixin` (legacy 1.20->1.21 datafixers removed), `BlockGetterMixin` (interface `@Overwrite`), `client.GameRendererMixin` (`pick` removed), `client.GuiGraphicsMixin` (legacy `PoseStack`/`bufferSource`), `client.LevelRendererMixin` (`renderHitOutline` removed), `client.ParticleEngineMixin` (`destroy` removed), `client.RenderSectionMixin` (`createCompileTask` refactored).
