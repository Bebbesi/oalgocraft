# Create: Quarry (`create_quarry`) — MC 26.4 Port

- **Upstream**: `create_quarry-1.1.0.jar` (MC 1.21.1 / NeoForge / GeckoLib 4.9.2)
- **Output JAR**: `out/jars/create_quarry-1.1.0-mc26.4.jar`
- **SHA-256**: `787C011B4FDFE399B6865465C3E518210A1DA3DCD80CC0C8966F9E5366D599F6`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / GeckoLib `5.6-alpha-1` / Java 25 (major `69`)
- **Dependencies**: `neoforge`, `minecraft`, `create`, `geckolib` (`[5.0,)`)
- **Verification**: `verify_jar.py` PASS (`44 classes, max_major=69, errors=0, warnings=0, 44 changed classes, 0 new problems`)

## Key Migration Changes
1. **Metadata & Dependencies**: Updated `gradle.properties` and `META-INF/neoforge.mods.toml` (`modId="create_quarry"`, `version="1.1.0-mc26.4"`, `displayName="Create: Quarry"`, `geckolib` `[5.0,)`). Added `compileOnly name: 'GeckoLib-Suite-26.4'`.
2. **GeckoLib 4 -> GeckoLib 5.6 Migration**:
   - Relocated all imports from `software.bernie.geckolib.*` to `com.geckolib.*`.
   - Migrated `QuarryGeoModel`, `QuarryStakeGeoModel`, `QuarryStakeItemGeoModel` to render-state `GeoModel` API (`GeoRenderState`, `DataTicket<Boolean> IS_ACTIVE` for active/sleeping quarry texture swap).
   - Migrated `QuarryGeoRenderer` and `QuarryStakeGeoRenderer` to `GeoBlockRenderer<T, BlockEntityRenderState>`.
   - Migrated `QuarryStakeItem` to `GeoItem#createGeoRenderer(Consumer<GeoRenderProvider>)` and updated `assets/create_quarry/items/quarry_stake.json` to `"type": "minecraft:special"` + `"geckolib:geckolib"`.
   - Relocated model & animation assets to GeckoLib 5 paths (`assets/create_quarry/geckolib/models/*.geo.json`, `assets/create_quarry/geckolib/animations/*.animation.json`).
   - Replaced removed `EntityRenderersEvent.RegisterRenderers` with NeoForge 26.4 `DependentDeferredRegister.createBlockEntityRenderers("create_quarry")` wired in `CreateQuarryClient`.
3. **MC 26.4 / NeoForge 26.4 APIs**:
   - `ModBlocks` & `ModItems`: Added `.setId(ResourceKey)` to all blocks/items; `BlockSoundSet` -> `BlockSoundSets`, `noCollission()` -> `noCollision()`.
   - `ModBlockEntities`: Replaced removed `BlockEntityType.Builder.of(...)` with `new BlockEntityType<>(...)`.
   - `QuarryTransferHelper`: Migrated legacy `IItemHandler`/`IFluidHandler` to NeoForge 26.4 `ResourceHandler<ItemResource>`/`ResourceHandler<FluidResource>` + `Transaction.openRoot()`.
   - `QuarryChunkLoader`: Migrated to `TicketType.FORCED`, `addTicketWithRadius`/`removeTicketWithRadius`, `ChunkPos.containing(BlockPos)`.
   - `ReplacementMappingReloadListener` & `CreateQuarry`: Migrated to `SimpleJsonResourceReloadListener<JsonElement>` (`ExtraCodecs.JSON`, `FileToIdConverter`), `AddServerReloadListenersEvent`, `ModConfig.Type.LOCAL`.
   - `QuarryBlock` & `QuarryStakeBlock`: Removed obsolete `CODEC`, `RenderShape.ENTITYBLOCK_ANIMATED` -> `RenderShape.INVISIBLE`, `BreakBlockEvent`, `GameRules.BLOCK_DROPS`, `placeItemBackInInventory(..., Prediction.PREDICTED)`, `spawnAfterBreak(..., player)`, `affectNeighborsAfterRemoval`, `TRY_WITH_EMPTY_HAND`.
   - `QuarryBlockEntity`, `QuarryStakeBlockEntity`, `OreScanner`, `QuarryArea`, `QuarryAreaVisualizer`, `ReplacementBlockResolver`: `getMinY()`, `Math.clamp`, `CompoundTag` `Optional` getters (`getIntOr`/`getBooleanOr`/`getLongOr`/`getFloatOr`/`getStringOr`), `.identifier()`, packed int RGB `DustParticleOptions`, `BuiltInRegistries.BLOCK.getValue(...)`.
   - `QuarryClientEvents`, `QuarryStakeLinkHandler`, `QuarryStakeLinkPacket`, `QuarryScenes`: Relocated `Outliner`/`Pointing`/`ParticleEmitter`, `ClientPacketDistributor.sendToServer`, `player.sendOverlayMessage`, `player.swing(hand, SwingAnimation.DEFAULT, true)`, `SoundEvents.AMETHYST_BLOCK_CHIME`, `ponderScene.getLevel().setBounds(...)`.

## Caveats
- `QuarryGeoRenderer` no longer calls Create's legacy `FilteringRenderer.renderOnBlockEntity` directly inside `GeoBlockRenderer.render(...)` (GeckoLib 5 uses extract/submit `BlockEntityRenderState`). Filter slot interaction still works normally on right-click.
