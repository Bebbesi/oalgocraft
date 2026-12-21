# Performance: measurements and settings

**Test machine:** "DRAKE666"
- Ryzen 7 9700X, 8 cores / 16 threads
- 32 GB DDR5
- GTX 1080 Ti
- NVMe
- Windows 10, Temurin 21.0.10

**Pack:** 381 server jars.

**Method:** every server number below comes from `scripts/bench_server.py` on a fresh world (seed `oalgocraft`). The
benchmark pre-generates the same 1,681 chunks (radius 320 around 0,0) with Chunky and records:
- **MSPT**: milliseconds per server tick, from `neoforge tps`;
- **GC pauses**: from a JFR recording;
- **heap and RSS**: `jcmd`, and the process working set.

The raw results are `_build/profile/bench_*.json`. The GPU, CUDA-database and DeltaNet questions are answered in
[GPU_EVALUATION.md](GPU_EVALUATION.md).

## Where the time goes

During generation, 58.6 % of CPU samples are in vanilla `PerlinNoise.getValue`, and a further ~20 % is other noise,
biome lookup and aquifers (see GPU_EVALUATION.md). The server tick itself stays under 1 ms (median MSPT
0.51–0.60, maximum 0.67–1.18 in every run). The 50 ms budget of a tick is never close; generation runs on the worker
threads. In practice, the server's speed is the speed at which it can generate terrain: about **15 chunks per second**.

## JVM and garbage collector

| Profile (Xms/Xmx) | Chunks/s | MSPT max | GC total | GC count | Longest pause | Peak heap | Peak RSS |
|---|---|---|---|---|---|---|---|
| default G1, 2/4 GB (`plain`) | 14.88 | 0.78 | 1,130 ms | 129 | 29.5 ms | 3,788 MB | 5,583 MB |
| tuned G1, 2/4 GB | 15.56 | 0.67 | 1,260 ms | 169 | 26.5 ms | 3,667 MB | 5,654 MB |
| tuned G1, 2/6 GB (two runs) | 14.88 / 15.28 | 0.67 / 0.78 | 752 / 800 ms | 77 / 83 | 25.2 / 33.0 ms | 4,488 / 4,517 MB | 7,023 / 6,979 MB |
| tuned G1, 6/6 GB, pre-touched | 16.01 | 0.76 | 535 ms | 53 | 24.5 ms | 5,283 MB | 7,678 MB |
| generational ZGC, 6/6 GB | 15.01 | 1.18 | 3.9 ms | 469 | 0.016 ms | 6,144 MB | 7,885 MB |

"Tuned G1" is Aikar's well-known flag set plus `G1PeriodicGCInterval` and string deduplication
(`scripts/jvm_flags.py`).

What the numbers say:
- The same profile measured twice moved by 3 % (14.88 and 15.28 chunks/s). Chunk throughput is the same within
  noise for every profile.
- At the same 4 GB heap, the tuned G1 flags were **not** better than default G1. Heap size is what matters: at 6 GB
  there is about 30 % less collection time than at 4 GB.
- No G1 pause reached 35 ms, less than one tick. GC does not cause lag spikes on this server.
- ZGC removes pauses entirely, but takes all of its heap up front, has the highest RSS and had the highest tick
  maximum. Use it only on a host with RAM to spare and many players.

**Shipped:** `user_jvm_args.txt` uses the tuned G1 flags with `-Xms2G -Xmx8G`. The heap starts small and grows only
when needed. `-Xmx8G` is the minimum (pass 5, 446 mods): a 6 GB test server ran out of heap
(`OutOfMemoryError` while saving a chunk) when four clients joined at once next to a 35,000-block force-loaded area.
Six live-heap samples after full GCs (`GC.class_histogram`), 78 s apart, with one player in that area, read 2.43,
2.74, 2.41, 2.42, 2.40 and 2.40 GB: flat, so it was load, not a leak (a longer soak was not run).

## Storage (region files)

`bench_server.py --load-pass`, tuned G1 2/6 GB, same 1,681 chunks.
- **Save** is `save-all flush` after generation.
- **Load** stops the generation, then force-loads four 16×16 blocks of chunks that are on disk and not in memory. It
  times until all 1,024 chunks are loaded, counted every 50 ms by a small benchmark datapack (Chunky can't do this,
  because it skips chunks that exist).

