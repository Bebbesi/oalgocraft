# OalgoCraft Performance Guide & Benchmarks (MC 26.4 / `v1.0.73`)

This document covers the active performance stack, the **`v1.0.73` 14-mod MC 26.4 / Java 25 performance bundle**, JVM & Netty flag profiles, Wave 2 & Wave 6 Java optimizations, 30+ fused suites, and verified multi-hardware benchmarks for **OalgoCraft `v1.0.73`** on **Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, and **Eclipse Temurin Java 25 LTS (`25.0.5.1+2-LTS`)** with Vulkan rendering (`Sodium` + `Iris` + `Distant Horizons 3.4.1` + `SeedGen 0.9.1`).

Historical Minecraft `1.21.1` RAM/startup optimization passes are preserved at the bottom for reference.

---

## 0. `v1.0.73` 14-Mod Performance Bundle & Verified A/B Benchmarks (2026-12-30)

OalgoCraft `v1.0.73` distributes **`159` client JARs in Cloudflare R2** and **`142` live dedicated-server JARs** (incl. server-only `gpucraft-2.0.6.jar` and `0` client-only JARs).

### Curated Performance Stack (14 Mods / 18 JARs)

- **Dual (Client + Server, 12 JARs):**
  - `ModernFix-mVUS` (`5.29.1+mc26.4.1`) with surgical zero-overlap `config/modernfix-mixins.properties` (disabling all mixins overlapping `oalgocraft-core`/`oalgocraft-client`/Sodium/Create plus `chunk_deadlock` and `release_protochunks`, enabling compact bit storage, entity models, registries, unihex font compression, wall shape dedup, encoder leak fix, biome lookups, enclosed water tick skip, and GC alloc reductions).
  - `Does It Tick?` (`2.0.0+26.4`) + `Chunk Activity Tracker` (`2.0.0+26.4`) with Create/Sable/boss/villager/projectile whitelist (`config/does_it_tick-common.toml`).
  - `Cerulean` (`2.0.0+26.4`) — advancement inventory-check optimization.
  - `Fast Paintings` (`26.4-1.4.1`) & `Fast Item Frames` (`v26.4.0`, ported to `puzzleslib 26.4.1`).
  - `Async Logger` (`2.2.3+26.3`) & `Put a Plug In It` (`papi` `26.4-1.4.2`, GeckoLib/IE/Iron's Spellbooks/JEI/Oritech/YUNG's leak fixes).
  - `Neruina` (`3.3.5+26.4`, ported to `26.4.0.32-beta`) + `Configurable` (`3.5.4+26.4.1`) — ticking entity/block-entity crash resilience.
  - `Krypton Reno` (`26.3.2-26.4`) + `SpringLotus` (`1.2.2+26.4`) ported to `26.4.0.32-beta` / Java 25 — native Windows x86_64 **`RecastXZ 3`** compression + zero-alloc Netty/VarInt/ServerEntity micro-optimizations (experimental packet culling disabled).
- **Client-Only (6 JARs, excluded from dedicated servers via `scripts/package.py`):**
  - `Gnetum` (`4.8.0+26.4.1`, Vulkan HUD pass distribution), `Ixeris` (`4.7.1+26.4`, SDL3 off-thread input), `RRLS` (`5.3.0+mc26.4`, ported to `26.4.0.32-beta`), `RSLS` (`1.5.0`, async sound engine), and `Sodium Leaf Culling` (`2.0.0+26.4`, `HOLLOW` mode preserving Better-Leaves) + `Sodium Options API` (`2.0.0+26.4`).

### Verified Client A/B Results (`v1.0.72` `141` JARs vs `v1.0.73` `159` JARs — RTX 5090, Identical World Template)

