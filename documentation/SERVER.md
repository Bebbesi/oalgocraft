# OalgoCraft Dedicated Server Guide (`v1.0.73`)

This guide covers installing, running, tuning, and operating an **OalgoCraft `v1.0.73`** dedicated server on **Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, and **Eclipse Temurin Java 25 LTS** (Generational ZGC).

- **Active server mod count:** **`142` live server JARs** (incl. `FastWorkbench-NeoForge-26.4.jar`, `create-aeronautics-bundled-26.4-1.3.2.jar`, `sable-neoforge-26.4-2.0.7.jar`, `latexcraft-1.0.0.jar`, `nuclearcraftneohaul-26.4.jar`, `celestech-26.4.jar`, `xenoflux`, `create-low-heated`, `create-control`, `fbxskins-1.3.0.jar`, `12` dual performance JARs incl. `ModernFix-mVUS`, `Does It Tick?`, `Cerulean`, `Neruina`, `Krypton Reno` with native Windows x86_64 `RecastXZ 3` compression, and server-only `gpucraft-2.0.6.jar`). All **18 client-only JAR prefixes** (`Sodium-Suite`, `Iris`, `FancyMenu-Suite`, `ETF-EMF-Suite`, `ClientQoL-Suite`, `TR7ZW-Suite`, `AmbientSounds-Suite`, `CrashAssistant`, `More Culling`, `InventoryProfilesNext`, `libIPN`, `oalgocraft-client`, `Gnetum`, `Ixeris`, `RRLS`, `RSLS`, `Sodium Leaf Culling`, `Sodium Options API`) are stripped automatically via `scripts/package.py` so they never load on the server.
- **Verified `v1.0.73` live boot telemetry** (`142/142` JARs, JDK `25.0.5.1` Generational ZGC `-XX:+UseZGC -XX:+UseCompactObjectHeaders -XX:AOTMode=off`):
  - **Boot:** **`Done (8.700s)!`** (isolated smoke test: `Done (6.017s)!`)
  - **Networking:** `Compression will use RecastXZ 3 (Windows x86_64)`
  - **Tick Rate:** **`20.000 TPS`** (`0.40–2.97 ms/tick` idle)
  - **Logs:** **`0` FATAL**, **`0` ERROR**, **`0` Mixin errors**, Create bedrock-drill protection (`v1.0.72` parity) active.

---

## 1. Quick Start Options

### Option A — Standalone Server Manager (`OalgoCraft.Server.exe`, Recommended on Windows)

