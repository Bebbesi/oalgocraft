using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using OalgoCraft.Launcher.Models;

namespace OalgoCraft.Launcher.Services;

public sealed partial class MinecraftLaunchService
{

    // The player picks the collector in the launcher (LauncherSettings.GarbageCollector, G1 by default); GcFlags
    // turns that choice into JVM flags. Only one collector flag may be given: two make the JVM refuse to start.

    // Flags every collector takes.
    // Use ExplicitGCInvokesConcurrent (instead of DisableExplicitGC) so java.nio.Bits.reserveMemory() can
    // concurrently reclaim dead DirectByteBuffers instead of throwing OutOfMemoryError: Direct buffer memory.
    private static readonly string[] CommonGcFlags =
    {
        "-XX:+ExplicitGCInvokesConcurrent", "-XX:+PerfDisableSharedMem",
        // Avoid CodeCache GC Threshold pauses (default 240M overflows on 349 mods; 512m still hit 2x CodeCache GC
        // thresholds in live gameplay) and NonNMethod CodeHeap exhaustion (~5.8M default fills to 0 KB free under
        // 300+ modded classes/JNI stubs). MetaspaceSize is scaled per host RAM in GcFlags() (768m on <16 GB,
        // 1024m on >=16 GB hosts where steady-state client Metaspace reaches ~1.16-1.21 GB).
        "-XX:ReservedCodeCacheSize=768m", "-XX:NonNMethodCodeHeapSize=16m",
        // Netty 4.2 defaults io.netty.allocator.type to "adaptive" (AdaptiveByteBufAllocator), silently ignoring
        // PooledByteBufAllocator arena/order/cache flags; force "pooled" so caps actually apply.
        // maxOrder=8 yields 2 MiB chunks (vs 4 MiB at 9); cacheTrimIntervalMillis=5000 releases idle thread-local
        // buffers. MaxDirectMemorySize is scaled per host RAM in GcFlags() (1280m / 1536m / 2G / 4G).
        // Skip Netty native epoll/kqueue probes on Windows to avoid Log4j2 DebugFile AppenderLoggingException errors.
        "-Dio.netty.transport.noNative=true",
        "-Dio.netty.allocator.type=pooled",
        "-Dio.netty.allocator.maxOrder=8", "-Dio.netty.allocator.numHeapArenas=2",
        "-Dio.netty.allocator.numDirectArenas=2", "-Dio.netty.allocator.smallCacheSize=64",
        "-Dio.netty.allocator.normalCacheSize=32", "-Dio.netty.allocator.maxCachedBufferCapacity=16384",
        "-Dio.netty.allocator.cacheTrimIntervalMillis=5000",
        "-Dio.netty.recycler.maxCapacityPerThread=512",
        "-Dio.netty.allocator.useCacheForAllThreads=false",
        // Clear soft caches (ModernFix keeps recipe ingredient stacks behind 1.3M soft references) after ~10 s per free
        // GB instead of ~17 min; documentation/PERFORMANCE.md, RAM pass 3.
        "-XX:SoftRefLRUPolicyMSPerMB=10"
    };

    // Generational ZGC, the only ZGC mode since Java 24 (so no -XX:+ZGenerational): pauses under a millisecond,
    // deduplicates strings concurrently (-32% byte[]), uncommits idle heap after 30 s across all client tiers,
    // raises ZAllocationSpikeTolerance=6 to preempt sudden post-idle datapack/worldgen bursts, and sets
    // SoftMaxHeapSize=(xmx-2)G on >=14 GB heaps (12G on 14G, 14G on 16G, 22G on 24G, 28G on 30G) so ZGC
    // keeps 2 GB burst headroom while scaling cleanly on high-RAM desktops. AlwaysPreTouch stays OFF on clients so idle/menu
    // memory commits lazily and uncommits cleanly.
    private static readonly string[] ZgcFlags =
    {
        "-XX:+UseZGC", "-XX:ZAllocationSpikeTolerance=6", "-XX:+UseStringDeduplication"
    };

    // G1 tuned for the client: tight pause target (15 ms) and bounded young gen (15-25%) prevent high-RAM hosts
    // (up to -Xmx30G) from growing an 8 GB Eden and suffering 40+ ms Young GC freezes during heavy allocation bursts.
    // IHOP=35 (+ Adaptive IHOP) starts concurrent marking early while staying strictly above Remark-shrunk occupancy
    // (100 - MaxHeapFreeRatio = 30%), preventing continuous Concurrent Mark thrashing; G1ReservePercent=15 cushions
    // sudden allocation spikes against to-space exhaustion. AlwaysPreTouch stays OFF on clients.
    private static readonly string[] G1Flags =
    {
        "-XX:+UseG1GC", "-XX:+ParallelRefProcEnabled", "-XX:+UnlockExperimentalVMOptions",
        "-XX:G1NewSizePercent=15", "-XX:G1MaxNewSizePercent=25", "-XX:G1ReservePercent=15",
        "-XX:G1HeapWastePercent=5", "-XX:G1MixedGCCountTarget=4",
        "-XX:InitiatingHeapOccupancyPercent=35", "-XX:+G1UseAdaptiveIHOP",
        "-XX:G1MixedGCLiveThresholdPercent=90", "-XX:G1RSetUpdatingPauseTimePercent=5", "-XX:SurvivorRatio=16",
        "-XX:MaxTenuringThreshold=4", "-XX:MaxGCPauseMillis=15", "-XX:+UseStringDeduplication",
        "-XX:MinHeapFreeRatio=25", "-XX:MaxHeapFreeRatio=70",
        "-XX:G1PeriodicGCInterval=60000" // give idle heap back to Windows in menus/idle without thrashing
    };

    // Shenandoah: short pauses like ZGC with CompressedOops + Compact Object Headers (lower live heap than ZGC).
    // Not every Java build has it (Temurin does, Oracle's does not), so CreateStartInfo falls back to G1 when refused.
    private static readonly string[] ShenandoahFlags =
    {
        "-XX:+UseShenandoahGC", "-XX:+UnlockExperimentalVMOptions", "-XX:ShenandoahUncommitDelay=30000",
        "-XX:+UseStringDeduplication"
    };

