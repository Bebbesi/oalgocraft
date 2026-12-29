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
    [InlineData("journeymap-neoforge-26.4-6.0.12.jar", true)]
    [InlineData("CustomPlayerModels-26.4-0.6.28c.jar", true)]
    [InlineData("fbxskins-1.3.0.jar", true)]
    [InlineData("InventoryProfilesNext-neoforge-26.4-2.3.9.jar", true)]
    [InlineData("libIPN-neoforge-26.4-6.10.0.jar", true)]
    [InlineData("Iceberg-Suite-26.4.jar", true)]
    [InlineData("Almanac-Suite-26.4.jar", true)]
    // Server-required or performance-critical mods MUST stay enabled:
    [InlineData("SkyAesthetics-Suite-26.4.jar", false)]
    [InlineData("Sodium-Suite-26.4.jar", false)]
    [InlineData("moreculling-neoforge-26.4-1.10.0-beta.1.jar", false)]
    [InlineData("ClientQoL-Suite-26.4.jar", false)]
    [InlineData("TR7ZW-Suite-26.4.jar", false)]
    [InlineData("Fzzy-Effects-Suite-26.4.jar", false)]
    [InlineData("VoiceChat-Suite-26.4.jar", false)]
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
    public void ApplyModsState_DisablesAndCleanlyRestoresAllExtraMods()
    {
        var modsDir = Path.Combine(_tempDir, "mods");
        Directory.CreateDirectory(modsDir);

        var stripped = new[]
        {
            "AmbientSounds-Suite-26.4.jar",
            "DistantHorizons-3.4.1-26.4-fabric-neoforge.jar",
            "journeymap-neoforge-26.4-6.0.12.jar",
            "CustomPlayerModels-26.4-0.6.28c.jar",
            "fbxskins-1.3.0.jar",
            "InventoryProfilesNext-neoforge-26.4-2.3.9.jar",
            "libIPN-neoforge-26.4-6.10.0.jar",
            "Iceberg-Suite-26.4.jar",
            "Almanac-Suite-26.4.jar",
        };
        var kept = new[]
        {
            "Sodium-Suite-26.4.jar",
            "SkyAesthetics-Suite-26.4.jar",
            "Fzzy-Effects-Suite-26.4.jar",
            "TR7ZW-Suite-26.4.jar",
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
    public void ApplyConfigState_AppliesExtremePotatoOverridesAndLosslesslyRestoresEvenAfterUpgrade()
    {
        var gameDir = Path.Combine(_tempDir, "game");
        var cfgDir = Path.Combine(gameDir, "config");
        Directory.CreateDirectory(Path.Combine(cfgDir, "subtle_effects"));
        Directory.CreateDirectory(Path.Combine(cfgDir, "visuality"));
        Directory.CreateDirectory(Path.Combine(cfgDir, "sound_physics_remastered"));
        Directory.CreateDirectory(Path.Combine(cfgDir, "jei", "client", "default"));

        // Simulate upgrading from Potato Mode v1 (marker already exists with only options.txt backed up).
        var backupDir = Path.Combine(gameDir, PotatoModeService.ConfigBackupFolderName);
        Directory.CreateDirectory(backupDir);
        File.WriteAllText(Path.Combine(backupDir, ".active"), "1\n");
        const string originalOptions = "renderDistance:12\nsimulationDistance:8\nresourcePacks:[\"vanilla\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\nkey_key.jump:key.keyboard.space\n";
        File.WriteAllText(Path.Combine(backupDir, "options.txt"), originalOptions);
        File.WriteAllText(Path.Combine(gameDir, "options.txt"), "renderDistance:4\nsimulationDistance:4\nresourcePacks:[\"vanilla\",\"file/OalgoCraft-UI\"]\nkey_key.jump:key.keyboard.space\n");

        const string origFlywheel = "backend = \"DEFAULT\"\nlimitUpdates = true\nworkerThreads = -1\n";
        File.WriteAllText(Path.Combine(cfgDir, "flywheel-client.toml"), origFlywheel);

        const string origSoundPhys = "enabled=true\nmax_occlusion_rays=8\n";
        File.WriteAllText(Path.Combine(cfgDir, "sound_physics_remastered", "soundphysics.properties"), origSoundPhys);

        const string origParticleCore = "version = 1\ndisableParticles = false\nmaxParticlesPerSheet = 6144\nparticleRenderDistanceMultiplier = 0.75\nreduceAllChance = 0.0\nturnOffPotionParticlesV2 = [\"NONE\"]\n";
        File.WriteAllText(Path.Combine(cfgDir, "particle_core_config.toml"), origParticleCore);

        const string origSubtleBlocks = "version = 0\nredstoneBlockDust = true\nbeaconParticlesDisplayType = \"ON\"\nminecartSparksDensity = 0.5\n";
        File.WriteAllText(Path.Combine(cfgDir, "subtle_effects", "blocks.toml"), origSubtleBlocks);

        const string origSubtleGeneral = "version = 1\nenableParticleCulling = true\ncullParticlesInUnloadedChunks = true\nparticleRenderDistance = 4\nmobSkullShaders = true\n";
        File.WriteAllText(Path.Combine(cfgDir, "subtle_effects", "general.toml"), origSubtleGeneral);

        const string origVoiceSpells = "autoDownloadModel = true\ncastVignette = true\nenableEchoSfx = true\n";
        File.WriteAllText(Path.Combine(cfgDir, "voicespells-client.toml"), origVoiceSpells);

        const string origFbx = "selected = \"Callie/Callie\"\nshowOthers = true\n";
        File.WriteAllText(Path.Combine(cfgDir, "fbxskins-client.toml"), origFbx);

        const string origMoreCulling = "leavesCullingMode = \"DEFAULT\"\nleavesCullingAmount = 2\npaintingCulling = false\n";
        File.WriteAllText(Path.Combine(cfgDir, "moreculling.toml"), origMoreCulling);

        const string origJei = "hideIngredientsWhenNotSearching = false\nmaxRows = 16\nmaxColumns = 9\nsmoothScrollingEnabled = true\n";
        File.WriteAllText(Path.Combine(cfgDir, "jei", "client", "default", "jei-client.ini"), origJei);

        const string origSodium = "{\"performance\":{\"chunk_builder_threads\":4,\"quad_splitting_mode\":\"SAFE\"}}\n";
        File.WriteAllText(Path.Combine(cfgDir, "sodium-options.json"), origSodium);

        const string origSodiumExtra = "{\"animation_settings\":{\"animation\":true,\"water\":true},\"detail_settings\":{\"sky\":true,\"stars\":true},\"particle_settings\":{\"particles\":true}}\n";
        File.WriteAllText(Path.Combine(cfgDir, "sodium-extra-options.json"), origSodiumExtra);

        const string origSkinLayers = "{\"enableHat\":true,\"enableJacket\":true,\"renderDistanceLOD\":14}\n";
        File.WriteAllText(Path.Combine(cfgDir, "skinlayers.json"), origSkinLayers);

        const string origNea = "{\"enableAnimationSmoothing\":true,\"animateLanterns\":true,\"dontHoldItemsInBed\":true}\n";
        File.WriteAllText(Path.Combine(cfgDir, "notenoughanimations.json"), origNea);

        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });

        var opts = File.ReadAllText(Path.Combine(gameDir, "options.txt"));
        Assert.Contains("renderDistance:2", opts);
        Assert.Contains("simulationDistance:5", opts);
        Assert.Contains("cloudRange:2", opts);
        Assert.Contains("weatherRadius:3", opts);
        Assert.Contains("maxAnisotropyBit:1", opts);
        Assert.Contains("overrideWidth:854", opts);
        Assert.Contains("overrideHeight:480", opts);
        Assert.Contains("mipmapLevels:0", opts);
        Assert.Contains("maxFps:30", opts);
        Assert.Contains("graphicsPreset:\"fast\"", opts);
        Assert.Contains("vignette:false", opts);
        Assert.Contains("menuBackgroundBlurriness:0", opts);
        Assert.DoesNotContain("file/Better-Leaves", opts);

        Assert.Contains("backend = \"flywheel:off\"", File.ReadAllText(Path.Combine(cfgDir, "flywheel-client.toml")));
        Assert.Contains("enabled=false", File.ReadAllText(Path.Combine(cfgDir, "sound_physics_remastered", "soundphysics.properties")));
        Assert.Contains("disableParticles = true", File.ReadAllText(Path.Combine(cfgDir, "particle_core_config.toml")));
        Assert.Contains("turnOffPotionParticlesV2 = [\"ALL\"]", File.ReadAllText(Path.Combine(cfgDir, "particle_core_config.toml")));

        var subtleBlocks = File.ReadAllText(Path.Combine(cfgDir, "subtle_effects", "blocks.toml"));
        Assert.Contains("version = 0", subtleBlocks);
        Assert.Contains("redstoneBlockDust = false", subtleBlocks);
        Assert.Contains("beaconParticlesDisplayType = \"OFF\"", subtleBlocks);
        Assert.Contains("minecartSparksDensity = 0.0", subtleBlocks);

        var subtleGeneral = File.ReadAllText(Path.Combine(cfgDir, "subtle_effects", "general.toml"));
        Assert.Contains("enableParticleCulling = true", subtleGeneral);
        Assert.Contains("cullParticlesInUnloadedChunks = true", subtleGeneral);
        Assert.Contains("particleRenderDistance = 0", subtleGeneral);
        Assert.Contains("mobSkullShaders = false", subtleGeneral);

        Assert.Contains("autoDownloadModel = false", File.ReadAllText(Path.Combine(cfgDir, "voicespells-client.toml")));
        Assert.Contains("selected = \"\"", File.ReadAllText(Path.Combine(cfgDir, "fbxskins-client.toml")));
        Assert.Contains("showOthers = false", File.ReadAllText(Path.Combine(cfgDir, "fbxskins-client.toml")));
        Assert.Contains("leavesCullingMode = \"DEPTH\"", File.ReadAllText(Path.Combine(cfgDir, "moreculling.toml")));
        Assert.Contains("hideIngredientsWhenNotSearching = true", File.ReadAllText(Path.Combine(cfgDir, "jei", "client", "default", "jei-client.ini")));

        var sodiumNode = JsonNode.Parse(File.ReadAllText(Path.Combine(cfgDir, "sodium-options.json")))!.AsObject();
        Assert.Equal(1, sodiumNode["performance"]!["chunk_builder_threads"]!.GetValue<int>());
        Assert.Equal("ALWAYS", sodiumNode["performance"]!["chunk_build_defer_mode"]!.GetValue<string>());
        Assert.Equal("OFF", sodiumNode["performance"]!["quad_splitting_mode"]!.GetValue<string>());

        var skinNode = JsonNode.Parse(File.ReadAllText(Path.Combine(cfgDir, "skinlayers.json")))!.AsObject();
        Assert.False(skinNode["enableHat"]!.GetValue<bool>());
        Assert.Equal(0, skinNode["renderDistanceLOD"]!.GetValue<int>());

        var neaNode = JsonNode.Parse(File.ReadAllText(Path.Combine(cfgDir, "notenoughanimations.json")))!.AsObject();
        Assert.False(neaNode["enableAnimationSmoothing"]!.GetValue<bool>());
        Assert.False(neaNode["animateLanterns"]!.GetValue<bool>());
        Assert.True(neaNode["dontHoldItemsInBed"]!.GetValue<bool>());

        // Disabling restores BOTH the v1 options.txt AND every newly backed-up v2 config cleanly.
        PotatoModeService.ApplyConfigState(gameDir, potatoMode: false, _ => { });
        Assert.Equal(originalOptions, File.ReadAllText(Path.Combine(gameDir, "options.txt")));
        Assert.Equal(origFlywheel, File.ReadAllText(Path.Combine(cfgDir, "flywheel-client.toml")));
        Assert.Equal(origSoundPhys, File.ReadAllText(Path.Combine(cfgDir, "sound_physics_remastered", "soundphysics.properties")));
        Assert.Equal(origParticleCore, File.ReadAllText(Path.Combine(cfgDir, "particle_core_config.toml")));
        Assert.Equal(origSubtleBlocks, File.ReadAllText(Path.Combine(cfgDir, "subtle_effects", "blocks.toml")));
        Assert.Equal(origSubtleGeneral, File.ReadAllText(Path.Combine(cfgDir, "subtle_effects", "general.toml")));
        Assert.Equal(origVoiceSpells, File.ReadAllText(Path.Combine(cfgDir, "voicespells-client.toml")));
        Assert.Equal(origFbx, File.ReadAllText(Path.Combine(cfgDir, "fbxskins-client.toml")));
        Assert.Equal(origMoreCulling, File.ReadAllText(Path.Combine(cfgDir, "moreculling.toml")));
        Assert.Equal(origJei, File.ReadAllText(Path.Combine(cfgDir, "jei", "client", "default", "jei-client.ini")));
        Assert.Equal(origSodium, File.ReadAllText(Path.Combine(cfgDir, "sodium-options.json")));
        Assert.Equal(origSodiumExtra, File.ReadAllText(Path.Combine(cfgDir, "sodium-extra-options.json")));
        Assert.Equal(origSkinLayers, File.ReadAllText(Path.Combine(cfgDir, "skinlayers.json")));
        Assert.Equal(origNea, File.ReadAllText(Path.Combine(cfgDir, "notenoughanimations.json")));
        Assert.False(Directory.Exists(backupDir));
    }

    [Fact]
    public void ComputeMemoryArgs_CapsHeapUltraLeanFor4GbLaptopInPotatoMode()
    {
        var (xms, xmx) = MinecraftLaunchService.ComputeMemoryArgs(
            configuredMemoryGb: 4, potatoMode: true, totalAvailableMemoryBytes: 3840 * MiB);

        Assert.Equal("-Xms384M", xms);
        Assert.Equal("-Xmx2176M", xmx);
    }

    [Fact]
    public void BuildCollectorFlags_PotatoMode_UsesUltraLeanG1AndMinimalNativeBudgets()
    {
        var flags = MinecraftLaunchService.BuildCollectorFlags(
            GarbageCollector.Zgc, javaMajor: 25, totalAvailableMemoryBytes: 4 * GiB, processorCount: 8, potatoMode: true);

        Assert.Contains("-XX:+UseG1GC", flags);
        Assert.DoesNotContain("-XX:+UseZGC", flags);
        Assert.Contains("-XX:G1HeapRegionSize=4M", flags);
        Assert.Contains("-XX:ReservedCodeCacheSize=256m", flags);
        Assert.Contains("-XX:MetaspaceSize=192m", flags);
        Assert.Contains("-XX:MaxDirectMemorySize=256m", flags);
        Assert.Contains("-XX:SoftRefLRUPolicyMSPerMB=0", flags);
        Assert.Contains("-XX:CICompilerCount=2", flags);
        Assert.DoesNotContain("-XX:CICompilerCount=1", flags);
        Assert.Contains("-Dmax.bg.threads=1", flags);
        Assert.Contains("-Doalgocraft.potato=true", flags);
    }

    [Fact]
    public void ModUpdateService_ComputeDiff_IgnoresAllPotatoExcludedMods()
    {
        var modsDir = Path.Combine(_tempDir, "mods-diff");
        Directory.CreateDirectory(modsDir);
        File.WriteAllBytes(Path.Combine(modsDir, "Sodium-Suite-26.4.jar"), new byte[10]);

        var remote = new[]
        {
            new RemoteMod("Sodium-Suite-26.4.jar", 10, "\"aaa\"", new Uri("https://example.invalid/s.jar")),
            new RemoteMod("DistantHorizons-3.4.1-26.4-fabric-neoforge.jar", 500, "\"bbb\"", new Uri("https://example.invalid/dh.jar")),
            new RemoteMod("journeymap-neoforge-26.4-6.0.12.jar", 400, "\"ccc\"", new Uri("https://example.invalid/jm.jar")),
            new RemoteMod("fbxskins-1.3.0.jar", 300, "\"ddd\"", new Uri("https://example.invalid/fbx.jar")),
            new RemoteMod("CustomPlayerModels-26.4-0.6.28c.jar", 200, "\"eee\"", new Uri("https://example.invalid/cpm.jar")),
            new RemoteMod("InventoryProfilesNext-neoforge-26.4-2.3.9.jar", 150, "\"fff\"", new Uri("https://example.invalid/ipn.jar")),
            new RemoteMod("Iceberg-Suite-26.4.jar", 120, "\"ggg\"", new Uri("https://example.invalid/ice.jar")),
            new RemoteMod("Almanac-Suite-26.4.jar", 110, "\"hhh\"", new Uri("https://example.invalid/alm.jar")),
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

    [Fact]
    public void ApplyConfigState_RemovesNewlyCreatedPotatoConfigsCleanlyEvenAfterSecondIdempotentApply()
    {
        var gameDir = Path.Combine(_tempDir, "fresh-game");
        Directory.CreateDirectory(gameDir);

        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });
        Assert.True(File.Exists(Path.Combine(gameDir, "options.txt")));
        Assert.True(File.Exists(Path.Combine(gameDir, "config", "flywheel-client.toml")));
        Assert.True(File.Exists(Path.Combine(gameDir, "config", "sodium-options.json")));
        Assert.True(File.Exists(Path.Combine(gameDir, "config", "sodium-extra-options.json")));
        Assert.True(File.Exists(Path.Combine(gameDir, "config", "dynamic_fps.json")));
        Assert.DoesNotContain("graphicsMode:", File.ReadAllText(Path.Combine(gameDir, "options.txt")));

        // Calling ApplyConfigState(true) a second time must NOT snapshot the potato-created files as "original".
        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });
        PotatoModeService.ApplyConfigState(gameDir, potatoMode: false, _ => { });

        Assert.False(File.Exists(Path.Combine(gameDir, "options.txt")));
        Assert.False(File.Exists(Path.Combine(gameDir, "config", "flywheel-client.toml")));
        Assert.False(File.Exists(Path.Combine(gameDir, "config", "sodium-options.json")));
        Assert.False(File.Exists(Path.Combine(gameDir, "config", "sodium-extra-options.json")));
        Assert.False(File.Exists(Path.Combine(gameDir, "config", "dynamic_fps.json")));
        Assert.False(Directory.Exists(Path.Combine(gameDir, PotatoModeService.ConfigBackupFolderName)));
    }

    [Fact]
    public void PruneJijCache_PreservesHashesForModsParkedInDisabledFolders()
    {
        var gameDir = Path.Combine(_tempDir, "jij-game");
        var clientRoot = Path.Combine(_tempDir, "jij-client");
        var modsDir = Path.Combine(gameDir, "mods");
        var potatoDir = Path.Combine(modsDir, PotatoModeService.DisabledModsFolderName);
        var jijRoot = Path.Combine(gameDir, ".cache", "jij");
        Directory.CreateDirectory(potatoDir);
        Directory.CreateDirectory(jijRoot);

        byte[] innerBytes = System.Text.Encoding.UTF8.GetBytes("fake-nested-jar-payload");
        string innerHash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(innerBytes)).ToLowerInvariant();
        string orphanHash = new('a', 64);

        CreateOuterJarWithNested(Path.Combine(modsDir, "active.jar"), "META-INF/jarjar/other.jar", System.Text.Encoding.UTF8.GetBytes("active-nested"));
        CreateOuterJarWithNested(Path.Combine(potatoDir, "parked.jar"), "META-INF/jarjar/inner.jar", innerBytes);

        var activeDir = Path.Combine(jijRoot, innerHash);
        var orphanDir = Path.Combine(jijRoot, orphanHash);
        Directory.CreateDirectory(activeDir);
        Directory.CreateDirectory(orphanDir);
        var oldUtc = DateTime.UtcNow - TimeSpan.FromHours(1);
        Directory.SetLastWriteTimeUtc(activeDir, oldUtc);
        Directory.SetLastWriteTimeUtc(orphanDir, oldUtc);

        DiskMaintenanceService.PruneJijCache(clientRoot, gameDir, "");

        Assert.True(Directory.Exists(activeDir));
        Assert.False(Directory.Exists(orphanDir));
    }

    private static void CreateOuterJarWithNested(string path, string entryName, byte[] payload)
    {
        using var fs = new FileStream(path, FileMode.Create, FileAccess.Write);
        using var zip = new System.IO.Compression.ZipArchive(fs, System.IO.Compression.ZipArchiveMode.Create);
        var entry = zip.CreateEntry(entryName, System.IO.Compression.CompressionLevel.NoCompression);
        using var es = entry.Open();
        es.Write(payload, 0, payload.Length);
    }
}
