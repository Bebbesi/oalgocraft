using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

[Collection("EnvVars")]
public sealed class OalgoPackAndAotTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-pack-" + Guid.NewGuid().ToString("N"));

    public OalgoPackAndAotTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try { if (Directory.Exists(_tempDir)) Directory.Delete(_tempDir, recursive: true); } catch { }
    }

    [Fact]
    public void LastUpdate_ReadsValidMissingAndCorruptState()
    {
        Assert.Null(OalgoPackService.LastUpdate(_tempDir));

        var statePath = Path.Combine(_tempDir, OalgoPackService.StateFileName);
        File.WriteAllText(statePath, """{"updated":"2026-12-27 12:00:00"}""");
        Assert.Equal("2026-12-27 12:00:00", OalgoPackService.LastUpdate(_tempDir));

        File.WriteAllText(statePath, "{}");
        Assert.Equal("unknown date", OalgoPackService.LastUpdate(_tempDir));

        File.WriteAllText(statePath, "{corrupt");
        Assert.Null(OalgoPackService.LastUpdate(_tempDir));
    }

    [Fact]
    public void FindArgsFile_PrefersPinnedVersionThenNumericNewest()
    {
        var argsName = OperatingSystem.IsWindows() ? "win_args.txt" : "unix_args.txt";
        var baseDir = Path.Combine(_tempDir, "libraries", "net", "neoforged", "neoforge");
        var v9 = Path.Combine(baseDir, "26.4.0.9-beta");
        var v31 = Path.Combine(baseDir, "26.4.0.31-beta");
        var old = Path.Combine(baseDir, "21.1.268");
        Directory.CreateDirectory(v9);
        Directory.CreateDirectory(v31);
        Directory.CreateDirectory(old);
        File.WriteAllText(Path.Combine(v9, argsName), "");
        File.WriteAllText(Path.Combine(v31, argsName), "");
        File.WriteAllText(Path.Combine(old, argsName), "");

        Assert.Equal(Path.Combine(v31, argsName), OalgoPackService.FindArgsFile(_tempDir));

        var pinned = PackPlatform.NeoForge;
        var pinnedDir = Path.Combine(baseDir, pinned);
        Directory.CreateDirectory(pinnedDir);
        File.WriteAllText(Path.Combine(pinnedDir, argsName), "");
        Assert.Equal(Path.Combine(pinnedDir, argsName), OalgoPackService.FindArgsFile(_tempDir));
    }

    [Fact]
    public void AotCacheService_DefaultPassesAotModeOffOnlyWhenMissingAndJava25Plus()
    {
        var prevEnable = Environment.GetEnvironmentVariable("OALGO_ENABLE_AOT");
        var prevDisable = Environment.GetEnvironmentVariable("OALGO_DISABLE_AOT");
        try
        {
            Environment.SetEnvironmentVariable("OALGO_ENABLE_AOT", null);
            Environment.SetEnvironmentVariable("OALGO_DISABLE_AOT", null);
            var argsFile = Path.Combine(_tempDir, "win_args.txt");
            File.WriteAllText(argsFile, "");

            var plan25 = AotCacheService.Prepare(_tempDir, "java", argsFile, knownJavaMajor: 25);
            Assert.Equal(ServerAotAction.Disabled, plan25.Action);
            Assert.Equal(new[] { "-XX:AOTMode=off" }, plan25.JvmArgs);

            var plan21 = AotCacheService.Prepare(_tempDir, "java", argsFile, knownJavaMajor: 21);
            Assert.Empty(plan21.JvmArgs);

            File.WriteAllText(Path.Combine(_tempDir, "user_jvm_args.txt"), "# comment\n-XX:AOTMode=off\n");
            var planWithFlag = AotCacheService.Prepare(_tempDir, "java", argsFile, knownJavaMajor: 25);
            Assert.Empty(planWithFlag.JvmArgs);
        }
        finally
        {
            Environment.SetEnvironmentVariable("OALGO_ENABLE_AOT", prevEnable);
            Environment.SetEnvironmentVariable("OALGO_DISABLE_AOT", prevDisable);
        }
    }

    [Fact]
    public void AotCacheService_FlagsReleaseAndCleanupWork()
    {
        var jvmArgs = Path.Combine(_tempDir, "user_jvm_args.txt");
        File.WriteAllText(jvmArgs, "# --enable-native-access=ignored\n-XX:+UseG1GC --enable-native-access=ALL-UNNAMED\n");
        Assert.True(AotCacheService.HasFlagPrefix(jvmArgs, "--enable-native-access"));
        Assert.False(AotCacheService.HasFlagPrefix(jvmArgs, "-XX:StartFlightRecording"));
        Assert.True(AotCacheService.HasConflictingJvmFlags(new[] { "-XX:StartFlightRecording=filename=a.jfr" }));
        Assert.False(AotCacheService.HasConflictingJvmFlags(new[] { "-XX:+UseG1GC" }));

        var binDir = Path.Combine(_tempDir, "jdk", "bin");
        Directory.CreateDirectory(binDir);
        File.WriteAllText(Path.Combine(_tempDir, "jdk", "release"), "JAVA_VERSION=\"25.0.1\"\n");
        Assert.Equal(25, AotCacheService.ReadJavaMajorFromRelease(Path.Combine(binDir, "java.exe")));

        var cacheDir = AotCacheService.GetCacheDirectory(_tempDir);
        Directory.CreateDirectory(cacheDir);
        var tmp = Path.Combine(cacheDir, "server.aot.123.abc.tmp");
        var cfg = Path.Combine(cacheDir, "server.aot.123.abc.tmp.config");
        var keep = Path.Combine(cacheDir, "server.aot");
        File.WriteAllText(tmp, "x");
        File.WriteAllText(cfg, "x");
        File.WriteAllText(keep, "x");
        AotCacheService.CleanOrphanedTempFiles(cacheDir);
        Assert.False(File.Exists(tmp));
        Assert.False(File.Exists(cfg));
        Assert.True(File.Exists(keep));
    }

    [Fact]
    public void AotCacheService_OptInIgnoresExplicitAotModeOffAndStripsUtf8Bom()
    {
        var prevEnable = Environment.GetEnvironmentVariable("OALGO_ENABLE_AOT");
        var prevDisable = Environment.GetEnvironmentVariable("OALGO_DISABLE_AOT");
        try
        {
            Environment.SetEnvironmentVariable("OALGO_ENABLE_AOT", "1");
            Environment.SetEnvironmentVariable("OALGO_DISABLE_AOT", null);
            var argsFile = Path.Combine(_tempDir, "win_args.txt");
            File.WriteAllText(argsFile, "");

            // UTF-8 BOM + explicit -XX:AOTMode=off written by default profile must NOT block opt-in OALGO_ENABLE_AOT=1.
            var jvmArgs = Path.Combine(_tempDir, "user_jvm_args.txt");
            File.WriteAllText(jvmArgs, "\uFEFF-XX:+UseZGC\n-XX:AOTMode=off\n");
            Assert.Equal("-XX:+UseZGC", AotCacheService.ReadActiveJvmArgs(jvmArgs)[0]);
            Assert.False(AotCacheService.HasConflictingJvmFlags(new[] { "-XX:AOTMode=off" }, ignoreExplicitOff: true));
            Assert.True(AotCacheService.HasConflictingJvmFlags(new[] { "-XX:AOTCache=foo.aot" }, ignoreExplicitOff: true));
            Assert.True(AotCacheService.HasConflictingJvmFlags(new[] { "-XX:+AOTRecordTraining" }, ignoreExplicitOff: true));
            Assert.True(AotCacheService.HasConflictingJvmFlags(new[] { "-XX:+AutoCreateSharedArchive" }, ignoreExplicitOff: true));
            Assert.True(AotCacheService.HasConflictingJvmFlags(new[] { "-XX:AOTMode=off" }, ignoreExplicitOff: false));

            var plan = AotCacheService.Prepare(_tempDir, "java", argsFile, knownJavaMajor: 25);
            Assert.Equal(ServerAotAction.TrainCache, plan.Action);
            Assert.Contains(plan.JvmArgs, a => a.StartsWith("-XX:AOTCacheOutput=", StringComparison.Ordinal));

            // Even if Prepare encounters an invalid-path ArgumentException, Java 25+ falls back to explicit -XX:AOTMode=off.
            var errorFallback = AotCacheService.Prepare("bad\0dir", "java", argsFile, knownJavaMajor: 25);
            Assert.Equal(ServerAotAction.Disabled, errorFallback.Action);
            Assert.Equal(new[] { "-XX:AOTMode=off" }, errorFallback.JvmArgs);
        }
        finally
        {
            Environment.SetEnvironmentVariable("OALGO_ENABLE_AOT", prevEnable);
            Environment.SetEnvironmentVariable("OALGO_DISABLE_AOT", prevDisable);
        }
    }
}