| Phase / Metric | Baseline (`v1.0.72`, 141 JARs) | Perf Bundle (`v1.0.73`, 159 JARs) | Delta |
|---|---:|---:|---:|
| **Boot → Menu** | `73.04s` | **`65.11s`** | **-7.93s (-10.9%)** |
| **World Load (template)** | `52.93s` | **`41.01s`** | **-11.92s (-22.5%)** |
| **Overworld Normal (Shaders OFF)** | `158.8` FPS · `16.32 ms` MSPT | **`307.8` FPS** · **`13.13 ms`** MSPT | **+93.8% FPS** · **-19.5% MSPT** |
| **Overworld Bliss Vulkan (`F8` ON)** | `77.2` FPS · `13.38 ms` MSPT | **`114.2` FPS** · **`8.42 ms`** MSPT | **+47.9% FPS** · **-37.1% MSPT** |
| **`/latexdim` Bliss + Better-Leaves** | `52.6` FPS (`min 34`) · `14.44 ms` · `9045 MiB` | **`57.2` FPS (`min 45`)** · **`12.43 ms`** · **`8733 MiB`** | **+8.7% FPS** · **-13.9% MSPT** · **-312 MiB** |
| **Post-`F8` Reload (`/latexdim`)** | `77.6` FPS · `8.83 ms` · `9944 MiB` | **`80.2` FPS** · **`7.47 ms`** · **`9253 MiB`** | **+3.4% FPS** · **-15.4% MSPT** · **-691 MiB** |
| **Dedicated Server (ZGC, `142` JARs)** | `Done (8.8s)` | **`Done (6.0–8.7s)` · `20.000 TPS` (`2.97 ms/t`)** | **`RecastXZ 3` active · `0` errors** |

---

## 1. Historical Performance Architecture (`v1.0.26`, `v1.0.22` Multi-Rig Baseline)

OalgoCraft `v1.0.26` distributes **`132` client JARs in R2** (`Iris` present, `Radiante` absent), **`122` dedicated-server JARs** (incl. `FastWorkbench`, `ScalableLux`, and server-only `gpucraft-2.0.6.jar`), **`133` union**, and **`546` mod IDs** built around **30 fused suites** (updating `oalgocraft-core`, `oalgocraft-client`, and `Quark-Suite` on top of the `v1.0.22` baseline of `130` client / `120` server JARs and `gpucraft-2.0.5.jar`).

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

## 2. Tuned G1GC, Netty & Memory Flags (`#361`, `#674`)

Both `launcher/Services/MinecraftLaunchService.cs`, `scripts/jvm_flags.py`, and the dedicated server `user_jvm_args.txt` template share the same tuned **Java 25 LTS** G1GC + Netty profile.

### Why `MaxHeapFreeRatio=60` and `IHOP=65` Replaced Earlier Ratios (GC Thrash Fix)

Under earlier profiles, `-XX:MaxHeapFreeRatio=30` combined with `-XX:InitiatingHeapOccupancyPercent=45` (server) or `35` (client) forced Remark-shrunk Old-Gen occupancy to **`69–70%`**, triggering continuous Concurrent Mark cycles. Raising to `MaxHeapFreeRatio=55` / `IHOP=50` (`#361`) helped, but live server logs still sat near `53.6%` (`3,988M / 7,440M`), causing `229` wasted Concurrent Mark cycles out of `292` Young GCs. PR `#674` updated both launcher and `scripts/jvm_flags.py` to:
- **`-XX:InitiatingHeapOccupancyPercent=65`** (`+ -XX:+G1UseAdaptiveIHOP`) and **`-XX:MaxHeapFreeRatio=60`**, shrinking idle heap to **`40%`** occupancy (a 25-point margin below IHOP=65) while `-Xms2G` + `-XX:G1PeriodicGCInterval=60000` still uncommits idle heap back to the OS.
- **Unclamped `ParallelGCThreads`** on `<=8` logical CPUs (clamping STW GC workers to 4 regressed median pause `67.45 -> 105.02 ms` on 4C/8T HT CPUs), while keeping `-XX:ConcGCThreads=1`, `-XX:CICompilerCount=2`, and adding **`-Dmax.bg.threads=2`** (`5..8` logical CPUs) or **`1`** (`<=4` logical CPUs).

### Critical Java 25 Stability Rules

| Flag / Setting | Status on `v1.0.26` | Reason |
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
-XX:InitiatingHeapOccupancyPercent=65 -XX:+G1UseAdaptiveIHOP
-XX:G1MixedGCLiveThresholdPercent=90 -XX:G1RSetUpdatingPauseTimePercent=5
-XX:SurvivorRatio=16 -XX:MaxTenuringThreshold=4 -XX:MaxGCPauseMillis=50
-XX:+UseStringDeduplication -XX:MinHeapFreeRatio=20 -XX:MaxHeapFreeRatio=60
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

