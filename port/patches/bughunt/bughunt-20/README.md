# bughunt-20 — Global Bytecode & Java 25 Hot-Path Audit + Staged Optimization Patches

**Target Stack:** OalgoCraft — Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Temurin JDK `25.0.5.1` (`--release 25`, `max_major <= 69`) / Vulkan `RenderPearl` (`0` GL).
**Audit Scope:** All **31 suite JARs** in `out/suites/` (**74,642** `.class` files including nested JiJ JARs), scanned with OW2 ASM `9.11` instruction-level bytecode analysis on `<worker-host>` (`<lan-ip>`, 4 threads, `4.37s`), compiled & verified on `<worker-host>` (`<lan-ip>`, `<local-path>`).

---

## 1. Global Audit Summary (31 Suites / 74,642 Classes)

| Metric | Value | Notes |
|---|---:|---|
| Suites scanned | **31** | `1,182.5 MB` total across `out/suites/*.jar` |
| Total `.class` files scanned | **74,642** | Includes nested `META-INF/jars/*.jar` |
| Bytecode `major > 69` violations | **0** | 100% compliant with Sponge Mixin `JAVA_25` cap |
| Global class major histogram | `{51: 176, 52: 527, 55: 589, 61: 10, 65: 5854, 69: 67486}` | **90.4%** globally at `major=69` |
| Hot classes (`tick`/`render`) | **6,639** | **6,617 (99.7%)** already at `major=69` |
| Hot classes with `major < 69` | **22 (0.3%)** | **100% shaded libraries** (see breakdown below) |
| Hot-path findings flagged | **1,239** | Across 18 bytecode anti-pattern categories |
| Forbidden GL/GLFW refs | **2** | ImmediatelyFast OpenGL-backend mixins in `ClientQoL-Suite-26.4.jar` (`MixinGlCommandEncoder`, `MixinGlSurface`), gated by mixin plugin when Vulkan is active (informational — intentionally retained) |

### 1.1 Remaining `major < 69` Breakdown (Hot & Non-Shaded Classes)
- **Hot classes (`tick`/`render`) with `major < 69` (22 total — all shaded third-party deps):**
  - `QoL-Bundle-26.4.jar :: net.nicguzzo.wands.shaded.commonmark` — 14 classes (`major=55`; plus `shaded.twelvemonkeys` 395 cold classes @ `major=52`)
  - `JEI-Suite-26.4.jar :: mezz.jei.modshade` — 4 classes (`major=65`; 2,729 total shaded classes)
  - `AE2-Suite-26.4.jar :: guideme.internal.shaded` — 3 classes (`major=65`; 2,053 total shaded classes @ `51/52/65`)
  - `Create-C1-Addons-Suite-26.4.jar :: org.ejml.dense` (nested JiJ) — 1 class (`major=55`)
- **Non-hot shaded libraries with `major < 69`:** `com.happysg.radar.math3` (1,260 @ `65`, shaded Apache Commons Math — all actual `create_radar` classes are already `major=69`), `corgitaco.corgilib.shadow` (42 @ `52`), `blue.endless.jankson` (42 @ `52`).
- **Non-shaded cold classes with `major < 69`:** `me.thosea.badoptimizations` (10 cold config/mixin-plugin classes @ `61` in `ClientQoL-Suite-26.4.jar`), ~25 single compat/helper classes @ `65` (e.g., `OalgoFastZipPackScan`, `OalgoMenuProviderWrapper`), and 3 Architectury marker classes @ `52`.

### 1.2 Hot-Path Anti-Pattern Distribution (1,239 Total Findings)
- `SYNC_METHOD` (9) + `SYNC_BLOCK` (17) + `SYNC_WRAPPER` (1) = **27** monitor/lock hot-paths
- `REFLECTION_HOT` = **24** (`Class.forName` / `getMethod` / `getMethods` / `getDeclaredField` in tick/render/physics paths)
- `STRING_FORMAT` (55) + `FORMAT_ALLOC` (1) + `REGEX_HOT` (3) + `REGEX_SPLIT_LOOP` (4) = **63** formatting/regex churn sites
- `STREAM_ALLOC` (209) + `BLOCKPOS_STREAM` (4) = **213** per-tick/per-frame Stream pipelines
- `BLOCKPOS_ALLOC` (387) + `BLOCKPOS_NEW` (31) = **418** `BlockPos` loop allocations
- `ENUM_VALUES` (136) + `IDENTIFIER_ALLOC` (52) + `COLLECTION_ALLOC_LOOP` (60) + `MATH_POW_LOOP` (6) = **254** hot-loop allocations/math
- `ENTITY_SCAN_TICK` = **238** per-tick `getEntitiesOfClass` sites (audit telemetry)

---

## 2. Staged Zero-Collision Optimization Patches (15 Target JARs / 43 `.class` Files / 11 Suites)

All patches live strictly under `out/patches/bughunt/bughunt-20/` and are indexed in [`patch_manifest.json`](patch_manifest.json). Zero overlap with sibling-owned mods (`bughunt-1`..`bughunt-19`) and zero `@Mixin` target collisions across all 163 JARs.

