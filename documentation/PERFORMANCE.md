# OalgoCraft Performance Guide & Benchmarks (MC 26.4 / `v1.0.22`)

This document covers the active performance stack, JVM & Netty flag profiles, Wave 2 deep Java optimizations, 30-suite JAR fusion, and verified multi-hardware benchmarks for **OalgoCraft `v1.0.22`** on **Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, and **Eclipse Temurin Java 25 LTS (`25.0.5.1+2-LTS`)** with Vulkan rendering (`Sodium` + `Iris` + `Distant Horizons 3.4.1` + `SeedGen 0.9.1`).

Historical Minecraft `1.21.1` RAM/startup optimization passes are preserved at the bottom for reference.

---

## 1. Active `v1.0.22` Performance Architecture

OalgoCraft `v1.0.22` runs **539 active client mod IDs** consolidated into **130 fused client JARs** (down from 207 standalone JARs) and **120 fused dedicated-server JARs** (down from 202, stripping **11 strictly client-only JARs / 33 client-only mod IDs**, leaving **506 server mod IDs** plus server-only `gpucraft-2.0.5.jar`).

### Verified Cross-Hardware Results (`v1.0.21` `207` JARs vs `v1.0.22` `130` Fused JARs)

All client runs below used **Shaders OFF** (default), **Java 25 LTS (`-XX:AOTMode=off`)**, and the `#361` tuned G1GC + Netty flag profile.

| Hardware Profile | Mode & Heap | Boot to Title | Playable World | Steady Live Heap / RSS | GPU VRAM (Steady) | Log Hygiene (`WARN` / `ERROR`) |
|---|---|---:|---:|---:|---:|---|
| **RTX 5090 Desktop** | SP, `-Xms2G -Xmx12G` | `139.1s` -> **`79.9s`** warm (`118.2s` cold, **-42.6%**) | `278.8s` -> **`173.3s–188.8s`** (**-32% to -38%**) | Live heap `7,700` -> **`6,477–6,718 MB`** (**-1.0 to -1.2 GB**); RSS `15,363` -> **`14,227 MB`** (**-1.14 GB**) | `+1,916–2,116 MiB` delta (with `blocks.png` `mip=2` restored) | `535` -> **`119` WARN** (**-77.8%**), `0` crashes |
| **RTX 5080 Desktop** (`1280x720`, RD=6) | SP, `-Xms2G -Xmx12G` | `161.8s` -> **`128.2s`** (**-20.8%**) | `318.9s` -> **`256.1s`** (**-19.7%**); FPS `64–65` -> **`96–106 fps`** (**+50–63%**) | Heap used `7,711` -> **`6,427–6,452 MiB`** (**-1.25 GiB**); Private `18,734` -> **`17,621 MiB`** (**-1.09 GiB**); Alloc `3,784` -> **`1,405 MB/s`** (**-63%**) | `+1,901 MiB` delta (lower even with `mip=2`) | `583` -> **`183` WARN** (**-68.6%**), `0` crashes |
| **GTX 1060 6 GB Laptop** (`i7-7700HQ`, 16 GB RAM) | Live LAN MP, `-Xms2G -Xmx8G` | `263.8s` -> **`240.5s`** (**-8.8%**) | `379.2s` -> **`365.9s`** | Private `13,511` -> **`12,704 MiB`** (**-807 MiB**); post-GC RSS **`9,357 MiB`** (`5,513 MiB` heap used) | `2,243` -> **`2,137 MiB`** (**-106 MiB**, `4.0 GiB` free!) | `124` -> **`86` WARN** (**-30.6%**), `0` crashes |
| **RTX 3070 8 GB Desktop** (`i7-7700K` 4C/8T) | Live MP (Final Zero-Warn), `-Xms2G -Xmx12G` | **`155.6s`** (0 Mojang-bar deadlocks) | **`213.4s`** (**-18.9s** vs pre-Zero-Warn); JEI `54.7s` -> **`33.3s`** (**-39.1%**) | Peak RSS **`11,915 MiB`** | `2,423 MiB` (Shaders OFF) / `2,774 MiB` (Bliss Vulkan ON) | **`125` WARN** (cold cache), `0` fatal, `0` SeedGen/DragonLib/JEI-plugin errors |
| **Dedicated Server** (`view-distance=32`, `sim=16`, 36 dims) | Live MP (`120` JARs), `-Xms2G -Xmx12G` | **`Done (9.876s)!`** (`58.1s` wall clock) | **Overall `20.000 TPS` (`7.619 ms/t`)**; **Overworld `1.886 ms/t`** | RSS **`7,622.9 MB`**; G1 committed `6,512 MiB` / used **`3,516 MiB`**; idle Eden churn **`-97%`** | N/A (GPUCraft `v2.0.5` CUDA worldgen active) | `200` -> **`21` WARN** (**-89.5%**), **`0` ERROR / `0` FATAL** |

