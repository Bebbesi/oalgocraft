# create-ender-transmission (MC 26.4 Port)

- **Mod ID**: `createendertransmission`
- **Version**: `2.1.1-mc26.4`
- **Target Stack**: Minecraft 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 (`Create-Suite-26.4.jar`) / Java 25 (`--release 25`, bytecode major 69) / Vulkan
- **Verification**: `verify_jar.py` PASS (30 classes, max_major=69, errors=0, warnings=0, `check_jar_links.py` 0 new problems)

## Key Porting Changes
- Updated `pack.mcmeta` (`min_format: 104, max_format: 129`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.0,)"`).
- Flattened all 4 recipe JSONs (`chunk_loader`, `energy_transmitter`, `fluid_transmitter`, `item_transmitter`) from legacy object keys to MC 26.4 flat strings.
- Added `assets/createendertransmission/items/*.json` for all 4 block items.
- Replaced legacy `INBTSerializable<CompoundTag>` with lightweight `SerializableInv` interface.
- `MatterTransmitterNetwork.java`: migrated `ItemStackHandler` -> `CreateItemStackHandler`, added `clearAll()` leak cleanup.
- `MatterWorldSavedData.java`: migrated to MC 26.4 `SavedDataType(Identifier, Supplier, CompoundTag.CODEC.xmap(...))` with `WeakReference<MinecraftServer>` cleared on `ServerStoppedEvent` (zero `RegistryAccess`/server leak).
- `EnergyNetwork.java`: added `clearAll()` called on `ServerStoppedEvent` (zero cross-world `BlockEntity`/`Level` leak).
- `ItemTransmitterInventoryHandler.java` / `ItemTransmitterBlockEntity.java`: migrated to `ResourceHandler<ItemResource>` delegating to `CreateItemStackHandler`.
- `FluidTransmitterInventoryHandler.java` / `FluidTransmitterBlockEntity.java`: migrated to `ResourceHandler<FluidResource>` delegating to `SerializableSmartFluidTank` (`SmartFluidTank` -> `CreateFluidTank`).
- `LoaderBlock.java` / `LoaderBlockEntity.java` / `EnergyTransmitterBlock.java` / `FluidTransmitterBlock.java` / `ItemTransmitterBlock.java`: `onRemove` -> `affectNeighborsAfterRemoval`, `ItemInteractionResult` -> `InteractionResult`, `isClientSide` -> `isClientSide()`, `ChunkPos(BlockPos)` -> `pos.getX() >> 4` / `pos.getZ() >> 4`, moved screen opening into client-only `ClientScreenOpener` to prevent dedicated server `NoClassDefFoundError`.
- `TransmitterScreen.java`: `CreateAbstractSimiScreen`, `GuiGraphicsExtractor` with **`0xFF6B3802`** opaque text alpha, `ClientPacketDistributor.sendToServer(...)`.
- `ConfigureTransmitterPacket.java` / `TransmissionPackets.java`: clean NeoForge `CustomPacketPayload` + `RegisterPayloadHandlersEvent` registration.
- `TransmissionBlocks.java` / `TransmissionTab.java` / `CreateEnderTransmission.java`: removed client-only `addLayer`/`ItemRenderer` references, `ModConfig.Type.COMMON` -> `LOCAL`, `Capabilities.{Item,Fluid}.BLOCK`, scoped `@EventBusSubscriber(modid = MOD_ID)`.
