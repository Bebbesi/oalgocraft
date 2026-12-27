# create-photomovement — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `createphotomovement` (`Create Photomovement`)
- **Version**: `0.4.0-mc26.4`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Java 25 (`--release 25`, class major `69`) / Vulkan
- **Source**: Merged `sources/create-photomovement/repo/common` + `neoforge/1211` (excluded `gametest/`).

## Key Changes
1. **Create 6.0.11 / Catnip / Ponder APIs**:
   - Remapped `net.createmod.catnip.*` -> `.api.*`, `ConfigBase` -> `com.simibubi.create.infrastructure.config.ConfigBase`, `CachedBuffers`/`CreateSuperByteBuffer`/`MultiBufferSource` -> `com.simibubi.create.foundation.render.*`, `Ponder*` -> `net.createmod.ponder.api.client.*`.
   - `SolarSailBlock.java`: `PlacementHelpers.register(new PlacementHelper())` returning `IPlacementHelper`, `.placeInLevel(...)`, `DyeColor.getColor(stack)`, `world.getRandom()`, 4-arg `getCloneItemStack`, 5-arg `fallOn(double)`, 5-arg `bounceOn`.
   - `SolarSailScenes.java`: `Items.BLUE_DYE` -> `Items.DYE.blue()`.
   - `SolarGeneratorRenderer.java` / `HorizontalSolarGeneratorRenderer.java`: `CreateSuperByteBuffer`, `MultiBufferSource`, `RenderTypes.solidMovingBlock()`.
2. **MC 26.4 & NeoForge 26.4**:
   - `AllBlocks.java`: `BlockSoundSets`, `.setId(ResourceKey.create(Registries.BLOCK, id))` on every block.
   - `AllItems.java`: `registerSimpleBlockItem` (IDs guaranteed).
   - `AllBlockEntityTypes.java`: `new BlockEntityType<>(...)`.
   - `CreatePhotomovementClient.java`: `@Mod(dist = Dist.CLIENT)` + `net.neoforged.neoforge.client.registries.DependentDeferredRegister.createBlockEntityRenderers` (`registerRenderer`).
   - `PMConfigs.java`: `ModConfig.Type.SYNCED`, removed obsolete `bus = EventBusSubscriber.Bus.MOD`.
   - Block entities: `level.isClientSide()`, `level.getOverworldClockTime()`, `state.getLightDampening()`, `CompoundTag.getFloatOr/getIntOr/getBooleanOr` with defaults.
3. **Resources**:
   - Normalized `pack.mcmeta` (`[104,0]..[129,0]`), `neoforge.mods.toml`, 171 flattened recipes, 101 generated `assets/createphotomovement/items/*.json`.
4. **Hygiene**:
   - Zero mixins, zero OpenGL/GLFW/`GlStateManager`, zero `ClientLevel` leaks.