Download **`OalgoCraft.Server.exe`** and **`modpack.zip`** from the [GitHub latest Release (`v1.0.73`)](https://github.com/Bebbesi/oalgocraft/releases/latest) (syncing the **142** live server JARs, with all client-only JARs excluded and `gpucraft-2.0.6.jar` included).

- `OalgoCraft.Server.exe` is a standalone Windows desktop manager built on `.NET 8` (**WebView2** dark OalgoCraft theme) with an integrated **1:1 mirrored Web Server Panel** (configurable in **Settings** for localhost, LAN, or Tailscale access with optional password and read-only mode), **INFO PC / WATCHDOG PC** telemetry, RCON controls, Spark profiler, and live Mod Search.
- You can also run `Start OalgoCraft Server.bat` from a repository clone to build/launch the manager directly from source.
- Full manager documentation: [serverlauncher/README.md](../serverlauncher/README.md).

### Option B — Command-Line Repository Loader (`scripts/server_loader.py`)

When running from a git clone of the repository:

```powershell
# Install or update NeoForge 26.4.0.32-beta, configs, kubejs, defaultconfigs, and user_jvm_args.txt
python scripts/server_loader.py --dir C:\oalgocraft-server --xms 8G --xmx 12G --no-start
```

> **Note on `scripts/modlist.lock.json`:** `scripts/platform.json` pins Minecraft `26.4`, NeoForge `26.4.0.32-beta`, and Java `25`. While `scripts/modlist.lock.json` remains on legacy 1.21.1 metadata, `server_loader.py` installs NeoForge and the pack's `config/`, `defaultconfigs/`, and `kubejs/` layers cleanly without overwriting 26.4 mods — place the **142** live server JARs (stripping all client-only JARs and adding `gpucraft-2.0.6.jar`) into `<server>/mods/`.

---

## 2. Server Manager Features (`OalgoCraft.Server.exe` — `v1.0.73`)

The manager provides five navigation pages:

1. **Overview (Dashboard):**
   - One-click **Start**, **Stop** (graceful `/stop`), **Restart**, and **Kill** controls.
   - Live **TPS**, **MSPT**, and online player telemetry streamed from `GPUCraft` (`.oalgo-metrics.json`) with automatic RCON fallback.
   - Live **Watchdog** status card, host CPU/RAM/temperature meters, and **NVIDIA GPU / CUDA readiness** probe for GPUCraft `v2.0.6`.
2. **Server (`SERVER` tab):**
   - Pack installation/update, Minecraft EULA acceptance, and live **Server Console** (forwards commands to stdin or RCON when attaching to an external process).
   - **Full Watchdog Panel** (moved directly onto the `SERVER` tab in `v1.0.22`):
     - Toggle Watchdog monitoring, auto-restart on crash (with **crash-loop breaker**: trips after `3` crashes in `10` minutes), freeze-timeout detection (default `120s`), and scheduled periodic graceful restarts (`0` = disabled, `1..10080` minutes).
     - **5 customizable RCON `/say` restart broadcast message slots**: `5 min`, `1 min`, `30 sec`, `10 sec`, and `Restarting now` (sent in-game before saving and restarting).
3. **Players (`PLAYERS` tab):**
   - Live player list with click-to-manage admin actions: Kick, Ban, Pardon, Heal, Feed, Clear Effects, Kill, XP, Gamemode, OP, TP Spawn, Clear Inventory, and Whisper.
4. **Mods & World (`MOD & WORLD` tab):**
   - Installed `.jar` list with a live **Mod Search bar** (instant case-insensitive filename filtering + Clear button and match counter), Add/Remove `.jar`, world selector, and full ZIP backup/restore with exclusive-handle safety checks.
5. **Settings (`SETTINGS` tab):**
   - Java 25 executable auto-discovery, heap size (`-Xms2G` + configurable `-Xmx`, 8 GB minimum / 12 GB recommended), `server.properties` editor, and GPUCraft CUDA toggle.

---

## 3. Recommended JVM Flags (`user_jvm_args.txt`)

OalgoCraft `v1.0.26` ships with tuned **Java 25 LTS G1GC + Netty** flags (`scripts/jvm_flags.py --profile g1`, PR `#361`, updated in PR `#674`). Raising `InitiatingHeapOccupancyPercent` to **`65`** and `MaxHeapFreeRatio` to **`60`** keeps Remark-shrunk occupancy (`40%`) 25 points below IHOP, eliminating Concurrent Mark thrashing at ~54% live occupancy while bounding Netty 4 off-heap direct buffers, capping GC log disk usage at 15 MiB, and explicitly disabling Project Leyden AOT:

```text
-Xms2G
-Xmx12G
-XX:+UseG1GC
-XX:+ParallelRefProcEnabled
-XX:MaxGCPauseMillis=100
-XX:+UnlockExperimentalVMOptions
-XX:+DisableExplicitGC
-XX:G1NewSizePercent=20
-XX:G1MaxNewSizePercent=40
-XX:G1HeapRegionSize=16M
-XX:G1ReservePercent=12
-XX:G1HeapWastePercent=5
-XX:G1MixedGCCountTarget=4
-XX:InitiatingHeapOccupancyPercent=65
-XX:+G1UseAdaptiveIHOP
-XX:G1MixedGCLiveThresholdPercent=90
-XX:G1RSetUpdatingPauseTimePercent=5
-XX:SurvivorRatio=16
-XX:+PerfDisableSharedMem
-XX:MaxTenuringThreshold=4
-XX:ReservedCodeCacheSize=512m
-XX:MetaspaceSize=512m
-XX:MaxDirectMemorySize=2G
-Dio.netty.allocator.maxOrder=9
-Dio.netty.allocator.numHeapArenas=4
-Dio.netty.allocator.numDirectArenas=4
-Dio.netty.recycler.maxCapacityPerThread=1024
-Dio.netty.allocator.useCacheForAllThreads=false
-XX:+UseStringDeduplication
-XX:G1PeriodicGCInterval=60000
-XX:SoftRefLRUPolicyMSPerMB=10
-XX:MinHeapFreeRatio=20
-XX:MaxHeapFreeRatio=60
-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=3,filesize=5M
-Dneoforge.readTimeout=300
-XX:AOTMode=off
```

### Important Java 25 Server Notes

- **Always keep `-XX:AOTMode=off` (and `.oalgo-aot/` empty):** `ServerProcessService` / `AotCacheService` automatically passes `-XX:AOTMode=off` on Java 25+ unless `OALGO_ENABLE_AOT=1` is explicitly set. Project Leyden AOT is disabled in production to prevent `JDK-8397398` C2 `SIGSEGV` crashes during NeoForge 26.4 dynamic class unloading.
- **Do NOT add `-XX:+UseCompactObjectHeaders` with G1GC:** Omitted intentionally on G1 due to a Temurin `25.0.5.1+2-LTS` G1 concurrent-mark `nKlass` segfault under modded heap load. Only enable `-XX:+UseCompactObjectHeaders` if switching to Generational ZGC (`scripts/jvm_flags.py --profile zgc`).
- **Native access flag:** `OalgoCraft.Server.exe` automatically passes `--enable-native-access=ALL-UNNAMED` on Java 25+ so `oshi-core-ffm` and native libraries start without FFM access warnings.
- **Heap sizing:** Minimum **`-Xmx8G`**, recommended **`-Xmx12G`** for multiplayer with high view distance (`view-distance=32`, `simulation-distance=16`) and Distant Horizons LOD sync. Keep `-Xms2G` so G1 can uncommit idle heap back to the OS.

---

## 4. Safe Server Upgrades & Preserved Files

When updating an existing live server to a new OalgoCraft release, **preserve** the following server-owned state:

| Preserved File / Folder | Reason |
|---|---|
| `world/` (and `world/level.dat`, `world/datapacks/`) | Player builds, claims, chunks, and active world datapacks |
| `server.properties` | Custom port, `view-distance`, `simulation-distance`, RCON password, MOTD, `online-mode` |
| `ops.json`, `whitelist.json`, `banned-players.json`, `banned-ips.json` | Operator and access lists |
| `config/Mekanism/` (and all `Mekanism*` server configs) | Preserves live server energy/generator/worldgen tuning without triggering Mekanism `.bak` rewrites |
| `libraries/` | NeoForge `26.4.0.32-beta` runtime libraries |

Always mirror:
- `mods/` -> exact fused server JAR set (remove obsolete unfused or client-only JARs so duplicate mod IDs cannot conflict; include `v1.0.26` `oalgocraft-core-1.0.0-mc26.4.jar` and `Quark-Suite-26.4.jar` for worldgen deadlock protection).
- `kubejs/` (including the 16 bilingual GuideME Age books), `defaultconfigs/`, and updated non-Mekanism `config/` files (including `config/oalgocraft/day_night_cycle.json`, `config/dragonlib-common.toml` `thread_count = 2`, and `config/valkyrienskies/valkyrienskies-core-server.toml` `physicsThreads = 0`, `terrainBakingThreads = 4`).
- `user_jvm_args.txt` -> canonical `#361`/`#674` G1GC + Netty template (`IHOP=65`, `MaxHeapFreeRatio=60`, `-XX:AOTMode=off`).

---

## 5. GPUCraft `v2.0.6` & Thread-Pool Tuning

- **Asymmetric day/night cycle (`#1054`):** Configured via `config/oalgocraft/day_night_cycle.json` (`DayNightCycleConfig` / `DayNightCycleController` in `oalgocraft-core`). Defaults keep the 24,000-tick Overworld period with `dayRate = 2/3` (**15 min day**) and `nightRate = 2.0` (**5 min night**).
- **Worldgen deadlock protection (`10464af3`):** Two-layer fix in `oalgocraft-core` (`ServerLevelDifficultyDeadlockMixin`) and `Quark-Suite` (`patch_quark_forgotten_worldgen_deadlock_26_4.py`) prevents off-thread `ServerLevel.getCurrentDifficultyAt()` deadlocks during chunk generation.
- **GPUCraft `v2.0.6`** (`gpucraft-2.0.6.jar`, server-only; upgraded from `v2.0.5` in the `v1.0.22` baseline) accelerates chunk/worldgen math on hosts equipped with an NVIDIA CUDA GPU and streams live TPS/MSPT/player telemetry to `.oalgo-metrics.json` for `OalgoCraft.Server.exe`. On hosts without a CUDA GPU, it falls back gracefully to CPU without errors.
- **Valkyrien Skies 2 (`#366` `OalgoKrunchIdleSkip`):** Automatically skips `KrunchJni64` physics thread spawning on ship-free dimensions, cutting idle server allocation churn by **`-97%`** (`1.8–4.3 GiB/s` eliminated) and reducing thread creation from `44,511/20s` to `0`.
- **Distant Horizons & SeedGen (`#360`, `#383`, `#389`):** Fixed `ChunkUpdateQueueManager` busy-spin (`37.9%` idle server CPU) and MP `WORLD_REGISTRIES` loading. Players joining with matching datapacks get real Terratonic/Terralith/Biomes O' Plenty LOD generation; if a server includes extra world-only datapacks, DH cleanly falls back to server-streamed LODs with zero errors.

---

## 6. Networking, Voice Chat & RCON

| Port | Protocol | Service |
|---:|---|---|
| `25565` | TCP | Minecraft multiplayer game traffic |
| `24454` | UDP | Simple Voice Chat (`voicechat` in `VoiceChat-Suite-26.4.jar`) |
| `25575` | TCP (localhost only) | RCON for `OalgoCraft.Server.exe` Watchdog broadcasts & admin commands |

Keep RCON bound to localhost (`127.0.0.1`) or a private firewall rule; never expose port `25575` to the public internet.

For deeper JVM profiling, benchmark tables, and client/server memory optimization details, see [PERFORMANCE.md](PERFORMANCE.md).
