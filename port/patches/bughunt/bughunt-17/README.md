# `bughunt-17` — Create-C1-Addons-Suite Part 1 Deep Bug Hunt, Fix & Java 25 Optimization

- **Host used for compile/verify/benchmarks:** `<worker-host>` (`<host>@<lan-ip>`, `<local-path>` 25.0.5.1, `--release 25`, scratch `<local-qa-sandbox>` cleaned)
- **Staged patches:** `84` verified `.class` files across all `9` assigned JARs (`0` deletes; `out/suites/` and `out/jars/` untouched)
- **Manifest:** `out/patches/bughunt/bughunt-17/patch_manifest.json` (`SHA-256: 4404505F7284D5664307A042BCE8B224D5A20A91EB92C2F7F732ABC047DAC806`)
- **Merge note:** `crowns-26.4-2.2.5/com/rae/crowns/content/fields/util/PhysicsSaveManager.class` is a strict superset of `bughunt-25`'s `serverInstance = null` memory-leak fix in `reset()` (apply `bughunt-17`'s version).

## Summary by Mod

1. **`crowns-26.4-2.2.5.jar`** (`Create-C1-Addons-Suite-26.4.jar`, `18` classes):
   - **#1759 500–4103ms section init ticks fixed:** Eliminated blocking `ServerLevel.getChunk()` calls from `Physics-Thread` (which blocked on `ServerChunkCache`'s main-thread `CompletableFuture.join()` 4x per section) via non-blocking `PhysicsSaveManager.getLoadedChunk()` backed by `ChunkEvent.Load`/`Unload`.
   - Rewrote `PhysicsWorldData.initialise()` to single-pass with `section.hasOnlyAir()` fast-path (`Arrays.fill`), 64-quart biome cache (8192 -> 64 lookups), section-local `BlockState` property cache, and bulk `TemperatureDataLayer.copyFrom()`.
   - Replaced `Math.log()` in `ConductionDataLayer.encode()` with exact IEEE-754 float bit extraction (`4.4x` faster across 2M voxels).
   - Synchronized `PhysicsWorldData` state between Server thread & `Physics-Thread`; preserved `#1691` + `#1761` `PhysicsMatrix`/`ThermalMatrix` resize fixes; clamped `PhysicThread` catch-up spiral; zero-allocation `CommonEvents.onEntityTick`; fixed `SteamFlowManager` O(P²) empty-packet flood & server-stop leak; fixed `ClientEvents` tooltip adding bogus `"composition"` line to all `CUSTOM_DATA` items.

2. **`powergrid-0.6.2-mc26.4.jar`** (`Create-C1-Addons-Suite-26.4.jar`, `26` classes):
   - **JavaMNA fallback solver optimized:** Replaced O(N² log(nnz/N)) `unsafe_get` scan in `JavaMNA.computeScales()` with O(nnz) CSC pass `DynamicallyTypedMatrix.computeRowNormSq()` (`31.6x` speedup at `N=300`); added single-pass sparse `add()` and fused `scaleInto()`; eliminated 3-pass residual copy + lambda allocation in `computeResidual()`; fused error subtract/max-abs norm loops.
   - `NativeMNA.tryLoad()` checks for DLL/SO existence before calling `System.loadLibrary()` (eliminates Java 25 restricted-method warning & `UnsatisfiedLinkError` stacktrace spam while keeping native support intact if present).
   - Fixed 55+ null-level BE `remove()` NPEs (`ElectricBehaviour.breakConnections`, `SegmentedBehaviour.remove`, `BridgeElectricBehaviour.constructBehaviours`, `SolarPanelBearingBlockEntity.remove`); switched `NegotiateSyncC2SPacket.SYNC_TYPES` to synchronized `WeakHashMap` (fixes `ServerPlayer`/`ServerLevel` leak); replaced O(N²) `ArrayList.remove(0)` in `WorldNetworks.runIslandDiscoveryFor` with `ArrayDeque`.

3. **`creatingspace-1.7.23-mc26.4.jar`** (`Create-C1-Addons-Suite-26.4.jar`, `8` classes):
   - Fixed `CSEventHandler.entityLivingEvent` running client-side `getBiome()`/`hurt()` and missing Venus check on non-player mob `over_heat` damage.
   - Added active `RoomAtmosphere` per-level tracking so `CSEventHandler.onBlockPlaced` (`NeighborNotifyEvent`) fast-returns in O(1) when no rooms exist (0 AABB/entity-section scans on every block update).
   - Optimized `RoomAtmosphere` floodfill (air fast-path before `CopycatBlock.getMaterial` BE lookup, hoisted `tempPos` check, `LongOpenHashSet` frontier dedup, fixed `AtmosphereFilterData.add` duplicate `globalImpact` inflation & `volume <= 0` divide-by-zero).
   - Guarded `CSDimensionUtil` client-only `Minecraft.getInstance()` behind `Env.CLIENT`; stopped idle `RocketContraptionEntity` per-tick packet spam and added null guards in `disassemble()`/`tickDimensionChangeLogic()`.