| `server.properties` | Generation | Save (flush) | Region files | Load from disk |
|---|---|---|---|---|
| defaults (`deflate`, `sync-chunk-writes=true`) | 14.88 c/s | 3.74 s | 33.7 MB | 52.9 c/s |
| `region-file-compression=lz4` | 14.88 c/s | 2.12 s | 46.5 MB | 53.4 c/s |
| `sync-chunk-writes=false` | 15.71 c/s | 3.32 s | 33.6 MB | 51.7 c/s |

What the numbers say:
- Loading from disk runs at ~52 chunks/s with every setting, three times faster than generating. Decompression and
  disk writes are not the bottleneck.
- **lz4** saves 43 % faster but uses 38 % more disk. It also makes worlds unreadable by older tools (vanilla
  reads lz4 since 1.20.5).
- **No sync** is within the noise of the default. It gives up the guarantee that a chunk is on disk when a save
  returns, so a power cut can lose recent chunks.

**Shipped:** the defaults (`deflate`, `sync-chunk-writes=true`). A host with fast backups and little disk pressure can
set `region-file-compression=lz4` for shorter saves and shutdowns.

These runs, and the JVM runs above, were made with The Hordes' `pauseEventServer = true`, the pack's setting at the
time. With no player online, that option cancels the whole `ServerLevel.tick` (not only the day cycle and hordes its
description names), so during the load pass the world clock stood still and force-loaded chunks never became
entity-ticking; that is why vanilla `execute if loaded` answered "Test failed" there. It is `false` now (see the
changelog). Generation and saving run on Chunky's and the storage threads and the timings compare settings run under
the same conditions, so the comparisons above hold, but absolute numbers on an empty server may differ slightly now
that its level ticks.

## Client

RAM pass 3, 2026-12-14. Pack at 569 locked mods plus the two OalgoCraft jars. Singleplayer copy of `OalgoTest` with
cheats on, render distance 10. Load before each sample: two 3,000-block teleports (new chunks) and the inventory
with JEI. RSS is the process working set. The live heap is measured after `jcmd GC.run`. One sample per row.

| Run | -Xmx | Start | Peak RSS | RSS | Live heap | Notes |
|---|---|---|---|---|---|---|
| baseline | 10G | 406 s | 14,900 MB | 14,726 MB | 7,868 MB | metaspace 938 MB, classes and symbols 579 MB |
| ModernFix `deduplicate_location`, `clear_mixin_classinfo`, `dynamic_entity_renderers`; FerriteCore `compactFastMap`, `useSmallThreadingDetector` | 10G | 599 s | 14,675 MB | 13,655 MB | 7,758 MB | −110 MB live heap, about 3 min slower start: not kept |
| same + `SoftRefLRUPolicyMSPerMB=1` | 10G | 642 s | 14,689 MB | 14,755 MB | 6,912 MB | soft caches cleared: −850 MB live heap |
| same + `SoftRefLRUPolicyMSPerMB=10` | 7G | 654 s | 11,558 MB | 11,511 MB | 6,526 MB | no OutOfMemoryError, but the heap is 93 % full: too tight to ship |
| **shipped**: pack config + `SoftRefLRUPolicyMSPerMB=10` | 8G | 390 s | 12,827 MB | 12,540 MB | 6,584 MB | launcher default, no OutOfMemoryError |

Findings:
- G1 grows the heap to `-Xmx` under load, so RSS is about `-Xmx` plus 4.4 GB. Native memory: metaspace and class data
  about 1.5 GB, GC structures 0.3 GB, code 0.15 GB and about 2.3 GB outside Native Memory Tracking (OpenGL driver,
  LWJGL buffers, textures).
- The default soft-reference policy keeps soft caches for 1 s per free MB, which is about 40 minutes with a 10 GB
  heap. ModernFix keeps the item stacks of recipe ingredients behind about 1.3M soft references. At
  `SoftRefLRUPolicyMSPerMB=10`, a soft cache lives about 10 s per free GB. The launcher and `launch_client.py` now use
  that value.