    // Ultra-lean G1 profile for Extreme Potato Mode (4 GB RAM / Intel UHD laptops and low-VRAM GPUs):
    // uses 8M regions (avoiding 2-4 MiB humongous allocation churn & fragmentation), keeps Remark-shrunk
    // occupancy (100 - MaxHeapFreeRatio = 50%) strictly below IHOP (60%) + Adaptive IHOP so G1 never
    // enters continuous Concurrent Mark thrashing while still uncommitting idle heap to Windows every 30s,
    // preserves hot SoftRef caches briefly (5 ms/MB) without multi-minute retention, reserves 16m non-nmethod
    // CodeHeap on a 384m CodeCache, and keeps CICompilerCount >= 2 for HotSpot TieredCompilation.
    private static readonly string[] PotatoBaseGcFlags =
    {
        "-XX:+UseG1GC",
        "-XX:+ParallelRefProcEnabled",
        "-XX:+UnlockExperimentalVMOptions",
        "-XX:G1NewSizePercent=15",
        "-XX:G1MaxNewSizePercent=35",
        "-XX:G1HeapRegionSize=8M",
        "-XX:G1ReservePercent=10",
        "-XX:G1HeapWastePercent=5",
        "-XX:G1MixedGCCountTarget=4",
        "-XX:InitiatingHeapOccupancyPercent=60",
        "-XX:+G1UseAdaptiveIHOP",
        "-XX:G1MixedGCLiveThresholdPercent=90",
        "-XX:G1RSetUpdatingPauseTimePercent=5",
        "-XX:SurvivorRatio=16",
        "-XX:MaxTenuringThreshold=4",
        "-XX:MaxGCPauseMillis=50",
        "-XX:+UseStringDeduplication",
        "-XX:MinHeapFreeRatio=20",
        "-XX:MaxHeapFreeRatio=50",
        "-XX:G1PeriodicGCInterval=30000",
        "-XX:+ExplicitGCInvokesConcurrent",
        "-XX:+PerfDisableSharedMem",
        "-XX:ReservedCodeCacheSize=384m",
        "-XX:NonNMethodCodeHeapSize=16m",
        "-XX:MetaspaceSize=384m",
        "-XX:MaxDirectMemorySize=384m",
        "-XX:SoftRefLRUPolicyMSPerMB=5",
        "-XX:ConcGCThreads=1",
        "-XX:CICompilerCount=2",
        "-Dio.netty.transport.noNative=true",
        "-Dio.netty.allocator.type=pooled",
        "-Dio.netty.allocator.maxOrder=7",
        "-Dio.netty.allocator.numHeapArenas=1",
        "-Dio.netty.allocator.numDirectArenas=1",
        "-Dio.netty.allocator.smallCacheSize=32",
        "-Dio.netty.allocator.normalCacheSize=16",
        "-Dio.netty.allocator.maxCachedBufferCapacity=8192",
        "-Dio.netty.allocator.cacheTrimIntervalMillis=5000",
        "-Dio.netty.recycler.maxCapacityPerThread=256",
        "-Dio.netty.allocator.useCacheForAllThreads=false",
        "-Doalgocraft.potato=true"
    };

    internal static IReadOnlyList<string> BuildPotatoGcFlags(int processorCount)
    {
        var flags = new List<string>(PotatoBaseGcFlags.Length + 1);
        flags.AddRange(PotatoBaseGcFlags);
        flags.Add(processorCount <= 4 ? "-Dmax.bg.threads=1" : "-Dmax.bg.threads=2");
        return flags;
    }

    /// <summary>
    /// Computes the <c>-Xms</c> and <c>-Xmx</c> arguments for the game process.
    /// In Potato Mode, automatically caps heap in megabytes so 4 GB (3.75 GB usable) PCs leave ample headroom for
    /// Windows, JVM native memory (~700 MB max ceiling), and shared Intel UHD graphics without swap-thrashing.
    /// </summary>
    internal static (string XmsArg, string XmxArg) ComputeMemoryArgs(
        int configuredMemoryGb, bool potatoMode, long totalAvailableMemoryBytes)
    {
        if (!potatoMode)
        {
            // Keep -Xms capped at 2G on all client tiers so ZGC/G1/Shenandoah can uncommit idle heap back to Windows.
            const int xmsCap = 2;
            var xmsGb = Math.Min(xmsCap, Math.Max(1, configuredMemoryGb));
            return ($"-Xms{xmsGb}G", $"-Xmx{configuredMemoryGb}G");
        }

        var totalMb = (int)(totalAvailableMemoryBytes / (1024L * 1024));
        var configuredMb = Math.Max(1536, configuredMemoryGb * 1024);
        int xmxMb;
        if (totalMb <= 5120)
        {
            // 4 GB class machine (e.g. 3840 MB usable): leave ~1664 MB for OS + native/GPU, floor 1536 MB, cap 2176 MB.
            xmxMb = Math.Clamp(totalMb - 1664, 1536, Math.Min(configuredMb, 2176));
        }
        else if (totalMb <= 9216)
        {
            // 6-8 GB class machine in Potato Mode: cap at 4096 MB (4 GiB) to keep memory lean while reducing GC pressure.
            xmxMb = Math.Min(configuredMb, 4096);
        }
        else
        {
            // Larger host with Potato Mode enabled: cap at 6144 MB (6 GiB) so 673-mod Singleplayer world creation avoids OOM/Full-GC thrashing.
            xmxMb = Math.Min(configuredMb, 6144);
        }

        var xmsMb = Math.Min(384, xmxMb);
        return ($"-Xms{xmsMb}M", $"-Xmx{xmxMb}M");
    }

    /// <summary>
    /// Minimum client heap in GB required to run Generational ZGC safely. Below 12 GB, modded MC 26.4 live-set
    /// occupancy reaches ~85% (&lt;15% concurrent headroom), stretching ZGC major cycles past 30s and causing
    /// multi-second allocation stalls; smaller heaps automatically fall back to G1GC.
    /// </summary>
    internal const int MinZgcMemoryGb = 12;

    /// <summary>
    /// Resolves the effective garbage collector for the launch: Potato Mode always uses G1, and ZGC is reserved
    /// for heaps of at least <see cref="MinZgcMemoryGb"/> GB (falling back to G1 below 12 GB).
    /// </summary>
    internal static GarbageCollector ResolveEffectiveCollector(
        GarbageCollector configuredCollector, bool potatoMode, int configuredMemoryGb)
    {
        if (potatoMode)
            return GarbageCollector.G1;
        if (configuredCollector == GarbageCollector.Zgc && configuredMemoryGb > 0 && configuredMemoryGb < MinZgcMemoryGb)
            return GarbageCollector.G1;
        return configuredCollector;
    }

    /// <summary>
    /// Computes the client ZGC <c>-XX:SoftMaxHeapSize</c> target in GB, or <c>null</c> when omitted (<c>&lt;14 GB</c>).
    /// Leaves 2 GB burst headroom below <paramref name="configuredMemoryGb"/> (12 GB at 14 GB, 14 GB at 16 GB,
    /// 22 GB at 24 GB, 28 GB at 30 GB) without artificially capping high-RAM desktops at 14 GB.
    /// </summary>
    internal static int? ComputeZgcSoftMaxHeapGb(int configuredMemoryGb) =>
        configuredMemoryGb >= 14 ? configuredMemoryGb - 2 : null;

    /// <summary>The JVM flags for a collector using the current host's RAM and logical processor count.</summary>
    internal static IReadOnlyList<string> GcFlags(GarbageCollector collector) =>
        GcFlags(collector, GC.GetGCMemoryInfo().TotalAvailableMemoryBytes, Environment.ProcessorCount);