## 3a. Wave 6 JEI, Worldgen & Lifecycle Gains (`v1.0.24`, single-run GTX 1060 / 16 GB SP)

PRs `#985`–`#1006` and `#1017` delivered further startup, JEI, disconnect, and shutdown gains on top of `v1.0.23`:

- **World joined (warm OS cache):** `369.87s` -> **`278.88s`** (**`-90.99s`**).
- **JEI `Starting JEI`:** `138.90s` -> **`119.16s`** (**`-14.2%`**); `Sending Runtime` Render-thread stall: `5,089.0 ms` -> **`568.9 ms`** (**`8.9x`**); `malum:main`: `2,876.0 ms` -> **`94.5 ms`** (**`30.4x`**).
- **JEI plugins:** `create` `16.58s` -> **`8.55s`** (`1.94x`), `tconstruct` `6.30s` -> **`2.52s`** (`2.5x`), `jeresources` `3.71s` -> **`0.64s`** (`5.8x`), `create_dragons_plus` `2.12s` -> **`0.70s`** (`3.0x`), `jeed` -> **`<10 ms`** each.
- **Disconnect / Shutdown:** Disconnect stall `5.30s` -> **`0.77s`** (**`6.9x`**); shutdown `7.74s` -> **`1.39s`** (**`5.6x`**).
- **Clean logs:** `0` mod ERRORs (down from `1`), `12` WARNs (down from `15`).

---

## 4. Active Performance Mod Stack (MC 26.4)

| Category | Active Mods in `v1.0.26` | Role |
|---|---|---|
| **Rendering & Shaders (Client)** | `Sodium`, `Sodium Extra`, `Reese's Sodium Options`, `Iris` (Vulkan), `ImmediatelyFast`, `Entity Culling`, `More Culling`, `Dynamic FPS`, `Model Fix` | Vulkan chunk rendering, frustum/entity/block-face culling, menu FPS throttling, atlas/model fixes. Shaders (`OalgoCraft-Bliss-Vulkan`) default **OFF** and toggle live in-game. |
| **LOD World Rendering** | `Distant Horizons 3.4.1`, `SeedGen 0.9.1` | Distant terrain LODs over Terratonic/Terralith/Biomes O' Plenty with Vulkan Iris integration. |
| **Memory & Boot (Shared)** | `OalgoCraft Core`, `OalgoCraft Client`, `FerriteCore`, `BadOptimizations` (client), `Noisium` | BlockState cache dedup (`97.9%`), `BakedQuad` dedup, lazy DFU, Mixin cache pruning, lock-free Fusion cache, fast noise chunk generation. |
| **Worldgen & Server (Server)** | `GPUCraft v2.0.6` (server-only), `Lithium`, `Chunky`, `Ksyxis`, `Structure Layout Optimizer`, `Spark` | CUDA GPU-accelerated worldgen, server tick/AI/physics optimizations, fast spawn chunk loading, live TPS/GC/heap profiling. |

---

## 5. Client & Server Hardware Recommendations

| Target | Minimum | Recommended |
|---|---|---|
| **Client RAM** | 16 GB system RAM (`-Xmx8G`) | 24–32 GB system RAM (`-Xmx10G`–`-Xmx12G`, auto-selected by launcher) |
| **Client GPU** | 6 GB VRAM Vulkan-capable GPU (GTX 1060 6 GB verified at `2.1 GiB` VRAM) | 8 GB+ VRAM GPU (RTX 3070 / RTX 5080 / RTX 5090 for Bliss Vulkan shaders) |
| **Dedicated Server** | `-Xms2G -Xmx8G`, 4+ CPU threads | `-Xms2G -Xmx12G`, 6+ CPU threads, NVMe SSD, optional NVIDIA CUDA GPU for GPUCraft `v2.0.6` |

> **Client tip:** The launcher automatically allocates `12 GB` on hosts with `>=24 GB` RAM, `8 GB` on `>=16 GB`, and `6 GB` on smaller hosts, while reserving at least 4 GB for Windows and native Vulkan/Distant Horizons memory. Do not over-allocate `-Xmx` above `RAM - 4 GB` or Windows will page native Vulkan buffers to disk.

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