---

## 2. Tuned G1GC, Netty & Memory Flags (`#361`)

Both `launcher/Services/MinecraftLaunchService.cs`, `scripts/jvm_flags.py`, and the dedicated server `user_jvm_args.txt` template share the same tuned **Java 25 LTS** G1GC + Netty profile.

### Why `MaxHeapFreeRatio=55` Replaced `MaxHeapFreeRatio=30` (Server & Client GC Thrash Fix)

Under earlier profiles, `-XX:MaxHeapFreeRatio=30` combined with `-XX:InitiatingHeapOccupancyPercent=45` (server) or `35` (client) caused a severe **G1GC feedback loop**:
- At every G1 Remark pause, `MaxHeapFreeRatio=30` shrank committed heap to `live / (1 - 0.30)`, pushing live Old-Gen occupancy to **`69–70%`**.
- Because `70%` is permanently above `IHOP=45`/`35`, G1 immediately scheduled another **Concurrent Mark Cycle + Mixed GC** on the very next young collection (`28` mark cycles + `26` `76.5 ms` mixed GCs every `42 s` = `10,673` GCs in 72 minutes on an idle server, rotating ~100 MB of `gc.log.*`).
- Setting **`-XX:MaxHeapFreeRatio=55`** shrinks idle heap to **`45%` occupancy**, keeping a clean 5-point margin strictly below **`-XX:InitiatingHeapOccupancyPercent=50` + `-XX:+G1UseAdaptiveIHOP`**, eliminating thrashing while `-Xms2G` + `-XX:G1PeriodicGCInterval=60000` still uncommits idle heap back to the OS.

### Critical Java 25 Stability Rules

| Flag / Setting | Status on `v1.0.22` | Reason |
|---|---|---|
| **`-XX:AOTMode=off`** | **ALWAYS ON (Java 25+)** | Explicitly disables Project Leyden AOT on client and server. Prevents HotSpot JDK 25/26 `AOTMode=record` bootstrap hangs on oversized `META-INF/MANIFEST.MF` jars and `JDK-8397398` C2 `SIGSEGV` crashes under NeoForge 26.4 dynamic class unloading. Keep `.oalgo-aot/` empty unless explicitly opting in for tests (`OALGO_ENABLE_AOT=1`). See [port/JAVA26_REPORT.md](../port/JAVA26_REPORT.md). |
| **`-XX:+UseCompactObjectHeaders`** | **DISABLED on G1; enabled on ZGC / Shenandoah only** | Disabled on G1GC to avoid a Temurin `25.0.5.1+2-LTS` G1 concurrent-mark `nKlass` segfault under heavy modded heap load. Still enabled automatically when selecting ZGC or Shenandoah in the launcher or `scripts/jvm_flags.py --profile zgc`. |
| **Netty 4 Direct Arena Caps** | **ENABLED (Client & Server)** | Bounds Netty 4 pooled direct memory and per-thread recyclers so high-core hosts do not reserve hundreds of MiB of off-heap buffers: `-Dio.netty.allocator.maxOrder=9`, `-Dio.netty.allocator.numHeapArenas=2` (client) / `4` (server), `-Dio.netty.allocator.numDirectArenas=2` (client) / `4` (server), `-Dio.netty.recycler.maxCapacityPerThread=1024`, `-Dio.netty.allocator.useCacheForAllThreads=false`. |
| **`-XX:MaxDirectMemorySize`** | **`4G` client / `2G` server** | Caps off-heap NIO/Netty/LWJGL direct buffers alongside `-XX:ReservedCodeCacheSize=512m` and `-XX:MetaspaceSize=512m` (prevents 240 MB CodeCache overflow on 539 mod IDs). |
| **`-XX:SoftRefLRUPolicyMSPerMB=10`** | **ENABLED (Client & Server)** | Evicts stale soft-referenced recipe/model caches in ~10 seconds per free GB instead of ~17 minutes. |
| **Server GC Log Rotation** | **`filecount=3,filesize=5M`** | Info-level `-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=3,filesize=5M` caps rotated logs at **15 MiB** total instead of 100+ MiB. |