- Where the live heap goes:
  - 4.7M `ItemStack`s and their component maps, about 1.2 GB with owo's `DerivedComponentMap`. Holders: recipe
    ingredients and JEI's indexes.
  - Iron's Spellbooks attaches a `SpellContainer` to 1.35M stacks, about 130 MB.
  - 2.45M block states with their shapes and caches, about 0.8 GB. The largest contributors: Train Utilities 232k,
    Quark 145k, Simple Storage Network 115k, Rechiseled 105k, Dramatic Doors 103k, Amendments 93k, Framed Blocks
    75k, Botany Pots Tiers 70k, Create Food 68k, Handcrafted 61k and Chipped 60k.
  - Baked models (`BakedQuad`, `int[]`), about 0.55 GB.
  - 10.5M strings, about 0.25 GB.
- Floor with this mod set: about 6.6 GB of live heap plus about 4.4 GB native, so about 11 GB. Halving the 14.7 GB
  baseline (to about 7.4 GB) needs the live heap below about 3 GB, which only removing mods can do.

Resource unification (Almost Unified, pass 10) was measured the same way and doesn't change memory: client live
heap 6,960 -> 6,855 MB and RSS 12,596 -> 12,617 MB (2 runs without, 5 with), which is within the noise. Merging
the mod jars would not help either: Jar-in-Jar already loads each library once. See [UNIFICATION.md](UNIFICATION.md).


### RAM pass 4: Java 25 and compact object headers

2026-12-14. Java 25 has `-XX:+UseCompactObjectHeaders`: every object's header shrinks from 12 to 8 bytes. The client
heap holds about 150M mostly small objects (item stacks, block states, strings), so this saves memory without
removing anything. Java 21 does not know the flag and refuses to start, so the OalgoCraft Launcher,
`launch_client.py`, `setup_test_server.py` and `server_loader.py` add it only when the Java they start is 25 or newer
(`scripts/jvm_flags.py`). Minecraft 26.4 requires Java 25, so on 26.4 the flag always applies.

Client, singleplayer copy of `RamBench`, render distance 10. With "teleports", a datapack moves the player 3,000 blocks
twice, 90 s apart, and the GC log is kept (`scripts/au_client_measure.py --teleports 2`). After two `jcmd GC.run`:
"objects" is the class histogram total (object bytes only, the steadiest figure), "live heap" is G1's used heap,
which moves by several hundred MB between identical runs.

| Java | -Xmx | Load | Objects | Live heap | RSS | Full GCs (until JEI / after) | Start | JEI |
|---|---|---|---|---|---|---|---|---|
| 21 | 8G | none (7 runs, pass 10) | 6,365–6,458 MB | 6,667–6,985 MB | 12,580–12,647 MB | not logged | 297–402 s | 28.6–35.1 s |
| 25 | 8G | none (5 runs) | 5,815–5,972 MB | 6,294–7,045 MB | 12,251–12,338 MB | not logged | 285–301 s | 27.2–27.9 s |
| 21 | 8G | teleports | 6,551 MB | 7,348 MB | 12,664 MB | 2 / 3 | 310 s | 29.7 s |
| 25 | 8G | teleports | 5,864 MB | 6,107 MB | 12,220 MB | 1 / 1 | 582 s (slow start, see below) | 27.8 s |
| 21 | 7G | teleports | not taken | 6,541 MB | 11,564 MB | **42 / 255** | 322 s | 65.8 s |
| 25 | 7G | teleports (2 runs) | 5,879 / 5,875 MB | 6,722 / 6,050 MB | 11,228 / 11,226 MB | 3 / 18 and 5 / 13 | 551 (slow) / 305 s | 32.0 / 32.1 s |

Server, `au_measure.py` (boot, then two GCs): live heap 3,455 MB on Java 21, **3,164 MB** on Java 25 (−8 %), same
61,996 recipes and the same log errors. Chunk generation with `bench_server.py`, radius 320, 2/8 GB:

| Java | Chunks/s | MSPT median / max | GC total (count) | Peak RSS |
|---|---|---|---|---|
| 21 (two runs) | 10.19 / 11.28 | 5.3 / 47.0 and 5.1 / 48.9 | 3,080 ms (344) / 2,340 ms (249) | 7,905 / 7,924 MB |
| 25 | 13.13 | 3.4 / 6.0 | 928 ms (78) | 7,599 MB |

Findings:
- The client's objects take about 0.5 GB less (−8 %: 6,365–6,458 MB on Java 21, 5,815–5,972 MB on Java 25), and
  the server's live heap about 0.3 GB less (−8 %).