    /// <summary>
    /// The JVM flags for a collector, scaled to the given host RAM and logical processor count:
    /// scales -XX:MaxDirectMemorySize (1280m on &lt;16 GB, 1536m on 16-23 GB, 2G on 24-31 GB, 4G on &gt;=32 GB hosts) and
    /// -XX:MetaspaceSize (768m on &lt;16 GB, 1024m on &gt;=16 GB hosts), and caps JIT/MC background executor threads
    /// on 4-core/8-thread (and smaller) CPUs without clamping STW ParallelGCThreads (or restricting ZGC/Shenandoah
    /// concurrent threads, which causes allocation stalls). Reserves ZGC for &gt;=12 GB heaps, falling back to G1
    /// when <paramref name="configuredMemoryGb"/> is in <c>1..11</c>.
    /// </summary>
    internal static IReadOnlyList<string> GcFlags(
        GarbageCollector collector, long totalAvailableMemoryBytes, int processorCount, int configuredMemoryGb = 0)
    {
        collector = ResolveEffectiveCollector(collector, potatoMode: false, configuredMemoryGb);
        var collectorFlags = collector switch
        {
            GarbageCollector.G1 => G1Flags,
            GarbageCollector.Shenandoah => ShenandoahFlags,
            _ => ZgcFlags
        };
        var totalGb = (int)Math.Round(totalAvailableMemoryBytes / (1024.0 * 1024 * 1024));
        var metaspaceFlag = totalGb >= 16 ? "-XX:MetaspaceSize=1024m" : "-XX:MetaspaceSize=768m";
        var directMemoryFlag = totalGb >= 32
            ? "-XX:MaxDirectMemorySize=4G"
            : totalGb >= 24
                ? "-XX:MaxDirectMemorySize=2G"
                : totalGb >= 16
                    ? "-XX:MaxDirectMemorySize=1536m"
                    : "-XX:MaxDirectMemorySize=1280m";

        var flags = new List<string>(collectorFlags.Length + CommonGcFlags.Length + 10);
        flags.AddRange(collectorFlags);
        if (collector == GarbageCollector.G1)
        {
            // 16M regions for >=8 GB heaps raise the humongous threshold to 8 MiB and keep region counts in G1's
            // 512-1920 sweet spot up to 30 GB; smaller (<8 GB) heaps keep 8M regions.
            var effectiveMemoryGb = configuredMemoryGb > 0
                ? configuredMemoryGb
                : LauncherSettings.ComputeDefaultMemoryGb(totalAvailableMemoryBytes);
            var useLargeRegions = effectiveMemoryGb >= 8;
            flags.Add(useLargeRegions ? "-XX:G1HeapRegionSize=16M" : "-XX:G1HeapRegionSize=8M");
        }
        else if (collector == GarbageCollector.Zgc)
        {
            flags.Add("-XX:ZUncommitDelay=30");
            if (ComputeZgcSoftMaxHeapGb(configuredMemoryGb) is { } softMaxGb)
                flags.Add($"-XX:SoftMaxHeapSize={softMaxGb}G");
        }
        flags.AddRange(CommonGcFlags);
        flags.Add(metaspaceFlag);
        flags.Add(directMemoryFlag);
        if (processorCount <= ClientSetupService.FourCoreMaxLogicalProcessors)
        {
            // Only cap ConcGCThreads on G1: forcing ZGC/Shenandoah down to 1 concurrent thread on 4C/8T CPUs
            // starves concurrent marking/relocation and triggers allocation stalls.
            if (collector == GarbageCollector.G1)
                flags.Add("-XX:ConcGCThreads=1");
            flags.Add("-XX:CICompilerCount=2");
            flags.Add(processorCount <= 4 ? "-Dmax.bg.threads=1" : "-Dmax.bg.threads=2");
        }
        else if (processorCount >= 16)
        {
            if (collector == GarbageCollector.G1)
            {
                flags.Add("-XX:ParallelGCThreads=12");
                flags.Add("-XX:ConcGCThreads=3");
                flags.Add("-XX:G1ConcRefinementThreads=6");
            }
            else if (collector == GarbageCollector.Shenandoah)
            {
                // Shenandoah runs with UseDynamicNumberOfGCThreads=false, so bound its static worker pool.
                flags.Add("-XX:ConcGCThreads=4");
            }
            else if (processorCount > 32)
            {
                // Generational ZGC runs with UseDynamicNumberOfGCThreads=true and scales ergonomically
                // to processorCount / 4 (4 on 16T, 6 on 24T, 8 on 32T). Hard-clamping ZGC to 4 on
                // 24-32T hosts starves concurrent marking/relocation during 31-thread worldgen bursts;
                // only bound >32T HEDT hosts at 8.
                flags.Add("-XX:ConcGCThreads=8");
            }
            flags.Add("-XX:CICompilerCount=6");
        }
        return flags;
    }

    /// <summary>Display name of a collector, for the launcher's button.</summary>
    public static string GcName(GarbageCollector collector) => collector switch
    {
        GarbageCollector.G1 => "G1",
        GarbageCollector.Shenandoah => "Shenandoah",
        _ => "ZGC"
    };

    private readonly object _activeProcessLock = new();
    private Process? _activeProcess;
    private readonly Dictionary<Process, LaunchExitState> _exitStates = new();

    private static readonly System.Collections.Concurrent.ConcurrentDictionary<(string Path, long Length, long MtimeTicks), int> JavaMajorCache = new();
    private static readonly System.Collections.Concurrent.ConcurrentDictionary<(string Path, long Length, long MtimeTicks, string FlagsKey), bool> JavaFlagsCache = new();
    private static readonly TimeSpan RuleRegexTimeout = TimeSpan.FromMilliseconds(100);

    [GeneratedRegex(@"java\.specification\.version = (\d+)", RegexOptions.CultureInvariant)]
    private static partial Regex JavaSpecVersionRegex();

    private sealed class LaunchExitState(RotatingLogWriter logWriter, AotPlan aotPlan, Process process)
    {
        private readonly object _exitLock = new();
        private readonly object _logLock = new();
        private bool _finalized;
        private int _capturedExitCode = -1;
        private bool _processExited;
        private bool _stdoutClosed;
        private bool _stderrClosed;
        private bool _logDisposed;

        public void OnStdoutClosed()
        {
            lock (_logLock)
                _stdoutClosed = true;
            TryDisposeLogWriter();
        }

        public void OnStderrClosed()
        {
            lock (_logLock)
                _stderrClosed = true;
            TryDisposeLogWriter();
        }

        public int FinalizeExit(Action<Process> onFirstFinalize)
        {
            lock (_exitLock)
            {
                if (_finalized)
                    return _capturedExitCode;

                var exitCode = -1;
                try
                {
                    if (process.HasExited)
                        exitCode = process.ExitCode;
                }
                catch (Exception e) when (e is InvalidOperationException or ObjectDisposedException)
                {
                }

                _capturedExitCode = exitCode;
                _finalized = true;

                if (exitCode != 0)
                    logWriter.WriteLine($"[Launcher] Minecraft exited with code {CrashDiagnostics.FormatExitCode(exitCode)}");

                if (AotCacheService.FinalizeAfterExit(aotPlan, exitCode))
                    logWriter.WriteLine($"[AOT] Promoted Project Leyden cache to {aotPlan.CachePath}");

                onFirstFinalize(process);
                lock (_logLock)
                    _processExited = true;
                TryDisposeLogWriter();
                return _capturedExitCode;
            }
        }

        private void TryDisposeLogWriter()
        {
            var shouldDispose = false;
            lock (_logLock)
            {
                if (!_logDisposed && _processExited && _stdoutClosed && _stderrClosed)
                {
                    _logDisposed = true;
                    shouldDispose = true;
                }
            }
            if (shouldDispose)
                logWriter.Dispose();
        }
    }

    public LauncherPaths Paths { get; }

    public MinecraftLaunchService()
    {
        Paths = LauncherPaths.FindProjectRoot();
    }

    public string VerifyPack() => VerifyPack(out _);

    internal string VerifyPack(out int modCount)
    {
        RequireFile(Paths.NeoForgeVersionJson, $"NeoForge {Paths.Platform.NeoForge} profile (install the client with the NeoForge installer)");
        RequireFile(Paths.MinecraftVersionJson, $"Minecraft {Paths.MinecraftVersion} profile");
        RequireDirectory(Paths.GameDirectory, "Minecraft game folder");
        RequireDirectory(Path.Combine(Paths.GameDirectory, "mods"), "Mod folder");
        RequireDirectory(Path.Combine(Paths.GameDirectory, "config"), "Config folder");
        RequireDirectory(Path.Combine(Paths.GameDirectory, "kubejs"), "KubeJS folder");

        // The mods are ported to a new Minecraft version separately (documentation/PORT_26_4.md): until then the game
        // starts with NeoForge alone.
        modCount = Directory.EnumerateFiles(Path.Combine(Paths.GameDirectory, "mods"), "*.jar").Count();
        return modCount == 0 ? "LOCAL PACK READY  ·  NO MODS" : $"LOCAL PACK READY  ·  {modCount} MODS";
    }

