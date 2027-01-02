using System.IO;
using System.IO.Compression;
using System.Text;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

[Collection("EnvVars")]
public sealed class AotDiskModUpdateTests : IDisposable
{
    private readonly string _tempRoot;

    public AotDiskModUpdateTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-aot-disk-mod-tests-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(_tempRoot);
    }

    public void Dispose() => TestCleanup.DeleteDirectorySafe(_tempRoot);

    [Fact]
    public void AotCacheService_ConflictingFlagsAndOversizedManifest_DisableAotSafely()
    {
        Assert.True(AotCacheService.HasConflictingJvmFlags(["-XX:StartFlightRecording=filename=a.jfr"]));
        Assert.True(AotCacheService.HasConflictingJvmFlags(["-XX:+FlightRecorder"]));
        Assert.True(AotCacheService.HasConflictingJvmFlags(["-XX:SharedArchiveFile=custom.jsa"]));
        Assert.False(AotCacheService.HasConflictingJvmFlags(["-XX:+UseG1GC", "-Xmx8G"]));

        var badJar = Path.Combine(_tempRoot, "huge-manifest.jar");
        using (var zip = ZipFile.Open(badJar, ZipArchiveMode.Create))
        {
            using var writer = new StreamWriter(zip.CreateEntry("META-INF/MANIFEST.MF").Open(), Encoding.ASCII);
            writer.Write(new string('A', (int)AotCacheService.MaxClasspathManifestBytes + 64));
        }
        Assert.True(AotCacheService.HasOversizedClasspathManifest(["-cp", badJar]));

        var okJar = Path.Combine(_tempRoot, "small-manifest.jar");
        using (var zip = ZipFile.Open(okJar, ZipArchiveMode.Create))
        {
            using var writer = new StreamWriter(zip.CreateEntry("META-INF/MANIFEST.MF").Open(), Encoding.ASCII);
            writer.Write("Manifest-Version: 1.0\r\n");
        }
        Assert.False(AotCacheService.HasOversizedClasspathManifest(["-cp", okJar]));
    }

    [Fact]
    public void AotCacheService_TrainFinalizeUseCache_AndCleanOrphanedTemps()
    {
        var prevEnable = Environment.GetEnvironmentVariable("OALGO_ENABLE_AOT");
        var prevDisable = Environment.GetEnvironmentVariable("OALGO_DISABLE_AOT");
        try
        {
            Environment.SetEnvironmentVariable("OALGO_ENABLE_AOT", "1");
            Environment.SetEnvironmentVariable("OALGO_DISABLE_AOT", null);

            var gameDir = Path.Combine(_tempRoot, "game");
            Directory.CreateDirectory(Path.Combine(gameDir, "mods"));
            var jvmArgs = new[] { "-XX:+UseG1GC", "-Xmx8G" };

            var trainPlan = AotCacheService.Prepare(_tempRoot, gameDir, "java.exe", 25, "neoforge-26.4", jvmArgs);
            Assert.Equal(AotAction.TrainCache, trainPlan.Action);
            Assert.NotNull(trainPlan.TempOutputPath);

            // Failed run or undersized artifact cleans up temp files and does not promote cache.
            File.WriteAllBytes(trainPlan.TempOutputPath!, new byte[128]);
            File.WriteAllText(trainPlan.TempOutputPath! + ".config", "cfg");
            Assert.False(AotCacheService.FinalizeAfterExit(trainPlan, exitCode: 0));
            Assert.False(File.Exists(trainPlan.TempOutputPath));
            Assert.False(File.Exists(trainPlan.TempOutputPath + ".config"));
            Assert.False(File.Exists(trainPlan.CachePath));

            // Successful >=1 MiB run promotes cache and stamp; subsequent Prepare reuses cache.
            var trainPlan2 = AotCacheService.Prepare(_tempRoot, gameDir, "java.exe", 25, "neoforge-26.4", jvmArgs);
            File.WriteAllBytes(trainPlan2.TempOutputPath!, new byte[1024 * 1024 + 64]);
            Assert.True(AotCacheService.FinalizeAfterExit(trainPlan2, exitCode: 0));
            Assert.True(File.Exists(trainPlan2.CachePath));
            Assert.True(File.Exists(trainPlan2.StampPath));

            var usePlan = AotCacheService.Prepare(_tempRoot, gameDir, "java.exe", 25, "neoforge-26.4", jvmArgs);
            Assert.Equal(AotAction.UseCache, usePlan.Action);
            Assert.Contains($"-XX:AOTCache={trainPlan2.CachePath}", usePlan.JvmArgs);

            // Orphan cleanup removes .tmp* while leaving valid client.aot intact.
            var cacheDir = AotCacheService.GetCacheDirectory(_tempRoot);
            var orphan = Path.Combine(cacheDir, "client.aot.999.dead.tmp");
            File.WriteAllText(orphan, "x");
            AotCacheService.CleanOrphanedTempFiles(_tempRoot);
            Assert.False(File.Exists(orphan));
            Assert.True(File.Exists(trainPlan2.CachePath));
        }
        finally
        {
            Environment.SetEnvironmentVariable("OALGO_ENABLE_AOT", prevEnable);
            Environment.SetEnvironmentVariable("OALGO_DISABLE_AOT", prevDisable);
        }
    }

    [Fact]
    public void AotCacheService_FingerprintSurvivesMtimeTouch_AndInvalidatesOnJarByteChange()
    {
        var gameDir = Path.Combine(_tempRoot, "aot-mtime-game");
        var modsDir = Path.Combine(gameDir, "mods");
        Directory.CreateDirectory(modsDir);
        var jarPath = Path.Combine(modsDir, "sample-mod.jar");
        File.WriteAllBytes(jarPath, Encoding.UTF8.GetBytes("sample-jar-content-v1"));
        var jvmArgs = new[] { "-XX:+UseG1GC", "-Xmx8G" };

        var fp1 = AotCacheService.ComputeFingerprint("java.exe", "neoforge-26.4", gameDir, jvmArgs);

        // Touching mtime on identical bytes must NOT invalidate the AOT fingerprint.
        File.SetLastWriteTimeUtc(jarPath, DateTime.UtcNow.AddHours(2));
        var fpTouched = AotCacheService.ComputeFingerprint("java.exe", "neoforge-26.4", gameDir, jvmArgs);
        Assert.Equal(fp1, fpTouched);

        // Changing JAR bytes (even with identical byte length!) MUST invalidate the AOT fingerprint.
        File.WriteAllBytes(jarPath, Encoding.UTF8.GetBytes("sample-jar-content-v2"));
        var fpChanged = AotCacheService.ComputeFingerprint("java.exe", "neoforge-26.4", gameDir, jvmArgs);
        Assert.NotEqual(fp1, fpChanged);
    }

    [Fact]
    public void RotatingLogWriter_RotatesAndFlushesOnDispose()
    {
        var logsDir = Path.Combine(_tempRoot, "logs");
        Directory.CreateDirectory(logsDir);
        var logPath = Path.Combine(logsDir, "launcher.log");
        using (var writer = new RotatingLogWriter(logPath, maxBytes: 512))
        {
            for (var i = 0; i < 30; i++)
                writer.WriteLine($"entry-{i:D2}-" + new string('Z', 40));
        }

        Assert.True(File.Exists(logPath));
        Assert.True(new FileInfo(logPath).Length <= 512);
        var content = File.ReadAllText(logPath);
        Assert.Contains("entry-29-", content);
    }

    [Fact]
    public void DiskMaintenanceService_CleanConfigBackupsAndPruneNewestFiles_WorkCleanly()
    {
        var cfgDir = Path.Combine(_tempRoot, "config");
        Directory.CreateDirectory(cfgDir);
        File.WriteAllText(Path.Combine(cfgDir, "foo.toml"), "ok");
        File.WriteAllText(Path.Combine(cfgDir, "foo.toml.bak"), "stale");
        File.WriteAllText(Path.Combine(cfgDir, "orphan.toml.bak"), "keep");

        DiskMaintenanceService.CleanConfigBackups(cfgDir);
        Assert.False(File.Exists(Path.Combine(cfgDir, "foo.toml.bak")));
        Assert.True(File.Exists(Path.Combine(cfgDir, "orphan.toml.bak")));

        var logsDir = Path.Combine(_tempRoot, "prune");
        Directory.CreateDirectory(logsDir);
        var baseTime = DateTime.UtcNow.AddHours(-5);
        for (var i = 0; i < 4; i++)
        {
            var path = Path.Combine(logsDir, $"crash-{i}.log");
            File.WriteAllText(path, "log");
            File.SetLastWriteTimeUtc(path, baseTime.AddMinutes(i));
        }
        DiskMaintenanceService.PruneNewestFiles(logsDir, "crash-*.log", keepCount: 2);
        Assert.Equal(["crash-2.log", "crash-3.log"], Directory.GetFiles(logsDir).Select(Path.GetFileName).OrderBy(x => x));
    }

    [Fact]
    public void ModUpdateStateStore_AndPromptCoordinator_HandleCorruptStateAndPlayReaskFlow()
    {
        var statePath = Path.Combine(_tempRoot, "mod-update-state.json");
        var store = new ModUpdateStateStore(statePath);

        // Corrupt JSON returns null without throwing.
        File.WriteAllText(statePath, "{not valid json");
        Assert.Null(store.LoadDismissedFingerprint());

        store.SaveDismissedFingerprint("fp-1");
        Assert.Equal("fp-1", store.LoadDismissedFingerprint());
        Assert.Empty(Directory.GetFiles(_tempRoot, "*.tmp"));

        var modA = new RemoteMod("A.jar", 2048, "e1", new Uri("https://example.r2.cloudflarestorage.com/mod/A.jar"));
        var diff = new ModUpdateDiff([modA], [], ["Old.jar"], "fp-1", [modA]);
        Assert.Contains("1 added", diff.SummaryText);
        Assert.Contains("1 removed", diff.SummaryText);
        Assert.Equal("Mods: 2 updates available", diff.IndicatorText);

        var coord = new ModUpdatePromptCoordinator(store);
        Assert.True(coord.IsDismissed("fp-1"));
        Assert.True(coord.ShouldReaskOnPlay(diff));
        Assert.False(coord.ShouldSkipModSyncOnPlay(diff));

        coord.RecordPlayDeclined("fp-1");
        Assert.False(coord.ShouldReaskOnPlay(diff));
        Assert.True(coord.ShouldSkipModSyncOnPlay(diff));

        var diff2 = new ModUpdateDiff([modA], [], [], "fp-2", [modA]);
        Assert.False(coord.ShouldPromptNowOrDefer(diff2, isBusy: true, isGameRunning: false, isDialogOpen: false));
        Assert.True(coord.HasDeferredPrompt);
        Assert.Equal("fp-2", coord.TryTakeDeferredPrompt(isBusy: false, isGameRunning: false, isDialogOpen: false)?.RemoteFingerprint);

        coord.RecordSynced();
        Assert.Null(store.LoadDismissedFingerprint());
        Assert.False(File.Exists(statePath));
    }
}
