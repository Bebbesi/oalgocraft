# create-aeronautics-and-connected-fluid-vessel-compatability (`aeroconnectedfluidvessel` 1.0.0) — MC 26.4 Port

- Target: MC 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 / Sable 2.0.7 / Create-Aeronautics 1.3.2 / Java 25 (`--release 25`, class major 69) / Vulkan
- JAR: `out/jars/aeroconnectedfluidvessel-1.0.0.jar` (9 classes, `max_major=69`, `errors=0, warnings=0, 0 new link problems`)

## Key Changes
- Replaced `ResourceLocation` with `Identifier`.
- Updated `SteamVentBlockMixin`: retargeted `onRemove` -> `affectNeighborsAfterRemoval(BlockState, ServerLevel, BlockPos, boolean)` and `level.isClientSide` -> `level.isClientSide()`.
- Updated `FluidVesselBoilerDataMixin`: `tag.getInt("SimVents")` -> `tag.getIntOr("SimVents", 0)`.
- Normalized `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`), `pack.mcmeta` (`[104,0]..[129,0]`), and both mixin configs (`JAVA_25`, removed refmap).
- Verified all mixin targets (`FluidTankBlock#updateBoilerState`, CC `BoilerData#{evaluate,write,read,getEngineEfficiency}`, `SteamVentBlock#{onPlace,affectNeighborsAfterRemoval}`, `SteamVentBlockEntity#{rawSignalStrength,source,updateSignal,signalSync}`, `AeroBlocks.STEAM_VENT`) via `javap`.