    /// <summary>
    /// Captures <paramref name="process"/>'s exit code and finalizes logging/AOT cache promotion exactly once
    /// before the caller disposes the <see cref="Process"/> handle. Prevents <see cref="ObjectDisposedException"/>
    /// from turning a clean exit (0) into -1 and discarding a trained AOT cache.
    /// </summary>
    internal int FinalizeGameExit(Process process)
    {
        LaunchExitState? state;
        lock (_activeProcessLock)
            _exitStates.TryGetValue(process, out state);

        if (state is not null)
            return state.FinalizeExit(ClearTrackedProcess);

        try
        {
            return process.HasExited ? process.ExitCode : 0;
        }
        catch (Exception e) when (e is InvalidOperationException or ObjectDisposedException)
        {
            return 0;
        }
    }

    private void ClearTrackedProcess(Process process)
    {
        lock (_activeProcessLock)
        {
            if (ReferenceEquals(_activeProcess, process))
                _activeProcess = null;
            _exitStates.Remove(process);
        }
    }

    public Process StartGame(GameSession session)
    {
        if (!IsTrackedGameRunning())
        {
            var potatoMode = LauncherSettings.PotatoMode;
            DiskMaintenanceService.CleanPreLaunch(Paths.ClientRoot, Paths.GameDirectory, Paths.Platform.NeoForge);
            ApplyPreLaunchConfigGuards(Paths.GameDirectory, potatoMode, LauncherSettings.MemoryGb);
            PotatoModeService.ApplyAll(Paths.GameDirectory, potatoMode);
            ShaderConflictGuard.MoveConflictingIrisToBackup(Path.Combine(Paths.GameDirectory, "mods"));
        }

        var (startInfo, aotPlan, launchSummary) = CreateStartInfo(session);
        var logDirectory = Path.Combine(Paths.GameDirectory, "logs");
        Directory.CreateDirectory(logDirectory);
        var logPath = Path.Combine(logDirectory, "oalgocraft-launcher.log");
        var logWriter = new RotatingLogWriter(logPath);

        logWriter.WriteLine(launchSummary);
        if (aotPlan.Action == AotAction.UseCache)
            logWriter.WriteLine($"[AOT] Reusing Project Leyden cache: {aotPlan.CachePath}");
        else if (aotPlan.Action == AotAction.TrainCache)
            logWriter.WriteLine($"[AOT] Training Project Leyden cache on clean exit: {aotPlan.TempOutputPath}");

        var process = new Process { StartInfo = startInfo, EnableRaisingEvents = true };
        var exitedBeforeTracking = false;
        var exitState = new LaunchExitState(logWriter, aotPlan, process);
        lock (_activeProcessLock)
            _exitStates[process] = exitState;

        process.OutputDataReceived += (_, eventArgs) =>
        {
            if (eventArgs.Data is null)
            {
                exitState.OnStdoutClosed();
                return;
            }
            logWriter.WriteLine(eventArgs.Data);
        };
        process.ErrorDataReceived += (_, eventArgs) =>
        {
            if (eventArgs.Data is null)
            {
                exitState.OnStderrClosed();
                return;
            }
            logWriter.WriteLine(eventArgs.Data);
        };
        process.Exited += (_, _) =>
        {
            exitState.FinalizeExit(p =>
            {
                lock (_activeProcessLock)
                {
                    exitedBeforeTracking = true;
                    if (ReferenceEquals(_activeProcess, p))
                        _activeProcess = null;
                    _exitStates.Remove(p);
                }
            });
        };

        try
        {
            if (!process.Start())
                throw new InvalidOperationException("Java could not start the Minecraft process.");
        }
        catch
        {
            lock (_activeProcessLock)
                _exitStates.Remove(process);
            logWriter.Dispose();
            process.Dispose();
            throw;
        }

        lock (_activeProcessLock)
        {
            if (!exitedBeforeTracking)
                _activeProcess = process;
        }

        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        return process;
    }

    internal static void ApplyPreLaunchConfigGuards(string gameDirectory, bool potatoMode, int configuredMemoryGb)
    {
        if (string.IsNullOrWhiteSpace(gameDirectory) || !Directory.Exists(gameDirectory))
            return;

        var configDir = Path.Combine(gameDirectory, "config");
        try
        {
            if (!Directory.Exists(configDir) || File.GetAttributes(configDir).HasFlag(FileAttributes.ReparsePoint))
                return;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return;
        }

        ModernFixConfigMigration.MigrateFile(Path.Combine(configDir, "modernfix-mixins.properties"));
        if (!potatoMode)
            DistantHorizonsConfigMigration.MigrateFile(Path.Combine(configDir, "DistantHorizons.toml"), configuredMemoryGb);
    }

    private bool IsTrackedGameRunning()
    {
        lock (_activeProcessLock)
        {
            if (_activeProcess is null)
                return false;
            try
            {
                if (!_activeProcess.HasExited)
                    return true;
            }
            catch (Exception e) when (e is InvalidOperationException or ObjectDisposedException)
            {
            }
            _activeProcess = null;
            return false;
        }
    }

    private (ProcessStartInfo StartInfo, AotPlan AotPlan, string LaunchSummary) CreateStartInfo(GameSession session)
    {
        if (!OperatingSystem.IsWindows())
            throw new PlatformNotSupportedException("This launcher currently starts the prepared Windows client.");

        var javaPath = FindJavaExecutable(Paths.Platform.JavaMajor);
        var gameDirectory = Paths.GameDirectory;
        var libraryDirectory = Path.Combine(Paths.ClientRoot, "libraries");
        var nativesDirectory = Path.Combine(Paths.ClientRoot, "natives");

        using var baseDocument = JsonDocument.Parse(File.ReadAllText(Paths.MinecraftVersionJson));
        using var forgeDocument = JsonDocument.Parse(File.ReadAllText(Paths.NeoForgeVersionJson));
        var baseVersion = baseDocument.RootElement;
        var forgeVersion = forgeDocument.RootElement;
        var assetIndex = baseVersion.GetProperty("assetIndex").GetProperty("id").GetString() ?? "19";
        var assetsDirectory = FindAssetsDirectory(assetIndex);
        var versionName = forgeVersion.GetProperty("id").GetString() ?? Paths.ProfileId;
        var placeholders = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["${auth_player_name}"] = session.Name,
            ["${version_name}"] = versionName,
            ["${game_directory}"] = gameDirectory,
            ["${assets_root}"] = assetsDirectory,
            ["${assets_index_name}"] = assetIndex,
            ["${auth_uuid}"] = session.Uuid,
            ["${auth_access_token}"] = session.AccessToken,
            ["${clientid}"] = "",
            ["${auth_xuid}"] = session.Xuid,
            ["${user_type}"] = session.UserType,
            ["${version_type}"] = "OalgoCraft",
            ["${natives_directory}"] = nativesDirectory,
            ["${launcher_name}"] = "OalgoCraft",
            ["${launcher_version}"] = "1.0",
            ["${library_directory}"] = libraryDirectory,
            ["${classpath_separator}"] = Path.PathSeparator.ToString(),
            ["${resolution_width}"] = "1280",
            ["${resolution_height}"] = "720"
        };

