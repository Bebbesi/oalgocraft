# OalgoCraft Dedicated Server Manager (`OalgoCraft.Server.exe`)

Windows desktop server manager for **OalgoCraft** (**Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, **Java 25 LTS**; platform versions read from `scripts/platform.json` when run inside a repository clone). Built with `.NET 8` Windows Forms (`net8.0-windows`) on top of GPUcraft with an OalgoCraft pack management layer and shipped as a standalone single-file executable **`OalgoCraft.Server.exe`** on the [GitHub Releases](https://github.com/Bebbesi/oalgocraft/releases/latest) page.

---

## Key Capabilities & Recent Server Manager Updates

- **Standalone single-file `OalgoCraft.Server.exe`:** When published with `dotnet publish`, runs with zero sidecar DLL dependencies required for day-to-day server operation.
- **Full Watchdog panel on the `SERVER` tab:**
  - Crash detection & automatic restart with a built-in **crash-loop circuit breaker** (stops auto-restarting after `3` crashes within `10` minutes).
  - Freeze-timeout monitoring (default `120s`) and scheduled periodic graceful restarts (`0` = disabled, `1..10080` minutes).
  - **5 customizable RCON `/say` restart broadcast message slots:** `5 min`, `1 min`, `30 sec`, `10 sec`, and `Restarting now`, sent in-game before saving the world and restarting.
  - Compact Watchdog status card also remains visible on **Overview**.
- **Live Mod Search bar on `MODS & WORLDS`:** Case-insensitive real-time filename filtering across installed server JARs, with a Clear button and live match counter.
- **JDK 25 Generational ZGC + Netty flags, tuned `server.properties`, & `-XX:AOTMode=off`:**
  - Defaults to JDK 25 Generational ZGC (`-Xms8G -Xmx12G -XX:ZAllocationSpikeTolerance=5 -XX:ZUncommitDelay=300 -XX:+AlwaysPreTouch -XX:+UseCompactObjectHeaders`; `-XX:SoftMaxHeapSize=Xmx-2G` only on `>= 16 GB` heaps) for sub-millisecond STW pauses (eliminating 370+ ms G1 Remark pauses) and fixed-heap `-Xms == -Xmx` when running tuned G1GC (`2–128G`, `8G` minimum, `12G` recommended), while preserving leading comment headers and all custom flags in `user_jvm_args.txt`. `-Dio.netty.transport.noNative=true` is emitted on Windows only so Linux hosts keep Netty `epoll`.
  - Seeds missing `server.properties` with pack performance defaults (`view-distance=12`, `simulation-distance=8`, `region-file-compression=lz4`, `sync-chunk-writes=false`, `network-compression-threshold=512`, `entity-broadcast-range-percentage=75`) without ever overwriting existing owner configs.
  - `AotCacheService` explicitly passes **`-XX:AOTMode=off`** on Java 25+ by default (Project Leyden AOT is strictly opt-in via `OALGO_ENABLE_AOT=1` to prevent `JDK-8397398` C2 `SIGSEGV` crashes during NeoForge 26.4 dynamic class unloading), keeping `.oalgo-aot/` empty.
  - Automatically adds `--enable-native-access=ALL-UNNAMED` on Java 25+.
- **`Mekanism*` config & world safety:** Pack updates preserve `world/`, `server.properties`, `ops.json`, `whitelist.json`, `banned-*.json`, and live server `Mekanism*` configs (`0` unwanted `.bak` overwrites).
- **Last recorded live `v1.0.22` server benchmark** (`120` fused JARs, `view-distance=32`, `simulation-distance=16`, `-Xms2G -Xmx12G`):
  - **`Done (9.876s)!`** (`58.1s` wall-clock boot)
  - **`20.000 TPS`** overall (`7.619 ms/tick`), Overworld **`20.000 TPS` (`1.886 ms/tick`)** across 36 dimensions
  - **`7,622.9 MB` RSS** (`3,516 MiB` live G1 heap used / `6,512 MiB` committed)
  - **`0` FATAL / `0` ERROR / `21` WARN** (`-89.5%` vs `v1.0.21`)

---

## Navigation Pages

| Page | Capabilities |
|---|---|
| **Overview** | Start / graceful Stop / Restart / Kill controls, live TPS / MSPT / player count (from GPUCraft `.oalgo-metrics.json` with automatic RCON fallback), compact Watchdog health card, CPU / RAM / temperature monitor, and NVIDIA CUDA GPU readiness probe. |
| **Server** | OalgoCraft pack installation & updates (via `scripts/server_loader.py` when run inside a repo clone), EULA acceptance, interactive server console (stdin or external RCON attach; leading `/` is stripped), and the full **Watchdog & 5-slot RCON restart message** configuration panel. |
| **Giocatori (Players)** | Live online player list with click-to-run admin actions (Kick, Ban, Pardon, Heal, Feed, Clear Effects, Kill, XP, Gamemode, OP, TP Spawn, Clear Inv, Whisper). |
| **Mods & Worlds** | Searchable `mods/*.jar` browser, Add/Remove `.jar`, world selector, and full ZIP server backup & restore (uses Windows Restart Manager to detect external `session.lock` handles safely). |
| **Settings** | Java 25 executable auto-discovery, JDK 25 ZGC / fixed-heap G1 memory allocation (`2–128 GB`, `8 GB` minimum / `12 GB` recommended), and GPUCraft CUDA driver/toolkit diagnostics and mod installer. |

---

## Project Layout

```text
serverlauncher/
  NeoForgeServerManager.csproj      # .NET 8 WinForms app (AssemblyName: OalgoCraft.Server)
  MainForm.cs                       # 5-page UI (Overview, Server, Players, Mods & World, Settings)
  PlayerActionsDialog.cs            # Admin actions modal for online players
  UiControls.cs                     # Dark OalgoCraft theme controls & metric tiles
  Build.ps1                         # Release build + OalgoCraftServer-win-x64.zip packager
  Services/
    ServerProcessService.cs         # Direct Java launch via @user_jvm_args.txt + NeoForge win_args.txt
    ServerWatchdogService.cs        # Crash-loop breaker, freeze detector, scheduled restarts & 5-slot /say warnings
    AotCacheService.cs              # Explicit -XX:AOTMode=off default on Java 25+; opt-in Leyden AOT
    ServerFilesService.cs           # Heap writer, mod search filter, Restart Manager lock detection, backup/restore
    OalgoPackService.cs             # Repo detection, NeoForge args discovery, server_loader.py bridge
    PackPlatform.cs                 # Reads scripts/platform.json (MC 26.4, NeoForge 26.4.0.32-beta, Java 25)
    ServerMetricsService.cs         # GPUCraft .oalgo-metrics.json reader + RCON metrics fallback
    ServerStatusService.cs          # Local MC 26.4 Server List Ping client (protocol 778)
    RconClient.cs                   # Built-in Source RCON client
    AppSettings.cs                  # Persisted settings in %LOCALAPPDATA%\OalgoCraftServer\settings.json
    NvidiaGpuBackendProbe.cs        # NVIDIA GPU / CUDA driver & toolkit detection for GPUCraft
```

---

## Build & Package

Requires the **.NET 8 SDK** on Windows (`net8.0-windows`).

```powershell
# Build Release (multi-file output under serverlauncher\bin\Release\net8.0-windows\)
dotnet build serverlauncher\NeoForgeServerManager.csproj -c Release

# Publish standalone single-file OalgoCraft.Server.exe
dotnet publish serverlauncher\NeoForgeServerManager.csproj -c Release -r win-x64 --self-contained false -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true

# Or package the multi-file Release output into OalgoCraftServer-win-x64.zip
.\serverlauncher\Build.ps1
```

Manager settings are saved to `%LOCALAPPDATA%\OalgoCraftServer\settings.json` (kept strictly separate from the client launcher settings in `%APPDATA%\OalgoCraftLauncher\`).

For full dedicated server setup, JVM flags, and performance tuning, see [documentation/SERVER.md](../documentation/SERVER.md) and [documentation/PERFORMANCE.md](../documentation/PERFORMANCE.md).