### Canonical Default Flag Profiles (`scripts/jvm_flags.py` & `MinecraftLaunchService.cs`)

**Client Default (G1GC, `-Xms2G`, `-Xmx` host-RAM-aware: `12G` on >=24 GB RAM, `10G` on >=16 GB, `8G` below):**
```text
-Xms2G -Xmx12G
-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:+UnlockExperimentalVMOptions
-XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 -XX:G1HeapRegionSize=16M
-XX:G1ReservePercent=12 -XX:G1HeapWastePercent=5 -XX:G1MixedGCCountTarget=4
-XX:InitiatingHeapOccupancyPercent=50 -XX:+G1UseAdaptiveIHOP
-XX:G1MixedGCLiveThresholdPercent=90 -XX:G1RSetUpdatingPauseTimePercent=5
-XX:SurvivorRatio=16 -XX:MaxTenuringThreshold=4 -XX:MaxGCPauseMillis=50
-XX:+UseStringDeduplication -XX:MinHeapFreeRatio=20 -XX:MaxHeapFreeRatio=55
-XX:G1PeriodicGCInterval=60000
-XX:+DisableExplicitGC -XX:+PerfDisableSharedMem
-XX:ReservedCodeCacheSize=512m -XX:MetaspaceSize=512m -XX:MaxDirectMemorySize=4G
-Dio.netty.allocator.maxOrder=9 -Dio.netty.allocator.numHeapArenas=2
-Dio.netty.allocator.numDirectArenas=2 -Dio.netty.recycler.maxCapacityPerThread=1024
-Dio.netty.allocator.useCacheForAllThreads=false
-XX:SoftRefLRUPolicyMSPerMB=10 -XX:AOTMode=off
```

**Dedicated Server Default (`user_jvm_args.txt`, `-Xms2G -Xmx12G` recommended, `8G` minimum):**
- Same G1GC + Netty base with server-tuned pause target (`-XX:MaxGCPauseMillis=100`), `-XX:G1NewSizePercent=20`, `-XX:MaxDirectMemorySize=2G`, `4` Netty heap/direct arenas, `-Dneoforge.readTimeout=300`, `-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=3,filesize=5M`, and `-XX:AOTMode=off`.
- **Collector choices in Client Launcher:** `G1` (default, lowest live RAM and steady RSS), `ZGC` (`-XX:+UseZGC -XX:ZUncommitDelay=30 -XX:+UseCompactObjectHeaders -XX:+UseStringDeduplication`, sub-millisecond pauses at higher live heap), and `Shenandoah` (`-XX:+UseShenandoahGC -XX:ShenandoahUncommitDelay=30000 -XX:+UseCompactObjectHeaders`, falls back to G1 if unsupported by the selected JDK).

---

## 3. Wave 2 Deep Java Optimizations (`v1.0.22`, PRs `#341`–`#389`)

Every optimization below is built into `modsrc/oalgocraft-core`, `modsrc/oalgocraft-client`, `kubejs/`, `config/`, or reproducible bytecode patchers in `port/tools/` (see [port/MOD_OPTIMIZATIONS.md](../port/MOD_OPTIMIZATIONS.md) for patcher-level technical details).