        var classpathEntries = ResolveLibraries(baseVersion, forgeVersion, libraryDirectory);
        // Legacy NeoForge profiles (e.g. 1.21.1) expect the vanilla jar on -cp under the profile name and skip it via
        // -DignoreList. MC 26.4 / FML 13 has no -DignoreList and loads minecraft-client-patched directly from libraries/,
        // so adding the signed vanilla jar (5+ MiB META-INF/MANIFEST.MF) is unnecessary and blocks Leyden AOT.
        var baseMinecraftVersion = forgeVersion.ValueKind == JsonValueKind.Object &&
                                   forgeVersion.TryGetProperty("inheritsFrom", out var inheritsFrom) &&
                                   inheritsFrom.ValueKind == JsonValueKind.String &&
                                   inheritsFrom.GetString() is { Length: > 0 } inherited
            ? inherited
            : Paths.Platform.Minecraft;
        if (ForgeUsesIgnoreList(forgeVersion))
        {
            var vanillaJar = Path.Combine(Paths.ClientRoot, "versions", baseMinecraftVersion, $"{baseMinecraftVersion}.jar");
            var clientJar = Path.Combine(Paths.ClientRoot, "versions", versionName, $"{versionName}.jar");
            DiskMaintenanceService.EnsureClientJarLinkedOrCopied(vanillaJar, clientJar);
            classpathEntries.Add(clientJar);
        }
        placeholders["${classpath}"] = string.Join(Path.PathSeparator, classpathEntries.Distinct(StringComparer.OrdinalIgnoreCase));

        var startInfo = new ProcessStartInfo
        {
            FileName = javaPath,
            WorkingDirectory = gameDirectory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };

        var javaMajor = JavaMajorVersion(javaPath);
        var potatoMode = LauncherSettings.PotatoMode;
        var configuredMemoryGb = LauncherSettings.MemoryGb;
        var collector = ResolveEffectiveCollector(LauncherSettings.GarbageCollector, potatoMode, configuredMemoryGb);
        var totalMemoryBytes = GC.GetGCMemoryInfo().TotalAvailableMemoryBytes;
        var collectorFlags = BuildCollectorFlags(
            collector, javaMajor, totalMemoryBytes, Environment.ProcessorCount, potatoMode, configuredMemoryGb);
        if (!potatoMode && collector == GarbageCollector.Shenandoah && !JavaAcceptsFlags(javaPath, collectorFlags))
        {
            collector = GarbageCollector.G1; // e.g. Shenandoah on a Java build without it
            collectorFlags = BuildCollectorFlags(
                collector, javaMajor, totalMemoryBytes, Environment.ProcessorCount, potatoMode: false, configuredMemoryGb);
        }
        // G1/ZGC/Shenandoah never uncommit below -Xms; Potato Mode further caps -Xmx in MB for 4 GB PCs.
        var (xmsArg, xmxArg) = ComputeMemoryArgs(configuredMemoryGb, potatoMode, totalMemoryBytes);
        startInfo.ArgumentList.Add(xmsArg);
        startInfo.ArgumentList.Add(xmxArg);
        foreach (var flag in collectorFlags)
            startInfo.ArgumentList.Add(flag);
        // NeoForge's early loading window reads this before Default Options has copied options.txt, so without it the
        // very first launch shows the red Mojang background instead of the dark one the rest of the pack uses.
        startInfo.Environment["FML_EARLY_WINDOW_DARK"] = "1";
        AddProfileJvmArguments(startInfo, baseVersion, forgeVersion, placeholders, javaMajor);

        var jvmArgsSnapshot = startInfo.ArgumentList.ToArray();
        var aotPlan = AotCacheService.Prepare(
            Paths.ClientRoot,
            gameDirectory,
            javaPath,
            javaMajor,
            versionName,
            jvmArgsSnapshot);
        foreach (var aotArg in aotPlan.JvmArgs)
            startInfo.ArgumentList.Add(aotArg);

        var mainClass = forgeVersion.GetProperty("mainClass").GetString();
        if (string.IsNullOrWhiteSpace(mainClass))
            throw new InvalidOperationException("The NeoForge profile has no main class.");
        startInfo.ArgumentList.Add(mainClass);
        AddMetadataArguments(startInfo, baseVersion, "game", placeholders);
        AddMetadataArguments(startInfo, forgeVersion, "game", placeholders);

