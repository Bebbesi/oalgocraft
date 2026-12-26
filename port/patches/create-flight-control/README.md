# create-flight-control — MC 26.4 / NeoForge 26.4.0.32-beta / Vulkan Port

- **Mod ID:** `create_flight_control`
- **Version:** `0.8.4-beta-mc26.4`
- **Upstream base:** `sources\create-flight-control\decompiled\` + 576 resources from `create_flight_control-neoforge-0.8.4-beta.jar`
- **Output JAR:** `out\jars\create_flight_control-0.8.4-beta-mc26.4.jar` (`5,573,678` B, SHA-256 `2BCA331DD60364D578F0F032EAAF271CF5B70A8756BFDF726C2C3679DE1C7BD4`)
- **Profile:** **Profile A** (requires `sable`, `create-aeronautics-bundled`, `Create-Suite-26.4.jar`, `GeckoLib-Suite-26.4.jar`; optional `CC-Suite-26.4.jar`).

## Major Port Changes (841 Java files, 3,825 → 0 compile errors)
1. **Java 25 / MC 26.4 / NeoForge 26.4.0.32-beta:**
   - `--release 25` (bytecode major `69`).
   - `ResourceLocation` → `Identifier`, `writeResourceLocation`/`readResourceLocation` → `writeIdentifier`/`readIdentifier`.
   - `ChunkPos.containing`, `x()`/`z()`, `Direction.getUnitVec3i()`, `Direction.getApproximateNearest`, `Math.clamp`, `Vec3.atCenterOf`, `level.getRandom()`, `isClientSide()`, `player.level().getServer()`.
   - `BlockSoundSets`, `EnumProperty.create(..., Direction.class)`, `DataComponents.DYED_COLOR` (`new DyedItemColor(rgb)`), `BuiltInRegistries.ITEM.getValue(...)`, `TypedEntityData`, `GameRules.registerBoolean`, `SavedDataType` + `RecordCodecBuilder`.
   - `affectNeighborsAfterRemoval`, `neighborChanged(..., Orientation, boolean)`, `bounceOn`, `appendHoverText(..., TooltipDisplay, Consumer<Component>, TooltipFlag)`, `displayClientMessage` → `sendOverlayMessage`/`sendSystemMessage`, `addParticle`.
   - `ValueOutput`/`ValueInput` bridges on 7 root BEs + `arrester/DeviceBE`; `util/CfcNbt.java` helper (`putUUID`/`hasUUID`/`getUUID`, item save/parse, `dyeRgb`).
   - **NeoForge Transfer API:** `Capabilities.{Fluid,Energy,Item}.BLOCK`, `ResourceHandler<FluidResource>`, `ResourceHandler<ItemResource>`, `EnergyHandler`, `SnapshotJournal`, `Transaction.openRoot()`.
   - Reconstructed `ThrusterLinks.toggle(...)` cleanly from bytecode comment (Vineflower decompile failure).
2. **Vulkan / SDL3 / GUI:**
   - **ZERO** `org/lwjgl/opengl/`, `org/lwjgl/glfw/`, `GlStateManager`, or `blaze3d/opengl/` hits.
   - `SmartVectorEngineDepthPrepass.java` replaced with Vulkan-safe no-op (was sole GL file); `AttitudeDisplaySubLevelWorldRenderer` Vulkan-safe no-op (no `ClientLevel` leaks).
   - `FlightRenderTypes` (`CONE_FLAME`/`HUD_PROJECTOR`) → `RenderTypes.lightning()`; `SonicBoomRenderTypes` → `RenderTypes.{entityTranslucent,debugQuads,lightning}`; `setLineWidth(1.5F)` on `RenderTypes.lines()`.
   - `GuiGraphicsExtractor`, `0xFF` alpha text literals, `GuiPipeline.TEXTURED`, 2D `Matrix3x2fStack`, `nextStratum()`, `setTooltipForNextFrame`, 5-arg `AbstractContainerScreen`, SDL3 `MouseButtonEvent` (`isLeftMouse`/`isRightMouse`) & `KeyEvent`, `bindEditBoxFilter`, `ClientPacketDistributor.sendToServer`.
   - `FlightClientNeoForge` & `arrester/client/Client` migrated to `RegisterEvent` on `ClientRegistries.{MENU_SCREEN,BLOCK_ENTITY_RENDERER,PARTICLE_PROVIDER}` with generic `regMenu(...)` helper.
3. **GeckoLib 5.6 / Create 6.0.11 / Ponder:**
   - `software.bernie.geckolib.*` → `com.geckolib.*`; `GeoModel<T>` state-based signatures, `GeoBlockRenderer<T, EngineRenderState>` (`EngineRenderState implements GeoRenderState`), `GeoItemRenderer<T>`, `GeoRenderLayer`, `SingleMeshModel` cast in `SmartVectorEngineVisual`.
   - `ConfigBase`, `LevelAttached`, `CreateSuperByteBuffer` (removed bogus `(SuperByteBuffer)` casts), `ponder.api.client.*` / `PonderUI`, `SingleQuadParticle.Layer.TRANSLUCENT`, `SubmitCustomGeometryEvent`.
4. **Mixins & Optional Compat:**
   - All 5 active mixin configs upgraded to `JAVA_25` with no stale refmap.
   - Kept `ace/flight/compat/afn/**` (zero external mod imports; used by core + 3 client screens).
   - Excluded absent optional compat (`synaxis`, `aero_com`, `toolgun`, `ControlEngineering*`, `AdjustableShapeRapierColliders`, `neoforge/compat/afn/**`, `neoforge/mixin/afn/**`), removed 4 orphan mixin JSONs (`aero_com`, `afn_menu`, `synaxis`, `toolgun`), and removed `ControlEngineeringMixinPlugin` + excluded classes from `create_flight_control.compat.mixins.json` (`40` → `31` mixins).
5. **Resources:**
   - Flattened all **31** recipes (`{"item":...}`/`{"tag":...}` → flat strings).
   - Generated **35** `assets/create_flight_control/items/*.json`.
   - Normalized `neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge = "[26.4.0-beta,)"`, `minecraft = "[26.4,26.5)"`) and `pack.mcmeta` (`[104,0]..[129,0]`).

## Caveats
- Not yet live-booted in Gate 3/4 Profile A.
- Check `FlightBlocksNeoForge.java` / `ArresterWires.java` `BLOCKS.register(...)` at Gate 3 if MC 26.4 throws `Block id not set`.
- `SmartVectorEngineDepthPrepass` and `AttitudeDisplaySubLevelWorldRenderer` are Vulkan-safe no-ops.
