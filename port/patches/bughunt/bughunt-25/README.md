# `bughunt-25` — Global Network Payload, StreamCodec, DataComponent, SavedData (ValueInput/ValueOutput) & Static Memory-Leak Audit (All 31 Suites)

## Scope & Methodology
- **Audit Host**: `<worker-host>` (`<worker-host>@<lan-ip>`, 4-core parallel native .NET 4.8 C# bytecode scanners; scratch directory `<local-path>` cleaned after completion).
- **Coverage**: All **31 fused suites** in `out/suites/*.jar` (**74,256 `.class` files**, 1,182.5 MB total), cross-referenced against ground-truth **Minecraft 26.4** (`minecraft_26.4_client.jar`) and **NeoForge 26.4.0.32-beta** (`neoforge-26.4.0.32-beta-universal.jar`) bytecode.
- **Staged Output**: **55 root-cause `.class` patches** across **30 target JARs** spanning **11 suites**, written strictly under `out/patches/bughunt/bughunt-25/` with [`patch_manifest.json`](./patch_manifest.json).

---

## Summary of Findings & Fixes Staged

### 1. Missing Clientbound Payload Handlers (`network_clientbound_handler` — 11 classes / 11 JARs)
In NeoForge 26.4 (`PayloadRegistrar`), the 3-argument overloads `playBidirectional(Type, StreamCodec, IPayloadHandler)` and `commonBidirectional(Type, StreamCodec, IPayloadHandler)` pass `clientHandler = null` (unlike NeoForge 1.21.1 where a single handler served both sides). Without a separate `RegisterClientPayloadHandlersEvent` registration, clientbound dispatch is silently dropped/broken.
- **Fixed (11 mods)**: Upgraded 3-arg calls to 4-arg `(type, codec, handler, handler)` via `DUP` + 4-arg descriptor:
  - `Corgilib-NeoForge-26.4-9.0.0.1.jar` (`Biomes-R5-Suite`): `dev/corgitaco/corgilib/neoforge/network/NeoForgeNetworkHandler` (`playBidirectional`)
  - `Darkhax-Suite-26.4.jar` (Bookshelf): `net/darkhax/bookshelf/neoforge/impl/network/NeoForgeNetworkHandler` (`commonBidirectional`)
  - 9 MCreator mods (`CreateSimulatedAdditionsMod`, `CreatepolymerMod`, `CreateRusticStructuresMod`, `CreateUltimateFactoryMod`, `CreateStructuresOverhaulMod`, `CreateEasyStructuresMod`, `SABMod`, `CreateRealWaterWheelMod`, `AquaculturedelightMod`)
- **Verified Clean**: `0` unsubscribed `Register[Client]PayloadHandlersEvent` listeners across all 74,256 classes.

### 2. StreamCodec & DataComponent Audit (`datacomponent_*` — 2 classes / 2 JARs)
Audited all **119 `StreamCodec.unit`** call sites and all **786 `DataComponentType<T>`** fields across all 31 suites:
- **`refurbished_furniture-neoforge-1.0.27+26.4.jar` (`RefurbishedFurniture-Suite`)** — `PaletteImage`: Value class backing `ModDataComponents.PALETTE_IMAGE` lacked `equals(Object)` and `hashCode()`, breaking MC 26.4 `DataComponentMap` equality, item stacking, and network sync delta detection. Added value `equals` + allocation-free `hashCode` comparing `id`, `width`, `height`, and `bits`.
- **`extradelight-neoforge-26.4-26.4-2.7.2.jar` (`FarmersDelight-Suite`)** — `ExtraDelightComponents.CHILL`: Omitted `.networkSynchronized(ChillComponent.STREAM_CODEC)`, forcing slow NBT `Codec` round-trips over the wire instead of the existing native `int` `StreamCodec`. Chained `.networkSynchronized(ChillComponent.STREAM_CODEC)`.
- **Verified Clean**: `0` crashing `StreamCodec.unit` calls on stateful or externally-instantiated non-`equals` payloads; `FTBQCodecs.LONG_LONG_MAP_CODEC` / `LONG_INT_MAP_CODEC` verified safe (Json5 compressed map ops only).

### 3. MC 26.4 `BlockEntity.getUpdateTag(HolderGetter$Provider)` Sync Bridges (`mc26_4_getUpdateTag_bridge` — 27 classes / 10 JARs, covering 29 BlockEntities)
MC 26.4 changed `BlockEntity.getUpdateTag` from `HolderLookup$Provider` to `HolderGetter$Provider`. Legacy `getUpdateTag(HolderLookup$Provider)` overrides were silently never called during chunk/BE sync (returning empty `CompoundTag`). Added a `getUpdateTag(HolderGetter$Provider)` override bridging `if (p instanceof HolderLookup$Provider lp) return this.getUpdateTag(lp); else return super.getUpdateTag(p);` on:
- **`create_flight_control-0.8.4-beta-mc26.4.jar`** (8 classes, 9 BEs incl. `SmartVectorIonThrusterBlockEntity`): `AerodynamicTrailCreatorBlockEntity`, `AttitudeDisplayBlockEntity`, `CreativeFlightControlComputerBlockEntity`, `FlightControlRedstoneProxyBlockEntity`, `ForwardIndicatorBlockEntity`, `HudProjectorBlockEntity`, `SmartVectorThrusterBlockEntity`, `DeviceBE`
- **`create_radar-5.1.3-mc26.4.jar`**: `NetworkFiltererBlockEntity`
- **`create_simulated_additions-0.2.3.jar`** (4 classes): `CKBGI2EngineBlockEntity`, `CKBGMidDriveEngineBlockEntity`, `CKBGV4EngineBlockEntity`, `CKBRedstoneComputatorBlockEntity`
- **`create_aeronautics_automated_logistics-26.4-0.7.0.jar`** (4 classes, 5 BEs incl. `AdvancedTransponderBlockEntity`): `ShipTransponderBlockEntity`, `AirshipStationBlockEntity`, `DriveModuleBlockEntity`, `LogisticsTerminalBlockEntity`
- **`galosphere-neoforge-26.4-26.4-1.4.2.jar`**: `ShadowFrameBlockEntity`
- **`struts-1.3.1-mc26.4.jar`**: `StrutBlockEntity`
- **`solarpunk-2.2.1-mc26.4.jar`**: `net/succ/offbyonelib/wire/WireNodeBlockEntity`
- **`hearthandharvest-neoforge-26.4-26.4-1.5.0.jar`**: `HHSyncedBlockEntity` (fixes all Hearth & Harvest synced BEs)
- **`farmerspizzeria-1.3.0-mc26.4.jar`** (4 classes): `BasilBlockEntity`, `Basil2BlockEntity`, `Basil3BlockEntity`, `Basil4BlockEntity`
- **`brewinandchewin-neoforge-26.4-26.4-4.5.0.jar`** (2 classes): `AgingCaskBlockEntity`, `KegBlockEntity` (fixes missing `"Temperature"` sync from parent `SyncedBlockEntity`)

### 4. Unguarded `ValueInput` `Optional.get()`/`orElseThrow()` Crash Guards (`valueinput_optional_guard` — 3 classes / 3 JARs)
- **`FTB-Suite-26.4.jar`** (`DetectorBlockEntity.loadAdditional`): Replaced `input.getString("Object").orElseThrow()` with `input.getStringOr("Object", "")`.
- **`AE2-Suite-26.4.jar`** (`IExperienceHandler.lambda$deserialize$1`): Replaced 5 unguarded `getInt`/`getLong(...).orElseThrow()` calls (`slot`, `capacity`, `amount`, `max_extract`, `max_insert`) with `getIntOr(..., 0)` / `getLongOr(..., 0L)`.
- **`QoL-Bundle-26.4.jar`** (`Guard.readAdditionalSaveData`): Replaced unguarded `input.read("equipment", EntityEquipment.CODEC).get()` with null/empty-safe `oalgo$applyEquipmentSlot(Optional, EquipmentSlot)`.

### 5. Static World/Entity/RecipeManager Memory Leaks (`static_memory_leak` — 12 classes / 9 JARs)
- **`powergrid-0.6.2-mc26.4.jar`**: `JunctionWireEndpoint.JUNCTION_NODES` (`HashMap<Level, WorldEntry>`) never evicted unloaded worlds; added `oalgo$unloadWorld(Level)` and wired it into `GlobalElectricNetworks.unloadWorld(ServerLevel)`.
- **`crowns-26.4-2.2.5.jar`**: `PhysicsSaveManager.reset()` forgot to clear static `serverInstance`; added `serverInstance = null`.
- **`productivebees-26.4-13.13.0.jar`**: `AmberBlockEntity.cachedEntities` and `JarBlockItemRenderer.beeEntities` strongly pinned `Entity -> ClientLevel` across disconnects/reloads; added `WeakReference<Level>` invalidation + size caps (`256` / `512`).
- **`AE2-Suite-26.4.jar`**: `LightningAssemblyRecipeService` & `LightningSimulationRecipeService` (`cachedRecipeManager` + `sortedRecipeCache`) migrated to `WeakHashMap<RecipeManager, Object[]>`; `WorkbenchUpgradeRecipeEvents.oalgo$lastPatchedManager` converted to `WeakReference<RecipeManager>`.
- **`Immersive-Vehicles-26.4-24.0.0.jar`**: `InterfaceEventsEntityRendering.mcPlayer` was written and immediately read back in `onIVCameraSetup` and never cleared, pinning `LocalPlayer + ClientLevel`; removed redundant `PUTSTATIC`/`GETSTATIC`.
- **`create_radar-5.1.3-mc26.4.jar`**: `MonitorInputHandler` (`lastHoveredAradLevel`, `lastHoveredAradMonitor`) converted to `WeakReference`.
- **`create_flight_control-0.8.4-beta-mc26.4.jar`**: `FireControlCameraCompat` (`cachedLevel`, `cachedVehicle`, `cachedMouseController`) converted to `WeakReference`.
- **`neruina-3.3.5+26.4-neoforge.jar`**: `PersitanceHandler.level` (`ServerLevel`) converted to `WeakReference<ServerLevel>`.

---

## Verification
- **`javap -v -p` (`55/55 PASS`)**: All 55 `.class` files disassemble cleanly with `major version: 69` (`<= 69`) and `0` references to `org/lwjgl/opengl`, `org/lwjgl/opengles`, `org/lwjgl/glfw`, `GlStateManager`, or `blaze3d/opengl`.
- **OW2 ASM 9.11 `CheckClassAdapter.verify` + HotSpot JDK 25 `java -Xverify:all` (`55/55 PASS`)**: All 55 classes loaded from `out/patches/bughunt/bughunt-25/` against the full 1,454-JAR runtime classpath (all 31 suites + `Create-Suite` + MC 26.4 + NeoForge 26.4.0.32-beta + nested libs) and verified with `0` errors.
- **Live JVM 25 Runtime Unit Test**: `PaletteImage.equals` & `hashCode` verified live (`PASS`).
- **Manifest Validation**: `json.load` passed on `patch_manifest.json` (`30` target JAR entries, all `target_jar` and `entries_replace` paths verified on disk).
