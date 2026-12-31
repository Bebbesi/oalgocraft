using System.IO.Compression;
using System.Text;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class ServerFilesServiceTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-files-" + Guid.NewGuid().ToString("N"));

    public ServerFilesServiceTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try
        {
            if (!Directory.Exists(_tempDir))
                return;
            foreach (var file in Directory.EnumerateFiles(_tempDir, "*", SearchOption.AllDirectories))
            {
                try
                {
                    var attrs = File.GetAttributes(file);
                    if ((attrs & FileAttributes.ReadOnly) != 0)
                        File.SetAttributes(file, attrs & ~FileAttributes.ReadOnly);
                }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
            }
            Directory.Delete(_tempDir, recursive: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    [Fact]
    public void Eula_AcceptResetAndIsAccepted_HandleWhitespaceCommentsAndDuplicates()
    {
        var eula = Path.Combine(_tempDir, "eula.txt");
        File.WriteAllText(eula, "# eula=true\n! eula=true\neula = true\n");
        Assert.True(ServerFilesService.IsEulaAccepted(_tempDir));

        File.WriteAllText(eula, "eula=true\neula=false\n");
        Assert.False(ServerFilesService.IsEulaAccepted(_tempDir));

        File.WriteAllText(eula, "eula=false\neula = true\neula:true\n");
        ServerFilesService.ResetEulaToFalse(_tempDir);
        Assert.False(ServerFilesService.IsEulaAccepted(_tempDir));
        Assert.DoesNotContain("true", File.ReadAllText(eula), StringComparison.OrdinalIgnoreCase);

        File.WriteAllText(eula, "eula=false\neula = false\n");
        ServerFilesService.AcceptEula(_tempDir);
        Assert.True(ServerFilesService.IsEulaAccepted(_tempDir));
        Assert.Single(File.ReadAllLines(eula), l => l.StartsWith("eula=", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void SetHeap_PreservesLeadingCommentsAndNonHeapFlags_AndUsesFixedHeapForG1()
    {
        var jvmFile = Path.Combine(_tempDir, "user_jvm_args.txt");
        File.WriteAllText(jvmFile, "# header line 1\n# header line 2\n-Xms1G -Xmx4G -XX:+UseG1GC\n-Xmx6G\n-Dneoforge.readTimeout=300\n");

        ServerFilesService.SetHeap(_tempDir, 10);
        var lines = File.ReadAllLines(jvmFile);

        Assert.Equal("# header line 1", lines[0]);
        Assert.Equal("# header line 2", lines[1]);
        Assert.Equal("-Xms10G", lines[2]);
        Assert.Equal("-Xmx10G", lines[3]);
        Assert.Contains("-XX:+UseG1GC", lines);
        Assert.Contains("-Dneoforge.readTimeout=300", lines);
        Assert.Single(lines, l => l.StartsWith("-Xms", StringComparison.OrdinalIgnoreCase));
        Assert.Single(lines, l => l.StartsWith("-Xmx", StringComparison.OrdinalIgnoreCase));

        Assert.Throws<ArgumentOutOfRangeException>(() => ServerFilesService.SetHeap(_tempDir, 1));
        Assert.Throws<ArgumentOutOfRangeException>(() => ServerFilesService.SetHeap(_tempDir, 129));
    }

    [Fact]
    public void SetHeap_ZgcProfile_UpdatesXmsXmxAndSoftMaxHeapSize()
    {
        var jvmFile = Path.Combine(_tempDir, "user_jvm_args.txt");
        File.WriteAllText(jvmFile, "# managed header\n-Xms4G\n-Xmx8G\n-XX:+UseZGC\n-XX:SoftMaxHeapSize=6G\n-Dneoforge.readTimeout=300\n");

        // <= 12 GB omits SoftMaxHeapSize to avoid Minor:High Usage cycles & allocation stalls on modded live sets.
        ServerFilesService.SetHeap(_tempDir, 12);
        var lines12 = File.ReadAllLines(jvmFile);
        Assert.Equal("# managed header", lines12[0]);
        Assert.Equal("-Xms8G", lines12[1]);
        Assert.Equal("-Xmx12G", lines12[2]);
        Assert.DoesNotContain(lines12, l => l.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.OrdinalIgnoreCase));
        Assert.Contains("-XX:+UseZGC", lines12);

        // >= 16 GB sets SoftMaxHeapSize = Xmx - 2G.
        ServerFilesService.SetHeap(_tempDir, 16);
        var lines16 = File.ReadAllLines(jvmFile);
        Assert.Equal("-Xms12G", lines16[1]);
        Assert.Equal("-Xmx16G", lines16[2]);
        Assert.Equal("-XX:SoftMaxHeapSize=14G", lines16[3]);
        Assert.Single(lines16, l => l.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.OrdinalIgnoreCase));

        ServerFilesService.SetHeap(_tempDir, 8);
        var lines8 = File.ReadAllLines(jvmFile);
        Assert.Equal("-Xms6G", lines8[1]);
        Assert.Equal("-Xmx8G", lines8[2]);
        Assert.DoesNotContain(lines8, l => l.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.OrdinalIgnoreCase));

        ServerFilesService.SetHeap(_tempDir, 6);
        var lines6 = File.ReadAllLines(jvmFile);
        Assert.Equal("-Xms6G", lines6[1]);
        Assert.Equal("-Xmx6G", lines6[2]);
        Assert.DoesNotContain(lines6, l => l.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void SetHeap_CreatesRecommendedJdk25ZgcArgs_WhenFileMissing()
    {
        var freshDir = Path.Combine(_tempDir, "fresh-jvm");
        Directory.CreateDirectory(freshDir);

        ServerFilesService.SetHeap(freshDir, 12);
        var lines = File.ReadAllLines(Path.Combine(freshDir, "user_jvm_args.txt"));

        Assert.Contains("-Xms8G", lines);
        Assert.Contains("-Xmx12G", lines);
        Assert.Contains("-XX:+UseZGC", lines);
        Assert.DoesNotContain(lines, l => l.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.OrdinalIgnoreCase));
        Assert.Contains("-XX:ZAllocationSpikeTolerance=5", lines);
        Assert.Contains("-XX:NonNMethodCodeHeapSize=16m", lines);
        Assert.Contains("-XX:+AlwaysPreTouch", lines);
        Assert.Contains("-XX:+ExplicitGCInvokesConcurrent", lines);
        Assert.DoesNotContain("-XX:+DisableExplicitGC", lines);
        Assert.Contains("-XX:+PerfDisableSharedMem", lines);
        Assert.Contains("-XX:+UseCompactObjectHeaders", lines);
        Assert.Contains("-XX:AOTMode=off", lines);
        Assert.Contains("--enable-native-access=ALL-UNNAMED", lines);
        Assert.Contains("--sun-misc-unsafe-memory-access=allow", lines);
        Assert.DoesNotContain("-XX:+ZGenerational", lines);
        Assert.DoesNotContain(lines, l => l.StartsWith("-XX:G1PeriodicGCInterval=", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void BuildRecommendedJvmArgs_CoversJdk25ZgcAndTunedFixedG1()
    {
        var zgc25 = ServerFilesService.BuildRecommendedJvmArgs(12, useZgc: true, javaMajor: 25, isWindows: true);
        Assert.Contains("-Xms8G", zgc25);
        Assert.Contains("-Xmx12G", zgc25);
        Assert.Contains("-XX:+UseZGC", zgc25);
        Assert.DoesNotContain(zgc25, l => l.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.OrdinalIgnoreCase));
        Assert.Contains("-XX:ZAllocationSpikeTolerance=5", zgc25);
        Assert.Contains("-XX:+ExplicitGCInvokesConcurrent", zgc25);
        Assert.DoesNotContain("-XX:+DisableExplicitGC", zgc25);
        Assert.Contains("-XX:ZUncommitDelay=300", zgc25);
        Assert.Contains("-XX:MaxDirectMemorySize=1536m", zgc25);
        Assert.Contains("-Dio.netty.allocator.type=pooled", zgc25);
        Assert.Contains("-Dio.netty.allocator.maxOrder=8", zgc25);
        Assert.Contains("-Dio.netty.allocator.smallCacheSize=64", zgc25);
        Assert.Contains("-Dio.netty.allocator.normalCacheSize=32", zgc25);
        Assert.Contains("-Dio.netty.allocator.maxCachedBufferCapacity=16384", zgc25);
        Assert.Contains("-Dio.netty.allocator.cacheTrimIntervalMillis=5000", zgc25);
        Assert.Contains("-Dio.netty.recycler.maxCapacityPerThread=512", zgc25);
        Assert.Contains("-XX:NonNMethodCodeHeapSize=16m", zgc25);
        Assert.Contains("-XX:+UseCompactObjectHeaders", zgc25);
        Assert.Contains("-Dio.netty.transport.noNative=true", zgc25);
        Assert.Contains("-XX:AOTMode=off", zgc25);
        Assert.Contains("--enable-native-access=ALL-UNNAMED", zgc25);
        Assert.Contains("--sun-misc-unsafe-memory-access=allow", zgc25);
        Assert.DoesNotContain("-XX:+ZGenerational", zgc25);

        var zgcSmall = ServerFilesService.BuildRecommendedJvmArgs(8, useZgc: true, javaMajor: 25, isWindows: true);
        Assert.Contains("-XX:MaxDirectMemorySize=1G", zgcSmall);

        var zgcLinux = ServerFilesService.BuildRecommendedJvmArgs(16, useZgc: true, javaMajor: 25, isWindows: false);
        Assert.Contains("-Xms12G", zgcLinux);
        Assert.Contains("-Xmx16G", zgcLinux);
        Assert.Contains("-XX:SoftMaxHeapSize=14G", zgcLinux);
        Assert.Contains("-XX:MaxDirectMemorySize=2G", zgcLinux);
        Assert.DoesNotContain("-Dio.netty.transport.noNative=true", zgcLinux);

        var zgc21 = ServerFilesService.BuildRecommendedJvmArgs(12, useZgc: true, javaMajor: 21);
        Assert.Contains("-XX:+ZGenerational", zgc21);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", zgc21);
        Assert.DoesNotContain("-XX:AOTMode=off", zgc21);
        Assert.DoesNotContain("--sun-misc-unsafe-memory-access=allow", zgc21);

        var g1 = ServerFilesService.BuildRecommendedJvmArgs(10, useZgc: false, javaMajor: 25);
        Assert.Contains("-Xms10G", g1);
        Assert.Contains("-Xmx10G", g1);
        Assert.Contains("-XX:+UseG1GC", g1);
        Assert.Contains("-XX:+ExplicitGCInvokesConcurrent", g1);
        Assert.DoesNotContain("-XX:+DisableExplicitGC", g1);
        Assert.Contains("-XX:+AlwaysPreTouch", g1);
        Assert.Contains("-XX:InitiatingHeapOccupancyPercent=25", g1);
        Assert.Contains("-XX:MaxTenuringThreshold=1", g1);
        Assert.Contains("-XX:NonNMethodCodeHeapSize=16m", g1);
        Assert.Contains("-XX:AOTMode=off", g1);
        Assert.Contains("--enable-native-access=ALL-UNNAMED", g1);
        Assert.Contains("--sun-misc-unsafe-memory-access=allow", g1);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", g1);
        Assert.DoesNotContain(g1, l => l.StartsWith("-XX:G1PeriodicGCInterval=", StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(g1, l => l.StartsWith("-XX:MaxHeapFreeRatio=", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void ServerProperties_DefaultSeedingAndRecommendedTuning_PreserveOwnerSettings()
    {
        var dir = Path.Combine(_tempDir, "props-defaults");
        Directory.CreateDirectory(dir);

        Assert.True(ServerFilesService.EnsureDefaultServerProperties(dir));
        var created = ServerFilesService.ReadProperties(dir);
        Assert.Equal("12", created["view-distance"]);
        Assert.Equal("8", created["simulation-distance"]);
        Assert.Equal("lz4", created["region-file-compression"]);
        Assert.Equal("false", created["sync-chunk-writes"]);
        Assert.Equal("512", created["network-compression-threshold"]);
        Assert.Equal("75", created["entity-broadcast-range-percentage"]);
        Assert.Equal("true", created["allow-flight"]);
        Assert.Equal("180000", created["max-tick-time"]);
        Assert.Equal("0", created["pause-when-empty-seconds"]);

        // Never overwrites an existing server.properties
        ServerFilesService.UpdateProperties(dir, new Dictionary<string, string>
        {
            ["view-distance"] = "16",
            ["motd"] = "Custom Server"
        });
        Assert.False(ServerFilesService.EnsureDefaultServerProperties(dir));
        Assert.Equal("16", ServerFilesService.ReadProperties(dir)["view-distance"]);

        // Explicit ApplyRecommendedPerformanceProperties updates only performance keys and preserves custom motd
        ServerFilesService.ApplyRecommendedPerformanceProperties(dir);
        var tuned = ServerFilesService.ReadProperties(dir);
        Assert.Equal("12", tuned["view-distance"]);
        Assert.Equal("8", tuned["simulation-distance"]);
        Assert.Equal("lz4", tuned["region-file-compression"]);
        Assert.Equal("false", tuned["sync-chunk-writes"]);
        Assert.Equal("512", tuned["network-compression-threshold"]);
        Assert.Equal("75", tuned["entity-broadcast-range-percentage"]);
        Assert.Equal("Custom Server", tuned["motd"]);
    }

    [Fact]
    public void Properties_ReadAndUpdate_HandleSpacesCommentsDuplicatesAndNewlines()
    {
        var props = Path.Combine(_tempDir, "server.properties");
        File.WriteAllText(props, "# comment\n! bang comment\nlevel-name = oldworld\nlevel-name=shadowworld\nserver-port=25565\n");

        var parsed = ServerFilesService.ReadProperties(_tempDir);
        Assert.Equal("shadowworld", parsed["level-name"]);
        Assert.Equal("25565", parsed["server-port"]);
        Assert.Equal(2, parsed.Count);

        ServerFilesService.UpdateProperties(_tempDir, new Dictionary<string, string>
        {
            ["level-name"] = "new\r\nworld",
            ["motd"] = "OalgoCraft"
        });

        var after = ServerFilesService.ReadProperties(_tempDir);
        Assert.Equal("new  world", after["level-name"]);
        Assert.Equal("OalgoCraft", after["motd"]);
        Assert.Single(File.ReadAllLines(props), l => l.StartsWith("level-name=", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void IsTargetNeoForge_ChecksRunBatAndLibraries()
    {
        var dirA = Path.Combine(_tempDir, "a");
        Directory.CreateDirectory(dirA);
        File.WriteAllText(Path.Combine(dirA, "run.bat"), "java @libraries\\net\\neoforged\\neoforge\\26.4.0.32-beta\\win_args.txt");
        Assert.True(ServerFilesService.IsTargetNeoForge(dirA));

        var dirB = Path.Combine(_tempDir, "b");
        Directory.CreateDirectory(dirB);
        File.WriteAllText(Path.Combine(dirB, "run.bat"), "java @libraries\\net\\neoforged\\neoforge\\21.1.268\\win_args.txt");
        Assert.False(ServerFilesService.IsTargetNeoForge(dirB));

        var dirC = Path.Combine(_tempDir, "c");
        Directory.CreateDirectory(Path.Combine(dirC, "libraries", "net", "neoforged", "neoforge", "26.4.0.32-beta"));
        Assert.True(ServerFilesService.IsTargetNeoForge(dirC));
    }

    [Fact]
    public void ModsAndWorlds_FilterListAddRemove()
    {
        var mods = Path.Combine(_tempDir, "mods");
        Directory.CreateDirectory(mods);
        var src = Path.Combine(_tempDir, "ExampleMod-1.0.jar");
        File.WriteAllText(src, "jar-bytes");
        File.WriteAllText(Path.Combine(mods, "Alpha.jar"), "a");

        ServerFilesService.AddMods(_tempDir, new[] { src });
        var listed = ServerFilesService.ListMods(_tempDir);
        Assert.Equal(2, listed.Count);
        Assert.True(ServerFilesService.MatchesModFilter(listed[1], "example"));
        Assert.Single(ServerFilesService.FilterMods(listed, "ALPHA"));
        Assert.Equal(2, ServerFilesService.FilterMods(listed, "   ").Count);

        ServerFilesService.RemoveMod(Path.Combine(mods, "ExampleMod-1.0.jar"));
        Assert.Single(ServerFilesService.ListMods(_tempDir));

        var world = Path.Combine(_tempDir, "overworld");
        Directory.CreateDirectory(world);
        File.WriteAllText(Path.Combine(world, "level.dat"), "nbt");
        Directory.CreateDirectory(Path.Combine(_tempDir, "not-a-world"));
        Assert.Equal(new[] { "overworld" }, ServerFilesService.ListWorlds(_tempDir));
    }

    [Fact]
    public async Task BackupAndRestore_SkipBackupsFolderAndRejectZipSlip()
    {
        var server = Path.Combine(_tempDir, "server");
        var backups = Path.Combine(server, "backups");
        var simpleBackups = Path.Combine(server, "simplebackups");
        var aotDir = Path.Combine(server, ".oalgo-aot");
        var preRestore = Path.Combine(server, "_pre_restore_world_20261230");
        Directory.CreateDirectory(backups);
        Directory.CreateDirectory(simpleBackups);
        Directory.CreateDirectory(aotDir);
        Directory.CreateDirectory(preRestore);
        File.WriteAllText(Path.Combine(server, "server.properties"), "motd=hi");
        File.WriteAllText(Path.Combine(backups, "old.zip"), "ignored");
        File.WriteAllText(Path.Combine(simpleBackups, "chain.zip"), "ignored");
        File.WriteAllText(Path.Combine(aotDir, "server.aot"), "ignored");
        File.WriteAllText(Path.Combine(preRestore, "level.dat"), "ignored");

        var zipPath = await ServerFilesService.CreateBackupAsync(server);
        Assert.True(File.Exists(zipPath));
        using (var zip = ZipFile.OpenRead(zipPath))
        {
            Assert.Contains(zip.Entries, e => e.FullName == "server.properties");
            Assert.DoesNotContain(zip.Entries, e => e.FullName.StartsWith("backups/", StringComparison.OrdinalIgnoreCase));
            Assert.DoesNotContain(zip.Entries, e => e.FullName.StartsWith("simplebackups/", StringComparison.OrdinalIgnoreCase));
            Assert.DoesNotContain(zip.Entries, e => e.FullName.StartsWith(".oalgo-aot/", StringComparison.OrdinalIgnoreCase));
            Assert.DoesNotContain(zip.Entries, e => e.FullName.StartsWith("_pre_restore_", StringComparison.OrdinalIgnoreCase));
        }

        var evilZip = Path.Combine(_tempDir, "evil.zip");
        using (var zip = ZipFile.Open(evilZip, ZipArchiveMode.Create))
        {
            var entry = zip.CreateEntry("../escape.txt");
            using var writer = new StreamWriter(entry.Open());
            writer.Write("nope");
        }
        var restoreTarget = Path.Combine(_tempDir, "restored");
        await Assert.ThrowsAsync<InvalidDataException>(() => ServerFilesService.RestoreBackupAsync(evilZip, restoreTarget));
        Assert.False(File.Exists(Path.Combine(_tempDir, "escape.txt")));
    }

    [Fact]
    public async Task ImportServerPack_ResetsEulaAndEnforcesByteLimit()
    {
        var packZip = Path.Combine(_tempDir, "pack.zip");
        using (var zip = ZipFile.Open(packZip, ZipArchiveMode.Create))
        {
            WriteEntry(zip, "sub/run.bat", "java @libraries/net/neoforged/neoforge/26.4.0.32-beta/win_args.txt");
            WriteEntry(zip, "sub/eula.txt", "eula=true\n");
            WriteEntry(zip, "sub/payload.bin", new string('A', 2048));
        }

        var targetOk = Path.Combine(_tempDir, "ok");
        await ServerFilesService.ImportServerPackAsync(packZip, targetOk);
        Assert.False(ServerFilesService.IsEulaAccepted(targetOk));
        Assert.True(File.Exists(Path.Combine(targetOk, "payload.bin")));

        var targetCap = Path.Combine(_tempDir, "cap");
        await Assert.ThrowsAsync<InvalidDataException>(() => ServerFilesService.ImportServerPackAsync(packZip, targetCap, maxExpandedBytes: 1024));

        // Directly verify streamed byte cap catches payloads even when no ZIP header is trusted.
        using var input = new MemoryStream(new byte[2048]);
        using var output = new MemoryStream();
        await Assert.ThrowsAsync<InvalidDataException>(() => ServerFilesService.CopyWithLimitAsync(input, output, remainingBytes: 1024, CancellationToken.None));
    }

    [Fact]
    public async Task BackupRestore_SkipsTmpFiles_EnforcesRestoreLimit_AndHandlesReadOnlyModsAndColonProps()
    {
        var server = Path.Combine(_tempDir, "srv-ro");
        Directory.CreateDirectory(server);
        File.WriteAllText(Path.Combine(server, "server.properties"), "server-port:25566\nmotd=Hello: World\n");
        var props = ServerFilesService.ReadProperties(server);
        Assert.Equal("25566", props["server-port"]);
        Assert.Equal("Hello: World", props["motd"]);

        var srcJar = Path.Combine(_tempDir, "ReadOnly.jar");
        File.WriteAllText(srcJar, "mod-content");
        File.SetAttributes(srcJar, FileAttributes.ReadOnly);
        ServerFilesService.AddMods(server, new[] { srcJar });
        File.SetAttributes(srcJar, FileAttributes.Normal);

        var installedJar = Path.Combine(server, "mods", "ReadOnly.jar");
        File.SetAttributes(installedJar, FileAttributes.ReadOnly);
        ServerFilesService.RemoveMod(installedJar);
        Assert.False(File.Exists(installedJar));

        File.WriteAllText(Path.Combine(server, "volatile.tmp"), "skip-me");
        File.WriteAllText(Path.Combine(server, "payload.txt"), new string('Z', 2048));
        var backupZip = await ServerFilesService.CreateBackupAsync(server);
        using (var zip = ZipFile.OpenRead(backupZip))
        {
            Assert.DoesNotContain(zip.Entries, e => e.FullName.EndsWith(".tmp", StringComparison.OrdinalIgnoreCase));
        }

        var capTarget = Path.Combine(_tempDir, "restore-cap");
        await Assert.ThrowsAsync<InvalidDataException>(() =>
            ServerFilesService.RestoreBackupAsync(backupZip, capTarget, maxExpandedBytes: 512));
        Assert.Empty(Directory.GetFiles(capTarget, "*.restore.tmp", SearchOption.AllDirectories));
    }

    [Fact]
    public void ServerRotatingLogWriter_RotatesLogsAtMaxBytes_AndBoundsArchives()
    {
        var logPath = Path.Combine(_tempDir, "logs", "oalgocraft-server-manager.log");
        using (var writer = new ServerRotatingLogWriter(logPath, maxBytes: 1024, maxArchived: 2))
        {
            for (var i = 0; i < 60; i++)
                writer.WriteLine($"line-{i:D3}-" + new string('X', 60));
        }

        Assert.True(File.Exists(logPath));
        Assert.True(File.Exists(ServerFilesService.RotatedLogPath(logPath, 1)));
        Assert.True(File.Exists(ServerFilesService.RotatedLogPath(logPath, 2)));
        Assert.False(File.Exists(ServerFilesService.RotatedLogPath(logPath, 3)));
        Assert.True(new FileInfo(logPath).Length <= 1024);
    }

    [Fact]
    public void ServerProcessService_InspectUserJvmArgTokens_WarnsOnUnsafeJdk25Combinations()
    {
        var safeZgc = ServerFilesService.BuildRecommendedJvmArgs(12, useZgc: true, javaMajor: 25);
        Assert.Empty(ServerProcessService.InspectUserJvmArgTokens(safeZgc, 25));

        var unsafeG1Compact = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseG1GC", "-XX:+UseCompactObjectHeaders" }, 25);
        Assert.Contains(unsafeG1Compact, w => w.Contains("UseCompactObjectHeaders", StringComparison.Ordinal));

        var implicitG1Compact = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-Xms8G", "-Xmx12G", "-XX:+UseCompactObjectHeaders" }, 25);
        Assert.Contains(implicitG1Compact, w => w.Contains("UseCompactObjectHeaders", StringComparison.Ordinal));

        var badCi = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseZGC", "-XX:CICompilerCount=1" }, 25);
        Assert.Contains(badCi, w => w.Contains("CICompilerCount", StringComparison.Ordinal));

        var legacyZGen = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseZGC", "-XX:+ZGenerational" }, 25);
        Assert.Contains(legacyZGen, w => w.Contains("ZGenerational", StringComparison.Ordinal));

        // ZGenerational is valid on JDK 21 (only check no ZGenerational warning).
        Assert.DoesNotContain(ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseZGC", "-XX:+ZGenerational", "-XX:NonNMethodCodeHeapSize=16m" }, 21),
            w => w.Contains("ZGenerational", StringComparison.Ordinal));

        // New hazard warnings: G1 periodic/shrink trap, ZGC SoftMaxHeapSize on <=12G, small CodeCache, G1 >30G.
        var g1Thrash = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseG1GC", "-XX:G1PeriodicGCInterval=60000", "-XX:MaxHeapFreeRatio=60", "-XX:ReservedCodeCacheSize=512m", "-Xmx32G" }, 25);
        Assert.Contains(g1Thrash, w => w.Contains("G1PeriodicGCInterval", StringComparison.Ordinal));
        Assert.Contains(g1Thrash, w => w.Contains("ReservedCodeCacheSize", StringComparison.Ordinal));
        Assert.Contains(g1Thrash, w => w.Contains("30 GB", StringComparison.Ordinal));

        var zgcSoftMax = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseZGC", "-Xmx12G", "-XX:SoftMaxHeapSize=10G", "-XX:NonNMethodCodeHeapSize=16m" }, 25);
        Assert.Contains(zgcSoftMax, w => w.Contains("SoftMaxHeapSize", StringComparison.Ordinal));

        var miscasedZgc = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+usezgc", "-XX:NonNMethodCodeHeapSize=16m" }, 25);
        Assert.Contains(miscasedZgc, w => w.Contains("case-sensitive", StringComparison.Ordinal));

        var missingLiveFlags = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseZGC", "-Xmx12G", "-XX:NonNMethodCodeHeapSize=16m", "-Dio.netty.allocator.maxOrder=9" }, 25);
        Assert.Contains(missingLiveFlags, w => w.Contains("ZAllocationSpikeTolerance", StringComparison.Ordinal));
        Assert.Contains(missingLiveFlags, w => w.Contains("AOTMode=off", StringComparison.Ordinal));
        Assert.Contains(missingLiveFlags, w => w.Contains("allocator.type=pooled", StringComparison.Ordinal));

        var adaptiveNetty = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseZGC", "-XX:ZAllocationSpikeTolerance=5", "-XX:AOTMode=off", "-XX:NonNMethodCodeHeapSize=16m", "-Dio.netty.allocator.type=adaptive" }, 25);
        Assert.Contains(adaptiveNetty, w => w.Contains("allocator.type=pooled", StringComparison.Ordinal));

        var explicitAotOn = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseZGC", "-XX:ZAllocationSpikeTolerance=5", "-XX:AOTMode=on", "-XX:NonNMethodCodeHeapSize=16m" }, 25);
        Assert.Contains(explicitAotOn, w => w.Contains("Project Leyden AOT", StringComparison.Ordinal));

        // Explicit -XX:AOTMode=off overriding an earlier AOT flag stays clean.
        var aotOverriddenOff = ServerProcessService.InspectUserJvmArgTokens(
            new[] { "-XX:+UseZGC", "-XX:ZAllocationSpikeTolerance=5", "-XX:AOTMode=auto", "-XX:AOTMode=off", "-XX:NonNMethodCodeHeapSize=16m" }, 25);
        Assert.Empty(aotOverriddenOff);
    }

    [Fact]
    public void SetHeap_UpgradesObsoleteFlags_AndUpgradeHelperCreatesBackup()
    {
        var dir = Path.Combine(_tempDir, "upgrade-jvm");
        Directory.CreateDirectory(dir);
        var jvmFile = Path.Combine(dir, "user_jvm_args.txt");
        File.WriteAllText(jvmFile, "# header\n-Xms2G\n-Xmx8G\n-XX:+UseZGC\n-XX:+DisableExplicitGC\n-XX:ZUncommitDelay=30\n-XX:ReservedCodeCacheSize=512m\n-XX:MetaspaceSize=512m\n-XX:+ZGenerational\n-Dio.netty.allocator.maxOrder=9\n-Dio.netty.recycler.maxCapacityPerThread=1024\n");

        ServerFilesService.SetHeap(dir, 12, javaMajor: 25);
        var upgraded = File.ReadAllLines(jvmFile);
        Assert.Contains("-XX:+ExplicitGCInvokesConcurrent", upgraded);
        Assert.DoesNotContain("-XX:+DisableExplicitGC", upgraded);
        Assert.Contains("-XX:ZUncommitDelay=300", upgraded);
        Assert.Contains("-XX:ReservedCodeCacheSize=768m", upgraded);
        Assert.Contains("-XX:MetaspaceSize=768m", upgraded);
        Assert.Contains("-XX:ZAllocationSpikeTolerance=5", upgraded);
        Assert.Contains("-XX:NonNMethodCodeHeapSize=16m", upgraded);
        Assert.Contains("-XX:AOTMode=off", upgraded);
        Assert.Contains("-XX:MaxDirectMemorySize=1536m", upgraded);
        Assert.Contains("-Dio.netty.allocator.type=pooled", upgraded);
        Assert.Contains("-Dio.netty.allocator.maxOrder=8", upgraded);
        Assert.Contains("-Dio.netty.allocator.smallCacheSize=64", upgraded);
        Assert.Contains("-Dio.netty.allocator.normalCacheSize=32", upgraded);
        Assert.Contains("-Dio.netty.allocator.maxCachedBufferCapacity=16384", upgraded);
        Assert.Contains("-Dio.netty.allocator.cacheTrimIntervalMillis=5000", upgraded);
        Assert.Contains("-Dio.netty.recycler.maxCapacityPerThread=512", upgraded);
        Assert.DoesNotContain("-Dio.netty.allocator.maxOrder=9", upgraded);
        Assert.DoesNotContain("-Dio.netty.recycler.maxCapacityPerThread=1024", upgraded);
        Assert.DoesNotContain("-XX:+ZGenerational", upgraded);
        Assert.Equal(12, ServerFilesService.ReadConfiguredMaxHeapGb(dir));

        var adaptiveDir = Path.Combine(_tempDir, "adaptive-jvm");
        Directory.CreateDirectory(adaptiveDir);
        File.WriteAllText(Path.Combine(adaptiveDir, "user_jvm_args.txt"), "-Xms8G\n-Xmx12G\n-XX:+UseZGC\n-Dio.netty.allocator.type=adaptive\n");
        ServerFilesService.SetHeap(adaptiveDir, 12, javaMajor: 25);
        var adaptiveUpgraded = File.ReadAllLines(Path.Combine(adaptiveDir, "user_jvm_args.txt"));
        Assert.Contains("-Dio.netty.allocator.type=pooled", adaptiveUpgraded);
        Assert.DoesNotContain("-Dio.netty.allocator.type=adaptive", adaptiveUpgraded);

        var backup = ServerFilesService.UpgradeJvmArgsToRecommended(dir, 16, useZgc: true, javaMajor: 25);
        Assert.True(File.Exists(backup));
        var fresh = File.ReadAllLines(jvmFile);
        Assert.Equal("# header", fresh[0]);
        Assert.Contains("-Xmx16G", fresh);
        Assert.Contains("-XX:SoftMaxHeapSize=14G", fresh);
        Assert.Contains("-XX:MaxDirectMemorySize=2G", fresh);
    }

    [Fact]
    public void ServerProcessService_Start_UsesConsistentEulaValidation()
    {
        var server = Path.Combine(_tempDir, "srv-eula");
        Directory.CreateDirectory(server);
        File.WriteAllText(Path.Combine(server, "run.bat"), "java @libraries\\net\\neoforged\\neoforge\\26.4.0.32-beta\\win_args.txt");
        File.WriteAllText(Path.Combine(server, "eula.txt"), "eula=true\neula=false\n");

        using var svc = new ServerProcessService();
        var ex = Assert.Throws<InvalidOperationException>(() => svc.Start(server, "java"));
        Assert.Contains("EULA", ex.Message, StringComparison.OrdinalIgnoreCase);

        // With spaced eula = true, EULA check passes and reaches the missing NeoForge argsFile check instead.
        File.WriteAllText(Path.Combine(server, "eula.txt"), "eula = true\n");
        var ex2 = Assert.Throws<InvalidOperationException>(() => svc.Start(server, "java"));
        Assert.Contains("argument file", ex2.Message, StringComparison.OrdinalIgnoreCase);
    }

    private static void WriteEntry(ZipArchive zip, string name, string content)
    {
        var entry = zip.CreateEntry(name);
        using var s = entry.Open();
        var bytes = Encoding.UTF8.GetBytes(content);
        s.Write(bytes, 0, bytes.Length);
    }
}