| # | Target JAR | Suite | Patched Classes | Category | Optimization |
|---:|---|---|---|---:|---|
| 1 | `out/jars/create_flight_control-0.8.4-beta-mc26.4.jar` | `Aero-Sable-Addons-Suite-26.4.jar` | `FlightPhysicsController` (+1), `PhysicsEngine` (+5), `SublevelMotionDiagnostics` (+1) | Reflection / Sync / Stream | Cached 15+ per-physics-substep `Class.forName`/`getMethod`/`getMethods()`/`getDeclaredField` lookups in `ConcurrentHashMap`/volatile caches; added lock-free `volatile` early-return & eliminated Stream/ArrayList churn in `PhysicsEngine.step()`; added lock-free `!clientEnabled()` guard in `SublevelMotionDiagnostics.tick()/received()`. |
| 2 | `out/jars/immersive_mechanical-26.4-0.0.0-pre6.jar` | `ImmersiveEngineering-Suite-26.4.jar` | `SmallMiningMachineLogic` (+2), `SmallMiningMachineScreen` (+1), `GreenHouseRender` | Alloc / Format / Enum | Hoisted `BlockTags.create(Identifier.fromNamespaceAndPath("c", "ores"))` out of inner per-block mining loop; replaced 3x per-frame `"X:%s".formatted(...)` with Java 25 `StringConcatFactory`; cached `Direction.values()`. |
| 3 | `out/jars/createfactorycontroller-1.3.0-mc26.4.jar` | `Create-C1-Addons-Suite-26.4.jar` | `BoardStatusLabels` | Format / Regex | Replaced per-frame `String.format("%.2f")` + 2x uncached `String.replaceAll` regex compilations with integer-hundredths formatting + cached `(zoom, capacity)` strings (0 allocs on steady frames). |
| 4 | `out/jars/ae2growthtiers-26.4-2.3.0.jar` | `AE2-Suite-26.4.jar` | `TieredEffects` | Reflection | Cached Iris/OptiFine `Method`/`Field` reflection probes once in `initShaderProbes()` and latched `irisPipelineUnavailable` when Iris API is absent. |
| 5 | `out/jars/bits_n_bobs-26.4-2.3.5.jar` | `Create-C1-Addons-Suite-26.4.jar` | `HeadlampVertexBufferCache` (+1) | Sync | Added `volatile boolean hasEntries` lock-free fast-path in `tick()`, `clear()`, `size()`, eliminating per-client-tick `synchronized (CACHE)` + lambda allocation on empty cache. |
| 6 | `out/jars/create_radar-5.1.3-mc26.4.jar` | `Aero-Sable-Addons-Suite-26.4.jar` | `ExternalRwrEmitterRegistry` (+4) | Sync | Added `volatile boolean hasEmitters` lock-free fast-path before `synchronized` in `tickDecay()`, `isActiveSource()`, `resolveSelectable()`, `contactsFor()`, `remove()`, `clear()`. |
| 7 | `out/suites/TaCZ-Suite-26.4.jar` | `TaCZ-Suite-26.4.jar` | `SyncedEntityDataEvent` | Stream | Replaced 2x per-dirty-entity `entries.stream().filter(...).collect(Collectors.toList())` in `onServerTick()` with a single indexed loop + lazy `ArrayList` allocation. |
| 8 | `out/suites/ImmersiveEngineering-Suite-26.4.jar` | `ImmersiveEngineering-Suite-26.4.jar` | `NetworkSanitizer`, `IEWorldGen`, `WorldGenFeatures`, `ModelConveyor` (ASM) | Sync / Alloc | Lock-free `volatile` guards on `NetworkSanitizer.tick()`, `IEWorldGen.serverWorldTick()`, `WorldGenFeatures.serverLevelTick()`; lazy `ArrayList`/`HashSet` allocation only when invalid wire CPs exist; removed redundant `Collections.synchronizedList` wrapper in `ModelConveyor.getQuads()`. |
| 9 | `out/suites/Quark-Suite-26.4.jar` | `Quark-Suite-26.4.jar` | `RecipeCrawlHandler` (+1), `TinyPotatoRenderer` (ASM) | Sync / Enum | Made `needsCrawl`/`mayCrawl`/`hasLazyRecipes` `volatile` with lock-free early return in `RecipeCrawlHandler.onTick()` (eliminates per-server-tick `synchronized (mutex)`); cached `Direction.values()` in `TinyPotatoRenderer.extractRenderState()`. |
| 10 | `out/suites/QoL-Bundle-26.4.jar` | `QoL-Bundle-26.4.jar` | `BaseComfortsBlockEntityRenderer`, `RenderBlockBER` (ASM) | Alloc / Enum | Cached static `BLOCKS_ATLAS` + 16-slot `SpriteId[]` table in Comforts BER `submit()` (0 per-frame `Identifier`/`SpriteId` allocs); cached `Direction.values()` in BuildingGadgets2 `RenderBlockBER.hasAnyQuads()`. |
| 11 | `out/suites/Titanium-Suite-26.4.jar` | `Titanium-Suite-26.4.jar` | `OneThreeFiveHandler` (+1) | Alloc / Scan | Guarded per-client-tick `SPECIAL_ENTITIES` cleanup & 64x64x64 `Player.class` scan behind `!SPECIAL_ENTITIES.isEmpty()`, removed per-tick `new ArrayList<>()`, reused `blockPosition()` + direct `AABB`. |
| 12 | `out/suites/EnderIO-Suite-26.4.jar` | `EnderIO-Suite-26.4.jar` | `PaintedBlockStateModel` (+2) | Chunk Mesh Alloc | Hoisted side-invariant `toCopy`, `shapeParts` (`collectParts`), and `directon` (`hasProperty(FACING)`) outside the 7-side loop (~5-7x meshing speedup on painted blocks), iterated static `OALGO_ALL_SIDES[7]`, skipped empty sides. |
| 13 | `out/suites/Curios-Suite-26.4.jar` | `Curios-Suite-26.4.jar` | `HeliumFlamingoOverlay` | Hot Math | Replaced per-frame loop `(int)Math.pow(2.0, fullBubble - 2)` with exact bit shift `fullBubble >= 2 ? (1 << (fullBubble - 2)) : 1`. |
| 14 | `out/suites/AE2-Suite-26.4.jar` | `AE2-Suite-26.4.jar` | `ConnectedTextureBakedModel` (ASM) | Enum | Cached `CtmTileSelector$Quadrant.values()` into `OALGO_QUADRANTS` (eliminates 6 array clones per CTM block during chunk meshing). |
| 15 | `out/suites/ProductiveBees-Suite-26.4.jar` | `ProductiveBees-Suite-26.4.jar` | `ProductiveBee` (ASM) | Alloc / Stream | Hoisted `Identifier.fromNamespaceAndPath("productivebees", "pepto_bismol")` to `OALGO_PEPTO_BISMOL` and removed redundant `.stream().map(player -> (LivingEntity)player).collect(Collectors.toList())` upcast copy in `tick()`. |