### Memory & VRAM Reductions
- **`oalgocraft-core` 6-Mixin Heap & Boot Deduplication (`#354`):**
  - Whole-object `BlockStateBase$Cache` deduplication: **`2,073,328 / 2,117,896` caches deduplicated (`97.9%`)**.
  - `BakedQuad` + vertex/vector deduplication: `BakedQuad` heap dropped `624.9 MB -> 383.5 MB` (`-241.4 MB`), `Vector3f` dropped `131.4 MB -> 54.7 MB` (`-76.7 MB`).
  - Canonical `Identifier`, `Climate.Parameter`, and `AttributeSupplier` interning (`136,547` IDs interned).
  - Lazy/Soft `DataFixerUpper` initialization (builds on demand in `85–211 ms` instead of pinning hundreds of MB eagerly).
  - Post-boot Mixin `ClassInfo.cache` cleanup (`-860` server / `-1,311` client stale entries pruned) and auto-streaming OGG sounds `>= 256 KiB`.
- **Texture Atlas & VRAM Caps (`#356`, `#373`):**
  - `kubejs/assets/` downscales oversized non-atlas assets (`-340 MiB` off-atlas textures) and `oalgocraft-client` (`SpriteLoaderMixin` / `StitcherMixin`) caps mipmap padding cleanly so:
    - `blocks.png`: **`8192x8192x2`** (full `mip=2` crisp foliage/blocks restored with `0` `SpriteLoader` WARNs)
    - `items.png`: **`4096x4096x0`** (`2x` smaller)
    - `particles.png`: **`4096x1024x0`** (`4x` smaller)
    - `gui.png`: **`2048x2048x0`** (`4x` smaller)
    - `brandonscore:gui`: **`512x512x0`** (`2x` smaller), `fallingleaves`: **`64x32x0`** (`2x` smaller)
  - Keeps 6 GB GPUs (GTX 1060) at **`2,137 MiB` VRAM** (`4.0 GiB` headroom) and 8 GB GPUs (RTX 3070) at **`2,423 MiB` (Shaders OFF) / `2,774 MiB` (Bliss Vulkan ON)**.
- **SuperMartijn642 Fusion & ETF/EMF Model Optimization (`#362`, `#382`):**
  - Lock-free `OalgoFusionBakeCache` (separate per-`ModelBaker` `ConcurrentHashMap` with `get -> bake -> putIfAbsent`, eliminating the re-entrant `ModelBaker.compute` AB-BA deadlock at 100% Mojang bar) + Fusion `MutableQuadImpl` heap cut `93.3 MB -> 43.5 MB` (`~475 MB` peak bake savings) + O(1) ETF/EMF resource indexing.
- **FerriteCore & VS2 / Animation Lazy-Loading (`#355`, `#357`):**
  - FerriteCore post-bake `ModelBakery` unbaked tree pruning, lazy `AttributeInstance` maps, and face-slice dedup.
  - `VS2` `OalgoCompactBlockStateMap` + `VsiBlockState` interning (`51.1 MB -> <29 MB`) plus lazy-load `TaCZ`, `GeckoLib`, and `AzureLib` (`~430–475 MB` client RAM saved).
- **World-Leave Memory Leak Fixes (`#345`, `#347`, `#359`):**
  - Fixed 5 mods (`IronsSpellbooks`, `AlexsCaves`, `NTGL`, `Immersive Vehicles`, `VS2`) retaining references to old `ClientLevel` instances after disconnecting.
  - `oalgocraft-core` releases stopped integrated-server references on world leave (`#347`); `oalgocraft-client` `TitleScreenMixin` releases title-screen textures on `removed()` (`#359`).