- The RAM the process takes (RSS) goes down less: about −0.32 GB at 8G (12,611 → 12,290 MB on average). G1 grows the heap towards `-Xmx`
  anyway, so RSS stays about `-Xmx` + 4.2 GB. What Java 25 mainly buys is headroom: far fewer Full GCs (each one a
  stall of about a second in the client) and a faster JEI start when the heap is tight.
- **7G is still not enough**, even on Java 25. The heap stays 85–90 % full and G1 falls back to Full GCs while the
  world loads and JEI builds its index (3–5 before JEI, 13–18 more by the second teleport). On Java 21 the same test
  ran 297 Full GCs. The launcher default stays 8 GB.
- The server generated chunks no slower, with fewer and shorter pauses. The two Java 21 runs differ by 10 % in
  chunks/s, so one Java 25 run is not proof that it is faster.
- Start time: 6 of 8 Java 25 starts took 285–305 s (Java 21: 297–402 s in 9 starts). Two Java 25 starts took
  551 s and 582 s, and the cause is not known. In both, every phase was slower, including the first seconds of
  scanning the mod jars (44–56 s instead of 10 s), which is before most of the JVM's own work. GC pauses explain only
  15 s of it. Three more Java 25 starts right after each other were normal (285, 291, 288 s). Watch for it in play.
- No new errors on Java 25 (13 client starts compared with 9 on Java 21). The client log has the same GeckoLib, KubeJS and GLFW messages in the same numbers.
  Ars Nouveau's bundled Lucene prints a one-line warning that it does not know Java 25's Vector API; it falls back
  to its plain code path.
- Also run on Java 25 with the flag: the 16-Age progression test and `feature_test.py` (Age lock, Curios slot,
  classes, spawn gate, force-loaded chunks) all pass; `block_grid_sweep.py` placed all 42,474 block ids with no crash
  (the same 10 blocks EnderIO and Forbidden Arcanus disable were refused) and the server stayed at 20 TPS. Sable
  physics, assembled with `/sable assemble connected` as in Pass 8: an oak platform fell and floats on the sea, a
  levitite platform stayed at y 250, a platform with a creative motor (-256 RPM) and an andesite propeller climbed
  from y 144 to y 180 and hovered, and Sable's own `jenga` stack ran with 15 sub-levels at 20 TPS. The core mod builds
  on JDK 25 and still targets Java 21 bytecode. Not tested: client FPS.

### MC 26.4 client boot-time pass (JVM flags, PackForge, JDK 25 AOT)

2026-12-20, secondary Windows test machine (GTX 1060, Temurin `25.0.5.1+2-LTS`, `-Xmx8G`, 332 client mods). Each row
measures `T0` (first log line) to `Connecting to` (title screen / quick-play start) in an interactive session:

| Variant | PackForge 1.4.3 | Client JVM flags | `build_cl` | `setting_user` | `reload_start` | `sound_done` | Boot to title | Errors |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Cold baseline | No | `-Xms1G`, dedup, `8M`, `IHOP=15` | 17.11 s | 116.62 s | 129.71 s | 176.71 s | 229.91 s | 5 |
| `pf_default_timed` | Default + timings | `-Xms1G`, dedup, `8M`, `IHOP=15` | 9.42 s | 97.31 s | 109.93 s | 155.74 s | 216.76 s | 4 |
| `pf_tuned` | Tuned (`atlasCap=false`) | `-Xms1G`, dedup, `8M`, `IHOP=15` | 9.50 s | 98.03 s | 110.87 s | 152.24 s | 216.88 s | 4 |
| `pf_tuned_xms4g_nodedup` | Tuned (`atlasCap=false`) | `-Xms4G`, no dedup, `16M`, `IHOP=35` | 9.16 s | 96.65 s | 111.09 s | 153.49 s | 209.05 s | 4 |
| Warm baseline | No | `-Xms1G`, dedup, `8M`, `IHOP=15` | 8.63 s | 94.74 s | 108.36 s | 149.17 s | 200.79 s | 4 |
| **Shipped (`no_pf_xms4g_nodedup`)** | **No** | **`-Xms4G`, no dedup, `16M`, `IHOP=35`** | **8.09 s** | **88.62 s** | **99.88 s** | **142.98 s** | **193.95 s** | **4** |
| Optional JEP 483 AOT cache | No | shipped + `-XX:AOTCache=<file>` (805 MB) | 7.48 s | 85.59 s | 95.76 s | 134.80 s | **181.44 s** | 4 |

