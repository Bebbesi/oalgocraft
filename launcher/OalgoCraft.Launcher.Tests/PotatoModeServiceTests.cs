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

        const string origJei =
            "[ingredientList]\n\tmaxRows = 16\n\tmaxColumns = 9\n\thideIngredientsWhenNotSearching = false\n" +
            "[input]\n\tsmoothScrollingEnabled = true\n" +
            "[lookups]\n\tmaxRows = 2\n\tmaxColumns = 9\n";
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
        Assert.Contains("maxFps:120", opts);
        Assert.Contains("graphicsPreset:\"fast\"", opts);
        Assert.Contains("vignette:false", opts);
        Assert.Contains("menuBackgroundBlurriness:0", opts);
        Assert.DoesNotContain("file/Better-Leaves", opts);

        Assert.Contains("backend = \"flywheel:off\"", File.ReadAllText(Path.Combine(cfgDir, "flywheel-client.toml")));
        Assert.Contains("enabled=false", File.ReadAllText(Path.Combine(cfgDir, "sound_physics_remastered", "soundphysics.properties")));
        var particleCoreAfter = File.ReadAllText(Path.Combine(cfgDir, "particle_core_config.toml"));
        Assert.Contains("disableParticles = true", particleCoreAfter);
        Assert.Contains("particleRenderDistanceMultiplier = 0.1", particleCoreAfter);
        Assert.Contains("turnOffPotionParticlesV2 = [\"ALL\"]", particleCoreAfter);

        var subtleBlocks = File.ReadAllText(Path.Combine(cfgDir, "subtle_effects", "blocks.toml"));
        Assert.Contains("version = 0", subtleBlocks);
        Assert.Contains("redstoneBlockDust = false", subtleBlocks);
        Assert.Contains("beaconParticlesDisplayType = \"OFF\"", subtleBlocks);
        Assert.Contains("minecartSparksDensity = 0.1", subtleBlocks);

        var subtleGeneral = File.ReadAllText(Path.Combine(cfgDir, "subtle_effects", "general.toml"));
        Assert.Contains("enableParticleCulling = true", subtleGeneral);
        Assert.Contains("cullParticlesInUnloadedChunks = true", subtleGeneral);
        Assert.Contains("particleRenderDistance = 1", subtleGeneral);
        Assert.Contains("mobSkullShaders = false", subtleGeneral);

        Assert.Contains("autoDownloadModel = false", File.ReadAllText(Path.Combine(cfgDir, "voicespells-client.toml")));
        Assert.Contains("selected = \"\"", File.ReadAllText(Path.Combine(cfgDir, "fbxskins-client.toml")));
        Assert.Contains("showOthers = false", File.ReadAllText(Path.Combine(cfgDir, "fbxskins-client.toml")));
        Assert.Contains("leavesCullingMode = \"DEPTH\"", File.ReadAllText(Path.Combine(cfgDir, "moreculling.toml")));
        var jeiAfter = File.ReadAllText(Path.Combine(cfgDir, "jei", "client", "default", "jei-client.ini"));
        Assert.Contains("hideIngredientsWhenNotSearching = true", jeiAfter);
        Assert.Contains("\tmaxRows = 6", jeiAfter);
        Assert.Contains("[lookups]\n\tmaxRows = 2", jeiAfter);
        Assert.DoesNotContain("maxRows = 8", jeiAfter);
        Assert.Contains("\tmaxColumns = 6", jeiAfter);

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

        var (xms16, xmx16) = MinecraftLaunchService.ComputeMemoryArgs(
            configuredMemoryGb: 10, potatoMode: true, totalAvailableMemoryBytes: 16 * GiB);
        Assert.Equal("-Xms384M", xms16);
        Assert.Equal("-Xmx6144M", xmx16);

        var (xms8, xmx8) = MinecraftLaunchService.ComputeMemoryArgs(
            configuredMemoryGb: 8, potatoMode: true, totalAvailableMemoryBytes: 8 * GiB);
        Assert.Equal("-Xms384M", xms8);
        Assert.Equal("-Xmx4096M", xmx8);
    }

    [Fact]
    public void BuildCollectorFlags_PotatoMode_UsesNonThrashingLeanG1AndMinimalNativeBudgets()
    {
        var flags4c = MinecraftLaunchService.BuildCollectorFlags(
            GarbageCollector.Zgc, javaMajor: 25, totalAvailableMemoryBytes: 4 * GiB, processorCount: 4, potatoMode: true);

        Assert.Contains("-XX:+UseG1GC", flags4c);
        Assert.DoesNotContain("-XX:+UseZGC", flags4c);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", flags4c);
        Assert.Contains("-XX:G1HeapRegionSize=8M", flags4c);
        Assert.Contains("-XX:InitiatingHeapOccupancyPercent=60", flags4c);
        Assert.Contains("-XX:+G1UseAdaptiveIHOP", flags4c);
        Assert.Contains("-XX:MinHeapFreeRatio=20", flags4c);
        Assert.Contains("-XX:MaxHeapFreeRatio=50", flags4c);
        Assert.Contains("-XX:G1PeriodicGCInterval=30000", flags4c);
        Assert.Contains("-XX:+ExplicitGCInvokesConcurrent", flags4c);
        Assert.DoesNotContain("-XX:+DisableExplicitGC", flags4c);
        Assert.Contains("-XX:ReservedCodeCacheSize=384m", flags4c);
        Assert.Contains("-XX:NonNMethodCodeHeapSize=16m", flags4c);
        Assert.Contains("-XX:MetaspaceSize=384m", flags4c);
        Assert.Contains("-XX:MaxDirectMemorySize=384m", flags4c);
        Assert.Contains("-XX:SoftRefLRUPolicyMSPerMB=5", flags4c);
        Assert.Contains("-XX:CICompilerCount=2", flags4c);
        Assert.DoesNotContain("-XX:CICompilerCount=1", flags4c);
        Assert.Contains("-Dmax.bg.threads=1", flags4c);
        Assert.Contains("-Doalgocraft.potato=true", flags4c);

        var flags8t = MinecraftLaunchService.BuildCollectorFlags(
            GarbageCollector.G1, javaMajor: 25, totalAvailableMemoryBytes: 16 * GiB, processorCount: 8, potatoMode: true);
        Assert.Contains("-Dmax.bg.threads=2", flags8t);
    }

    [Fact]
    public void ApplyConfigState_DisablesHeavyRenderTargetsAndRestoresLosslessly()
    {
        var gameDir = Path.Combine(_tempDir, "heavy-rt-potato");
        var cfgDir = Path.Combine(gameDir, "config");
        Directory.CreateDirectory(cfgDir);

        var malumPath = Path.Combine(cfgDir, "malum-client.toml");
        var lodestonePath = Path.Combine(cfgDir, "lodestone-client.toml");
        var ifPath = Path.Combine(cfgDir, "immediatelyfast.json");
        var sablePath = Path.Combine(cfgDir, "sable-client.toml");
        var oritechPath = Path.Combine(cfgDir, "oritech-client.toml");
        var taczPath = Path.Combine(cfgDir, "tacz-client.toml");

        const string origMalum = "[renderpass]\n\trenderParallelWorld = true\n";
        const string origLodestone = "buffer_particles = true\nscreen_particles = true\nscreenshake_intensity = 1.0\nlod_distance_multiplier = 1.0\n";
        const string origIf = "{\"font_atlas_size\":1024,\"map_atlas_size\":2048,\"enhanced_batching\":true}\n";
        const string origSable = "sub_level_dynamic_shading = true\nsub_level_water_occlusion = true\n";
        const string origOritech = "visualEffects = \"FULL\"\n";
        const string origTacz = "RenderMuzzleSmoke = true\nBulletHoleParticleLife = 400\n";

        File.WriteAllText(malumPath, origMalum);
        File.WriteAllText(lodestonePath, origLodestone);
        File.WriteAllText(ifPath, origIf);
        File.WriteAllText(sablePath, origSable);
        File.WriteAllText(oritechPath, origOritech);
        File.WriteAllText(taczPath, origTacz);

        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });

        Assert.Contains("renderParallelWorld = false", File.ReadAllText(malumPath));
        var lodeAfter = File.ReadAllText(lodestonePath);
        Assert.Contains("buffer_particles = false", lodeAfter);
        Assert.Contains("screen_particles = false", lodeAfter);
        Assert.Contains("screenshake_intensity = 0.0", lodeAfter);
        Assert.Contains("lod_distance_multiplier = 0.1", lodeAfter);
        var ifAfter = JsonNode.Parse(File.ReadAllText(ifPath))!.AsObject();
        Assert.Equal(512, ifAfter["font_atlas_size"]!.GetValue<int>());
        Assert.Equal(512, ifAfter["map_atlas_size"]!.GetValue<int>());
        Assert.True(ifAfter["enhanced_batching"]!.GetValue<bool>());
        Assert.Contains("sub_level_dynamic_shading = false", File.ReadAllText(sablePath));
        Assert.Contains("sub_level_water_occlusion = false", File.ReadAllText(sablePath));
        Assert.Contains("visualEffects = \"NONE\"", File.ReadAllText(oritechPath));
        Assert.Contains("RenderMuzzleSmoke = false", File.ReadAllText(taczPath));
        Assert.Contains("BulletHoleParticleLife = 1", File.ReadAllText(taczPath));

        PotatoModeService.ApplyConfigState(gameDir, potatoMode: false, _ => { });

        Assert.Equal(origMalum, File.ReadAllText(malumPath));
        Assert.Equal(origLodestone, File.ReadAllText(lodestonePath));
        Assert.Equal(origIf, File.ReadAllText(ifPath));
        Assert.Equal(origSable, File.ReadAllText(sablePath));
        Assert.Equal(origOritech, File.ReadAllText(oritechPath));
        Assert.Equal(origTacz, File.ReadAllText(taczPath));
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
        using (var dynDoc = System.Text.Json.JsonDocument.Parse(File.ReadAllText(Path.Combine(gameDir, "config", "dynamic_fps.json"))))
        {
            var states = dynDoc.RootElement.GetProperty("states");
            Assert.Equal("default", states.GetProperty("unfocused").GetProperty("graphics_state").GetString());
            Assert.Equal("default", states.GetProperty("invisible").GetProperty("graphics_state").GetString());
        }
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

    [Fact]
    public void ApplyConfigState_EnablingBeforeModpackConfigsExist_PreservesLaterArrivingConfigsOnDisable()
    {
        var gameDir = Path.Combine(_tempDir, "pre-sync-potato");
        var cfgDir = Path.Combine(gameDir, "config");
        Directory.CreateDirectory(gameDir);

        // 1. User toggles Potato Mode ON before first pack sync (no modpack configs exist yet).
        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });
        Assert.True(File.Exists(Path.Combine(gameDir, "options.txt")));

        // 2. Pack sync unpacks real modpack configs (create-client, moreculling, jei, travelerstitles 26_4, subtle_effects).
        Directory.CreateDirectory(Path.Combine(cfgDir, "jei", "client", "default"));
        Directory.CreateDirectory(Path.Combine(cfgDir, "subtle_effects"));
        const string origCreate = "fanParticleDensity = 0.5\nfilterItemRenderDistance = 10.0\nenableAmbientSounds = true\n";
        const string origMoreCulling = "leavesCullingMode = \"DEFAULT\"\nleavesCullingAmount = 2\npaintingCulling = false\n";
        const string origJei = "hideIngredientsWhenNotSearching = false\nmaxRows = 16\n";
        const string origTravelers = "\"Enable Biome Titles\" = true\n\"Enable Dimension Titles\" = true\n";
        const string origSubtle = "minecartSparksDensity = 5 # default\n";

        var createPath = Path.Combine(cfgDir, "create-client.toml");
        var moreCullingPath = Path.Combine(cfgDir, "moreculling.toml");
        var jeiPath = Path.Combine(cfgDir, "jei", "client", "default", "jei-client.ini");
        var travelersPath = Path.Combine(cfgDir, "travelerstitles-neoforge-26_4.toml");
        var subtlePath = Path.Combine(cfgDir, "subtle_effects", "blocks.toml");

        File.WriteAllText(createPath, origCreate);
        File.WriteAllText(moreCullingPath, origMoreCulling);
        File.WriteAllText(jeiPath, origJei);
        File.WriteAllText(travelersPath, origTravelers);
        File.WriteAllText(subtlePath, origSubtle);

        // 3. Second Potato apply (e.g. end of PackSyncService.SyncAsync) backs up the newly unpacked configs and tunes them.
        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });
        Assert.Contains("fanParticleDensity = 0.0", File.ReadAllText(createPath));
        Assert.Contains("leavesCullingMode = \"DEPTH\"", File.ReadAllText(moreCullingPath));
        Assert.Contains("hideIngredientsWhenNotSearching = true", File.ReadAllText(jeiPath));
        Assert.Contains("maxRows = 6", File.ReadAllText(jeiPath));
        Assert.Contains("\"Enable Biome Titles\" = false", File.ReadAllText(travelersPath));
        Assert.Contains("minecartSparksDensity = 1 # default", File.ReadAllText(subtlePath));

        // 4. Disabling Potato Mode restores ALL later-arrived modpack configs losslessly (never deleting them!)
        // while removing files that Potato Mode itself created from scratch (options.txt, flywheel-client.toml, etc.).
        PotatoModeService.ApplyConfigState(gameDir, potatoMode: false, _ => { });
        Assert.Equal(origCreate, File.ReadAllText(createPath));
        Assert.Equal(origMoreCulling, File.ReadAllText(moreCullingPath));
        Assert.Equal(origJei, File.ReadAllText(jeiPath));
        Assert.Equal(origTravelers, File.ReadAllText(travelersPath));
        Assert.Equal(origSubtle, File.ReadAllText(subtlePath));
        Assert.False(File.Exists(Path.Combine(gameDir, "options.txt")));
        Assert.False(File.Exists(Path.Combine(cfgDir, "flywheel-client.toml")));
        Assert.False(Directory.Exists(Path.Combine(gameDir, PotatoModeService.ConfigBackupFolderName)));
    }

    [Fact]
    public void ApplyConfigState_HandlesReadOnlyTargets_AndRetriesPartialLockedRestoreWithoutLosingBackups()
    {
        var gameDir = Path.Combine(_tempDir, "ro-locked-potato");
        var cfgDir = Path.Combine(gameDir, "config");
        Directory.CreateDirectory(cfgDir);

        var optionsPath = Path.Combine(gameDir, "options.txt");
        var createPath = Path.Combine(cfgDir, "create-client.toml");
        File.WriteAllText(optionsPath, "renderDistance:12\n");
        File.WriteAllText(createPath, "fanParticleDensity = 0.5\n");

        File.SetAttributes(optionsPath, FileAttributes.ReadOnly);
        File.SetAttributes(createPath, FileAttributes.ReadOnly);

        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });
        Assert.Contains("renderDistance:2", File.ReadAllText(optionsPath));
        Assert.Contains("fanParticleDensity = 0.0", File.ReadAllText(createPath));

        File.SetAttributes(optionsPath, FileAttributes.ReadOnly);
        var backupDir = Path.Combine(gameDir, PotatoModeService.ConfigBackupFolderName);
        using (new FileStream(createPath, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
        {
            // create-client.toml is locked: options.txt must still restore, and backupDir must stay for retry!
            PotatoModeService.ApplyConfigState(gameDir, potatoMode: false, _ => { });
            Assert.Equal("renderDistance:12\n", File.ReadAllText(optionsPath));
            Assert.True(Directory.Exists(backupDir));
        }

        // Once unlocked, second disable finishes restoring create-client.toml and deletes backupDir.
        PotatoModeService.ApplyConfigState(gameDir, potatoMode: false, _ => { });
        Assert.Equal("fanParticleDensity = 0.5\n", File.ReadAllText(createPath));
        Assert.False(Directory.Exists(backupDir));
    }

    [Fact]
    public void ApplyAll_DisablingPotatoMode_EnforcesRadianteVsIrisExclusion()
    {
        var gameDir = Path.Combine(_tempDir, "radiante-potato");
        var modsDir = Path.Combine(gameDir, "mods");
        var potatoDisabledDir = Path.Combine(modsDir, PotatoModeService.DisabledModsFolderName);
        Directory.CreateDirectory(potatoDisabledDir);

        File.WriteAllBytes(Path.Combine(potatoDisabledDir, "Radiante-NeoForge-26.4.jar"), [1, 2, 3]);
        File.WriteAllBytes(Path.Combine(potatoDisabledDir, "iris-neoforge-1.12.5+mc26.4.1.jar"), [4, 5, 6]);

        PotatoModeService.ApplyAll(gameDir, potatoMode: false, _ => { });

        Assert.True(File.Exists(Path.Combine(modsDir, "Radiante-NeoForge-26.4.jar")));
        Assert.False(File.Exists(Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar")));
        Assert.True(File.Exists(Path.Combine(modsDir, ShaderConflictGuard.DisabledShadersFolderName, "iris-neoforge-1.12.5+mc26.4.1.jar")));
    }

    [Fact]
    public void CleanPreLaunch_PrunesOldHsErrLogs_AndPruneJijCacheEarlyExitsWhenNoOldCandidates()
    {
        var gameDir = Path.Combine(_tempDir, "clean-hserr-game");
        var clientRoot = Path.Combine(_tempDir, "clean-hserr-client");
        var modsDir = Path.Combine(gameDir, "mods");
        var jijRoot = Path.Combine(gameDir, ".cache", "jij");
        Directory.CreateDirectory(modsDir);
        Directory.CreateDirectory(jijRoot);

        // Fresh JiJ dir (<1 min old) + corrupt jar in mods/: early-exit avoids scanning jars altogether.
        var recentDir = Path.Combine(jijRoot, new string('b', 64));
        Directory.CreateDirectory(recentDir);
        File.WriteAllText(Path.Combine(modsDir, "not-a-zip.jar"), "corrupt");

        for (var i = 0; i < 8; i++)
        {
            var hs = Path.Combine(gameDir, $"hs_err_pid{1000 + i}.log");
            File.WriteAllText(hs, "crash");
            File.SetLastWriteTimeUtc(hs, DateTime.UtcNow - TimeSpan.FromMinutes(10 - i));
        }

        DiskMaintenanceService.CleanPreLaunch(clientRoot, gameDir, "");

        Assert.True(Directory.Exists(recentDir));
        var remaining = Directory.GetFiles(gameDir, "hs_err_pid*.log").Select(Path.GetFileName).OrderBy(x => x).ToArray();
        Assert.Equal(5, remaining.Length);
        Assert.Contains("hs_err_pid1007.log", remaining);
        Assert.DoesNotContain("hs_err_pid1000.log", remaining);
    }

    [Fact]
    public void ApplyPotatoSubtleEffectsConfigs_WritesValidFzzyConfigBoundsAndEnums()
    {
        var gameDir = Path.Combine(_tempDir, "subtle-bounds-potato");
        var subtleDir = Path.Combine(gameDir, "config", "subtle_effects");
        Directory.CreateDirectory(subtleDir);

        File.WriteAllText(
            Path.Combine(subtleDir, "general.toml"),
            "version = 1\nparticleRenderDistance = 4\nenableParticleCulling = true\ncullParticlesInUnloadedChunks = true\n");
        File.WriteAllText(
            Path.Combine(subtleDir, "blocks.toml"),
            "version = 0\nlavaSparksDensity = 1.0\nweakSupportDustDensity = 4\nredstoneBlockDustDensity = \"DEFAULT\"\nglowstoneBlockDustDensity = \"DEFAULT\"\nbeaconParticlesDisplayType = \"ON\"\n");
        File.WriteAllText(
            Path.Combine(subtleDir, "items.toml"),
            "version = 0\nparticlesDisplayType = \"ON\"\nparticleDensity = 1.0\nxpBottleParticlesDensity = 10\nxpBottleParticlesDisplayType = \"DEFAULT\"\naxeScrapeParticlesDisplayType = \"DEFAULT\"\naxeWaxOffParticlesDisplayType = \"DEFAULT\"\n");

        PotatoModeService.ApplyConfigState(gameDir, potatoMode: true, _ => { });

        var general = File.ReadAllText(Path.Combine(subtleDir, "general.toml"));
        var blocks = File.ReadAllText(Path.Combine(subtleDir, "blocks.toml"));
        var items = File.ReadAllText(Path.Combine(subtleDir, "items.toml"));

        Assert.Contains("particleRenderDistance = 1", general);
        Assert.Contains("lavaSparksDensity = 0.1", blocks);
        Assert.Contains("weakSupportDustDensity = 1", blocks);
        Assert.Contains("redstoneBlockDustDensity = \"MINIMAL\"", blocks);
        Assert.Contains("glowstoneBlockDustDensity = \"MINIMAL\"", blocks);
        Assert.Contains("beaconParticlesDisplayType = \"OFF\"", blocks);
        Assert.Contains("particlesDisplayType = \"OFF\"", items);
        Assert.Contains("particleDensity = 0.1", items);
        Assert.Contains("xpBottleParticlesDensity = 5", items);
        Assert.Contains("xpBottleParticlesDisplayType = \"VANILLA\"", items);
        Assert.Contains("axeScrapeParticlesDisplayType = \"VANILLA\"", items);
        Assert.Contains("axeWaxOffParticlesDisplayType = \"VANILLA\"", items);
        Assert.DoesNotContain("= 0.0", blocks);
        Assert.DoesNotContain("= 0.0", items);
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