### Server Tick, Allocation Churn & Boot-Time Reductions
- **Eliminated `1.8–4.3 GiB/s` Idle Server Eden Churn (`#366`):**
  - Root cause: Valkyrien Skies 2's native `KrunchJni64.dll` spawned `44,511` `KrunchWorkerThread` instances per 20 seconds even with zero ships in any dimension.
  - Fix (`OalgoKrunchIdleSkip`): Skips `simulateMultipleWorlds` on ship-free dimensions (`44,511 -> 0` JNI threads/20s, **`-97%` idle Eden churn**; client `BetterF3` allocation rate cut from `3,784 MB/s` to `1,405–1,493 MB/s`, **`-61% to -63%`**).
- **Eliminated `crimson_curse` 72.6% Active-Player Allocation Storm (`#364`):**
  - Replaced per-tick player NBT scans (`ServerRecipeBook.pack()`) with scoreboard criteria (`CC_Player_Death`, `CC_Player_Health`, `CC_Damage_Taken`) + 6 MC 26.4 predicates and idle short-circuiting in `tick.mcfunction`.
- **Distant Horizons & SeedGen CPU / Thread Fixes (`#360`, `#371`, `#383`, `#389`):**
  - Fixed `DistantHorizons` `ChunkUpdateQueueManager` busy-spin (`37.9%` idle server CPU).
  - Reduced `SeedGen` modded feature paints by **`-80.2%`** (`17,334 -> 3,437`) and fixed MP `WORLD_REGISTRIES` loading (`0` `RegistryDataLoader` errors, no vanilla fallback).
  - Bounded background thread pools in `config/dragonlib-common.toml` (`thread_count = 2`) and `config/valkyrienskies/valkyrienskies-core-server.toml` (`physicsThreads = 0`, `terrainBakingThreads = 4`).
- **JEI, Create, Moonlight & Creative Tab Boot Speedups (`#359`, `#363`, `#367`, `#375`, `#377`, `#380`, `#386`):**
  - `JEI`: Replaced O(N^2) `AnyHolderSet.get(i)` loops with single-pass `HolderSet.iterator()`, optimized `AnvilRecipeMaker` (`isEnchantable()` + single `setChanged()`), cutting `Starting JEI` by **`-39.1%`** (`54.69s -> 33.32s` on 4C/8T i7-7700K).
  - `Create`: JEI plugin reduced from O(N^2) to O(N) (`12.62s -> 3.57s–4.03s`, **`3.5x` faster**), `RuntimeDataGenerator` cached.
  - `oalgocraft-client` (`#375`): Stops rebuilding all Creative tabs 4x on world entry (`Unified 38 Creative tab families` now executes **1x**, saving `~9–12s` on world entry).
  - `ImmersiveEngineering` (`#341`): Fixed blockstate loot condition chunk-loading deadlock during worldgen.
- **30-Suite Addon-to-Parent JAR Fusion (`#369`):**
  - Consolidated `207 -> 130` client JARs (**-37.2%**) and `202 -> 120` server JARs (**-40.6%**) with strict side separation, reducing `SecureJar` / JPMS `ModuleLayer` scanning and FML discovery overhead. See [port/JAR_MERGE_BENCHMARK.md](../port/JAR_MERGE_BENCHMARK.md).

---

## 4. Active Performance Mod Stack (MC 26.4)

| Category | Active Mods in `v1.0.22` | Role |
|---|---|---|
| **Rendering & Shaders (Client)** | `Sodium`, `Sodium Extra`, `Reese's Sodium Options`, `Iris` (Vulkan), `ImmediatelyFast`, `Entity Culling`, `More Culling`, `Dynamic FPS`, `Model Fix` | Vulkan chunk rendering, frustum/entity/block-face culling, menu FPS throttling, atlas/model fixes. Shaders (`OalgoCraft-Bliss-Vulkan`) default **OFF** and toggle live in-game. |
| **LOD World Rendering** | `Distant Horizons 3.4.1`, `SeedGen 0.9.1` | Distant terrain LODs over Terratonic/Terralith/Biomes O' Plenty with Vulkan Iris integration. |
| **Memory & Boot (Shared)** | `OalgoCraft Core`, `OalgoCraft Client`, `FerriteCore`, `BadOptimizations` (client), `Noisium` | BlockState cache dedup (`97.9%`), `BakedQuad` dedup, lazy DFU, Mixin cache pruning, lock-free Fusion cache, fast noise chunk generation. |
| **Worldgen & Server (Server)** | `GPUCraft v2.0.5` (server-only), `Lithium`, `Chunky`, `Ksyxis`, `Structure Layout Optimizer`, `Spark` | CUDA GPU-accelerated worldgen, server tick/AI/physics optimizations, fast spawn chunk loading, live TPS/GC/heap profiling. |