Findings:
- **Shipped:** `scripts/jvm_flags.py` (`client_args`) and `launcher/Services/MinecraftLaunchService.cs` (`ClientGcFlags`)
  now use `-Xms4G` (clamped to `-Xmx`), `-XX:G1HeapRegionSize=16M`, `-XX:InitiatingHeapOccupancyPercent=35`, and drop
  `-XX:+UseStringDeduplication`. Warm boot-to-title improved by **−6.84 s** (`200.79 → 193.95 s`), with FML/mod loading
  dropping **−6.12 s** (`94.74 → 88.62 s`).
- **PackForge 1.4.3 rejected:** +15–16 s slower than vanilla warm controls on MC 26.4 (with `FONT_BITMAP_CACHE`,
  `MODEL_ADAPTIVE_BATCHING`, `MODEL_DUPLICATE_CACHE`, and `ATLAS_CAP` reported unavailable on 26.4).
- **Reload breakdown captured during profiling:** `ModelManager` ~124 s CPU (`63,983` tasks, `101,930` resolved model
  files), `AtlasManager` ~89 s CPU (`items.png` source enumeration 29.3 s, `blocks.png` decode 21.3 s / stitch 14.0 s),
  Tinkers' `DynamicTextureLoader` 27.0 s CPU, `ModelGatherer` 10.4 s, `LazyJsonDataManager` 9.3 s, `GuideME` 6.1 s,
  `Shader Loader` 5.9 s.
- **JDK 25 JEP 483 AOT cache (follow-up candidate, not yet automated in launcher):** recording a clean exit once
  (`-XX:AOTMode=record`) and dumping with the exact profile `--add-exports`/`--add-opens`/`--enable-native-access` flags
  (`-XX:AOTMode=create`, 40.9 s, 805 MB) cut another **−12.51 s** (`193.95 → 181.44 s`, **−19.35 s / −9.6%** vs warm
  baseline) with zero AOT errors.

### MC 26.4 dedicated server GC, chunk distance, and storage pass

2026-12-21, isolated port `25567` on the test host (Ryzen 7 9700X, Temurin `25.0.5.1+2-LTS`, `-Xmx8G`, 331 live jars,
fresh `level-seed=2026`, Chunky radius `240` = `961` chunks, `save-all flush`, + 25 s post-gen settle):

| Variant | JVM flags (`-Xmx8G`) | `server.properties` & mod configs | Boot wall | MC `Done` | Chunky c/s | `save-all` | Region MB | MSPT med / max | GC pauses (Conc / Meta) | GC total / max | Peak RSS |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A (`origin/main` baseline + heavy props) | `-Xms2G`, `8M`, `IHOP=15`, dedup, shrink | `vd=32`, `sd=16`, `deflate`, stock DH/SC | 120.09 s | 24.40 s | 30.22 | 5.83 s | 20.92 | 3.00 / 4.00 ms | 226 (37 / 18) | 3,279 ms / 83.9 ms | 5,739 MB |
| B (live hotfix JVM + tuned props/configs) | `-Xms2G`, `16M`, `IHOP=35`, no dedup/shrink | `vd=12`, `sd=8`, `deflate`, tuned DH/SC | 77.63 s | 15.81 s | 36.74 | **1.10 s** | **20.94** | 2.51 / 4.04 ms | 159 (28 / 18) | 2,112 ms / 96.4 ms | 7,159 MB |
| C (**shipped JVM** + `lz4` test) | `-Xms4G`, `16M`, `IHOP=45`, `MaxPause=100`, `New=20`, `Res=15`, `CC=512m`, `Meta=512m` | `vd=12`, `sd=8`, `lz4`, tuned DH/SC | 77.99 s | **12.69 s** | 36.22 | 1.91 s | 28.96 | **2.40 / 3.92 ms** | **100 (13 / 2)** | **1,966 ms / 89.3 ms** | 7,207 MB |