        var javaDirectory = Path.GetDirectoryName(javaPath)!;
        var existingPath = Environment.GetEnvironmentVariable("PATH") ?? "";
        startInfo.Environment["PATH"] = string.Join(Path.PathSeparator,
            new[] { javaDirectory, nativesDirectory, existingPath }.Where(x => !string.IsNullOrWhiteSpace(x)));
        var launchSummary =
            $"[Launcher] Starting OalgoCraft (MC {baseMinecraftVersion} / NeoForge {Paths.Platform.NeoForge}, " +
            $"Java {javaMajor}, GC={GcName(collector)}, Heap={xmsArg}/{xmxArg}, PotatoMode={potatoMode})";
        return (startInfo, aotPlan, launchSummary);
    }

    /// <summary>
    /// Appends JVM arguments from the vanilla base and NeoForge profiles plus Java 25+ compatibility flags.
    /// <para>
    /// Vanilla's top-level <c>logging.client</c> entry (e.g. Mojang's <c>log_configs/client-1.21.2.xml</c>) is
    /// deliberately omitted: passing <c>-Dlog4j.configurationFile</c> causes NeoForge FML's
    /// <c>Entrypoint.hasCustomLoggingConfiguration()</c> to skip FML's bundled <c>log4j2.xml</c>, disabling
    /// <c>logs/debug.log</c>, stripping <c>[logger/]</c> class names from <c>logs/latest.log</c>, and switching
    /// stdout to raw Log4j XML events.
    /// </para>
    /// </summary>
    internal static void AddProfileJvmArguments(
        ProcessStartInfo startInfo,
        JsonElement baseVersion,
        JsonElement forgeVersion,
        IReadOnlyDictionary<string, string> placeholders,
        int javaMajor)
    {
        AddMetadataArguments(startInfo, baseVersion, "jvm", placeholders);
        AddMetadataArguments(startInfo, forgeVersion, "jvm", placeholders);
        AddJava25CompatibilityFlags(startInfo.ArgumentList, javaMajor);
    }

    internal static void AddJava25CompatibilityFlags(IList<string> argumentList, int javaMajor)
    {
        if (javaMajor < 25)
            return;
        if (!argumentList.Any(a => a.StartsWith("--enable-native-access", StringComparison.Ordinal)))
            argumentList.Add("--enable-native-access=ALL-UNNAMED");
        // NeoForge FML 13 loads game and mod modules (minecraft, sodium, kairavk, rsls, oalgocraft_client,
        // dungeonconfig, voicechat, distanthorizons) into a dynamic child ModuleLayer after JVM boot.
        // Boot-layer --enable-native-access=<mod> triggers "WARNING: Unknown module" at startup and does not
        // grant native access to child-layer modules; JEP 472's --illegal-native-access=allow covers all layers
        // cleanly on Java 25 without stderr warnings.
        if (!argumentList.Any(a => a.StartsWith("--illegal-native-access", StringComparison.Ordinal)))
            argumentList.Add("--illegal-native-access=allow");
        if (!argumentList.Any(a => a.StartsWith("--sun-misc-unsafe-memory-access", StringComparison.Ordinal)))
            argumentList.Add("--sun-misc-unsafe-memory-access=allow");
    }

    internal static IReadOnlyList<string> BuildCollectorFlags(GarbageCollector collector, int javaMajor) =>
        BuildCollectorFlags(collector, javaMajor, GC.GetGCMemoryInfo().TotalAvailableMemoryBytes, Environment.ProcessorCount);

    internal static IReadOnlyList<string> BuildCollectorFlags(
        GarbageCollector collector, int javaMajor, long totalAvailableMemoryBytes, int processorCount,
        bool potatoMode = false, int configuredMemoryGb = 0)
    {
        if (potatoMode)
        {
            var potatoFlags = new List<string>(BuildPotatoGcFlags(processorCount));
            if (javaMajor >= 25)
                potatoFlags.Add("-XX:-UseCompactObjectHeaders");
            return potatoFlags;
        }

        var effectiveCollector = ResolveEffectiveCollector(collector, potatoMode: false, configuredMemoryGb);
        var flags = new List<string>(GcFlags(effectiveCollector, totalAvailableMemoryBytes, processorCount, configuredMemoryGb));
        // JEP 519 (UseCompactObjectHeaders): enabled on ZGC and Shenandoah for Java 25+, and explicitly disabled on
        // G1 (-XX:-UseCompactObjectHeaders) to prevent Temurin 25.0.5.1+2-LTS G1 concurrent-mark nKlass segfaults.
        if (javaMajor >= 25)
        {
            flags.Add(effectiveCollector is GarbageCollector.Zgc or GarbageCollector.Shenandoah
                ? "-XX:+UseCompactObjectHeaders"
                : "-XX:-UseCompactObjectHeaders");
        }
        return flags;
    }

    internal static bool ForgeUsesIgnoreList(JsonElement forgeVersion)
    {
        if (!forgeVersion.TryGetProperty("arguments", out var arguments) ||
            !arguments.TryGetProperty("jvm", out var jvmArgs) || jvmArgs.ValueKind != JsonValueKind.Array)
            return false;

        foreach (var item in jvmArgs.EnumerateArray())
        {
            if (item.ValueKind == JsonValueKind.String &&
                (item.GetString()?.Contains("-DignoreList", StringComparison.OrdinalIgnoreCase) ?? false))
                return true;

            if (item.ValueKind != JsonValueKind.Object || !RulesAllow(item) ||
                !item.TryGetProperty("value", out var values))
                continue;

            if (values.ValueKind == JsonValueKind.String &&
                (values.GetString()?.Contains("-DignoreList", StringComparison.OrdinalIgnoreCase) ?? false))
                return true;

            if (values.ValueKind == JsonValueKind.Array)
            {
                foreach (var value in values.EnumerateArray())
                {
                    if (value.ValueKind == JsonValueKind.String &&
                        (value.GetString()?.Contains("-DignoreList", StringComparison.OrdinalIgnoreCase) ?? false))
                        return true;
                }
            }
        }
        return false;
    }

    internal static string? SafeLibraryPath(string libraryDirectory, string relativePath)
    {
        var fullRoot = Path.GetFullPath(libraryDirectory).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        var full = Path.GetFullPath(Path.Combine(fullRoot, relativePath.Replace('/', Path.DirectorySeparatorChar)));
        return full.StartsWith(fullRoot, StringComparison.OrdinalIgnoreCase) ? full : null;
    }

    internal static List<string> ResolveLibraries(JsonElement baseVersion, JsonElement forgeVersion, string libraryDirectory)
    {
        var paths = new List<string>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var version in new[] { baseVersion, forgeVersion })
        {
            if (!version.TryGetProperty("libraries", out var libraries) || libraries.ValueKind != JsonValueKind.Array)
                continue;

            foreach (var library in libraries.EnumerateArray())
            {
                if (!RulesAllow(library))
                    continue;
                if (!library.TryGetProperty("downloads", out var downloads) ||
                    !downloads.TryGetProperty("artifact", out var artifact) ||
                    !artifact.TryGetProperty("path", out var pathElement) ||
                    pathElement.ValueKind != JsonValueKind.String)
                    continue;

                var relativePath = pathElement.GetString();
                if (string.IsNullOrWhiteSpace(relativePath))
                    continue;
                var fullPath = SafeLibraryPath(libraryDirectory, relativePath);
                if (fullPath is not null && seen.Add(fullPath) && File.Exists(fullPath))
                    paths.Add(fullPath);
            }
        }
        return paths;
    }

    internal static bool RulesAllow(JsonElement item)
    {
        if (!item.TryGetProperty("rules", out var rules) || rules.ValueKind != JsonValueKind.Array)
            return true;

        var allowed = false;
        foreach (var rule in rules.EnumerateArray())
        {
            if (!RuleMatches(rule))
                continue;
            var action = rule.TryGetProperty("action", out var actionElement) ? actionElement.GetString() : "allow";
            allowed = string.Equals(action, "allow", StringComparison.OrdinalIgnoreCase);
        }
        return allowed;
    }

    private static bool RuleMatches(JsonElement rule)
    {
        if (rule.TryGetProperty("os", out var os))
        {
            if (os.TryGetProperty("name", out var name) &&
                !string.Equals(name.GetString(), "windows", StringComparison.OrdinalIgnoreCase))
                return false;

            if (os.TryGetProperty("arch", out var architecture))
            {
                var processArch = RuntimeInformation.ProcessArchitecture switch
                {
                    Architecture.X86 => "x86",
                    Architecture.X64 => "x86_64",
                    Architecture.Arm64 => "aarch64",
                    _ => RuntimeInformation.ProcessArchitecture.ToString().ToLowerInvariant()
                };
                // Whole-word match: the rule for "x86" (32-bit) must not apply to "x86_64".
                try
                {
                    if (!Regex.IsMatch(processArch, "^(?:" + (architecture.GetString() ?? "") + ")$",
                            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, RuleRegexTimeout))
                        return false;
                }
                catch (RegexMatchTimeoutException)
                {
                    return false;
                }
            }

            if (os.TryGetProperty("version", out var version))
            {
                try
                {
                    if (!Regex.IsMatch(Environment.OSVersion.Version.ToString(), version.GetString() ?? "",
                            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant, RuleRegexTimeout))
                        return false;
                }
                catch (RegexMatchTimeoutException)
                {
                    return false;
                }
            }
        }

        if (rule.TryGetProperty("features", out var features))
        {
            foreach (var feature in features.EnumerateObject())
            {
                if (feature.Value.ValueKind == JsonValueKind.True)
                    return false;
            }
        }
        return true;
    }

    internal static void AddMetadataArguments(ProcessStartInfo startInfo, JsonElement version,
        string groupName, IReadOnlyDictionary<string, string> placeholders)
    {
        if (!version.TryGetProperty("arguments", out var arguments) ||
            !arguments.TryGetProperty(groupName, out var group) || group.ValueKind != JsonValueKind.Array)
            return;

        foreach (var item in group.EnumerateArray())
        {
            if (item.ValueKind == JsonValueKind.String)
            {
                startInfo.ArgumentList.Add(ReplacePlaceholders(item.GetString() ?? "", placeholders));
                continue;
            }

            if (item.ValueKind != JsonValueKind.Object || !RulesAllow(item) ||
                !item.TryGetProperty("value", out var values))
                continue;

            if (values.ValueKind == JsonValueKind.String)
                startInfo.ArgumentList.Add(ReplacePlaceholders(values.GetString() ?? "", placeholders));
            else if (values.ValueKind == JsonValueKind.Array)
            {
                foreach (var value in values.EnumerateArray())
                {
                    if (value.ValueKind == JsonValueKind.String)
                        startInfo.ArgumentList.Add(ReplacePlaceholders(value.GetString() ?? "", placeholders));
                }
            }
        }
    }

    internal static string ReplacePlaceholders(string value, IReadOnlyDictionary<string, string> placeholders)
    {
        if (!value.Contains("${", StringComparison.Ordinal))
            return value;
        foreach (var (placeholder, replacement) in placeholders)
            value = value.Replace(placeholder, replacement, StringComparison.Ordinal);
        return value;
    }

    // The pack ships no copy of Minecraft's assets (sounds, languages, ~1.2 GB). Minecraft exits at once if --assetsDir
    // does not exist, so use the first folder that holds the index this version needs: the pack's own _client/assets,
    // then the official launcher's, then the one NeoForge's Gradle dev runs download.
    private string FindAssetsDirectory(string assetIndex)
    {
        var candidates = AssetsDirectoryCandidates();
        return candidates.FirstOrDefault(directory =>
                   File.Exists(Path.Combine(directory, "indexes", assetIndex + ".json")) &&
                   Directory.Exists(Path.Combine(directory, "objects")))
               ?? throw new DirectoryNotFoundException(
                   $"Minecraft's assets (index {assetIndex}) were not found. Start Minecraft {Paths.MinecraftVersion} once from the " +
                   "official Minecraft Launcher to download them, or copy an assets folder to " +
                   Path.Combine(Paths.ClientRoot, "assets") + ".");
    }

    private IEnumerable<string> AssetsDirectoryCandidates()
    {
        yield return Path.Combine(Paths.ClientRoot, "assets");
        yield return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), ".minecraft", "assets");
        yield return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".gradle", "caches",
            "neoformruntime", "assets");
    }

    private string FindJavaExecutable(int minimumMajor) =>
        JavaLocator.Find(Paths)
        ?? throw new FileNotFoundException($"Java {minimumMajor} or newer was not found. Press Repair files to download it.");

    // JAVA_HOME, then PATH, then the JDKs installed in the usual folders: the first that is at least the Java the
    // Minecraft version needs. JAVA_HOME often still points at an older Java the previous Minecraft version used.
    internal static string FindInstalledJava(int minimumMajor)
    {
        var candidates = new List<string>();
        var javaHome = Environment.GetEnvironmentVariable("JAVA_HOME");
        if (!string.IsNullOrWhiteSpace(javaHome))
            candidates.Add(Path.Combine(javaHome, "bin", "java.exe"));

        var path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (var directory in path.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
            candidates.Add(Path.Combine(directory.Trim('"'), "java.exe"));

        // Newest first, so a machine with Java 25 and 26 installed uses 26 only if nothing on JAVA_HOME/PATH fits.
        var installed = new List<string>();
        foreach (var programFiles in new[] { Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86) }
                     .Where(directory => !string.IsNullOrEmpty(directory)).Distinct())
        {
            foreach (var vendor in new[] { "Java", "Microsoft", "Eclipse Adoptium", "Zulu", "Amazon Corretto", "BellSoft", "OpenJDK", "OpenLogic" })
            {
                var vendorDirectory = Path.Combine(programFiles, vendor);
                if (!Directory.Exists(vendorDirectory))
                    continue;
                try { installed.AddRange(Directory.GetDirectories(vendorDirectory).Select(jdk => Path.Combine(jdk, "bin", "java.exe"))); }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
            }
        }
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var installedWithVersions = new List<(string Path, int Major)>();
        foreach (var jarCandidate in installed)
        {
            if (!seen.Add(jarCandidate) || !File.Exists(jarCandidate))
                continue;
            installedWithVersions.Add((jarCandidate, JavaMajorVersion(jarCandidate)));
        }
        var found = new List<string>();
        foreach (var candidate in candidates)
        {
            if (!seen.Add(candidate) || !File.Exists(candidate))
                continue;
            var major = JavaMajorVersion(candidate);
            if (major >= minimumMajor)
                return candidate;
            found.Add($"{candidate} (Java {(major == 0 ? "?" : major)})");
        }
        foreach (var (candidate, major) in installedWithVersions.OrderByDescending(x => x.Major))
        {
            if (major >= minimumMajor)
                return candidate;
            found.Add($"{candidate} (Java {(major == 0 ? "?" : major)})");
        }
        throw new FileNotFoundException(found.Count == 0
            ? $"Java was not found. Install Java {minimumMajor} or newer and try again."
            : $"This Minecraft version needs Java {minimumMajor} or newer. Found only: {string.Join(", ", found)}. Install Java {minimumMajor} and try again.");
    }

    // The JAVA_VERSION line of the release file next to the JDK's bin folder, e.g. JAVA_VERSION="25.0.4". A PATH stub
    // such as Oracle's javapath has no release file: then java itself is asked. Returns 0 when neither works, so
    // version-specific flags are left out.
    internal static int JavaMajorVersion(string javaPath)
    {
        try
        {
            var fullPath = Path.GetFullPath(javaPath);
            var javaInfo = new FileInfo(fullPath);
            var cacheKey = javaInfo.Exists ? (fullPath, javaInfo.Length, javaInfo.LastWriteTimeUtc.Ticks) : default;
            if (javaInfo.Exists && JavaMajorCache.TryGetValue(cacheKey, out var cached))
                return cached;

            var home = Directory.GetParent(Path.GetDirectoryName(fullPath)!)?.FullName;
            var release = home is null ? null : Path.Combine(home, "release");
            int parsed;
            if (release is null || !File.Exists(release))
            {
                parsed = AskJavaMajorVersion(fullPath);
            }
            else
            {
                parsed = 0;
                foreach (var line in File.ReadLines(release))
                {
                    if (!line.StartsWith("JAVA_VERSION=", StringComparison.Ordinal))
                        continue;
                    var value = line["JAVA_VERSION=".Length..].Trim('"');
                    var major = value.Split('.', '+', '-')[0];
                    // Java 8 and older report 1.8.0_x.
                    if (major == "1")
                    {
                        var dotParts = value.Split('.');
                        if (dotParts.Length > 1)
                            major = dotParts[1];
                    }
                    parsed = int.TryParse(major, out var n) ? n : 0;
                    break;
                }
            }
            if (javaInfo.Exists)
                JavaMajorCache[cacheKey] = parsed;
            return parsed;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
        }
        return 0;
    }

    private static int AskJavaMajorVersion(string javaPath)
    {
        try
        {
            var info = new ProcessStartInfo(javaPath)
            {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardError = true, RedirectStandardOutput = true
            };
            info.ArgumentList.Add("-XshowSettings:properties");
            info.ArgumentList.Add("-version");
            using var process = Process.Start(info);
            if (process is null)
                return 0;
            var stdoutTask = process.StandardOutput.ReadToEndAsync();
            var stderrTask = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit(30_000))
            {
                TryKillProcessTree(process);
                WaitDrainQuietly(stdoutTask, stderrTask);
                return 0;
            }
            WaitDrainQuietly(stdoutTask, stderrTask);
            var output = stderrTask.IsCompletedSuccessfully ? stderrTask.Result : "";
            var match = JavaSpecVersionRegex().Match(output);
            return match.Success && int.TryParse(match.Groups[1].Value, out var n) ? n : 0;
        }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException or IOException)
        {
            return 0;
        }
    }

    /// <summary>Whether this Java starts with these flags (runs <c>java FLAGS -version</c>, cached by binary stat).</summary>
    private static bool JavaAcceptsFlags(string javaPath, IEnumerable<string> flags)
    {
        try
        {
            var fullPath = Path.GetFullPath(javaPath);
            var flagList = flags as IReadOnlyList<string> ?? flags.ToList();
            var flagsKey = string.Join('\n', flagList);
            var infoFile = new FileInfo(fullPath);
            var cacheKey = infoFile.Exists ? (fullPath, infoFile.Length, infoFile.LastWriteTimeUtc.Ticks, flagsKey) : default;
            if (infoFile.Exists && JavaFlagsCache.TryGetValue(cacheKey, out var cached))
                return cached;

            var info = new ProcessStartInfo(fullPath)
            {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardError = true, RedirectStandardOutput = true
            };
            foreach (var flag in flagList)
                info.ArgumentList.Add(flag);
            info.ArgumentList.Add("-version");
            using var process = Process.Start(info);
            if (process is null)
                return false;
            var stdoutTask = process.StandardOutput.ReadToEndAsync();
            var stderrTask = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit(30_000))
            {
                TryKillProcessTree(process);
                WaitDrainQuietly(stdoutTask, stderrTask);
                return false;
            }
            WaitDrainQuietly(stdoutTask, stderrTask);
            var accepted = process.ExitCode == 0;
            if (infoFile.Exists)
                JavaFlagsCache[cacheKey] = accepted;
            return accepted;
        }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or InvalidOperationException or IOException)
        {
            return false;
        }
    }

    private static void TryKillProcessTree(Process process)
    {
        try
        {
            if (!process.HasExited)
                process.Kill(entireProcessTree: true);
        }
        catch (Exception e) when (e is InvalidOperationException or System.ComponentModel.Win32Exception or NotSupportedException)
        {
        }
    }

    private static void WaitDrainQuietly(Task stdoutTask, Task stderrTask)
    {
        try
        {
            Task.WhenAll(stdoutTask, stderrTask).Wait(5_000);
        }
        catch
        {
        }
    }

    private static void RequireFile(string path, string label)
    {
        if (!File.Exists(path))
            throw new FileNotFoundException($"The {label} is missing from this project.", path);
    }

    private static void RequireDirectory(string path, string label)
    {
        if (!Directory.Exists(path))
            throw new DirectoryNotFoundException($"The {label} is missing from this project: {path}");
    }
}