---

## 5. Client & Server Hardware Recommendations

| Target | Minimum | Recommended |
|---|---|---|
| **Client RAM** | 16 GB system RAM (`-Xmx8G`) | 24–32 GB system RAM (`-Xmx10G`–`-Xmx12G`, auto-selected by launcher) |
| **Client GPU** | 6 GB VRAM Vulkan-capable GPU (GTX 1060 6 GB verified at `2.1 GiB` VRAM) | 8 GB+ VRAM GPU (RTX 3070 / RTX 5080 / RTX 5090 for Bliss Vulkan shaders) |
| **Dedicated Server** | `-Xms2G -Xmx8G`, 4+ CPU threads | `-Xms2G -Xmx12G`, 6+ CPU threads, NVMe SSD, optional NVIDIA CUDA GPU for GPUCraft `v2.0.5` |

> **Client tip:** The launcher automatically allocates `12 GB` on hosts with `>=24 GB` RAM, `10 GB` on `>=16 GB`, and `8 GB` on smaller hosts, while reserving at least 4 GB for Windows and native Vulkan/Distant Horizons memory. Do not over-allocate `-Xmx` above `RAM - 4 GB` or Windows will page native Vulkan buffers to disk.

---

## 6. Historical Baseline Reference (MC 1.21.1 Pre-Port Passes)

<details>
<summary>Archived MC 1.21.1 RAM, startup, and JVM collector pass measurements (preserved for historical comparison)</summary>

Before migrating OalgoCraft to **Minecraft 26.4 / NeoForge `26.4.0.32-beta` / Java 25 LTS**, four optimization passes were benchmarked on MC `1.21.1` / NeoForge `21.1.219` / Java 21 (and early Java 25 prototypes):

- **MC 1.21.1 Server (`381` mods -> `355` mods):**
  - Default G1 (`-Xms4G -Xmx12G`): `4,757 MB` idle RSS, `80.6s` boot.
  - Tuned G1 + `ModernFix` + `FerriteCore` + `Lithium` + `Ksyxis` + `-XX:SoftRefLRUPolicyMSPerMB=10` + `-XX:+UseStringDeduplication`: idle server RSS dropped from **`4,757 MB` -> `2,066 MB`** (`-56.6%`).
- **MC 1.21.1 Client (`402` mods):**
  - Tuned G1 (`-Xmx8G` with `16M` regions, `StringDeduplication`, `SoftRefLRU=10`, `G1PeriodicGCInterval=60000`) lowered steady client RSS from `~7.7 GB` to `~5.8 GB` while cutting world-join stalls compared to un-tuned defaults.
- **Why MC 1.21.1 numbers differ from MC 26.4 `v1.0.22`:**
  - MC `26.4` runs **539 active mod IDs** (including `Distant Horizons`, `SeedGen`, `Valkyrien Skies 2`, `Create-Suite`, `Mekanism`, `Alex's Caves`, `Biomes O' Plenty`, `Terratonic`, `TaCZ`, and Vulkan `Sodium`/`Iris`), which expands live blockstate/model/worldgen metadata substantially. The Wave 2 optimizations in Section 3 and the `#361` G1GC/Netty profile in Section 2 bring MC 26.4's live heap, VRAM, boot time, and server tick performance down to `20.000 TPS` (`1.886 ms/t` Overworld) and `~2.1 GiB` client VRAM on 6 GB GPUs.

</details>
