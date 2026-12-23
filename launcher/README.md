# OalgoCraft Client Launcher (`v1.0.22`)

Windows WPF desktop launcher for **OalgoCraft `v1.0.22`** (**Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, **Java 25 LTS**). Distributed as a single-file installer/executable **`OalgoCraft-Setup.exe`** on the [GitHub Releases](https://github.com/Bebbesi/oalgocraft/releases/latest) page.

---

## Key Features (`v1.0.22`)

- **One-click install & delta sync:** Automatically downloads and installs **Java 25 LTS**, **Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, the latest **`modpack.zip`** (`config/`, `defaultconfigs/`, `kubejs/`, `resourcepacks/`, `shaderpacks/`), and all **`130` fused `v5` client JARs** (`539` active mod IDs) over **8 parallel HTTPS streams** from Cloudflare R2 via short-lived signed URLs (the launcher holds zero R2 credentials).
- **Non-destructive updates:** Tracks pack-managed files in `.oalgocraft-install.json` so updates only download changed files, remove obsolete unfused JARs cleanly, and never touch personal worlds, screenshots, or extra user-added mods.
- **Host-RAM-aware memory sizing:** `LauncherSettings.ComputeDefaultMemoryGb()` automatically selects:
  - **`12 GB`** on hosts with `>= 24 GB` RAM
  - **`10 GB`** on hosts with `>= 16 GB` RAM
  - **`8 GB`** on smaller hosts
  - Always reserves at least `4 GB` for Windows and native Vulkan / Distant Horizons buffers (`MinMemoryGb = 4`, `MaxMemoryGb = max(4, totalRamGb - 4)`).
- **Tuned `#361` G1GC + Netty 4 defaults (Java 25 LTS):**
  - Starts with `-Xms2G` (capped at `2G` so idle heap uncommits back to Windows) and `-Xmx<MemoryGb>G`.
  - Uses `-XX:MaxHeapFreeRatio=55` + `-XX:InitiatingHeapOccupancyPercent=50` + `-XX:+G1UseAdaptiveIHOP` + `-XX:G1HeapRegionSize=16M` + `-XX:G1PeriodicGCInterval=60000` + `-XX:+UseStringDeduplication` + `-XX:SoftRefLRUPolicyMSPerMB=10`, eliminating the old `MaxHeapFreeRatio=30` vs `IHOP=35` Concurrent Mark thrash loop.
  - Caps off-heap memory: `-XX:ReservedCodeCacheSize=512m`, `-XX:MetaspaceSize=512m`, `-XX:MaxDirectMemorySize=4G`, and Netty 4 direct/heap arena caps (`maxOrder=9`, `numHeapArenas=2`, `numDirectArenas=2`, `recycler.maxCapacityPerThread=1024`, `useCacheForAllThreads=false`).
  - Explicitly passes **`-XX:AOTMode=off`** on Java 25+ (`AotCacheService` keeps Project Leyden AOT opt-in via `OALGO_ENABLE_AOT=1` to avoid `JDK-8397398` C2 crashes and oversized-manifest hangs).
  - Supports switching collectors in settings: **`G1`** (default), **`ZGC`** (`-XX:+UseZGC -XX:ZUncommitDelay=30 -XX:+UseCompactObjectHeaders`), and **`Shenandoah`** (`-XX:+UseShenandoahGC -XX:+UseCompactObjectHeaders`, auto-falls back to G1 if unsupported by the JDK). Note that `-XX:+UseCompactObjectHeaders` is intentionally omitted on G1 to avoid a Temurin `25.0.5.1+2-LTS` G1 concurrent-mark `nKlass` segfault.
- **Shaders OFF by default:** Ships with `OalgoCraft-Bliss-Vulkan` pre-installed and disabled by default for fast boot and low VRAM (`~2.1–2.4 GiB` on 6–8 GB GPUs); players can toggle shaders live in-game at any time.
- **Authentication & Self-Updates:** Microsoft OAuth login (with offline-mode fallback for LAN/private testing), skin avatar preview, movable game folder (`%LOCALAPPDATA%\OalgoCraft` by default), and automatic launcher self-update via GitHub Releases (`ETag`-cached).

---

## Verified `v1.0.22` Client Benchmarks (Shaders OFF, `-XX:AOTMode=off`)

| Rig | Heap | Boot to Title | Playable World | Steady VRAM | RAM / Heap Savings vs `v1.0.21` |
|---|---|---:|---:|---:|---|
| RTX 5090 Desktop | `-Xms2G -Xmx12G` | **`79.9s`** warm (`-42.6%`) | **`173.3–188.8s`** (`-32%` to `-38%`) | `+1,916–2,116 MiB` (`mip=2` on) | `-1.14 GB` RSS / `-1.22 GB` live heap |
| RTX 5080 Desktop (`720p`) | `-Xms2G -Xmx12G` | **`128.2s`** (`-20.8%`) | **`256.1s`** (`-19.7%`), **`96–106 fps`** (`+50–63%`) | `+1,901 MiB` (`mip=2` on) | `-1.09 GiB` Private / `-63%` alloc churn |
| GTX 1060 6 GB Laptop (`16 GB` RAM) | `-Xms2G -Xmx8G` (LAN MP) | **`240.5s`** (`-8.8%`) | **`365.9s`** | **`2,137 MiB`** (`4.0 GiB` free) | `-807 MiB` Private / `-106 MiB` VRAM |
| RTX 3070 8 GB Desktop (`i7-7700K`) | `-Xms2G -Xmx12G` (Live MP) | **`155.6s`** | **`213.4s`** (JEI **`33.3s`**, `-39.1%`) | **`2,423 MiB`** OFF / **`2,774 MiB`** Bliss ON | `0` fatal, `0` Mojang-bar deadlocks |

---

## Project Layout

```text
launcher/
  OalgoCraft.Launcher.csproj        # .NET 8 WPF app (net8.0-windows)
  MainWindow.xaml(.cs)              # Main play, progress, RAM/GC/folder settings UI
  LoginMethodWindow.xaml(.cs)       # Microsoft OAuth & offline sign-in flow
  ModUpdateWindow.xaml(.cs)         # Pack & mod delta sync progress window
  Services/
    MinecraftLaunchService.cs       # NeoForge 26.4 launch, JVM/G1/ZGC/Shenandoah/Netty flags
    LauncherSettings.cs             # Host-RAM-aware default memory, GC, and game folder storage
    PackSyncService.cs              # modpack.zip + 8-way parallel R2 130-JAR delta sync
    AotCacheService.cs              # Explicit -XX:AOTMode=off default; opt-in Leyden AOT guard
    ClientSetupService.cs           # Java 25 LTS, Minecraft 26.4, and NeoForge 26.4.0.32-beta setup
    DiskMaintenanceService.cs       # Pre-launch temp/crash/log hygiene
    GitHubReleaseClient.cs          # ETag-cached GitHub release lookup & self-updater
  OalgoCraft.Launcher.Tests/        # xUnit test suite (JvmFlagsTests, LauncherSettingsTests, PackSyncServiceTests)
```

---

## Build & Test

Requires the **.NET 8 SDK** on Windows (`net8.0-windows`).

```powershell
# Run unit tests (JVM flags, host-RAM defaults, pack sync)
dotnet test launcher\OalgoCraft.Launcher.Tests\OalgoCraft.Launcher.Tests.csproj

# Debug build
dotnet build launcher\OalgoCraft.Launcher.csproj

# Single-file Release publish (produces OalgoCraft-Setup.exe)
dotnet publish launcher\OalgoCraft.Launcher.csproj -c Release -r win-x64 --self-contained true -p:PublishSingleFile=true
```

Settings and account state are stored under `%APPDATA%\OalgoCraftLauncher\` (`settings.json`), while the default game directory is `%LOCALAPPDATA%\OalgoCraft\`.

For full JVM flag analysis, optimization details, and server docs, see [documentation/PERFORMANCE.md](../documentation/PERFORMANCE.md) and [documentation/SERVER.md](../documentation/SERVER.md).
