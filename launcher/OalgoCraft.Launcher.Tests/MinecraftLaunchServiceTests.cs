using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class MinecraftLaunchServiceTests : IDisposable
{
    private readonly string _tempRoot;

    public MinecraftLaunchServiceTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-launch-tests-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(_tempRoot);
    }

    public void Dispose()
    {
        try
        {
            if (Directory.Exists(_tempRoot))
                Directory.Delete(_tempRoot, recursive: true);
        }
        catch (IOException)
        {
        }
    }

    private static string CurrentOsArch() => RuntimeInformation.ProcessArchitecture switch
    {
        Architecture.X86 => "x86",
        Architecture.X64 => "x86_64",
        Architecture.Arm64 => "aarch64",
        _ => RuntimeInformation.ProcessArchitecture.ToString().ToLowerInvariant()
    };

    [Fact]
    public void RulesAllow_HandlesOsArchFeaturesAndAllowDisallowOrdering()
    {
        using var noRules = JsonDocument.Parse("{}");
        Assert.True(MinecraftLaunchService.RulesAllow(noRules.RootElement));

        using var allowWin = JsonDocument.Parse("""{"rules":[{"action":"allow","os":{"name":"windows"}}]}""");
        Assert.True(MinecraftLaunchService.RulesAllow(allowWin.RootElement));

        using var allowLinux = JsonDocument.Parse("""{"rules":[{"action":"allow","os":{"name":"linux"}}]}""");
        Assert.False(MinecraftLaunchService.RulesAllow(allowLinux.RootElement));

        using var allowAllExceptWin = JsonDocument.Parse("""{"rules":[{"action":"allow"},{"action":"disallow","os":{"name":"windows"}}]}""");
        Assert.False(MinecraftLaunchService.RulesAllow(allowAllExceptWin.RootElement));

        // Exact match ensures "x86" never matches "x86_64".
        using var x86Only = JsonDocument.Parse("""{"rules":[{"action":"allow","os":{"name":"windows","arch":"x86"}}]}""");
        Assert.Equal(CurrentOsArch() == "x86", MinecraftLaunchService.RulesAllow(x86Only.RootElement));

        using var demoFeature = JsonDocument.Parse("""{"rules":[{"action":"allow","features":{"is_demo_user":true}}]}""");
        Assert.False(MinecraftLaunchService.RulesAllow(demoFeature.RootElement));
    }

    [Fact]
    public void SafeLibraryPath_BlocksDirectoryTraversal()
    {
        var libDir = Path.Combine(_tempRoot, "libraries");
        Directory.CreateDirectory(libDir);

        var ok = MinecraftLaunchService.SafeLibraryPath(libDir, "net/neoforged/example/1.0/example-1.0.jar");
        Assert.NotNull(ok);
        Assert.StartsWith(Path.GetFullPath(libDir) + Path.DirectorySeparatorChar, ok!, StringComparison.OrdinalIgnoreCase);

        Assert.Null(MinecraftLaunchService.SafeLibraryPath(libDir, "../../evil.jar"));
        Assert.Null(MinecraftLaunchService.SafeLibraryPath(libDir, @"C:\Windows\System32\kernel32.dll"));
    }

    [Fact]
    public void ResolveLibraries_SkipsMissingDisallowedAndTraversalEntries()
    {
        var libDir = Path.Combine(_tempRoot, "libraries");
        var validPath = Path.Combine(libDir, "org", "example", "ok.jar");
        var outsideJar = Path.Combine(_tempRoot, "outside.jar");
        Directory.CreateDirectory(Path.GetDirectoryName(validPath)!);
        File.WriteAllBytes(validPath, [1, 2, 3]);
        File.WriteAllBytes(outsideJar, [4, 5, 6]);

        using var baseDoc = JsonDocument.Parse("""
            {
              "libraries": [
                {"downloads":{"artifact":{"path":"org/example/ok.jar"}}},
                {"downloads":{"artifact":{"path":"org/example/missing.jar"}}},
                {"downloads":{"artifact":{"path":"../outside.jar"}}},
                {"rules":[{"action":"allow","os":{"name":"osx"}}],"downloads":{"artifact":{"path":"org/example/ok.jar"}}},
                {"downloads":{"artifact":{"path":123}}}
              ]
            }
            """);
        using var forgeDoc = JsonDocument.Parse("""{"libraries":[]}""");

        var resolved = MinecraftLaunchService.ResolveLibraries(baseDoc.RootElement, forgeDoc.RootElement, libDir);
        Assert.Equal([Path.GetFullPath(validPath)], resolved);
    }

    [Fact]
    public void ReplacePlaceholders_AndAddMetadataArguments_SubstituteStringsAndRuleObjects()
    {
        var placeholders = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["${game_directory}"] = @"C:\Games\OalgoCraft",
            ["${auth_player_name}"] = "Steve"
        };
        Assert.Equal(@"--gameDir=C:\Games\OalgoCraft", MinecraftLaunchService.ReplacePlaceholders("--gameDir=${game_directory}", placeholders));

        using var version = JsonDocument.Parse("""
            {
              "arguments": {
                "game": [
                  "--username", "${auth_player_name}",
                  {"rules":[{"action":"allow","os":{"name":"windows"}}],"value":["--gameDir","${game_directory}"]},
                  {"rules":[{"action":"allow","os":{"name":"linux"}}],"value":"--skip-me"},
                  {"rules":[{"action":"allow"}],"value":"--single"}
                ]
              }
            }
            """);
        var startInfo = new ProcessStartInfo();
        MinecraftLaunchService.AddMetadataArguments(startInfo, version.RootElement, "game", placeholders);

        Assert.Equal(["--username", "Steve", "--gameDir", @"C:\Games\OalgoCraft", "--single"], startInfo.ArgumentList);
    }

    [Theory]
    [InlineData("""{"arguments":{"jvm":["-DignoreList=bootstraplauncher"]}}""", true)]
    [InlineData("""{"arguments":{"jvm":[{"rules":[{"action":"allow","os":{"name":"windows"}}],"value":["-DignoreList=foo"]}]}}""", true)]
    [InlineData("""{"arguments":{"jvm":[{"rules":[{"action":"allow","os":{"name":"linux"}}],"value":["-DignoreList=foo"]}]}}""", false)]
    [InlineData("""{"arguments":{"jvm":["-XX:+UseG1GC"]}}""", false)]
    public void ForgeUsesIgnoreList_DetectsDirectAndRuleBasedFlags(string json, bool expected)
    {
        using var doc = JsonDocument.Parse(json);
        Assert.Equal(expected, MinecraftLaunchService.ForgeUsesIgnoreList(doc.RootElement));
    }

    [Fact]
    public void AddJava25CompatibilityFlags_AddsNativeAccessAndUnsafeFlagsAndDeduplicatesExistingMetadata()
    {
        var args = new List<string> { "--enable-native-access=ALL-UNNAMED" };
        MinecraftLaunchService.AddJava25CompatibilityFlags(args, 25);
        Assert.Single(args, a => a.StartsWith("--enable-native-access", StringComparison.Ordinal));
        Assert.Contains("--enable-native-access=ALL-UNNAMED", args);
        Assert.Single(args, a => a.StartsWith("--illegal-native-access", StringComparison.Ordinal));
        Assert.Contains("--illegal-native-access=allow", args);
        Assert.Single(args, a => a.StartsWith("--sun-misc-unsafe-memory-access", StringComparison.Ordinal));
        Assert.Contains("--sun-misc-unsafe-memory-access=allow", args);

        // Dynamic child-layer FML modules must not be passed to boot-layer --enable-native-access (causes JDK 25
        // "WARNING: Unknown module" at startup without enabling native access in FML's child gameLayer).
        var enableNativeArg = Assert.Single(args, a => a.StartsWith("--enable-native-access", StringComparison.Ordinal));
        foreach (var childLayerModule in new[] { "minecraft", "sodium", "kairavk", "rsls", "oalgocraft_client", "dungeonconfig", "voicechat", "distanthorizons" })
            Assert.DoesNotContain(childLayerModule, enableNativeArg, StringComparison.Ordinal);

        // Second call stays idempotent
        MinecraftLaunchService.AddJava25CompatibilityFlags(args, 25);
        Assert.Equal(3, args.Count);

        // Explicit metadata override for --illegal-native-access is preserved without duplication
        var customArgs = new List<string> { "--illegal-native-access=warn" };
        MinecraftLaunchService.AddJava25CompatibilityFlags(customArgs, 25);
        Assert.Single(customArgs, a => a.StartsWith("--illegal-native-access", StringComparison.Ordinal));
        Assert.Contains("--illegal-native-access=warn", customArgs);
        Assert.Contains("--enable-native-access=ALL-UNNAMED", customArgs);
        Assert.Contains("--sun-misc-unsafe-memory-access=allow", customArgs);

        // Java 21 adds nothing
        var args21 = new List<string>();
        MinecraftLaunchService.AddJava25CompatibilityFlags(args21, 21);
        Assert.Empty(args21);
    }

    [Fact]
    public void AddProfileJvmArguments_OmitsVanillaLog4jConfig_AndAppliesJava25Flags()
    {
        var logConfigDir = Path.Combine(_tempRoot, "assets", "log_configs");
        Directory.CreateDirectory(logConfigDir);
        File.WriteAllText(Path.Combine(logConfigDir, "client-1.21.2.xml"), "<Configuration/>");

        using var baseDoc = JsonDocument.Parse("""
            {
              "arguments": {
                "jvm": [
                  "-Djava.library.path=${natives_directory}",
                  "-cp",
                  "${classpath}"
                ]
              },
              "logging": {
                "client": {
                  "argument": "-Dlog4j.configurationFile=${path}",
                  "file": {
                    "id": "client-1.21.2.xml"
                  },
                  "type": "log4j2-xml"
                }
              }
            }
            """);
        using var forgeDoc = JsonDocument.Parse("""
            {
              "arguments": {
                "jvm": [
                  "-Dfml.earlyprogresswindow=true"
                ]
              }
            }
            """);
        var placeholders = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["${natives_directory}"] = Path.Combine(_tempRoot, "natives"),
            ["${classpath}"] = "loader.jar"
        };

        var startInfo = new ProcessStartInfo();
        MinecraftLaunchService.AddProfileJvmArguments(startInfo, baseDoc.RootElement, forgeDoc.RootElement, placeholders, javaMajor: 25);

        Assert.DoesNotContain(startInfo.ArgumentList, a => a.Contains("log4j.configurationFile", StringComparison.OrdinalIgnoreCase));
        Assert.DoesNotContain(startInfo.ArgumentList, a => a.Contains("client-1.21.2.xml", StringComparison.OrdinalIgnoreCase));
        Assert.Contains("-Dfml.earlyprogresswindow=true", startInfo.ArgumentList);
        Assert.Contains("--enable-native-access=ALL-UNNAMED", startInfo.ArgumentList);
        Assert.Contains("--illegal-native-access=allow", startInfo.ArgumentList);
        Assert.Contains("--sun-misc-unsafe-memory-access=allow", startInfo.ArgumentList);
    }

    [Fact]
    public void BuildCollectorFlags_IncludesCompactObjectHeadersOnlyOnZgcAndShenandoahJava25Plus()
    {
        const long giB = 1024L * 1024 * 1024;
        Assert.Contains("-XX:+UseCompactObjectHeaders", MinecraftLaunchService.BuildCollectorFlags(GarbageCollector.Shenandoah, 25, 16 * giB, 8));
        Assert.Contains("-XX:+UseCompactObjectHeaders", MinecraftLaunchService.BuildCollectorFlags(GarbageCollector.Zgc, 25, 16 * giB, 8));
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", MinecraftLaunchService.BuildCollectorFlags(GarbageCollector.Shenandoah, 21, 16 * giB, 8));
        var g1Flags25 = MinecraftLaunchService.BuildCollectorFlags(GarbageCollector.G1, 25, 16 * giB, 8);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", g1Flags25);
        Assert.Contains("-XX:-UseCompactObjectHeaders", g1Flags25);
        var g1Flags21 = MinecraftLaunchService.BuildCollectorFlags(GarbageCollector.G1, 21, 16 * giB, 8);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", g1Flags21);
        Assert.DoesNotContain("-XX:-UseCompactObjectHeaders", g1Flags21);
    }

    [Theory]
    [InlineData(6)]
    [InlineData(8)]
    [InlineData(10)]
    [InlineData(11)]
    public void BuildCollectorFlags_Sub12GbZgc_FallsBackToG1WithCompactHeadersDisabled(int memoryGb)
    {
        const long giB = 1024L * 1024 * 1024;
        Assert.Equal(GarbageCollector.G1, MinecraftLaunchService.ResolveEffectiveCollector(GarbageCollector.Zgc, potatoMode: false, memoryGb));

        var flags = MinecraftLaunchService.BuildCollectorFlags(
            GarbageCollector.Zgc, javaMajor: 25, totalAvailableMemoryBytes: 32 * giB, processorCount: 16,
            potatoMode: false, configuredMemoryGb: memoryGb);
        Assert.Contains("-XX:+UseG1GC", flags);
        Assert.DoesNotContain("-XX:+UseZGC", flags);
        Assert.Contains("-XX:-UseCompactObjectHeaders", flags);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", flags);
    }

    [Theory]
    [InlineData(12)]
    [InlineData(14)]
    [InlineData(16)]
    public void BuildCollectorFlags_12GbOrMoreZgc_UsesZgcWithCompactHeadersOnJava25(int memoryGb)
    {
        const long giB = 1024L * 1024 * 1024;
        Assert.Equal(GarbageCollector.Zgc, MinecraftLaunchService.ResolveEffectiveCollector(GarbageCollector.Zgc, potatoMode: false, memoryGb));

        var flags = MinecraftLaunchService.BuildCollectorFlags(
            GarbageCollector.Zgc, javaMajor: 25, totalAvailableMemoryBytes: 32 * giB, processorCount: 16,
            potatoMode: false, configuredMemoryGb: memoryGb);
        Assert.Contains("-XX:+UseZGC", flags);
        Assert.DoesNotContain("-XX:+UseG1GC", flags);
        Assert.Contains("-XX:+UseCompactObjectHeaders", flags);
        Assert.DoesNotContain("-XX:-UseCompactObjectHeaders", flags);
    }

    [Theory]
    [InlineData("JAVA_VERSION=\"25.0.4\"", 25)]
    [InlineData("JAVA_VERSION=\"21.0.5+11\"", 21)]
    [InlineData("JAVA_VERSION=\"25-ea\"", 25)]
    [InlineData("JAVA_VERSION=\"1.8.0_402\"", 8)]
    [InlineData("IMPLEMENTOR=\"Eclipse Adoptium\"", 0)]
    public void JavaMajorVersion_ParsesReleaseFile(string releaseContent, int expected)
    {
        var jdkHome = Path.Combine(_tempRoot, "jdk-" + Guid.NewGuid().ToString("N"));
        var binDir = Path.Combine(jdkHome, "bin");
        Directory.CreateDirectory(binDir);
        File.WriteAllText(Path.Combine(jdkHome, "release"), releaseContent + "\n");

        Assert.Equal(expected, MinecraftLaunchService.JavaMajorVersion(Path.Combine(binDir, "java.exe")));
    }

    [Fact]
    public void PackPlatformLoad_HandlesValidFallbackCorruptAndInvalidTypes()
    {
        var scriptsDir = Path.Combine(_tempRoot, "scripts");
        Directory.CreateDirectory(scriptsDir);
        var platformPath = Path.Combine(scriptsDir, "platform.json");

        // Missing file falls back to BuiltIn.
        Assert.Equal(PackPlatform.BuiltIn, PackPlatform.Load(_tempRoot));

        // Valid custom platform.
        File.WriteAllText(platformPath, """{"minecraft":"26.5","neoforge":"26.5.0.1","java":25}""");
        Assert.Equal(new PackPlatform("26.5", "26.5.0.1", 25), PackPlatform.Load(_tempRoot));

        // Non-string fields and non-positive java fall back cleanly without throwing.
        File.WriteAllText(platformPath, """{"minecraft":123,"neoforge":true,"java":0}""");
        Assert.Equal(PackPlatform.BuiltIn, PackPlatform.Load(_tempRoot));

        // Corrupt JSON falls back to BuiltIn.
        File.WriteAllText(platformPath, "{ broken");
        Assert.Equal(PackPlatform.BuiltIn, PackPlatform.Load(_tempRoot));
    }

    [Fact]
    public void LauncherPaths_ReadsInheritsFromAndFallsBackOnInvalidType()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        Assert.Equal(PackPlatform.BuiltIn.Minecraft, paths.MinecraftVersion);

        Directory.CreateDirectory(Path.GetDirectoryName(paths.NeoForgeVersionJson)!);
        File.WriteAllText(paths.NeoForgeVersionJson, """{"inheritsFrom":"26.4.1"}""");
        Assert.Equal("26.4.1", paths.MinecraftVersion);

        File.WriteAllText(paths.NeoForgeVersionJson, """{"inheritsFrom":42}""");
        Assert.Equal(PackPlatform.BuiltIn.Minecraft, paths.MinecraftVersion);
    }
}
