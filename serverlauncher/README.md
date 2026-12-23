# OalgoCraft Dedicated Server Manager (`OalgoCraft.Server.exe` — `v1.0.22`)

Windows desktop server manager for **OalgoCraft `v1.0.22`** (**Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, **Java 25 LTS**, **`120` fused server JARs**). Built with `.NET 8` Windows Forms (`net8.0-windows`) on top of GPUcraft with an OalgoCraft pack management layer and shipped as a standalone single-file executable **`OalgoCraft.Server.exe`** on the [GitHub Releases](https://github.com/Bebbesi/oalgocraft/releases/latest) page.

---

## What's New in `v1.0.22`

- **Standalone single-file `OalgoCraft.Server.exe`:** Published with zero sidecar DLL dependencies required for day-to-day server operation.
- **Full Watchdog panel on the `SERVER` tab:**
  - Crash detection & automatic restart with a built-in **crash-loop circuit breaker** (stops auto-restarting after `3` crashes within `10` minutes).
  - Freeze-timeout monitoring (default `120s`) and scheduled periodic graceful restarts (`0` = disabled, `1..10080` minutes).
  - **5 customizable RCON `/say` restart broadcast message slots:** `5 min`, `1 min`, `30 sec`, `10 sec`, and `Restarting now`, sent in-game before saving the world and restarting.
  - Compact Watchdog status card also remains visible on **Overview**.
- **Live Mod Search bar on `MOD & WORLD`:** Case-insensitive real-time filename filtering across all `120` installed server JARs, with a Clear button and live match counter.
- **Tuned `#361` G1GC + Netty flags & `-XX:AOTMode=off`:**
  - Writes `-Xms2G` + configured `-Xmx` (`8G` minimum, `12G` recommended) to `user_jvm_args.txt` while preserving the pack's G1GC, Netty arena, and read-timeout flags.
  - `AotCacheService` explicitly passes **`-XX:AOTMode=off`** on Java 25+ by default (Project Leyden AOT is strictly opt-in via `OALGO_ENABLE_AOT=1` to prevent `JDK-8397398` C2 `SIGSEGV` crashes during NeoForge 26.4 dynamic class unloading), keeping `.oalgo-aot/` empty.
  - Automatically adds `--enable-native-access=ALL-UNNAMED` on Java 25+.
- **`Mekanism*` config & world safety:** Pack updates preserve `world/`, `server.properties`, `ops.json`, `whitelist.json`, `banned-*.json`, and live server `Mekanism*` configs (`0` unwanted `.bak` overwrites).
- **Verified live `v1.0.22` server performance** (`120` fused JARs, `view-distance=32`, `simulation-distance=16`, `-Xms2G -Xmx12G`):
  - **`Done (9.876s)!`** (`58.1s` wall-clock boot)
  - **`20.000 TPS`** overall (`7.619 ms/tick`), Overworld **`20.000 TPS` (`1.886 ms/tick`)** across 36 dimensions
  - **`7,622.9 MB` RSS** (`3,516 MiB` live G1 heap used / `6,512 MiB` committed)
  - **`0` FATAL / `0` ERROR / `21` WARN** (`-89.5%` vs `v1.0.21`)

---

## Navigation Pages

| Page | Capabilities |
|---|---|
| **Overview** | Start / graceful Stop / Restart / Kill controls, live TPS / MSPT / player count (from GPUCraft `.oalgo-metrics.json` with automatic RCON fallback), compact Watchdog health card, CPU / RAM / temperature monitor, and NVIDIA CUDA GPU readiness probe. |
| **Server** | OalgoCraft pack installation & updates (via `scripts/server_loader.py` when run inside a repo clone), EULA acceptance, interactive server console (stdin or external RCON attach), and the full **Watchdog & 5-slot RCON restart message** configuration panel. |
| **Players** | Live online player list with click-to-run admin actions (Kick, Ban, Pardon, Heal, Feed, Clear Effects, Kill, XP, Gamemode, OP, TP Spawn, Clear Inv, Whisper). |
| **Mods & World** | Searchable `mods/*.jar` browser (`120` fused server JARs), Add/Remove `.jar`, world selector, full ZIP server backup & restore (uses Windows Restart Manager to detect external `session.lock` handles safely), and Windows server-pack ZIP import. |
| **Settings** | Java 25 executable auto-discovery, `-Xms2G` / `-Xmx` memory allocation (`2–128 GB`, `8 GB` minimum / `12 GB` recommended), `server.properties` editor, and GPUCraft CUDA configuration. |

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
    ServerMetricsService.cs         # GPUCraft .oalgo-metrics.json reader + RCON metrics fallback
    RconClient.cs                   # Built-in Source RCON client
    AppSettings.cs                  # Persisted settings in %LOCALAPPDATA%\OalgoCraftServer\settings.json
    NvidiaGpuBackendProbe.cs        # NVIDIA GPU / CUDA driver & toolkit detection for GPUCraft v2.0.5
```

---

## Build & Package

Requires the **.NET 8 SDK** on Windows (`net8.0-windows`).

```powershell
# Build Release
dotnet build serverlauncher\NeoForgeServerManager.csproj -c Release

# Publish standalone single-file OalgoCraft.Server.exe
dotnet publish serverlauncher\NeoForgeServerManager.csproj -c Release -r win-x64 --self-contained false -p:PublishSingleFile=true -p:IncludeNativeLibrariesForSelfExtract=true

# Or package via Build.ps1
.\serverlauncher\Build.ps1
```

Manager settings are saved to `%LOCALAPPDATA%\OalgoCraftServer\settings.json` (kept strictly separate from the client launcher settings in `%APPDATA%\OalgoCraftLauncher\`).

For full dedicated server setup, JVM flags, and performance tuning, see [documentation/SERVER.md](../documentation/SERVER.md) and [documentation/PERFORMANCE.md](../documentation/PERFORMANCE.md).