/// <summary>The Minecraft, NeoForge and Java versions the pack runs on, from scripts/platform.json.</summary>
public sealed record PackPlatform(string Minecraft, string NeoForge, int JavaMajor)
{
    public static readonly PackPlatform BuiltIn = new("26.4", "26.4.0.32-beta", 25);

    public static PackPlatform Load(string projectRoot)
    {
        try
        {
            using var file = JsonDocument.Parse(File.ReadAllText(Path.Combine(projectRoot, "scripts", "platform.json")));
            var json = file.RootElement;
            if (json.ValueKind != JsonValueKind.Object)
                return BuiltIn;
            return new PackPlatform(
                json.TryGetProperty("minecraft", out var mc) && mc.ValueKind == JsonValueKind.String && mc.GetString() is { Length: > 0 } m ? m : BuiltIn.Minecraft,
                json.TryGetProperty("neoforge", out var nf) && nf.ValueKind == JsonValueKind.String && nf.GetString() is { Length: > 0 } n ? n : BuiltIn.NeoForge,
                json.TryGetProperty("java", out var java) && java.ValueKind == JsonValueKind.Number && java.TryGetInt32(out var j) && j > 0 ? j : BuiltIn.JavaMajor);
        }
        catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException)
        {
            return BuiltIn;
        }
    }
}

