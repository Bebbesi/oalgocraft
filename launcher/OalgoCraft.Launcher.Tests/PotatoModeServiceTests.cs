using System.IO;
using System.Text.Json.Nodes;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class PotatoModeServiceTests : IDisposable
{
    private const long MiB = 1024L * 1024;
    private const long GiB = 1024L * 1024 * 1024;

    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-potato-test-" + Guid.NewGuid().ToString("N"));

    public void Dispose()
    {
        try
        {
            if (Directory.Exists(_tempDir))
                Directory.Delete(_tempDir, recursive: true);
        }
        catch (IOException)
        {
        }
    }

    [Theory]
    [InlineData("AmbientSounds-Suite-26.4.jar", true)]
    [InlineData("FancyMenu-Suite-26.4.jar", true)]
    [InlineData("iris-neoforge-1.12.5+mc26.4.1.jar", true)]
    [InlineData("radiante-1.0.0.jar", true)]
    [InlineData("ETF-EMF-Suite-26.4.jar", true)]
    [InlineData("better-camera-26.4-neoforge-1.3.0.jar", true)]
    [InlineData("CrashAssistant-neoforge-26.4-1.11.15.jar", true)]
    [InlineData("DistantHorizons-3.4.1-26.4-fabric-neoforge.jar", true)]
    [InlineData("DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar", true)]
    [InlineData("spark-1.10.201-neoforge.jar", true)]
    [InlineData("servercore-neoforge-1.6.0+26.4.jar", true)]
    // Server-required or performance-critical mods MUST stay enabled:
    [InlineData("SkyAesthetics-Suite-26.4.jar", false)]
    [InlineData("Sodium-Suite-26.4.jar", false)]
    [InlineData("moreculling-neoforge-26.4-1.10.0-beta.1.jar", false)]
    [InlineData("ClientQoL-Suite-26.4.jar", false)]
    [InlineData("TR7ZW-Suite-26.4.jar", false)]
    [InlineData("ferritecore-9.0.0-neoforge.jar", false)]
    [InlineData("lithium-neoforge-0.27.0+mc26.4.jar", false)]
    [InlineData("oalgocraft-client-1.0.0-mc26.4.jar", false)]
    [InlineData("oalgocraft-core-1.0.0-mc26.4.jar", false)]
    [InlineData("Create-Suite-26.4.jar", false)]
    public void IsPotatoExcludedMod_MatchesOnlyVerifiedNonEssentialMods(string jarName, bool expectedExcluded)
    {
        Assert.Equal(expectedExcluded, PotatoModeService.IsPotatoExcludedMod(jarName));
    }

    [Fact]
    public void ApplyModsState_DisablesAndCleanlyRestoresMods()
    {
        var modsDir = Path.Combine(_tempDir, "mods");
        Directory.CreateDirectory(modsDir);

        var stripped = new[]
        {
            "AmbientSounds-Suite-26.4.jar",
            "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
            "DistantHorizonsSeedGen-0.9.1-neoforge-26.4.jar",
            "iris-neoforge-1.12.5+mc26.4.1.jar",
            "FancyMenu-Suite-26.4.jar",
        };
        var kept = new[]
        {
            "Sodium-Suite-26.4.jar",
            "SkyAesthetics-Suite-26.4.jar",
            "oalgocraft-client-1.0.0-mc26.4.jar",
        };
        foreach (var jar in stripped.Concat(kept))
            File.WriteAllText(Path.Combine(modsDir, jar), "jar");

        var disabled = PotatoModeService.ApplyModsState(modsDir, potatoMode: true, _ => { });
        Assert.Equal(stripped.Length, disabled.Count);
        foreach (var jar in stripped)
        {
            Assert.False(File.Exists(Path.Combine(modsDir, jar)));
            Assert.True(File.Exists(Path.Combine(modsDir, PotatoModeService.DisabledModsFolderName, jar)));
        }
        foreach (var jar in kept)
            Assert.True(File.Exists(Path.Combine(modsDir, jar)));

        var restored = PotatoModeService.ApplyModsState(modsDir, potatoMode: false, _ => { });
        Assert.Equal(stripped.Length, restored.Count);
        foreach (var jar in stripped)
            Assert.True(File.Exists(Path.Combine(modsDir, jar)));
        Assert.False(Directory.Exists(Path.Combine(modsDir, PotatoModeService.DisabledModsFolderName)));
    }

    [Fact]
    public void ApplyConfigState_TunesOptionsAndConfigsAndRestoresOriginalsWhenDisabled()
    {
        var gameDir = Path.Combine(_tempDir, "game");
        var cfgDir = Path.Combine(gameDir, "config");
        Directory.CreateDirectory(cfgDir);

        const string originalOptions =
            "renderDistance:12\n" +
            "simulationDistance:10\n" +
            "cutoutLeaves:true\n" +
            "renderClouds:\"fancy\"\n" +
            "particles:0\n" +
            "ao:true\n" +
            "mipmapLevels:4\n" +
            "resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\n" +
            "key_key.jump:key.keyboard.space\n";
        var optionsPath = Path.Combine(gameDir, "options.txt");
        File.WriteAllText(optionsPath, originalOptions);

        const string originalIris = "enableShaders=true\nshaderPack=OalgoCraft-Bliss-Vulkan\n";
        var irisPath = Path.Combine(cfgDir, "iris.properties");
        File.WriteAllText(irisPath, originalIris);

        const string originalFallingLeaves = "[wind]\n\tenabled = true\n[leaves]\n\tenabled = true\n";
        var flPath = Path.Combine(cfgDir, "fallingleaves-client.toml");
        File.WriteAllText(flPath, originalFallingLeaves);

        const string originalSodium = "{\"performance\":{\"chunk_builder_threads\":4}}\n";
        var sodiumPath = Path.Combine(cfgDir, "sodium-options.json");
        File.WriteAllText(sodiumPath, originalSodium);

        const string originalSodiumExtra = "{\"animation_settings\":{\"animation\":true},\"extra_settings\":{\"prevent_shaders\":false}}\n";
        var sodiumExtraPath = Path.Combine(cfgDir, "sodium-extra-options.json");
        File.WriteAllText(sodiumExtraPath, originalSodiumExtra);

        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });

        var potatoOptions = File.ReadAllText(optionsPath);
        Assert.Contains("renderDistance:4", potatoOptions);
        Assert.Contains("simulationDistance:4", potatoOptions);
        Assert.Contains("cutoutLeaves:false", potatoOptions);
        Assert.Contains("renderClouds:\"false\"", potatoOptions);
        Assert.Contains("particles:2", potatoOptions);
        Assert.Contains("ao:false", potatoOptions);
        Assert.Contains("mipmapLevels:0", potatoOptions);
        Assert.Contains("entityShadows:false", potatoOptions);
        Assert.DoesNotContain("file/Better-Leaves", potatoOptions);
        Assert.Contains("file/OalgoCraft-UI", potatoOptions);
        Assert.Contains("key_key.jump:key.keyboard.space", potatoOptions);

        Assert.Contains("enableShaders=false", File.ReadAllText(irisPath));
        Assert.DoesNotContain("enabled = true", File.ReadAllText(flPath));
        Assert.Contains("enabled = false", File.ReadAllText(flPath));

        var sodiumNode = JsonNode.Parse(File.ReadAllText(sodiumPath))!.AsObject();
        Assert.Equal(1, sodiumNode["performance"]!["chunk_builder_threads"]!.GetValue<int>());

        var sodiumExtraNode = JsonNode.Parse(File.ReadAllText(sodiumExtraPath))!.AsObject();
        Assert.False(sodiumExtraNode["animation_settings"]!["animation"]!.GetValue<bool>());
        Assert.True(sodiumExtraNode["extra_settings"]!["prevent_shaders"]!.GetValue<bool>());

        // Disabling Potato Mode restores every original file and removes the backup folder.
        PotatoModeService.ApplyConfigState(gameDir, potatoMode: false, _ => { });
        Assert.Equal(originalOptions, File.ReadAllText(optionsPath));
        Assert.Equal(originalIris, File.ReadAllText(irisPath));
        Assert.Equal(originalFallingLeaves, File.ReadAllText(flPath));
        Assert.Equal(originalSodium, File.ReadAllText(sodiumPath));
        Assert.Equal(originalSodiumExtra, File.ReadAllText(sodiumExtraPath));
        Assert.False(Directory.Exists(Path.Combine(gameDir, PotatoModeService.ConfigBackupFolderName)));
    }

    [Fact]
    public void ComputeMemoryArgs_CapsHeapSafelyFor4GbLaptopInPotatoMode()
    {
        // 3.75 GB usable RAM (3840 MiB), matching Intel i5-1035G1 / 4 GB laptop.
        var (xms, xmx) = MinecraftLaunchService.ComputeMemoryArgs(
            configuredMemoryGb: 4, potatoMode: true, totalAvailableMemoryBytes: 3840 * MiB);

        Assert.Equal("-Xms512M", xms);
        Assert.Equal("-Xmx2560M", xmx);
    }

    [Fact]
    public void BuildCollectorFlags_PotatoMode_UsesLeanG1AndLowNativeBudgets()
    {
        var flags = MinecraftLaunchService.BuildCollectorFlags(
            GarbageCollector.Zgc, javaMajor: 25, totalAvailableMemoryBytes: 4 * GiB, processorCount: 8, potatoMode: true);

        Assert.Contains("-XX:+UseG1GC", flags);
        Assert.DoesNotContain("-XX:+UseZGC", flags);
        Assert.Contains("-XX:ReservedCodeCacheSize=320m", flags);
        Assert.Contains("-XX:MetaspaceSize=256m", flags);
        Assert.Contains("-XX:MaxDirectMemorySize=512m", flags);
        Assert.Contains("-XX:SoftRefLRUPolicyMSPerMB=1", flags);
        Assert.Contains("-Dmax.bg.threads=1", flags);
        Assert.Contains("-Doalgocraft.potato=true", flags);
    }

    [Fact]
    public void ModUpdateService_ComputeDiff_IgnoresPotatoExcludedModsWhenPotatoModeIsOn()
    {
        var modsDir = Path.Combine(_tempDir, "mods-diff");
        Directory.CreateDirectory(modsDir);
        var sodiumPath = Path.Combine(modsDir, "Sodium-Suite-26.4.jar");
        File.WriteAllBytes(sodiumPath, new byte[10]);

        var remote = new[]
        {
            new RemoteMod("Sodium-Suite-26.4.jar", 10, "\"aaa\"", new Uri("https://example.invalid/s.jar")),
            new RemoteMod("DistantHorizons-3.4.1-26.4-fabric-neoforge.jar", 500, "\"bbb\"", new Uri("https://example.invalid/dh.jar")),
            new RemoteMod("iris-neoforge-1.12.5+mc26.4.1.jar", 300, "\"ccc\"", new Uri("https://example.invalid/iris.jar")),
            new RemoteMod("AmbientSounds-Suite-26.4.jar", 900, "\"ddd\"", new Uri("https://example.invalid/as.jar")),
        };
        var manifest = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["Sodium-Suite-26.4.jar"] = "\"aaa\"",
        };

        var diff = ModUpdateService.ComputeDiff(modsDir, manifest, remote, potatoMode: true);
        Assert.False(diff.HasChanges);
        Assert.Empty(diff.Added);
        Assert.Empty(diff.Updated);
        Assert.Empty(diff.Removed);
    }
}