4. **`electroenergetics-1.2.0-mc26.4.jar`** (`Create-C1-Addons-Suite-26.4.jar`, `7` classes):
   - Eliminated O(N²) `SparseRow.getNz()` `Arrays.copyOf()` allocations & `IntList` boxing across `SparseMatrix`, `CholeskySolver`, `LUSolver`, and `ILUPreconditioner`.
   - Fixed `Network.formMatrix()` `x`-array resize & `lastMNAResult` length guard; added single-solve linear fast-path in `Network.runSolver()` (eliminates redundant 2nd matrix rebuild on linear networks).
   - Fixed `SimulationTicker.endTick()` stale `Future` replay (`future = null` on consume), null-guarded `stopServer()`, and switched `allStats` to synchronized `WeakHashMap`.

5. **`tfmg-1.3.3a-community-mc26.4.jar`** (`Create-C1-Overrides-Suite-26.4.jar`, `8` classes):
   - Fixed 133x live worldgen `ERROR: Detected setBlock in a far chunk` in `OilDepositFeature` & `OilWellFeature` via `level.ensureCanWrite()` + `!level.isOutsideBuildHeight()` guards.
   - Fixed 35+ null-level BE `remove()` NPEs in `IElectric.onRemoved()` and `PumpjackBlockEntity.remove()`.
   - Replaced `BlockPos.betweenClosedStream()` in `DryIceFlake.onHitBlock` with zero-alloc `MutableBlockPos` loop; cached static zero-trail array in `Spark`.

6. **`cbc_going_ballistic-0.3.4-mc26.4.jar`** (`Create-C1-Overrides-Suite-26.4.jar`, `5` classes):
   - Fixed live boot mixin WARN `ClassNotFoundException: rbasamoyai/createbigcannons/compat/sable/SableCompat` in `GoingBallisticMixinPlugin` by checking target class existence before enabling optional compat mixins.
   - Cached server-side quadratic base drag coefficient on projectiles in `AbstractCannonProjectilePhysicsMixin`; added `SPEC.isLoaded()` guards in `Config`; downgraded 298x optional-addon unregistered entry WARN spam to DEBUG with single INFO summary.

7. **`createbigcannons-5.11.7-mc26.4.jar`** (`Create-C1-Addons-Suite-26.4.jar`, `7` classes):
   - Fixed `AbstractCannonProjectile.clipAndDamage()` division-by-zero / `NaN` 100-iteration raycast bug (`velMag < 1e-7`), duplicate entity-hit bug across penetration steps, and `inGroundTime == 400` -> `>= 400`.
   - Fixed null-level BE `remove()` NPEs in `CannonMountBlockEntity` and `FixedCannonMountBlockEntity`.

8. **`adlods-26.4-26.4.0.0.jar`** (`Create-C1-Addons-Suite-26.4.jar`, `3` classes):
   - Cached `WorldTargets` per `ServerLevel` in `ConcurrentHashMap` (synchronized first load, cleared on `onLevelUnloaded`) eliminating unsynchronized `SavedDataStorage` contention from parallel worldgen worker threads on every `Feature.place()`.
   - Fast-skipped `placedFeatures` recording in `WorldEvents.onFeaturePlaced` when deposit/geode generators have no matching feature anchor.

9. **`createmetallurgy-1.0.3-mc26.4.jar`** (`Create-C1-Addons-Suite-26.4.jar`, `2` classes):
   - Fixed `CastingBlockEntity.isInAirCurrent()` null `fanBe`/`airCurrent` NPE, skipped 6 redundant self-block checks (`i=1..3`), and eliminated 24 `BlockPos` allocations/tick via `MutableBlockPos`.
   - Fixed chunk-reload slag corruption in `CastingBlockEntity.tick()` by re-resolving `currentRecipe` via `updateCasting()` before `applyRecipe()` when `currentRecipe == null`.

## Verification

- `javac --release 25` (JDK 25.0.5.1 on `<worker-host>`): `0` compile errors across all 9 mods.
- `javap -v` on all `84/84` staged `.class` files: `100% major=69`, `0` GL/GLFW/`GlStateManager` references.
- `toolchain/verify_jar.py --skip-links` on all `9/9` scratch-spliced JARs: `PASS` (`0` errors, `0` warnings).
- `java -Xverify:all` live verification & benchmarks (`VerifyAndBench`):
  - CROWNS `ConductionDataLayer` (2M voxels): `75.66ms -> 17.04ms` (`4.4x` speedup); `ThermalMatrix` grow/shrink/CG/zero/regrow (`#1691`/`#1761`): `PASSED (x[0]=3.0)`.
  - PowerGrid `DynamicallyTypedMatrix.computeRowNormSq` (`N=300`, 200x): `177.21ms -> 5.61ms` (`31.6x` speedup); `scaleInto` + sparse LU solve: `PASSED (maxRes=1.78e-15)`.
  - ElectroEnergetics `CholeskySolver` vs `LUSolver` + `SparseMatrix` (`M=120`): `PASSED (maxDiff=3.33e-16, maxRes=1.78e-15)`.
- `json.load` on `out/patches/bughunt/bughunt-17/patch_manifest.json`: `PASS`.
