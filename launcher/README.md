# OalgoCraft Client Launcher (`v1.0.68`)

Windows WPF desktop launcher for **OalgoCraft `v1.0.68`** (**Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, **Java 25 LTS**). Distributed as a single-file installer/executable **`OalgoCraft-Setup.exe`** on the [GitHub Releases](https://github.com/Bebbesi/oalgocraft/releases/latest) page.

---

## Key Features (`v1.0.68`)

- **One-click install & delta sync:** Automatically downloads and installs **Java 25 LTS**, **Minecraft `26.4`**, **NeoForge `26.4.0.32-beta`**, the latest **`modpack.zip`** (`config/`, `defaultconfigs/`, `kubejs/`, `resourcepacks/`, `shaderpacks/`), and all client mod JARs over **8 parallel HTTPS streams** (largest-first LPT scheduling, HTTP/2 multiplexing, transient per-mod retries, and single-pass directory scanning) from Cloudflare R2 via short-lived signed URLs (the launcher holds zero R2 credentials). Channel switches reuse the prefetched mod listing.
- **Non-destructive updates & migrations:** Tracks pack-managed files in `.oalgocraft-install.json` so updates only download changed files, remove obsolete JARs cleanly, and never touch personal worlds, screenshots, or extra user-added mods. `UserSettingsGuard` preserves existing player-customized configs (`options.txt`, `DistantHorizons.toml`, Sodium/Iris/Radiante, JourneyMap, JEI bookmarks, etc.), `DistantHorizonsConfigMigration` applies targeted idempotent fixes to broken multiplayer streaming limits, and `ShaderConflictGuard` moves conflicting `iris*.jar` aside when optional `radiante*.jar` is installed.
- **Custom mods:** The **Custom mods** button lists the jars in `mods/` that the pack did not install, and adds or removes them. Pack updates and Repair files keep them. A jar with the same file name as a pack mod is refused; if the pack later adds a mod with that file name, the pack's copy replaces the custom one.
- **Channels (developers only):** an account the admin marked as **developer** sees "Developer" next to its name and a **Main / Development** menu at the top right. The next Play switches the files; the launcher first checks that the other channel has mods. Players always get Main, and the access server refuses Development to them. Both channels use the same worlds, so test on a copy.

  | Channel | Mods (Cloudflare R2 bucket) | `modpack.zip` (GitHub) |
  |---|---|---|
  | Main | `mod` | latest release |
  | Development | `development` | newest release or pre-release |
- **Host-RAM-aware memory sizing & 4-core profile:** `LauncherSettings.ComputeDefaultMemoryGb()` automatically selects:
  - **`10 GB`** on hosts with `>= 24 GB` RAM
  - **`8 GB`** on hosts with `>= 16 GB` RAM
  - **`6 GB`** on smaller hosts
  - Always reserves `8 GB` on `>= 32 GB` hosts, `6 GB` on `16–31 GB` hosts, and `4 GB` below for Windows and native Vulkan / Distant Horizons buffers (`MinMemoryGb = 4`, `MaxMemoryGb = clamp(totalRamGb - reserve, 4, 30)` to stay below the 32 GB CompressedOops cliff).
  - On hosts with `<= 8` logical processors, `ClientSetupService` seeds a lighter 4-core fresh-install profile (`sodium-options.json`, `DistantHorizons.toml`, `options.txt`) without overwriting existing user files.
- **Tuned G1GC + Netty 4.2 defaults (Java 25 LTS):**
  - Starts with `-Xms2G` (capped at `2G` so idle heap uncommits back to Windows) and `-Xmx<MemoryGb>G`.
  - Uses `-XX:MinHeapFreeRatio=25` + `-XX:MaxHeapFreeRatio=70` + `-XX:InitiatingHeapOccupancyPercent=65` + `-XX:+G1UseAdaptiveIHOP` + `-XX:G1HeapRegionSize=8M` (`<= 16 GB` heaps) + `-XX:G1PeriodicGCInterval=60000` + `-XX:+UseStringDeduplication` + `-XX:SoftRefLRUPolicyMSPerMB=10`, keeping Remark-shrunk occupancy (`30%`) well below `IHOP=65` to prevent Concurrent Mark thrash loops while shrinking idle heap cleanly.
  - Caps off-heap memory: `-XX:+ExplicitGCInvokesConcurrent`, `-XX:ReservedCodeCacheSize=768m`, `-XX:NonNMethodCodeHeapSize=16m`, host-scaled `-XX:MetaspaceSize` (`768m` on `< 16 GB`, `1024m` on `>= 16 GB`), host-scaled `-XX:MaxDirectMemorySize` (`1280m` on `< 16 GB`, `1536m` on `16–23 GB`, `2G` on `24–31 GB`, `4G` on `>= 32 GB`), and Netty 4.2 pooled direct/heap arena caps (`allocator.type=pooled`, `noNative=true`, `maxOrder=8`, `numHeapArenas=2`, `numDirectArenas=2`, `smallCacheSize=64`, `normalCacheSize=32`, `maxCachedBufferCapacity=16384`, `cacheTrimIntervalMillis=5000`, `recycler.maxCapacityPerThread=512`, `useCacheForAllThreads=false`). On `<= 8` logical processors, also adds `-XX:ConcGCThreads=1` (G1 only), `-XX:CICompilerCount=2`, and `-Dmax.bg.threads=1` (`<= 4` CPUs) or `2` (`5-8` CPUs).
  - Explicitly passes **`-XX:AOTMode=off`** on Java 25+ (`AotCacheService` keeps Project Leyden AOT opt-in via `OALGO_ENABLE_AOT=1` to avoid `JDK-8397398` C2 crashes and oversized-manifest hangs).
  - Supports switching collectors in settings: **`G1`** (default), **`ZGC`** (`-XX:+UseZGC -XX:ZAllocationSpikeTolerance=6 -XX:ZUncommitDelay=30 -XX:SoftMaxHeapSize=(xmx-2)G` on `>= 14 GB` `-XX:+UseStringDeduplication -XX:+UseCompactObjectHeaders`, auto-falling back to G1 below `12 GB`, leaving dynamic `ConcGCThreads` unclamped up to 32T and capped at `8` above 32T), and **`Shenandoah`** (`-XX:+UseShenandoahGC -XX:ShenandoahUncommitDelay=30000 -XX:+UseStringDeduplication -XX:+UseCompactObjectHeaders`, auto-falls back to G1 if unsupported by the JDK). Note that `-XX:+UseCompactObjectHeaders` is intentionally omitted on G1 to avoid a Temurin `25.0.5.1+2-LTS` G1 concurrent-mark `nKlass` segfault.
- **Shaders OFF by default:** Ships with `OalgoCraft-Bliss-Vulkan` pre-installed and disabled by default for fast boot and low VRAM (`~2.1–2.4 GiB` on 6–8 GB GPUs); players can toggle shaders live in-game at any time.
- **Authentication & Self-Updates:** Microsoft OAuth login (with offline-mode fallback for LAN/private testing), skin avatar preview, movable game folder (`%LOCALAPPDATA%\OalgoCraft` by default), background mod update checks (`ModUpdateService` / `ModUpdateWindow`), single-instance guard (`SingleInstanceGuard`), and automatic launcher self-update via GitHub Releases (`ETag`-cached, atomic swap with rollback).

---

## Verified `v1.0.22` Client Benchmarks (Historical Baseline, Shaders OFF, `-XX:AOTMode=off`)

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
  OalgoCraft.Launcher.csproj        # .NET 8 WPF app (net8.0-windows, v1.0.68)
  MainWindow.xaml(.cs)              # Main play, progress, RAM/GC/folder settings UI
  LoginMethodWindow.xaml(.cs)       # Microsoft OAuth & offline sign-in flow
  MicrosoftSignInWindow.xaml(.cs)   # Microsoft device-code sign-in dialog
  OfflineLoginWindow.xaml(.cs)      # Offline username dialog
  ModUpdateWindow.xaml(.cs)         # Background mod update prompt & diff view
  CustomModsWindow.xaml(.cs)        # The player's own mods: list, add, remove
  Services/
    AccessService.cs                # Access server client, whitelist & R2 signed URLs
    AccountStore.cs                 # DPAPI-protected account token storage
    AotCacheService.cs              # Explicit -XX:AOTMode=off default; opt-in Leyden AOT guard
    ClientSetupService.cs           # Java 25 LTS, Minecraft 26.4, NeoForge 26.4.0.32-beta & 4-core setup
    CustomModsService.cs            # Tells the player's own jars from the pack's; adds and removes them
    DeprecatedModCleanup.cs         # Removes retired mod jars, caches, and temp natives on update/launch
    DiskMaintenanceService.cs       # Pre-launch temp/crash/log hygiene & hardlink helper
    DistantHorizonsConfigMigration.cs # Idempotent migration for broken DH streaming caps
    GameFolderMover.cs              # Safe same/cross-drive game folder relocation
    GitHubReleaseClient.cs          # ETag-cached GitHub release lookup
    LauncherSettings.cs             # Host-RAM-aware default memory, GC, and game folder storage
    LauncherUpdater.cs              # Atomic self-updater with SHA-256 verification & rollback
    MicrosoftAuthService.cs         # Live/Xbox/XSTS/Minecraft OAuth flow
    MinecraftLaunchService.cs       # NeoForge 26.4 launch, JVM/G1/ZGC/Shenandoah/Netty flags
    ModUpdateService.cs             # Conditional remote mod diffing & prompt coordinator
    PackSyncService.cs              # modpack.zip + 8-way parallel R2 JAR delta sync
    SelfInstaller.cs                # Per-user single-file installer & uninstaller
    ShaderConflictGuard.cs          # Radiante vs Iris mutual exclusion guard
    SingleInstanceGuard.cs          # Per-user single-instance mutex & window focus
    SkinService.cs                  # Mojang skin avatar fetcher
    UserSettingsGuard.cs            # Preserves player configs across pack updates
  OalgoCraft.Launcher.Tests/        # xUnit test suite (access, account store, AOT/disk/mod updates, crash diagnostics, custom mods, DH migration, 4-core profile, JVM flags, keybinds, options migration, settings, pack sync, Potato Mode, shader guard, skin service, user settings guard)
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
