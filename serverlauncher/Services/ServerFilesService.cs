using System.IO.Compression;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;

namespace NeoForgeServerManager.Services;

public static class ServerFilesService
{
    private const int RestartManagerMoreData = 234;
    public static bool IsInstalled(string directory) => File.Exists(Path.Combine(directory, "run.bat"));
    /// <summary>True when the folder holds a NeoForge server for the pack's Minecraft version (scripts/platform.json).</summary>
    public static bool IsTargetNeoForge(string directory)
    {
        var launcher = Path.Combine(directory, "run.bat");
        try
        {
            var text = File.ReadAllText(launcher);
            var declaredVersion = Regex.Match(text, @"neoforge[\\/](?<version>\d+(?:\.\d+){2,3})", RegexOptions.IgnoreCase);
            if (declaredVersion.Success) return PackPlatform.IsTargetNeoForge(declaredVersion.Groups["version"].Value);
        }
        catch { }
        var versions = Path.Combine(directory, "libraries", "net", "neoforged", "neoforge");
        try { if (Directory.Exists(versions) && Directory.GetDirectories(versions).Any(path => PackPlatform.IsTargetNeoForge(Path.GetFileName(path)))) return true; }
        catch { }
        return false;
    }
    private static readonly Regex EulaLineRegex = new(@"^\s*eula\s*[=:]\s*(?<val>.*)$", RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly Regex HeapFlagRegex = new(@"^-Xm[sx]\S*", RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private static readonly Regex MemSizeSuffixRegex = new(@"^(\d+)\s*([kmgKMG])?$", RegexOptions.Compiled);
    private const long MaxServerPackExpandedBytes = 20L * 1024 * 1024 * 1024;

    public static bool IsEulaAccepted(string directory)
    {
        var path = Path.Combine(directory, "eula.txt");
        if (!File.Exists(path)) return false;
        string? lastValue = null;
        foreach (var line in File.ReadLines(path))
        {
            var trimmed = line.TrimStart();
            if (trimmed.Length == 0 || trimmed.StartsWith('#') || trimmed.StartsWith('!')) continue;
            var match = EulaLineRegex.Match(line);
            if (match.Success) lastValue = match.Groups["val"].Value.Trim();
        }
        return string.Equals(lastValue, "true", StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>
    /// Detects a server started or running outside this manager by probing the per-directory launch lock
    /// (<see cref="ServerInstanceLock"/>) plus Minecraft's exclusive <c>session.lock</c> and <c>logs/latest.log</c>.
    /// </summary>
    public static bool IsServerSessionActive(string serverDirectory) =>
        IsServerSessionActive(serverDirectory, includeInstanceLock: true);

    internal static bool IsServerSessionActive(string serverDirectory, bool includeInstanceLock)
    {
        try
        {
            var root = Path.GetFullPath(serverDirectory);
            if (!Directory.Exists(root)) return false;
            if (includeInstanceLock && ServerInstanceLock.IsActive(root)) return true;
            var worldName = ReadProperties(root).GetValueOrDefault("level-name", "world");
            if (string.IsNullOrWhiteSpace(worldName) || worldName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || worldName.Contains('/') || worldName.Contains('\\')) return true;
            var worldDirectory = Path.GetFullPath(Path.Combine(root, worldName));
            if (!worldDirectory.StartsWith(EnsureTrailingSeparator(root), StringComparison.OrdinalIgnoreCase)) return true;
            var sessionLock = Path.Combine(worldDirectory, "session.lock");
            if (File.Exists(sessionLock) && IsFileHeldOpen(sessionLock)) return true;
            var activeLog = Path.Combine(root, "logs", "latest.log");
            if (File.Exists(activeLog) && IsFileHeldOpen(activeLog)) return true;
            return false;
        }
        catch (IOException) { return true; }
        catch (UnauthorizedAccessException) { return true; }
    }

    private static bool IsFileHeldOpen(string path)
    {
        var restartManagerResult = RestartManagerFindsExternalOwner(path);
        if (restartManagerResult.HasValue) return restartManagerResult.Value;
        try
        {
            using var stream = new FileStream(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            return false;
        }
        catch (FileNotFoundException) { return false; }
        catch (IOException) { return true; }
        catch (UnauthorizedAccessException) { return true; }
    }

    // FileShare.None alone is not reliable for Minecraft's session.lock on Windows:
    // Java holds a byte-range lock, which may still allow another process to open it.
    // Restart Manager reports the processes that have registered handles on a resource.
    private static bool? RestartManagerFindsExternalOwner(string path)
    {
        uint session = 0;
        var key = new StringBuilder(33);
        var result = RmStartSession(out session, 0, key);
        if (result != 0) return null;
        try
        {
            var files = new[] { Path.GetFullPath(path) };
            result = RmRegisterResources(session, 1, files, 0, IntPtr.Zero, 0, IntPtr.Zero);
            if (result != 0) return null;

            uint needed = 0;
            uint count = 0;
            uint rebootReasons = 0;
            result = RmGetList(session, out needed, ref count, IntPtr.Zero, ref rebootReasons);
            if (result == 0) return false;
            if (result != RestartManagerMoreData || needed == 0) return null;

            var itemSize = Marshal.SizeOf<RestartManagerProcessInfo>();
            var buffer = Marshal.AllocHGlobal(checked((int)needed * itemSize));
            try
            {
                count = needed;
                result = RmGetList(session, out needed, ref count, buffer, ref rebootReasons);
                if (result != 0) return null;
                for (var index = 0; index < count; index++)
                {
                    var item = Marshal.PtrToStructure<RestartManagerProcessInfo>(IntPtr.Add(buffer, index * itemSize));
                    if (item.Process.ProcessId != 0 && item.Process.ProcessId != Environment.ProcessId) return true;
                }
                return false;
            }
            finally { Marshal.FreeHGlobal(buffer); }
        }
        catch { return null; }
        finally { _ = RmEndSession(session); }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RestartManagerUniqueProcess
    {
        public uint ProcessId;
        public System.Runtime.InteropServices.ComTypes.FILETIME ProcessStartTime;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct RestartManagerProcessInfo
    {
        public RestartManagerUniqueProcess Process;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string ApplicationName;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string ServiceShortName;
        public int ApplicationType;
        public uint ApplicationStatus;
        public uint TerminalServicesSessionId;
        [MarshalAs(UnmanagedType.Bool)] public bool Restartable;
    }

    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
    private static extern int RmStartSession(out uint sessionHandle, int sessionFlags, StringBuilder sessionKey);

    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
    private static extern int RmRegisterResources(uint sessionHandle, uint fileCount,
        [MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] fileNames,
        uint applicationCount, IntPtr applications, uint serviceCount, IntPtr serviceNames);

    [DllImport("rstrtmgr.dll")]
    private static extern int RmGetList(uint sessionHandle, out uint processInfoNeeded, ref uint processInfoCount,
        IntPtr affectedApplications, ref uint rebootReasons);

    [DllImport("rstrtmgr.dll")]
    private static extern int RmEndSession(uint sessionHandle);

    public static void PrepareEulaFile(string directory)
    {
        var path = Path.Combine(directory, "eula.txt");
        if (File.Exists(path)) return;
        Directory.CreateDirectory(directory);
        File.WriteAllText(path, "# Review the Minecraft EULA before starting a server.\r\n# EULA information: https://www.minecraft.net/en-us/eula\r\neula=false\r\n", new UTF8Encoding(false));
    }

    public static void ResetEulaToFalse(string directory) => SetEulaValue(directory, "false", requireExisting: false);

    public static void AcceptEula(string directory) => SetEulaValue(directory, "true", requireExisting: true);

    private static void SetEulaValue(string directory, string value, bool requireExisting)
    {
        var path = Path.Combine(directory, "eula.txt");
        if (requireExisting && !File.Exists(path))
            throw new FileNotFoundException("eula.txt has not been generated. Install the server first.", path);
        var lines = File.Exists(path) ? File.ReadAllLines(path).ToList() : new List<string>();
        var replaced = false;
        var updated = new List<string>(lines.Count + 1);
        foreach (var line in lines)
        {
            var trimmed = line.TrimStart();
            var isComment = trimmed.Length == 0 || trimmed.StartsWith('#') || trimmed.StartsWith('!');
            if (!isComment && EulaLineRegex.IsMatch(line))
            {
                if (!replaced)
                {
                    updated.Add($"eula={value}");
                    replaced = true;
                }
                continue;
            }
            updated.Add(line);
        }
        if (!replaced) updated.Add($"eula={value}");
        WriteLinesAtomic(path, updated);
    }

    public static readonly IReadOnlyDictionary<string, string> RecommendedPerformanceProperties =
        new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["view-distance"] = "12",
            ["simulation-distance"] = "8",
            ["region-file-compression"] = "lz4",
            ["sync-chunk-writes"] = "false",
            ["network-compression-threshold"] = "512",
            ["entity-broadcast-range-percentage"] = "75"
        };

    public static IReadOnlyDictionary<string, string> GetDefaultServerProperties() =>
        new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["allow-flight"] = "true",
            ["motd"] = $"OalgoCraft {PackPlatform.Minecraft}",
            ["view-distance"] = "12",
            ["simulation-distance"] = "8",
            ["region-file-compression"] = "lz4",
            ["sync-chunk-writes"] = "false",
            ["network-compression-threshold"] = "512",
            ["entity-broadcast-range-percentage"] = "75",
            ["spawn-protection"] = "0",
            ["max-tick-time"] = "180000",
            ["pause-when-empty-seconds"] = "0",
            ["difficulty"] = "normal"
        };

    /// <summary>
    /// Writes OalgoCraft's tuned default <c>server.properties</c> (<c>view-distance=12</c>,
    /// <c>simulation-distance=8</c>, <c>region-file-compression=lz4</c>, <c>sync-chunk-writes=false</c>,
    /// <c>allow-flight=true</c>, <c>max-tick-time=180000</c>, <c>pause-when-empty-seconds=0</c>) only if
    /// <c>server.properties</c> does not already exist. Returns true when created.
    /// </summary>
    public static bool EnsureDefaultServerProperties(string directory)
    {
        var path = Path.Combine(directory, "server.properties");
        if (File.Exists(path)) return false;
        var defaults = GetDefaultServerProperties();
        var lines = new List<string>(defaults.Count + 2)
        {
            "# OalgoCraft dedicated server defaults (edit freely; never overwritten once created).",
            "# Tuned for 600-mod NeoForge 26.4: view-distance=12, simulation-distance=8, lz4 regions, async chunk writes."
        };
        foreach (var (key, value) in defaults)
            lines.Add($"{key}={value}");
        WriteLinesAtomic(path, lines);
        return true;
    }

    /// <summary>
    /// Applies OalgoCraft's recommended chunk &amp; storage performance properties (<c>view-distance=12</c>,
    /// <c>simulation-distance=8</c>, <c>region-file-compression=lz4</c>, <c>sync-chunk-writes=false</c>)
    /// to <c>server.properties</c>, creating it with pack defaults if it does not yet exist.
    /// </summary>
    public static void ApplyRecommendedPerformanceProperties(string directory)
    {
        if (EnsureDefaultServerProperties(directory)) return;
        UpdateProperties(directory, RecommendedPerformanceProperties);
    }

    public static int ComputeRecommendedInitialHeapGb(int maxGigabytes, bool useZgc)
    {
        if (maxGigabytes is < 2 or > 128) throw new ArgumentOutOfRangeException(nameof(maxGigabytes), "Heap size must be between 2 and 128 GB.");
        if (!useZgc) return maxGigabytes; // Fixed-heap G1 avoids Remark shrinking trapping committed heap near IHOP.
        if (maxGigabytes >= 12) return Math.Max(8, maxGigabytes - 4);
        if (maxGigabytes >= 8) return maxGigabytes - 2;
        return maxGigabytes;
    }

    public static int? ComputeZgcSoftMaxHeapGb(int initialGigabytes, int maxGigabytes)
    {
        // On <= 12 GB modded servers, live heap (~6.4-8.1 GB) plus allocation bursts regularly hits 95% of a
        // lower SoftMaxHeapSize (triggering hundreds of Minor:High Usage cycles and allocation stalls). Only
        // set SoftMaxHeapSize on >= 16 GB heaps where leaving 2 GB headroom keeps plenty of room above live set.
        if (initialGigabytes >= maxGigabytes || maxGigabytes < 16) return null;
        return Math.Max(initialGigabytes, maxGigabytes - 2);
    }

    /// <summary>
    /// Generates OalgoCraft's verified JDK 25+ dedicated server JVM flags (matching <c>scripts/jvm_flags.py</c>).
    /// Default is Generational ZGC (<c>-XX:+UseZGC</c>, sub-millisecond STW pauses, no deprecated <c>-XX:+ZGenerational</c>
    /// on JDK 24+); when <paramref name="useZgc"/> is false, emits fixed-heap tuned G1GC without
    /// <c>-XX:G1PeriodicGCInterval</c> or Remark heap-shrinking traps.
    /// </summary>
    public static IReadOnlyList<string> BuildRecommendedJvmArgs(int maxGigabytes, bool useZgc = true, int javaMajor = 25, bool? isWindows = null)
    {
        if (maxGigabytes is < 2 or > 128) throw new ArgumentOutOfRangeException(nameof(maxGigabytes), "Heap size must be between 2 and 128 GB.");
        var xms = ComputeRecommendedInitialHeapGb(maxGigabytes, useZgc);
        var windows = isWindows ?? OperatingSystem.IsWindows();
        var maxDirect = maxGigabytes >= 16 ? "2G" : (maxGigabytes >= 10 ? "1536m" : "1G");
        var flags = new List<string>(42)
        {
            $"-Xms{xms}G",
            $"-Xmx{maxGigabytes}G"
        };

        if (useZgc)
        {
            flags.Add("-XX:+UseZGC");
            if (javaMajor is > 0 and < 24)
                flags.Add("-XX:+ZGenerational");
            if (ComputeZgcSoftMaxHeapGb(xms, maxGigabytes) is { } softMax)
                flags.Add($"-XX:SoftMaxHeapSize={softMax}G");
            flags.Add("-XX:ZAllocationSpikeTolerance=5");
            flags.Add("-XX:+AlwaysPreTouch");
            flags.Add("-XX:+ExplicitGCInvokesConcurrent");
            flags.Add("-XX:+PerfDisableSharedMem");
            flags.Add("-XX:+UseStringDeduplication");
            if (javaMajor >= 25)
                flags.Add("-XX:+UseCompactObjectHeaders");
            flags.Add("-XX:ZUncommitDelay=300");
            flags.Add("-XX:SoftRefLRUPolicyMSPerMB=10");
        }
        else
        {
            flags.AddRange(new[]
            {
                "-XX:+UseG1GC",
                "-XX:+ParallelRefProcEnabled",
                "-XX:MaxGCPauseMillis=100",
                "-XX:+UnlockExperimentalVMOptions",
                "-XX:+ExplicitGCInvokesConcurrent",
                "-XX:+AlwaysPreTouch",
                "-XX:G1NewSizePercent=30",
                "-XX:G1MaxNewSizePercent=40",
                "-XX:G1HeapRegionSize=16M",
                "-XX:G1ReservePercent=15",
                "-XX:G1HeapWastePercent=5",
                "-XX:G1MixedGCCountTarget=4",
                "-XX:InitiatingHeapOccupancyPercent=25",
                "-XX:+G1UseAdaptiveIHOP",
                "-XX:G1MixedGCLiveThresholdPercent=90",
                "-XX:G1RSetUpdatingPauseTimePercent=5",
                "-XX:SurvivorRatio=32",
                "-XX:+PerfDisableSharedMem",
                "-XX:MaxTenuringThreshold=1",
                "-XX:+UseStringDeduplication",
                "-XX:SoftRefLRUPolicyMSPerMB=10"
            });
        }

        flags.AddRange(new[]
        {
            "-XX:ReservedCodeCacheSize=768m",
            "-XX:NonNMethodCodeHeapSize=16m",
            "-XX:MetaspaceSize=768m",
            $"-XX:MaxDirectMemorySize={maxDirect}",
            "-Dio.netty.allocator.type=pooled",
            "-Dio.netty.allocator.maxOrder=8",
            "-Dio.netty.allocator.numHeapArenas=4",
            "-Dio.netty.allocator.numDirectArenas=4",
            "-Dio.netty.allocator.smallCacheSize=64",
            "-Dio.netty.allocator.normalCacheSize=32",
            "-Dio.netty.allocator.maxCachedBufferCapacity=16384",
            "-Dio.netty.allocator.cacheTrimIntervalMillis=5000",
            "-Dio.netty.recycler.maxCapacityPerThread=512",
            "-Dio.netty.allocator.useCacheForAllThreads=false"
        });
        if (windows)
            flags.Add("-Dio.netty.transport.noNative=true");
        flags.AddRange(new[]
        {
            "-Xlog:gc:file=gc.log:time,uptime,level,tags:filecount=3,filesize=5M",
            "-Dneoforge.readTimeout=300"
        });

        if (javaMajor >= 25)
        {
            flags.Add("-XX:AOTMode=off");
            flags.Add("--enable-native-access=ALL-UNNAMED");
            flags.Add("--sun-misc-unsafe-memory-access=allow");
        }

        return flags;
    }

    public static void SetHeap(string directory, int gigabytes, int javaMajor = 0)
    {
        if (gigabytes is < 2 or > 128) throw new ArgumentOutOfRangeException(nameof(gigabytes), "Heap size must be between 2 and 128 GB.");
        var effectiveMajor = javaMajor > 0 ? javaMajor : PackPlatform.JavaMajor;
        var path = Path.Combine(directory, "user_jvm_args.txt");
        var lines = File.Exists(path) ? File.ReadAllLines(path).ToList() : new List<string>();
        var activeTokens = new List<string>();
        for (var i = 0; i < lines.Count; i++)
        {
            var trimmed = (i == 0 ? lines[i].TrimStart('\uFEFF') : lines[i]).TrimStart();
            if (trimmed.Length == 0 || trimmed.StartsWith('#')) continue;
            activeTokens.AddRange(trimmed.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        }

        if (activeTokens.Count == 0)
        {
            var fresh = new List<string>(lines);
            fresh.AddRange(BuildRecommendedJvmArgs(gigabytes, useZgc: true, javaMajor: effectiveMajor));
            WriteLinesAtomic(path, fresh);
            return;
        }

        var usesZgc = activeTokens.Any(t => t.Equals("-XX:+UseZGC", StringComparison.Ordinal));
        var usesG1 = !usesZgc && !activeTokens.Any(t => t.Equals("-XX:+UseShenandoahGC", StringComparison.Ordinal));
        var hasSpikeTolerance = false;
        var hasNonNMethod = false;
        var hasMaxDirect = false;
        var hasAotFlag = false;
        var hasAnyNettyAllocator = false;
        var hasNettyAllocatorType = false;
        var hasNettySmallCache = false;
        var hasNettyNormalCache = false;
        var hasNettyMaxCachedCap = false;
        var hasNettyCacheTrimMs = false;
        var updated = new List<string>(lines.Count + 12);
        for (var i = 0; i < lines.Count; i++)
        {
            var line = i == 0 ? lines[i].TrimStart('\uFEFF') : lines[i];
            var trimmed = line.TrimStart();
            if (trimmed.Length == 0 || trimmed.StartsWith('#'))
            {
                updated.Add(line);
                continue;
            }
            var rawTokens = trimmed.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
            var kept = new List<string>(rawTokens.Length);
            var modified = false;
            foreach (var token in rawTokens)
            {
                if (HeapFlagRegex.IsMatch(token) ||
                    (usesZgc && token.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.OrdinalIgnoreCase)) ||
                    (usesG1 && (token.StartsWith("-XX:G1PeriodicGCInterval=", StringComparison.Ordinal) ||
                                token.StartsWith("-XX:MaxHeapFreeRatio=", StringComparison.Ordinal) ||
                                token.StartsWith("-XX:MinHeapFreeRatio=", StringComparison.Ordinal) ||
                                token.Equals("-XX:+UseCompactObjectHeaders", StringComparison.Ordinal))) ||
                    (effectiveMajor >= 24 && token.Equals("-XX:+ZGenerational", StringComparison.Ordinal)))
                {
                    modified = true;
                    continue;
                }
                if (token.Equals("-XX:+DisableExplicitGC", StringComparison.Ordinal))
                {
                    kept.Add("-XX:+ExplicitGCInvokesConcurrent");
                    modified = true;
                    continue;
                }
                if (token.Equals("-XX:ZUncommitDelay=30", StringComparison.Ordinal))
                {
                    kept.Add("-XX:ZUncommitDelay=300");
                    modified = true;
                    continue;
                }
                if (token.StartsWith("-XX:ReservedCodeCacheSize=", StringComparison.Ordinal) && ParseSizeMb(token["-XX:ReservedCodeCacheSize=".Length..]) is > 0 and < 768)
                {
                    kept.Add("-XX:ReservedCodeCacheSize=768m");
                    modified = true;
                    continue;
                }
                if (token.StartsWith("-XX:MetaspaceSize=", StringComparison.Ordinal) && ParseSizeMb(token["-XX:MetaspaceSize=".Length..]) is > 0 and < 768)
                {
                    kept.Add("-XX:MetaspaceSize=768m");
                    modified = true;
                    continue;
                }
                if (token.StartsWith("-XX:ZAllocationSpikeTolerance=", StringComparison.Ordinal)) hasSpikeTolerance = true;
                if (token.StartsWith("-XX:NonNMethodCodeHeapSize=", StringComparison.Ordinal)) hasNonNMethod = true;
                if (token.StartsWith("-XX:AOT", StringComparison.OrdinalIgnoreCase)) hasAotFlag = true;
                if (token.StartsWith("-Dio.netty.allocator.", StringComparison.Ordinal))
                {
                    hasAnyNettyAllocator = true;
                    if (token.StartsWith("-Dio.netty.allocator.type=", StringComparison.Ordinal))
                    {
                        hasNettyAllocatorType = true;
                        if (token.Equals("-Dio.netty.allocator.type=adaptive", StringComparison.OrdinalIgnoreCase))
                        {
                            kept.Add("-Dio.netty.allocator.type=pooled");
                            modified = true;
                            continue;
                        }
                    }
                    else if (token.Equals("-Dio.netty.allocator.maxOrder=9", StringComparison.Ordinal))
                    {
                        kept.Add("-Dio.netty.allocator.maxOrder=8");
                        modified = true;
                        continue;
                    }
                    else if (token.StartsWith("-Dio.netty.allocator.smallCacheSize=", StringComparison.Ordinal)) hasNettySmallCache = true;
                    else if (token.StartsWith("-Dio.netty.allocator.normalCacheSize=", StringComparison.Ordinal)) hasNettyNormalCache = true;
                    else if (token.StartsWith("-Dio.netty.allocator.maxCachedBufferCapacity=", StringComparison.Ordinal)) hasNettyMaxCachedCap = true;
                    else if (token.StartsWith("-Dio.netty.allocator.cacheTrimIntervalMillis=", StringComparison.Ordinal)) hasNettyCacheTrimMs = true;
                }
                if (token.Equals("-Dio.netty.recycler.maxCapacityPerThread=1024", StringComparison.Ordinal))
                {
                    hasAnyNettyAllocator = true;
                    kept.Add("-Dio.netty.recycler.maxCapacityPerThread=512");
                    modified = true;
                    continue;
                }
                if (token.StartsWith("-XX:MaxDirectMemorySize=", StringComparison.Ordinal))
                {
                    hasMaxDirect = true;
                    if (gigabytes >= 16 && ParseSizeMb(token["-XX:MaxDirectMemorySize=".Length..]) is > 0 and < 2048)
                    {
                        kept.Add("-XX:MaxDirectMemorySize=2G");
                        modified = true;
                        continue;
                    }
                }
                kept.Add(token);
            }
            if (kept.Count == 0) continue;
            updated.Add(!modified ? line : string.Join(' ', kept));
        }

        if (usesZgc && !hasSpikeTolerance) updated.Add("-XX:ZAllocationSpikeTolerance=5");
        if (!hasNonNMethod) updated.Add("-XX:NonNMethodCodeHeapSize=16m");
        if (!hasMaxDirect && gigabytes >= 16) updated.Add("-XX:MaxDirectMemorySize=2G");
        else if (!hasMaxDirect && gigabytes >= 10) updated.Add("-XX:MaxDirectMemorySize=1536m");
        if (hasAnyNettyAllocator)
        {
            if (!hasNettyAllocatorType) updated.Add("-Dio.netty.allocator.type=pooled");
            if (!hasNettySmallCache) updated.Add("-Dio.netty.allocator.smallCacheSize=64");
            if (!hasNettyNormalCache) updated.Add("-Dio.netty.allocator.normalCacheSize=32");
            if (!hasNettyMaxCachedCap) updated.Add("-Dio.netty.allocator.maxCachedBufferCapacity=16384");
            if (!hasNettyCacheTrimMs) updated.Add("-Dio.netty.allocator.cacheTrimIntervalMillis=5000");
        }
        if (effectiveMajor >= 25 && !hasAotFlag) updated.Add("-XX:AOTMode=off");

        // Keep leading comment headers (e.g. scripts/server_loader.py's managed header) on line 0.
        var insertAt = 0;
        while (insertAt < updated.Count && updated[insertAt].TrimStart().StartsWith('#'))
            insertAt++;
        var xms = ComputeRecommendedInitialHeapGb(gigabytes, usesZgc);
        if (usesZgc && ComputeZgcSoftMaxHeapGb(xms, gigabytes) is { } softMax)
            updated.Insert(insertAt, $"-XX:SoftMaxHeapSize={softMax}G");
        updated.Insert(insertAt, $"-Xmx{gigabytes}G");
        updated.Insert(insertAt, $"-Xms{xms}G");
        WriteLinesAtomic(path, updated);
    }

    public static string UpgradeJvmArgsToRecommended(string directory, int gigabytes, bool useZgc = true, int javaMajor = 0)
    {
        if (gigabytes is < 2 or > 128) throw new ArgumentOutOfRangeException(nameof(gigabytes), "Heap size must be between 2 and 128 GB.");
        var effectiveMajor = javaMajor > 0 ? javaMajor : PackPlatform.JavaMajor;
        var path = Path.Combine(directory, "user_jvm_args.txt");
        var headers = new List<string>();
        var backupPath = path + ".bak";
        if (File.Exists(path))
        {
            ClearReadOnlyIfPresent(backupPath);
            File.Copy(path, backupPath, overwrite: true);
            foreach (var raw in File.ReadLines(path))
            {
                var line = raw.TrimStart('\uFEFF');
                if (line.TrimStart().StartsWith('#')) headers.Add(line);
                else if (!string.IsNullOrWhiteSpace(line)) break;
            }
        }
        headers.AddRange(BuildRecommendedJvmArgs(gigabytes, useZgc, effectiveMajor));
        WriteLinesAtomic(path, headers);
        return backupPath;
    }

    public static int ReadConfiguredMaxHeapGb(string directory)
    {
        var path = Path.Combine(directory, "user_jvm_args.txt");
        if (!File.Exists(path)) return 0;
        try
        {
            foreach (var token in AotCacheService.ReadActiveJvmArgs(path))
            {
                if (token.StartsWith("-Xmx", StringComparison.OrdinalIgnoreCase) &&
                    ParseSizeMb(token[4..]) is { } mb && mb > 0)
                {
                    return Math.Max(1, mb / 1024);
                }
            }
        }
        catch { }
        return 0;
    }

    internal static int? ParseSizeMb(string raw)
    {
        var m = MemSizeSuffixRegex.Match(raw.Trim());
        if (!m.Success || !long.TryParse(m.Groups[1].Value, out var value) || value <= 0) return null;
        var suffix = m.Groups[2].Value.ToLowerInvariant();
        var mb = suffix switch
        {
            "g" => value * 1024L,
            "m" => value,
            "k" => Math.Max(1L, value / 1024L),
            _ => Math.Max(1L, value / (1024L * 1024L))
        };
        return mb > int.MaxValue ? int.MaxValue : (int)mb;
    }

    public static Dictionary<string, string> ReadProperties(string directory)
    {
        var path = Path.Combine(directory, "server.properties");
        var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (!File.Exists(path)) return values;
        foreach (var line in File.ReadLines(path))
        {
            var trimmed = line.Trim();
            if (trimmed.Length == 0 || trimmed.StartsWith('#') || trimmed.StartsWith('!')) continue;
            var separator = trimmed.IndexOfAny(new[] { '=', ':' });
            if (separator <= 0) continue;
            values[trimmed[..separator].Trim()] = trimmed[(separator + 1)..].Trim();
        }
        return values;
    }

    /// <summary>
    /// Resolves the host address to probe locally for Minecraft status / RCON: uses <c>server-ip</c> from
    /// <c>server.properties</c> when bound to a specific non-wildcard address, else <c>127.0.0.1</c>.
    /// </summary>
    public static string ResolveLocalHost(IReadOnlyDictionary<string, string> properties)
    {
        if (properties.TryGetValue("server-ip", out var rawIp) && !string.IsNullOrWhiteSpace(rawIp))
        {
            var ip = rawIp.Trim();
            if (ip != "0.0.0.0" && ip != "::" && ip != "*" && ip != "[::]")
                return ip;
        }
        return "127.0.0.1";
    }

    public static void UpdateProperties(string directory, IReadOnlyDictionary<string, string> updates)
    {
        var path = Path.Combine(directory, "server.properties");
        if (!File.Exists(path)) throw new FileNotFoundException("server.properties has not been generated. Start the server once, then edit settings.", path);
        if (updates.Count == 0) return;

        var pending = new Dictionary<string, (string Key, string Value)>(updates.Count, StringComparer.OrdinalIgnoreCase);
        var order = new List<string>(updates.Count);
        foreach (var (key, value) in updates)
        {
            var safeValue = (value ?? "").Replace("\r", " ").Replace("\n", " ");
            if (!pending.ContainsKey(key)) order.Add(key);
            pending[key] = (key, safeValue);
        }

        var existingLines = File.ReadAllLines(path);
        var updated = new List<string>(existingLines.Length + pending.Count);
        var written = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var line in existingLines)
        {
            var trimmed = line.TrimStart();
            if (trimmed.Length == 0 || trimmed.StartsWith('#') || trimmed.StartsWith('!'))
            {
                updated.Add(line);
                continue;
            }
            var separator = trimmed.IndexOfAny(new[] { '=', ':' });
            if (separator <= 0)
            {
                updated.Add(line);
                continue;
            }
            var lineKey = trimmed[..separator].Trim();
            if (pending.TryGetValue(lineKey, out var entry))
            {
                if (written.Add(lineKey))
                    updated.Add(entry.Key + "=" + entry.Value);
                continue;
            }
            updated.Add(line);
        }

        foreach (var key in order)
        {
            if (written.Add(key))
            {
                var entry = pending[key];
                updated.Add(entry.Key + "=" + entry.Value);
            }
        }

        WriteLinesAtomic(path, updated);
    }

    public static IReadOnlyList<string> ListMods(string directory)
    {
        var mods = Path.Combine(directory, "mods");
        if (!Directory.Exists(mods)) return Array.Empty<string>();
        return Directory.GetFiles(mods, "*.jar").OrderBy(Path.GetFileName, StringComparer.OrdinalIgnoreCase).ToArray();
    }

    public static bool MatchesModFilter(string modNameOrPath, string? query)
    {
        if (string.IsNullOrWhiteSpace(query)) return true;
        var trimmed = query.Trim();
        var fileName = Path.GetFileName(modNameOrPath);
        if (string.IsNullOrEmpty(fileName)) return false;
        return fileName.Contains(trimmed, StringComparison.OrdinalIgnoreCase);
    }

    public static IReadOnlyList<string> FilterMods(IEnumerable<string> modPaths, string? query)
    {
        if (string.IsNullOrWhiteSpace(query))
            return modPaths as IReadOnlyList<string> ?? modPaths.ToArray();
        return modPaths.Where(path => MatchesModFilter(path, query)).ToArray();
    }

    public static void AddMods(string directory, IEnumerable<string> sourceFiles)
    {
        var mods = Path.Combine(directory, "mods");
        Directory.CreateDirectory(mods);
        foreach (var source in sourceFiles)
        {
            if (!File.Exists(source) || !source.EndsWith(".jar", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException($"Select a valid .jar mod file: {Path.GetFileName(source)}");
            var destination = Path.Combine(mods, Path.GetFileName(source));
            if (File.Exists(destination)) throw new IOException($"A mod named {Path.GetFileName(source)} is already installed.");
            var part = $"{destination}.{Environment.ProcessId}.{Guid.NewGuid():N}.part";
            try
            {
                File.Copy(source, part, overwrite: true);
                File.SetAttributes(part, FileAttributes.Normal);
                File.Move(part, destination, overwrite: false);
            }
            finally
            {
                try { if (File.Exists(part)) File.Delete(part); } catch { }
            }
        }
    }

    public static void RemoveMod(string modPath)
    {
        if (!File.Exists(modPath) || !string.Equals(Path.GetExtension(modPath), ".jar", StringComparison.OrdinalIgnoreCase))
            throw new FileNotFoundException("The selected mod file no longer exists.", modPath);
        ClearReadOnlyIfPresent(modPath);
        File.Delete(modPath);
    }

    public static IReadOnlyList<string> ListWorlds(string directory)
    {
        if (!Directory.Exists(directory)) return Array.Empty<string>();
        return Directory.GetDirectories(directory)
            .Where(item => File.Exists(Path.Combine(item, "level.dat")))
            .Select(Path.GetFileName)
            .Where(name => !string.IsNullOrWhiteSpace(name))
            .Cast<string>()
            .OrderBy(name => name, StringComparer.OrdinalIgnoreCase)
            .ToArray();
    }

    public static async Task<string> CreateBackupAsync(string serverDirectory, CancellationToken cancellationToken = default)
    {
        var root = Path.GetFullPath(serverDirectory);
        if (!Directory.Exists(root)) throw new DirectoryNotFoundException(root);
        var backupDirectory = Path.Combine(root, "backups");
        Directory.CreateDirectory(backupDirectory);
        // Include a random suffix so two backups started in the same second cannot
        // contend for the same final or temporary filename.
        var fileName = $"server-backup-{DateTime.Now:yyyyMMdd-HHmmss}-{Guid.NewGuid():N}.zip";
        var destination = Path.Combine(backupDirectory, fileName);
        var temporary = destination + ".tmp";
        try
        {
            await using (var file = new FileStream(temporary, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None, 65536, useAsync: true))
            {
                using (var archive = new ZipArchive(file, ZipArchiveMode.Create, leaveOpen: true))
                {
                    var backupPrefix = EnsureTrailingSeparator(backupDirectory);
                    var simpleBackupsPrefix = EnsureTrailingSeparator(Path.Combine(root, "simplebackups"));
                    var aotCachePrefix = EnsureTrailingSeparator(Path.Combine(root, ".oalgo-aot"));
                    var rootPrefix = EnsureTrailingSeparator(root);
                    foreach (var source in Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories))
                    {
                        cancellationToken.ThrowIfCancellationRequested();
                        var fullPath = Path.GetFullPath(source);
                        if (fullPath.StartsWith(backupPrefix, StringComparison.OrdinalIgnoreCase) ||
                            fullPath.StartsWith(simpleBackupsPrefix, StringComparison.OrdinalIgnoreCase) ||
                            fullPath.StartsWith(aotCachePrefix, StringComparison.OrdinalIgnoreCase))
                            continue;
                        var relative = Path.GetRelativePath(root, fullPath);
                        if (relative.EndsWith(".tmp", StringComparison.OrdinalIgnoreCase) ||
                            string.Equals(relative, ServerInstanceLock.LockFileName, StringComparison.OrdinalIgnoreCase)) continue;
                        var topSegmentIdx = relative.IndexOfAny(new[] { Path.DirectorySeparatorChar, '/' });
                        var topSegment = topSegmentIdx > 0 ? relative[..topSegmentIdx] : relative;
                        if (topSegment.StartsWith("_pre_restore_", StringComparison.OrdinalIgnoreCase)) continue;
                        var entry = archive.CreateEntry(relative.Replace(Path.DirectorySeparatorChar, '/'), CompressionLevel.Fastest);
                        FileStream input;
                        try
                        {
                            input = new FileStream(fullPath, FileMode.Open, FileAccess.Read, FileShare.Read, 65536, useAsync: true);
                        }
                        catch (IOException ex)
                        {
                            throw new IOException(
                                $"The safety backup could not read '{relative}'. Another program may still be using this server file. Stop any server or file-sync program that has this folder open, then try again.", ex);
                        }
                        catch (UnauthorizedAccessException ex)
                        {
                            throw new IOException(
                                $"The safety backup could not read '{relative}' because access was denied. Check the file permissions, then try again.", ex);
                        }
                        await using (input)
                        {
                            await using var output = entry.Open();
                            await input.CopyToAsync(output, cancellationToken);
                        }
                    }
                }
                await file.FlushAsync(cancellationToken);
            }
            // Close the exclusive temp-file handle before moving it on Windows.
            File.Move(temporary, destination);
            return destination;
        }
        finally
        {
            // Preserve the original backup error if cleanup itself is blocked.
            try { if (File.Exists(temporary)) File.Delete(temporary); }
            catch { }
        }
    }

    public static Task RestoreBackupAsync(string backupZip, string serverDirectory, CancellationToken cancellationToken = default) =>
        RestoreBackupAsync(backupZip, serverDirectory, MaxServerPackExpandedBytes, cancellationToken);

    internal static async Task RestoreBackupAsync(string backupZip, string serverDirectory, long maxExpandedBytes, CancellationToken cancellationToken = default)
    {
        if (!File.Exists(backupZip)) throw new FileNotFoundException("Backup archive was not found.", backupZip);
        var root = Path.GetFullPath(serverDirectory);
        Directory.CreateDirectory(root);
        using var archive = ZipFile.OpenRead(backupZip);
        long declaredBytes = 0;
        foreach (var entry in archive.Entries)
        {
            var normalized = entry.FullName.Replace('\\', '/');
            if (string.IsNullOrEmpty(entry.Name) || normalized.EndsWith('/')) continue;
            declaredBytes = checked(declaredBytes + Math.Max(0, entry.Length));
            if (declaredBytes > maxExpandedBytes)
                throw new InvalidDataException("Backup archive expands beyond the 20 GB safety limit.");
        }

        long totalWritten = 0;
        foreach (var entry in archive.Entries)
        {
            cancellationToken.ThrowIfCancellationRequested();
            var normalized = entry.FullName.Replace('\\', '/');
            if (string.IsNullOrEmpty(entry.Name) || normalized.EndsWith('/')) continue;
            var destination = Path.GetFullPath(Path.Combine(root, normalized.Replace('/', Path.DirectorySeparatorChar)));
            if (!destination.StartsWith(EnsureTrailingSeparator(root), StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("The selected archive contains a path outside the server folder.");
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            var tempDest = $"{destination}.{Environment.ProcessId}.{Guid.NewGuid():N}.restore.tmp";
            try
            {
                await using (var input = entry.Open())
                await using (var output = new FileStream(tempDest, FileMode.CreateNew, FileAccess.Write, FileShare.None, 65536, useAsync: true))
                {
                    totalWritten += await CopyWithLimitAsync(input, output, maxExpandedBytes - totalWritten, cancellationToken);
                }
                ClearReadOnlyIfPresent(destination);
                File.Move(tempDest, destination, overwrite: true);
            }
            finally
            {
                try { if (File.Exists(tempDest)) File.Delete(tempDest); } catch { }
            }
        }
    }

    public static Task ImportServerPackAsync(string packZip, string serverDirectory, CancellationToken cancellationToken = default) =>
        ImportServerPackAsync(packZip, serverDirectory, MaxServerPackExpandedBytes, cancellationToken);

    internal static async Task ImportServerPackAsync(string packZip, string serverDirectory, long maxExpandedBytes, CancellationToken cancellationToken = default)
    {
        if (!File.Exists(packZip)) throw new FileNotFoundException("Server-pack archive was not found.", packZip);
        var root = Path.GetFullPath(serverDirectory);
        Directory.CreateDirectory(root);
        using var archive = ZipFile.OpenRead(packZip);
        var fileEntries = archive.Entries.Where(entry => !string.IsNullOrEmpty(entry.Name)).ToArray();
        var launchers = fileEntries.Where(entry => Path.GetFileName(entry.FullName.Replace('\\', '/')).Equals("run.bat", StringComparison.OrdinalIgnoreCase)).ToArray();
        if (launchers.Length != 1)
            throw new InvalidDataException("Choose a Windows server-pack ZIP with exactly one run.bat at its server root. Client modpack exports are not converted by this app.");
        var launcherPath = launchers[0].FullName.Replace('\\', '/');
        var prefix = launcherPath[..(launcherPath.LastIndexOf('/') + 1)];
        using (var launcherReader = new StreamReader(launchers[0].Open()))
        {
            var launcherText = await launcherReader.ReadToEndAsync(cancellationToken);
            if (!launcherText.Contains(PackPlatform.NeoForgePrefix, StringComparison.Ordinal))
                throw new InvalidDataException($"The selected server pack does not appear to target {PackPlatform.Label}.");
        }
        var selectedEntries = fileEntries.Where(entry => entry.FullName.Replace('\\', '/').StartsWith(prefix, StringComparison.Ordinal)).ToArray();
        long declaredBytes = 0;
        foreach (var entry in selectedEntries)
        {
            declaredBytes = checked(declaredBytes + Math.Max(0, entry.Length));
            if (declaredBytes > maxExpandedBytes) throw new InvalidDataException("Server-pack archive expands beyond the 20 GB safety limit.");
        }

        // Enforce the cap on actual decompressed bytes as well, because ZIP entry headers can under-report size.
        long totalWritten = 0;
        foreach (var entry in selectedEntries)
        {
            cancellationToken.ThrowIfCancellationRequested();
            var normalized = entry.FullName.Replace('\\', '/');
            var relative = normalized[prefix.Length..];
            if (string.IsNullOrEmpty(relative)) continue;
            var destination = Path.GetFullPath(Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar)));
            if (!destination.StartsWith(EnsureTrailingSeparator(root), StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("The selected archive contains a path outside the server folder.");
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            var tempDest = $"{destination}.{Environment.ProcessId}.{Guid.NewGuid():N}.import.tmp";
            try
            {
                await using (var input = entry.Open())
                await using (var output = new FileStream(tempDest, FileMode.CreateNew, FileAccess.Write, FileShare.None, 65536, useAsync: true))
                {
                    totalWritten += await CopyWithLimitAsync(input, output, maxExpandedBytes - totalWritten, cancellationToken);
                }
                ClearReadOnlyIfPresent(destination);
                File.Move(tempDest, destination, overwrite: true);
            }
            finally
            {
                try { if (File.Exists(tempDest)) File.Delete(tempDest); }
                catch { }
            }
        }
        // A server-pack archive cannot carry this user's EULA acceptance.
        ResetEulaToFalse(root);
    }

    internal static async Task<long> CopyWithLimitAsync(Stream input, Stream output, long remainingBytes, CancellationToken cancellationToken)
    {
        var buffer = new byte[81920];
        long copied = 0;
        int read;
        while ((read = await input.ReadAsync(buffer, cancellationToken)) > 0)
        {
            copied += read;
            if (copied > remainingBytes)
                throw new InvalidDataException("Server-pack archive expands beyond the 20 GB safety limit.");
            await output.WriteAsync(buffer.AsMemory(0, read), cancellationToken);
        }
        return copied;
    }

    private static string EnsureTrailingSeparator(string path) =>
        path.EndsWith(Path.DirectorySeparatorChar) ? path : path + Path.DirectorySeparatorChar;

    private static void WriteLinesAtomic(string path, IEnumerable<string> lines)
    {
        var dir = Path.GetDirectoryName(path);
        if (!string.IsNullOrWhiteSpace(dir)) Directory.CreateDirectory(dir);
        var tempPath = $"{path}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            File.WriteAllLines(tempPath, lines, new UTF8Encoding(false));
            ClearReadOnlyIfPresent(path);
            File.Move(tempPath, path, overwrite: true);
        }
        finally
        {
            try { if (File.Exists(tempPath)) File.Delete(tempPath); } catch { }
        }
    }

    private static void ClearReadOnlyIfPresent(string path)
    {
        try
        {
            if (!File.Exists(path)) return;
            var attrs = File.GetAttributes(path);
            if (!attrs.HasFlag(FileAttributes.ReparsePoint) && attrs.HasFlag(FileAttributes.ReadOnly))
                File.SetAttributes(path, attrs & ~FileAttributes.ReadOnly);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { }
    }

    public const long DefaultMaxManagerLogBytes = 5L * 1024 * 1024; // 5 MiB
    public const int DefaultMaxRotatedManagerLogs = 2;

    public static string RotatedLogPath(string logPath, int index)
    {
        var ext = Path.GetExtension(logPath);
        if (string.IsNullOrEmpty(ext)) return $"{logPath}.{index}";
        var stem = logPath[..^ext.Length];
        return $"{stem}.{index}{ext}";
    }

    public static void RotateLogFile(
        string logPath,
        long maxBytes = DefaultMaxManagerLogBytes,
        int maxArchived = DefaultMaxRotatedManagerLogs,
        bool force = false)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(logPath) || !File.Exists(logPath) || maxArchived < 1)
                return;
            if (!force && new FileInfo(logPath).Length <= maxBytes)
                return;

            var oldest = RotatedLogPath(logPath, maxArchived);
            if (File.Exists(oldest))
            {
                ClearReadOnlyIfPresent(oldest);
                File.Delete(oldest);
            }

            for (var i = maxArchived - 1; i >= 1; i--)
            {
                var src = RotatedLogPath(logPath, i);
                if (File.Exists(src))
                    File.Move(src, RotatedLogPath(logPath, i + 1), overwrite: true);
            }

            File.Move(logPath, RotatedLogPath(logPath, 1), overwrite: true);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
        }
    }
}

/// <summary>
/// Thread-safe UTF-8 (no BOM) rotating log writer for server manager stdout/stderr capture
/// (<c>logs/oalgocraft-server-manager.log</c>), keeping stdout-only JVM/FML crashes on disk with bounded size.
/// </summary>
public sealed class ServerRotatingLogWriter : IDisposable
{
    private static readonly UTF8Encoding Utf8NoBom = new(encoderShouldEmitUTF8Identifier: false);
    private static readonly int NewLineBytes = Utf8NoBom.GetByteCount(Environment.NewLine);

    private readonly string _logPath;
    private readonly long _maxBytes;
    private readonly int _maxArchived;
    private readonly object _lock = new();
    private StreamWriter? _writer;
    private long _bytesWritten;
    private bool _disposed;

    public ServerRotatingLogWriter(
        string logPath,
        long maxBytes = ServerFilesService.DefaultMaxManagerLogBytes,
        int maxArchived = ServerFilesService.DefaultMaxRotatedManagerLogs)
    {
        _logPath = logPath;
        _maxBytes = Math.Max(1024, maxBytes);
        _maxArchived = Math.Max(1, maxArchived);
        try
        {
            var dir = Path.GetDirectoryName(logPath);
            if (!string.IsNullOrWhiteSpace(dir)) Directory.CreateDirectory(dir);
            ServerFilesService.RotateLogFile(logPath, _maxBytes, _maxArchived, force: false);
            _writer = TryOpenWriter(logPath);
        }
        catch
        {
            _writer = null;
        }
    }

    public void WriteLine(string? line)
    {
        if (line is null) return;
        lock (_lock)
        {
            if (_disposed || _writer is null) return;
            try
            {
                var lineBytes = Utf8NoBom.GetByteCount(line) + NewLineBytes;
                if (_bytesWritten > 0 && _bytesWritten + lineBytes > _maxBytes)
                {
                    _writer.Dispose();
                    _writer = null;
                    ServerFilesService.RotateLogFile(_logPath, _maxBytes, _maxArchived, force: true);
                    _writer = TryOpenWriter(_logPath);
                    _bytesWritten = 0;
                    if (_writer is null) return;
                }
                _writer.WriteLine(line);
                _bytesWritten += lineBytes;
            }
            catch (Exception ex) when (ex is ObjectDisposedException or IOException or UnauthorizedAccessException)
            {
            }
        }
    }

    public void Dispose()
    {
        lock (_lock)
        {
            if (_disposed) return;
            _disposed = true;
            try { _writer?.Dispose(); } catch { }
            _writer = null;
        }
    }

    private static StreamWriter? TryOpenWriter(string path)
    {
        try
        {
            return new StreamWriter(new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.ReadWrite), Utf8NoBom)
            {
                AutoFlush = true
            };
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return null;
        }
    }
}