public sealed class LauncherPaths
{
    public string ProjectRoot { get; }

    /// <summary>True for a developer's checkout (the launcher runs inside the project, beside its _client).</summary>
    public bool IsDeveloperCopy { get; }

    public PackPlatform Platform { get; }
    public string ProfileId => $"neoforge-{Platform.NeoForge}";
    public string ClientRoot => Path.Combine(ProjectRoot, "_client");
    public string GameDirectory => Path.Combine(ClientRoot, "game");
    public string NeoForgeVersionJson => Path.Combine(ClientRoot, "versions", ProfileId, ProfileId + ".json");
    public string MinecraftVersionJson => Path.Combine(ClientRoot, "versions", MinecraftVersion, MinecraftVersion + ".json");

    private sealed record CachedMinecraftVersion(long Length, long MtimeTicks, string Version);

    private volatile CachedMinecraftVersion? _cachedMinecraftVersion;

    /// <summary>The vanilla version the NeoForge profile builds on ("inheritsFrom"), else the platform's.</summary>
    public string MinecraftVersion
    {
        get
        {
            try
            {
                var info = new FileInfo(NeoForgeVersionJson);
                if (!info.Exists)
                    return Platform.Minecraft;
                var cached = _cachedMinecraftVersion;
                if (cached is not null && cached.Length == info.Length && cached.MtimeTicks == info.LastWriteTimeUtc.Ticks)
                    return cached.Version;

                using var profile = JsonDocument.Parse(File.ReadAllText(info.FullName));
                var version = profile.RootElement.ValueKind == JsonValueKind.Object &&
                              profile.RootElement.TryGetProperty("inheritsFrom", out var parent) &&
                              parent.ValueKind == JsonValueKind.String && parent.GetString() is { Length: > 0 } id
                    ? id
                    : Platform.Minecraft;
                _cachedMinecraftVersion = new CachedMinecraftVersion(info.Length, info.LastWriteTimeUtc.Ticks, version);
                return version;
            }
            catch (Exception e) when (e is IOException or JsonException or UnauthorizedAccessException) { }
            return Platform.Minecraft;
        }
    }

    /// <summary>Minecraft and NeoForge are installed (the pack itself may still be missing).</summary>
    public bool IsGameInstalled => File.Exists(NeoForgeVersionJson) && File.Exists(MinecraftVersionJson);

    /// <summary>The game folder when the player has not chosen one: %LOCALAPPDATA%\OalgoCraft.</summary>
    public static string DefaultDataRoot => SelfInstaller.TestRoot is { } test
        ? Path.Combine(test, "Data")
        : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OalgoCraft");

    /// <summary>Where an installed launcher keeps the game: the folder chosen in the launcher, else the default.</summary>
    public static string DataRoot =>
        (SelfInstaller.TestRoot is null ? LauncherSettings.GameFolder : null) ?? DefaultDataRoot;

    internal LauncherPaths(string projectRoot, bool developerCopy)
    {
        ProjectRoot = projectRoot;
        IsDeveloperCopy = developerCopy;
        Platform = PackPlatform.Load(projectRoot);
    }

    /// <summary>
    /// A developer's checkout when the launcher runs inside one (a _client/game and scripts/platform.json above it);
    /// otherwise the data folder, where the first Play downloads the game.
    /// </summary>
    public static LauncherPaths FindProjectRoot()
    {
        if (!SelfInstaller.IsRunningInstalled && SelfInstaller.TestRoot is null)
        {
            // The project folder: the first one above the launcher with the pack's client folder and scripts/platform.json.
            for (var directory = new DirectoryInfo(AppContext.BaseDirectory); directory is not null; directory = directory.Parent)
            {
                if (Directory.Exists(Path.Combine(directory.FullName, "_client", "game")) &&
                    File.Exists(Path.Combine(directory.FullName, "scripts", "platform.json")))
                    return new LauncherPaths(directory.FullName, developerCopy: true);
            }
        }
        return new LauncherPaths(DataRoot, developerCopy: false);
    }
}