Findings:
- **G1GC server profile (`scripts/jvm_flags.py`):** moving from `8M`/`IHOP=15`/dedup/shrink to `-Xms4G`, `16M` regions,
  `IHOP=45`, `MaxGCPauseMillis=100`, `G1NewSizePercent=20`, `G1ReservePercent=15`, `ReservedCodeCacheSize=512m`, and
  `MetaspaceSize=512m` cut total GC pauses **−55.8%** (`226 → 100`), Concurrent Mark cycles **−64.9%** (`37 → 13`),
  `Metadata GC Threshold` pauses **−88.9%** (`18 → 2`), `G1 Humongous Allocation` pauses (`2 → 0`), and total GC pause
  time **−40.0%** (`3,279 → 1,966 ms`), while eliminating idle `CodeCache GC Threshold` pauses (`2 → 0`) and keeping max
  GC pause under 90 ms (vs 227.5 ms at `MaxGCPauseMillis=200` / `G1NewSizePercent=30`).
- **Chunk distances & storage:** lowering `view-distance` from `32` (`4,225` chunks/player) to `10`–`12` (`441`–`625`
  chunks/player; Distant Horizons renders 64-chunk LODs beyond vanilla distance) and `simulation-distance` from `16`
  (`1,089` ticking chunks) to `8` (`289` ticking chunks) cut `save-all flush` by **−81.1%** (`5.83 → 1.10 s`) and lifted
  Chunky throughput **+20%**. With `sync-chunk-writes=true`, `deflate` beat `lz4` on both flush time (`1.10` vs `1.91 s`)
  and disk footprint (`20.94` vs `28.96 MB`), so `region-file-compression=deflate` and `sync-chunk-writes=true` stay default.
- **Mod configs:** `config/DistantHorizons.toml` now excludes pocket/spatial dimensions (`ae2:spatial_storage`,
  `compactmachines:compact_world`, `irons_spellbooks:pocket_dimension`), caps `generationRequestRateLimit=20`,
  `syncOnLoadRateLimit=50`, `threadRunTimeRatio="0.25"`, `threadPriority=3`, and sets client `lodBiomeBlending=1` (`3x3`);
  `config/servercore/config.yml` enables `prevent-moving-into-unloaded-chunks: true` (mitigating fast-flight watchdog
  stalls) and `item-merge-radius: 1.5` while leaving `activation-range` and `dynamic` disabled to protect modded machines.
- **Host RAM headroom:** live `gc.log.1` showed a 24.7 s evacuation pause (`Sys=14.12 s`) caused by Windows paging when
  `-Xmx20G` competed with other 32 GB host workloads; steady-state server live set is 2.3–3.5 GB (peak committed 6–7 GB),
  so `-Xms4G -Xmx12G` is recommended on 32 GB multi-use hosts (`-Xms4G -Xmx8G` minimum default).

## What runs in the pack for performance

**Server and client:**
- ModernFix
- FerriteCore
- Lithium
- Noisium (forked)
- Structure Layout Optimizer
- Clumps
- AI Improvements
- FastSuite
- FastFurnace
- Packet Fixer
- Alternate Current (redstone, server side)
- Let Me Despawn (despawns mobs that picked up items)

**Client only:**
- Sodium and Sodium Extra
- Iris
- ImmediatelyFast
- Entity Culling
- More Culling
- Dynamic FPS
- BadOptimizations
- Particle Core
- Create Smart Bounds

**Start-up:** Ksyxis.

**Tools:** Spark and Chunky.

**Considered and rejected:**
- C2ME: hangs with AE2.
- Async Locator: an open watchdog-crash issue.
- ServerCore: Create desync reports.
- Carry On: duplication and a way around the Age lock.

## Oalgocraft-core

- **Faster Age lookups.** The core mod checks every inventory slot of every player against the Age rules. The Age
  of each item is now cached in a flat array indexed by the item's registry id. A lookup is one array read: no
  hashing, no allocation.
- **Less frequent inventory scan.** The scan for locked stacks runs every 4 ticks instead of every tick, staggered by
  player, so players are not all scanned on the same tick. Using, placing, attacking with, picking up and crafting
  locked items are still refused by their own events on the same tick. Players at the top Age skip the scan.

## Tools

| Script | What it does |
|---|---|
| `scripts/bench_server.py` | JVM and storage A/B on a fresh world, with an optional chunk-loading pass |
| `scripts/profile_server.py` | One profiled Chunky run: MSPT, GC pauses (JFR), heap and RSS |
| `scripts/bench_client.py` | Client start-up time and memory, per JVM / ModernFix variant |
| `scripts/jvm_flags.py` | The flag profiles used by the test server, the package and the benchmarks |
| `jfr view hot-methods <file>` | CPU hot spots of a recording; `profile_server.py --jfr profile` records one |
