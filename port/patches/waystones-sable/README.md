# waystones-sable (MC 26.4 Port)

- **Output JAR**: `out/jars/waystonessable-2.0.0-SNAPSHOT.jar`
- **Size**: `130,723` bytes
- **Classes**: `67` (`max_major=69`, `--release 25`)
- **SHA-256**: `FF82AF95F6739EBA170F95777B8C0962ECBAB07594982027FAA60701682B01BA`

## Summary of Changes
- Ported from MC 1.21.1 to MC 26.4 / NeoForge 26.4.0.32-beta / Sable 2.0.7 / Waystones (`Balm-Suite-26.4.jar`) / Create 6.0.11 / Java 25 (major 69).
- Extracted nested `shogi-api-26.4.0.1.jar` and `kuma-api-neoforge-26.4.0.3.jar` from `Balm-Suite-26.4.jar` into `work/mek-aero-waystones-sable/libs/` for `compileOnly`.
- Updated `waystonessable.mixins.json` to `JAVA_25` and audited all Sable/MC mixin targets (`HoldingSubLevel`, `SubLevelHoldingChunk`, `SubLevelHoldingChunkMap`, `SubLevelTrackingSystem`, `SubLevelAssemblyHelper`, `MinecraftServer`) via `javap`.
- Migrated MC 26.4 APIs: `ResourceLocation` -> `Identifier`, `package-info.java` removed deleted `net.minecraft.{Fields,Methods}ReturnNonnullByDefault`, `ChunkPos` record (`containing`, `x()`, `z()`, `pack()`), `ResourceKey.identifier()`, `Vec3.atCenterOf`, `Entity.isLocalInstanceAuthoritative`/`snapTo`/`moveOrInterpolateTo`, `FriendlyByteBuf.write/readIdentifier` & 3-double `Vec3`, `CompoundTag` `*Or`/`keySet()`/`putString`/`getStringOr` UUIDs, `SavedDataType` + `CompoundTag.CODEC.xmap` + `saveAndJoin()`.
- Migrated Waystones 26.4 APIs: `WaystoneManagerImpl` -> `SavedDataWaystonesStore`/`WaystonesAPI.getAllWaystones`, `Balm.getEvents().onEvent(...)` -> `Event.EVENT.register(...)`, `WaystoneInitialized/Updated/RemovedEvent.waystone()`, `WaystoneTeleportEvent.Pre` -> `Before`, `WaystoneKinds.TWINBOUND_FEATHER`/`WARP_PLATE`, `getWaystoneKind()`, `ModItems.returnScroll.asItem()`, `WaystonesConfig.getActive().rules.transportPets`.
- Migrated `SubLevelTeleportHandler.startTeleport` to cancel and re-dispatch via `WaystonesAPI.createDefaultTeleportContext` + `tryTeleportAsync` (with `ThreadLocal` + `PlayerTeleportTarget` recursion guards) since `WaystoneTeleportContextImpl.targetWaystone` is final in Waystones 26.4.
- Updated `SubLevelDistanceRequirements` to a clean no-op log because Waystones 26.4 replaced `ConditionResolver`/`VariableResolver`/`RequirementRegistry` with Shogi rules; dropped legacy `WarpRequirement` wrapper in `PlayerTeleportTarget`.
- Updated `META-INF/neoforge.mods.toml` and added `pack.mcmeta` (`[104,0]..[129,0]`).

## Verification
- `verify_jar.py`: 0 errors, 0 warnings, 0 GL/GLFW/GlStateManager calls, 0 non-sable/veil/aeronautics/simulated/offroad link errors.