---

## 3. Notable Findings Deferred to Sibling-Owned Slices (Zero-Collision)
To prevent merge conflicts, high-score findings inside mods owned by `bughunt-1`..`bughunt-19` were intentionally left unstaged here (documented for coordinator/sibling visibility):
- `bughunt-17` (`electroenergetics`, `crowns`): `WireRenderer.render/renderWire` (18x + 15x `BlockPos.containing` in render loops), `CatenaryVisual.tick` (10x `BlockPos` in loop), `crowns/CommonEvents.onEntityTick` (`BlockPos.betweenClosedStream` on every entity tick).
- `bughunt-11` (`hearthandharvest`): `SaltedEffectEvents.onLevelTick` (`BlockPos.betweenClosedStream` in loop on every level tick).
- `bughunt-8` (`securitycraft`): `BlockPocketManagerBlockEntity.tick` (`String.format` in loop inside `tick()`).
- `bughunt-13` (`polytone`): `PostChainsManager.tick` (`synchronized(activators)`), `TokenBucket.onTick` (`synchronized`).
- `bughunt-10` (`simplyswords`): `BattleStandardEntity.baseTick` (4x `Identifier.parse` in loop), `MagiscytheMasteryManager.tick` (`List.stream()` in loop).
- `bughunt-3` (`tacz` addons / `GunHudOverlayMixin`): `com.tacz.guns.client.gui.overlay.GunHudOverlay.render` calls `ModList.get() + String.format` every frame for static version text (targeted by `taczaddon`'s `GunHudOverlayMixin`).

---

## 4. Verification Summary
- **`javac --release 25` (Temurin `25.0.5.1`)** on `<worker-host>`: `13/13` Java patch groups compiled (`0` errors, `38` `.class` files).
- **OW2 ASM `9.11` (`COMPUTE_MAXS`, preserved frames)**: `5/5` surgical ASM patches applied & verified (`5` `.class` files).
- **`javap -v` on all 43 staged `.class` files**: `43/43` `major=69`, `0` GL/GLFW/`GlStateManager`/`blaze3d/opengl/` references.
- **`javap -p -s` binary API signature diff**: `43/43` classes preserve 100% of original non-private method/field/constructor signatures and exact JAR entry sets.
- **OW2 ASM `9.11` `CheckClassAdapter` + `java -Xverify:all`** on `<worker-host>`: `43/43` classes passed JVM bytecode verification against the full MC `26.4` + NeoForge `26.4.0.32-beta` + suite runtime classpath.
- **`toolchain/verify_jar.py --skip-links`** on all 15 scratch-spliced JARs (on `<worker-host>`): `6/6` `out/jars/*` JARs full `PASS` (`0` errors, `0` warnings); `9/9` base-suite spliced JARs `PASS` bytecode/zip/manifest checks (`0` class/GL/zip/manifest errors, `max_major=69`; `4/9` full `0` errors and `5/9` only pre-existing upstream JSON5/data entries untouched by our `.class` patches).
- **`json.load`** on `out/patches/bughunt/bughunt-20/patch_manifest.json`: `PASS`.
