using System.Collections.Concurrent;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class DeprecatedModCleanupTests : IDisposable
{
    private readonly string _tempRoot;
    private readonly string _fakeOsTemp;

    public DeprecatedModCleanupTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-deprecated-cleanup-tests-" + Guid.NewGuid().ToString("N"));
        _fakeOsTemp = Path.Combine(_tempRoot, "_os_temp");
        Directory.CreateDirectory(_tempRoot);
        Directory.CreateDirectory(_fakeOsTemp);
    }

    public void Dispose() => TestCleanup.DeleteDirectorySafe(_tempRoot);

    private LauncherPaths CreatePaths() => new(Path.Combine(_tempRoot, "install"), developerCopy: false);

    private static RemoteMod Mod(string name, long size, string etag) =>
        new(name, size, etag, new Uri($"https://example.r2.cloudflarestorage.com/mod/{name}"));

    [Theory]
    [InlineData("kaira-fractal-vulkan-26.4-1.0.0.jar", true)]
    [InlineData("KAIRA-FRACTAL-VULKAN-26.4-1.0.0.jar", true)]
    [InlineData("kaira_fractal_vulkan-1.0.0.jar", true)]
    [InlineData("kairavk-26.4-1.0.0.jar", true)]
    [InlineData("KairaVK.jar", true)]
    [InlineData("kaira-vk-1.0.0.jar", true)]
    [InlineData("kaira_vk-1.0.0.jar", true)]
    [InlineData("fractal-vulkan-1.0.0.jar", true)]
    [InlineData("iris-neoforge-1.12.5+mc26.4.1.jar", false)]
    [InlineData("Sodium-Suite-26.4.jar", false)]
    [InlineData("oalgocraft-client-1.0.0-mc26.4.jar", false)]
    [InlineData("_oalgomind-1.0.0-mc26.4.jar", false)]
    [InlineData("create-control-1.0.0.jar", false)]
    [InlineData("kaira-fractal-vulkan-26.4-1.0.0.jar.disabled", false)]
    public void IsDeprecatedModJar_MatchesOnlyRetiredKairaVkJars(string fileName, bool expected)
    {
        Assert.Equal(expected, DeprecatedModCleanup.IsDeprecatedModJar(fileName));
    }

    [Fact]
    public void PurgeFromGameDirectory_RemovesAllKairaVkArtifactsAndPreservesUnrelatedFiles()
    {
        var gameDir = Path.Combine(_tempRoot, "game");
        var modsDir = Path.Combine(gameDir, "mods");
        var potatoParked = Path.Combine(modsDir, PotatoModeService.DisabledModsFolderName);
        var shaderParked = Path.Combine(modsDir, ShaderConflictGuard.DisabledShadersFolderName);
        var configDir = Path.Combine(gameDir, "config");
        var oalgomindSchematics = Path.Combine(configDir, "oalgomind", "schematics");
        var kairavkConfigSubdir = Path.Combine(configDir, "kairavk");
        var crashCacheDir = Path.Combine(gameDir, "local", "crash_assistant", "mod_data_cache_v5");
        var nativeTempDir = Path.Combine(_fakeOsTemp, "kairavk-native");
        var unrelatedTempDir = Path.Combine(_fakeOsTemp, "keep-other-native");

        foreach (var d in new[] { modsDir, potatoParked, shaderParked, configDir, oalgomindSchematics, kairavkConfigSubdir, crashCacheDir, nativeTempDir, unrelatedTempDir })
            Directory.CreateDirectory(d);

        // Retired KairaVK artifacts matching real client layout
        var kvkJar = Path.Combine(modsDir, "kaira-fractal-vulkan-26.4-1.0.0.jar");
        var kvkDisabled = Path.Combine(modsDir, "kaira-fractal-vulkan-26.4-1.0.0.jar.disabled");
        var kvkPart = Path.Combine(modsDir, "kairavk-1.0.0.jar.part");
        var kvkPotato = Path.Combine(potatoParked, "kaira-fractal-vulkan-26.4-1.0.0.jar");
        var kvkShader = Path.Combine(shaderParked, "kairavk-26.4.jar");
        var kvkPipelineCache = Path.Combine(configDir, "kaira_vk_pipeline_cache.kfnx4");
        var kvkSubCfg = Path.Combine(kairavkConfigSubdir, "settings.toml");
        var kvkCrashCache = Path.Combine(crashCacheDir, "kaira-fractal-vulkan-26.4-1.0.0.jar.mod_data.json");
        var kvkNativeDll = Path.Combine(nativeTempDir, "kaira_vk_core_fa89613903af17bb.dll");

        // Unrelated files that MUST stay intact
        var keepIris = Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar");
        var keepSodium = Path.Combine(modsDir, "Sodium-Suite-26.4.jar");
        var keepMind = Path.Combine(modsDir, "_oalgomind-1.0.0-mc26.4.jar");
        var keepIrisCfg = Path.Combine(configDir, "iris.properties");
        var keepKairaSchematic1 = Path.Combine(oalgomindSchematics, "kaira_dream_bedroom_7x9.json");
        var keepKairaSchematic2 = Path.Combine(oalgomindSchematics, "kaira_azy_twin_home_7x9.json");
        var keepIrisCrashCache = Path.Combine(crashCacheDir, "iris-neoforge-1.12.5+mc26.4.1.jar.mod_data.json");
        var keepOtherTemp = Path.Combine(unrelatedTempDir, "other.dll");

        foreach (var f in new[] {
            kvkJar, kvkDisabled, kvkPart, kvkPotato, kvkShader, kvkPipelineCache, kvkSubCfg, kvkCrashCache, kvkNativeDll,
            keepIris, keepSodium, keepMind, keepIrisCfg, keepKairaSchematic1, keepKairaSchematic2, keepIrisCrashCache, keepOtherTemp })
        {
            File.WriteAllBytes(f, [1, 2, 3]);
        }

        // Verify read-only files are still removed cleanly.
        File.SetAttributes(kvkJar, FileAttributes.ReadOnly);
        File.SetAttributes(kvkPipelineCache, FileAttributes.ReadOnly);

        var logs = new List<string>();
        var result = DeprecatedModCleanup.PurgeFromGameDirectory(gameDir, logs.Add, _fakeOsTemp);

        Assert.True(result.AnyRemoved);
        Assert.Equal(3, result.RemovedModJars.Count);
        Assert.True(result.RemovedSupportFiles.Count >= 6);
        Assert.Single(logs);

        Assert.False(File.Exists(kvkJar));
        Assert.False(File.Exists(kvkDisabled));
        Assert.False(File.Exists(kvkPart));
        Assert.False(File.Exists(kvkPotato));
        Assert.False(File.Exists(kvkShader));
        Assert.False(File.Exists(kvkPipelineCache));
        Assert.False(Directory.Exists(kairavkConfigSubdir));
        Assert.False(File.Exists(kvkCrashCache));
        Assert.False(File.Exists(kvkNativeDll));
        Assert.False(Directory.Exists(nativeTempDir));

        // Intact checks
        Assert.True(File.Exists(keepIris));
        Assert.True(File.Exists(keepSodium));
        Assert.True(File.Exists(keepMind));
        Assert.True(File.Exists(keepIrisCfg));
        Assert.True(File.Exists(keepKairaSchematic1));
        Assert.True(File.Exists(keepKairaSchematic2));
        Assert.True(File.Exists(keepIrisCrashCache));
        Assert.True(File.Exists(keepOtherTemp));
    }

    [Fact]
    public async Task PackSync_RemovesKairaVkEvenIfStillListedInR2OrPackZip_AndKeepsIrisIntact()
    {
        var paths = CreatePaths();
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        var configDir = Path.Combine(paths.GameDirectory, "config");
        var crashDir = Path.Combine(paths.GameDirectory, "local", "crash_assistant", "mod_data_cache_v5");
        var nativeTempDir = Path.Combine(_fakeOsTemp, "kairavk-native");
        Directory.CreateDirectory(modsDir);
        Directory.CreateDirectory(configDir);
        Directory.CreateDirectory(crashDir);
        Directory.CreateDirectory(nativeTempDir);

        var irisBytes = Encoding.UTF8.GetBytes("iris-jar-payload");
        var kvkBytes = Encoding.UTF8.GetBytes("kairavk-jar-payload");
        await File.WriteAllBytesAsync(Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar"), irisBytes);
        await File.WriteAllBytesAsync(Path.Combine(modsDir, "kaira-fractal-vulkan-26.4-1.0.0.jar"), kvkBytes);
        await File.WriteAllBytesAsync(Path.Combine(configDir, "kaira_vk_pipeline_cache.kfnx4"), [9, 8, 7]);
        await File.WriteAllTextAsync(Path.Combine(crashDir, "kaira-fractal-vulkan-26.4-1.0.0.jar.mod_data.json"), "{}");
        await File.WriteAllBytesAsync(Path.Combine(nativeTempDir, "kaira_vk_core_test.dll"), [4, 5]);
        await File.WriteAllTextAsync(
            Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """
            {
              "Mods": {
                "iris-neoforge-1.12.5+mc26.4.1.jar": "etag-iris",
                "kaira-fractal-vulkan-26.4-1.0.0.jar": "etag-kvk"
              }
            }
            """);

        // Even a stale zip carrying KairaVK files must have them skipped on unpack.
        byte[] packZip;
        using (var ms = new MemoryStream())
        {
            using (var zip = new ZipArchive(ms, ZipArchiveMode.Create, leaveOpen: true))
            {
                using (var w = new StreamWriter(zip.CreateEntry("config/iris.properties").Open()))
                    w.Write("enableShaders=false\n");
                using (var w = new StreamWriter(zip.CreateEntry("config/kaira_vk_pipeline_cache.kfnx4").Open()))
                    w.Write("stale");
                using (var w = new StreamWriter(zip.CreateEntry("mods/kaira-fractal-vulkan-26.4-1.0.0.jar").Open()))
                    w.Write("stale");
            }
            packZip = ms.ToArray();
        }

        var releaseJson = $$"""
            {"tag_name":"v1.0.99","assets":[{"id":99,"name":"modpack.zip","size":{{packZip.Length}},
             "digest":"sha256:{{Convert.ToHexString(SHA256.HashData(packZip))}}",
             "browser_download_url":"https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.99/modpack.zip"}]}
            """;

        var listing = new[]
        {
            Mod("iris-neoforge-1.12.5+mc26.4.1.jar", irisBytes.Length, "etag-iris"),
            Mod("kaira-fractal-vulkan-26.4-1.0.0.jar", kvkBytes.Length, "etag-kvk"),
        };

        var downloadedUrls = new ConcurrentBag<string>();
        using var handler = new StubHandler(req =>
        {
            if (req.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(releaseJson) };
            if (req.RequestUri.Host.Equals("github.com", StringComparison.OrdinalIgnoreCase))
                return new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(packZip) };
            downloadedUrls.Add(req.RequestUri.AbsolutePath);
            return new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(irisBytes) };
        });

        using var sync = new PackSyncService(paths, handler)
        {
            PotatoModeOverride = false,
            TempRootOverride = _fakeOsTemp,
        };
        var result = await sync.SyncAsync(new FixedListingClient(listing), reinstall: false,
            new NullProgress(), CancellationToken.None);

        Assert.DoesNotContain(downloadedUrls, u => u.Contains("kaira-fractal-vulkan", StringComparison.OrdinalIgnoreCase));
        Assert.False(File.Exists(Path.Combine(modsDir, "kaira-fractal-vulkan-26.4-1.0.0.jar")));
        Assert.False(File.Exists(Path.Combine(configDir, "kaira_vk_pipeline_cache.kfnx4")));
        Assert.False(File.Exists(Path.Combine(crashDir, "kaira-fractal-vulkan-26.4-1.0.0.jar.mod_data.json")));
        Assert.False(Directory.Exists(nativeTempDir));
        Assert.True(File.Exists(Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar")));
        Assert.True(File.Exists(Path.Combine(configDir, "iris.properties")));
        Assert.Contains("1 old mod removed", result.Summary);

        var installed = PackSyncService.LoadInstalledMods(paths.GameDirectory);
        Assert.False(installed.ContainsKey("kaira-fractal-vulkan-26.4-1.0.0.jar"));
        Assert.True(installed.ContainsKey("iris-neoforge-1.12.5+mc26.4.1.jar"));

        // Post-sync update diff must report zero changes even though R2 still listed KairaVK.
        var postDiff = ModUpdateService.ComputeDiff(paths.GameDirectory, listing, potatoMode: false);
        Assert.False(postDiff.HasChanges);
        Assert.Empty(postDiff.Added);
        Assert.Empty(postDiff.Removed);
    }

    [Fact]
    public async Task PackSync_PurgesUntrackedKairaVkEvenWhenModSyncPostponed()
    {
        var paths = CreatePaths();
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        var configDir = Path.Combine(paths.GameDirectory, "config");
        Directory.CreateDirectory(modsDir);
        Directory.CreateDirectory(configDir);

        await File.WriteAllBytesAsync(Path.Combine(modsDir, "kaira-fractal-vulkan-26.4-1.0.0.jar"), [1, 2, 3]);
        await File.WriteAllBytesAsync(Path.Combine(configDir, "kaira_vk_pipeline_cache.kfnx4"), [4, 5, 6]);

        using var handler = new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.NotFound));
        using var sync = new PackSyncService(paths, handler)
        {
            PotatoModeOverride = false,
            TempRootOverride = _fakeOsTemp,
        };

        var result = await sync.SyncAsync(new FixedListingClient([]), reinstall: false,
            new NullProgress(), CancellationToken.None, syncMods: false);

        Assert.False(File.Exists(Path.Combine(modsDir, "kaira-fractal-vulkan-26.4-1.0.0.jar")));
        Assert.False(File.Exists(Path.Combine(configDir, "kaira_vk_pipeline_cache.kfnx4")));
        Assert.Contains("1 old mod removed", result.Summary);
    }

    [Fact]
    public void ModUpdateDiff_CustomMods_PotatoRestore_AndPreLaunch_AllBlockAndCleanKairaVk()
    {
        var paths = CreatePaths();
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        var configDir = Path.Combine(paths.GameDirectory, "config");
        var outsideDir = Path.Combine(_tempRoot, "outside");
        Directory.CreateDirectory(modsDir);
        Directory.CreateDirectory(configDir);
        Directory.CreateDirectory(outsideDir);

        // 1. ModUpdateService reports untracked local KairaVK as Removed and never offers remote KairaVK as Added.
        File.WriteAllBytes(Path.Combine(modsDir, "kaira-fractal-vulkan-26.4-1.0.0.jar"), [1, 2, 3]);
        File.WriteAllBytes(Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar"), [4, 5]);
        var remote = new[]
        {
            Mod("iris-neoforge-1.12.5+mc26.4.1.jar", 2, "etag-iris"),
            Mod("kaira-fractal-vulkan-26.4-1.0.0.jar", 3, "etag-kvk"),
            Mod("kairavk-2.0.0.jar", 99, "etag-kvk2"),
        };
        var manifest = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["iris-neoforge-1.12.5+mc26.4.1.jar"] = "etag-iris",
        };
        var diff = ModUpdateService.ComputeDiff(modsDir, manifest, remote, potatoMode: false);
        Assert.True(diff.HasChanges);
        Assert.Empty(diff.Added);
        Assert.Empty(diff.Updated);
        Assert.Equal(["kaira-fractal-vulkan-26.4-1.0.0.jar"], diff.Removed);

        // 2. CustomModsService refuses adding KairaVK jars.
        File.WriteAllText(Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"ReleaseTag":"v1","Mods":{"iris-neoforge-1.12.5+mc26.4.1.jar":"etag-iris"}}""");
        var kvkOutside = Path.Combine(outsideDir, "kaira-fractal-vulkan-26.4-1.0.0.jar");
        using (var zip = ZipFile.Open(kvkOutside, ZipArchiveMode.Create))
        {
            using var w = new StreamWriter(zip.CreateEntry("META-INF/neoforge.mods.toml").Open());
            w.Write("modId=\"kairavk\"\n");
        }
        var addResult = new CustomModsService(paths.GameDirectory).Add([kvkOutside]);
        Assert.Empty(addResult.Added);
        Assert.Single(addResult.Problems);
        Assert.Contains("removed from the pack", addResult.Problems[0], StringComparison.OrdinalIgnoreCase);

        // 3. PotatoMode restore deletes parked KairaVK instead of restoring it, while restoring Sodium.
        var potatoDir = Path.Combine(modsDir, PotatoModeService.DisabledModsFolderName);
        Directory.CreateDirectory(potatoDir);
        File.WriteAllBytes(Path.Combine(potatoDir, "kaira-fractal-vulkan-26.4-1.0.0.jar"), [1, 2]);
        File.WriteAllBytes(Path.Combine(potatoDir, "kairavk-2.0.0.jar"), [1, 2]);
        File.WriteAllBytes(Path.Combine(potatoDir, "Sodium-Suite-26.4.jar"), [3, 4]);
        PotatoModeService.ApplyModsState(modsDir, potatoMode: false);
        Assert.False(File.Exists(Path.Combine(potatoDir, "kaira-fractal-vulkan-26.4-1.0.0.jar")));
        Assert.False(File.Exists(Path.Combine(potatoDir, "kairavk-2.0.0.jar")));
        Assert.False(File.Exists(Path.Combine(modsDir, "kairavk-2.0.0.jar")));
        Assert.True(File.Exists(Path.Combine(modsDir, "Sodium-Suite-26.4.jar")));

        // 4. DiskMaintenanceService.CleanPreLaunch purges KairaVK jar + cache + temp natives.
        var nativeDir = Path.Combine(_fakeOsTemp, "kairavk-native");
        Directory.CreateDirectory(nativeDir);
        File.WriteAllBytes(Path.Combine(configDir, "kaira_vk_pipeline_cache.kfnx4"), [7, 8]);
        File.WriteAllBytes(Path.Combine(nativeDir, "kaira_vk_core_abc.dll"), [9, 10]);
        DiskMaintenanceService.CleanPreLaunch(paths.ClientRoot, paths.GameDirectory, "26.4.0.32-beta", _fakeOsTemp);
        Assert.False(File.Exists(Path.Combine(modsDir, "kaira-fractal-vulkan-26.4-1.0.0.jar")));
        Assert.False(File.Exists(Path.Combine(configDir, "kaira_vk_pipeline_cache.kfnx4")));
        Assert.False(Directory.Exists(nativeDir));
        Assert.True(File.Exists(Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar")));
    }

    private sealed class FixedListingClient(IReadOnlyList<RemoteMod> mods) : IModListingClient
    {
        public Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default) =>
            Task.FromResult(new ModListingFetchResult(mods, "etag-1", NotModified: false));
    }

    private sealed class StubHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct) =>
            Task.FromResult(respond(request));
    }

    private sealed class NullProgress : IProgress<string>
    {
        public void Report(string value) { }
    }
}
