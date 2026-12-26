# Quantum Quarry Plus (`quantum_quarry`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source**: `sources/quantum-quarry-plus/decompiled_cf/` (NeoForge 1.21.1 `quantum_quarry-1.1.0.jar`; did NOT use the 1.16.5 `decompiled/` dir)
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, class major `69`), Vulkan (`GuiGraphicsExtractor` / `GuiPipeline`)
- **Output JAR**: `out/jars/quantum_quarry-1.1.0-mc26.4.jar` (92,687 bytes)
- **SHA-256**: `1E194E62879B77617C57307E0A57954994A01B140A907EF122DC864C4B2A736C`
- **Verification**: `verify_jar.py` **PASS** (`29 classes, max_major=69, errors=0, warnings=0`, `check_jar_links.py rc=0: 29 changed classes, 0 new problems`)

## Key Changes
1. **Registration, Config & Legacy Removal**:
   - `QuantumQuarry`: `ModConfig.Type.COMMON` -> `LOCAL`, removed unused `@EventBusSubscriber` inner class and `bus = Bus.MOD`.
   - `Config`: `Identifier.parse`, `BuiltInRegistries.ITEM.getValue(...)`, `@EventBusSubscriber(modid = "quantum_quarry")`, `defineListAllowEmpty(..., () -> "", ...)`.
   - `ModBlocks` / `ModItems`: `DeferredRegister.Blocks.registerBlock` (`BlockSoundSets.STONE`) and `DeferredRegister.Items.registerItem` / `registerSimpleBlockItem` (ensures MC 26.4 `Properties.setId`).
   - `BlockEntities`: `new BlockEntityType<>(...)`.
   - `DataComponents`: `DeferredRegister.createDataComponents(Registries.DATA_COMPONENT_TYPE, "quantum_quarry")`, explicit `<Set<ResourceKey<Biome>>>xmap(...)` typing.
   - `Screens`: `@Mod(value = "quantum_quarry", dist = Dist.CLIENT)` + `DependentDeferredRegister.createMenuScreens("quantum_quarry")`.
   - Removed legacy 1.21 `BiomeGlobeModel*` / `Models.java` (`BakedModel`/`ModelLoader`) and replaced with clean MC 26.4 `assets/quantum_quarry/items/*.json`.
   - Removed unused dead-code `helpers/ChunkMiner.java`, `helpers/WorldGen/*`, `procedures/RightClicked.java`, `procedures/Tick.java`.
2. **Blocks, BlockEntities & Transfer API**:
   - `MinerBlock`: `EnumProperty<Direction>`, 6-arg `neighborChanged(..., @Nullable Orientation, boolean)`, `affectNeighborsAfterRemoval`.
   - `QuarryBlock`: 1-arg `serverPlayer.openMenu(quarryEntity)`, `affectNeighborsAfterRemoval`, `sendOverlayMessage`.
   - `QuarryBlockEntity`: `IMenuProviderExtension#writeClientSideData` writing `BlockPos`, `SimpleEnergyHandler`, `WorldlyContainerWrapper`, `ValueInput`/`ValueOutput` (`ContainerHelper.saveAllItems/loadAllItems`), `getUpdateTag(HolderGetter.Provider)`, `owner` UUID persistence, live `biomeText` update.
   - `BlockCapabilities`: registered `Capabilities.Energy.BLOCK` (both `quarry` and `miner` delegating to linked core) and `Capabilities.Item.BLOCK`.
   - `FindCore`: migrated `findStorage`/`findFluidStorage`/`insertItem`/`insertFluid` to `Capabilities.Item.BLOCK` / `Capabilities.Fluid.BLOCK`, `ResourceHandler<ItemResource/FluidResource>`, `ResourceHandlerUtil.insertStacking`, and `Transaction.openRoot()`.
   - `helpers/AlternateDimension/ChunkMiner`: `Identifier`, `ServerChunkCache.addTicketWithRadius/removeTicketWithRadius`, `ChunkPos.x()/z()`, `getMinY()/getMaxY()`, `level.getBiome(samplePos)` (replaces removed `LevelChunk.getNoiseBiome`), `registryAccess().lookupOrThrow(Registries.BIOME)`.
3. **Items, Networking, Menu & Screen (Vulkan)**:
   - `BiomeMarkerItem` / `MagicSnowGlobeItem` / `SnowGlobeItem`: `Item.Properties` ctor, `InteractionResult`, 5-arg `appendHoverText(..., TooltipDisplay, Consumer<Component>, TooltipFlag)`, 4-arg `inventoryTick(..., ServerLevel, Entity, @Nullable EquipmentSlot)`, immutable `HashSet` copy when updating `VISITED_BIOMES`, `sendOverlayMessage`, `.identifier()`.
   - `packets/*` + `Network.java`: `Identifier`, `player.getInventory().getItem(i)`, main-thread `context.enqueueWork` for `ChangeModeResponse`.
   - `ScreenMenu.java`: `RegistryFriendlyByteBuf` ctor, `Slot.Section.{INPUT, INVENTORY, HOTBAR}`, fixed `this.z = pos.getZ()` (was `pos.getY()`), fixed slot 1 clear calling `setBiome(ItemStack.EMPTY)` (was `setEnchants(null)`).
   - `Screen.java`: `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED`, 1-arg `extractBackground`/`extractRenderState`/`extractLabels`, `KeyEvent` (`InputConstants.KEY_ESCAPE`), `ClientPacketDistributor.sendToServer`, `setTooltipForNextFrame` with int coords, `0xFF3C3C3C` alpha-bearing text color.
4. **Assets & Data**:
   - Converted all 4 `data/quantum_quarry/recipe/*.json` to flat string ingredients (`"item"`, `"#tag"`).
   - Removed deprecated `"seed": null` from all 3 `data/quantum_quarry/dimension/*_dimension_mock.json`.
   - Generated `assets/quantum_quarry/items/{quarry,miner,snow_globe,magic_snow_globe,biome_marker}.json`.
   - Normalized obsolete `"thirdperson"` item model display key -> `"thirdperson_righthand"`.
   - Expanded `blockstates/{miner,quarry}.json` to include `powered=false` / `powered=true` variants.
   - Wrote `META-INF/neoforge.mods.toml` (`[13,)`, `[26.4.0-beta,)`, `[26.4,26.5)`) and `pack.mcmeta` (`104`, `[84..129]`); zero BOMs / invalid JSON.
