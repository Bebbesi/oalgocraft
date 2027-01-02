using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class DistantHorizonsConfigMigrationTests : IDisposable
{
    private readonly string _tempRoot;

    public DistantHorizonsConfigMigrationTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-dh-migration-tests-" + Guid.NewGuid().ToString("N"));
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

    [Fact]
    public void MigrateContent_FixesStreamingCapsClampsRadiusDisablesDebugWireframe_AndPreservesUserQuality()
    {
        const string input =
            "_version = 6\r\n" +
            "[client]\r\n" +
            "\t[client.advanced.graphics]\r\n" +
            "\t\tenableSsao = true\r\n" +
            "\t\tenableAntiAliasing = true\r\n" +
            "\t\t[client.advanced.graphics.quality]\r\n" +
            "\t\t\t# Player customized quality\r\n" +
            "\t\t\tlodChunkRenderDistanceRadius = 4096 # runaway\r\n" +
            "\t\t\thorizontalQuality = \"EXTREME\"\r\n" +
            "\t\t\tverticalQuality = \"HIGH\"\r\n" +
            "\t\t\tmaxHorizontalResolution = \"BLOCK\"\r\n" +
            "\t\t[client.advanced.debugging.debugWireframe]\r\n" +
            "\t\t\tenableRendering = true\r\n" +
            "[common.multiThreading]\r\n" +
            "\tnumberOfThreads = 12\r\n" +
            "[server]\r\n" +
            "\tlevelKeyPrefix = \"v6\"\r\n" +
            "\tgenerationRequestRateLimit = 8\r\n" +
            "\tmaxGenerationRequestDistance = 64\r\n" +
            "\trealTimeUpdateDistanceRadiusInChunks = 20\r\n" +
            "\tsyncOnLoadRateLimit = 12\r\n" +
            "\tmaxSyncOnLoadRequestDistance = 64\r\n" +
            "\tplayerBandwidthLimit = 1000\r\n" +
            "\tglobalBandwidthLimit = 10000\r\n" +
            "\tenableAdaptiveTransferSpeed = true\r\n";

        var (first, changedFirst) = DistantHorizonsConfigMigration.MigrateContent(input);
        Assert.True(changedFirst);

        // Broken streaming limits & runaway/debug overrides fixed
        Assert.Contains("lodChunkRenderDistanceRadius = 384 # runaway\r\n", first);
        Assert.Contains("enableRendering = false\r\n", first);
        Assert.Contains("generationRequestRateLimit = 20\r\n", first);
        Assert.Contains("maxGenerationRequestDistance = 384\r\n", first);
        Assert.Contains("realTimeUpdateDistanceRadiusInChunks = 64\r\n", first);
        Assert.Contains("syncOnLoadRateLimit = 48\r\n", first);
        Assert.Contains("maxSyncOnLoadRequestDistance = 1024\r\n", first);
        Assert.Contains("playerBandwidthLimit = 8000\r\n", first);
        Assert.Contains("enableAdaptiveTransferSpeed = false\r\n", first);

        // User quality settings, comments, and CRLF line endings preserved intact
        Assert.Contains("# Player customized quality\r\n", first);
        Assert.Contains("enableSsao = true\r\n", first);
        Assert.Contains("enableAntiAliasing = true\r\n", first);
        Assert.Contains("horizontalQuality = \"EXTREME\"\r\n", first);
        Assert.Contains("verticalQuality = \"HIGH\"\r\n", first);
        Assert.Contains("maxHorizontalResolution = \"BLOCK\"\r\n", first);
        Assert.Contains("numberOfThreads = 12\r\n", first);
        Assert.Contains("levelKeyPrefix = \"v6\"\r\n", first);
        Assert.Contains("globalBandwidthLimit = 10000\r\n", first);

        // Idempotent: second pass reports zero changes and identical text
        var (second, changedSecond) = DistantHorizonsConfigMigration.MigrateContent(first);
        Assert.False(changedSecond);
        Assert.Equal(first, second);
    }

    [Fact]
    public void MigrateContent_DoesNotLowerHigherLimitsOrUnlimitedZero_AndRespectsSections()
    {
        const string input =
            "[client.advanced.graphics.quality]\n" +
            "\tlodChunkRenderDistanceRadius = 512\n" +
            "\tenableRendering = true\n" +
            "[client.advanced.debugging.debugWireframe]\n" +
            "\tenableRendering = false\n" +
            "[server]\n" +
            "\tgenerationRequestRateLimit = 80\n" +
            "\tmaxGenerationRequestDistance = 512\n" +
            "\trealTimeUpdateDistanceRadiusInChunks = 96\n" +
            "\tsyncOnLoadRateLimit = 100\n" +
            "\tmaxSyncOnLoadRequestDistance = 2048\n" +
            "\tplayerBandwidthLimit = 0\n" +
            "\tenableAdaptiveTransferSpeed = false\n";

        var (output, changed) = DistantHorizonsConfigMigration.MigrateContent(input);
        Assert.False(changed);
        Assert.Equal(input, output);
    }

    [Fact]
    public void MigrateFile_UpdatesOnlyWhenNeeded_AndHandlesMissingFile()
    {
        var missingPath = Path.Combine(_tempRoot, "missing.toml");
        Assert.False(DistantHorizonsConfigMigration.MigrateFile(missingPath));

        var dhPath = Path.Combine(_tempRoot, "DistantHorizons.toml");
        File.WriteAllText(dhPath,
            "[server]\n\tenableAdaptiveTransferSpeed = true\n\tplayerBandwidthLimit = 4000\n",
            new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));

        Assert.True(DistantHorizonsConfigMigration.MigrateFile(dhPath));
        var migrated = File.ReadAllText(dhPath);
        Assert.Contains("enableAdaptiveTransferSpeed = false", migrated);
        Assert.Contains("playerBandwidthLimit = 8000", migrated);
        Assert.False(File.Exists(dhPath + ".tmp"));

        Assert.False(DistantHorizonsConfigMigration.MigrateFile(dhPath));
    }

    [Fact]
    public void MigrateContent_RaisesLowGlobalBandwidthAndDisablesAutoUpdater_WhilePreservingZeroAndUnrelatedSections()
    {
        const string input =
            "[client.advanced.autoUpdater]\n" +
            "\tenableAutoUpdater = true\n" +
            "\tenableSilentUpdates = true\n" +
            "[client.advanced.graphics.quality]\n" +
            "\tenableAutoUpdater = true\n" +
            "[server]\n" +
            "\tglobalBandwidthLimit = 1000\n" +
            "\tplayerBandwidthLimit = 0\n";

        var (updated, changed) = DistantHorizonsConfigMigration.MigrateContent(input);
        Assert.True(changed);
        Assert.Contains("[client.advanced.autoUpdater]\n\tenableAutoUpdater = false\n\tenableSilentUpdates = false\n", updated);
        Assert.Contains("[client.advanced.graphics.quality]\n\tenableAutoUpdater = true\n", updated);
        Assert.Contains("\tglobalBandwidthLimit = 8000\n", updated);
        Assert.Contains("\tplayerBandwidthLimit = 0\n", updated);

        var (second, changedSecond) = DistantHorizonsConfigMigration.MigrateContent(updated);
        Assert.False(changedSecond);
        Assert.Equal(updated, second);

        const string zeroGlobal = "[server]\n\tglobalBandwidthLimit = 0\n";
        var (zeroOut, zeroChanged) = DistantHorizonsConfigMigration.MigrateContent(zeroGlobal);
        Assert.False(zeroChanged);
        Assert.Equal(zeroGlobal, zeroOut);
    }

    [Fact]
    public async Task PackSync_MigratesExistingDistantHorizonsToml_OnPackUpdate_AndSyncsSeedGen()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var configDir = Path.Combine(paths.GameDirectory, "config");
        Directory.CreateDirectory(configDir);
        var dhPath = Path.Combine(configDir, "DistantHorizons.toml");
        await File.WriteAllTextAsync(dhPath,
            "[client.advanced.graphics]\n" +
            "\tenableSsao = true\n" +
            "[client.advanced.graphics.quality]\n" +
            "\tlodChunkRenderDistanceRadius = 4096\n" +
            "\thorizontalQuality = \"EXTREME\"\n" +
            "[client.advanced.debugging.debugWireframe]\n" +
            "\tenableRendering = true\n" +
            "[server]\n" +
            "\tgenerationRequestRateLimit = 8\n" +
            "\tsyncOnLoadRateLimit = 12\n" +
            "\tmaxGenerationRequestDistance = 64\n" +
            "\tmaxSyncOnLoadRequestDistance = 64\n" +
            "\trealTimeUpdateDistanceRadiusInChunks = 20\n" +
            "\tplayerBandwidthLimit = 1000\n" +
            "\tenableAdaptiveTransferSpeed = true\n");

        var zipBytes = BuildZip(new Dictionary<string, string>
        {
            ["config/DistantHorizons.toml"] = "[server]\n\tgenerationRequestRateLimit = 80\n",
            ["config/seedgen.json"] = "{\"enabled\":false,\"shareSeedWithClients\":false,\"serverGeneration\":false}\n",
        });
        var releaseJson = JsonSerializer.Serialize(new
        {
            tag_name = "v1.0.23",
            assets = new[]
            {
                new
                {
                    id = 5001L,
                    name = "modpack.zip",
                    size = (long)zipBytes.Length,
                    browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.23/modpack.zip"
                }
            }
        });

        using (var handler = new StubHandler(req => Route(req, releaseJson, zipBytes)))
        using (var sync = new PackSyncService(paths, handler) { ProcessorCount = 16, ConfiguredMemoryGbOverride = 12, PotatoModeOverride = false })
        {
            await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);
        }

        // DH file was migrated, not overwritten (user quality preserved!)
        var dhAfter = File.ReadAllText(dhPath);
        Assert.Contains("enableSsao = true", dhAfter);
        Assert.Contains("horizontalQuality = \"EXTREME\"", dhAfter);
        Assert.Contains("lodChunkRenderDistanceRadius = 384", dhAfter);
        Assert.Contains("enableRendering = false", dhAfter);
        Assert.Contains("generationRequestRateLimit = 20", dhAfter);
        Assert.Contains("syncOnLoadRateLimit = 48", dhAfter);
        Assert.Contains("maxGenerationRequestDistance = 384", dhAfter);
        Assert.Contains("maxSyncOnLoadRequestDistance = 1024", dhAfter);
        Assert.Contains("realTimeUpdateDistanceRadiusInChunks = 64", dhAfter);
        Assert.Contains("playerBandwidthLimit = 8000", dhAfter);
        Assert.Contains("enableAdaptiveTransferSpeed = false", dhAfter);

        // seedgen.json is NOT in UserSettingsGuard, so pack default synced cleanly
        Assert.False(UserSettingsGuard.IsPreservedUserConfig("config/seedgen.json"));
        Assert.Equal("{\"enabled\":false,\"shareSeedWithClients\":false,\"serverGeneration\":false}\n",
            File.ReadAllText(Path.Combine(configDir, "seedgen.json")));
    }

    [Fact]
    public async Task PackSync_MigratesExistingDistantHorizonsToml_WhenReleaseTagUnchanged()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var configDir = Path.Combine(paths.GameDirectory, "config");
        Directory.CreateDirectory(configDir);
        await File.WriteAllTextAsync(
            Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"ReleaseTag":"v1.0.23","ReleaseAssetId":5001,"ReleaseFiles":[],"Mods":{}}""");

        var dhPath = Path.Combine(configDir, "DistantHorizons.toml");
        await File.WriteAllTextAsync(dhPath,
            "[client.advanced.graphics.quality]\n" +
            "\tlodChunkRenderDistanceRadius = 2048\n" +
            "[server]\n" +
            "\tenableAdaptiveTransferSpeed = true\n" +
            "\tplayerBandwidthLimit = 1000\n");

        var releaseJson = JsonSerializer.Serialize(new
        {
            tag_name = "v1.0.23",
            assets = new[]
            {
                new
                {
                    id = 5001L,
                    name = "modpack.zip",
                    size = 10L,
                    browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.23/modpack.zip"
                }
            }
        });

        using var handler = new StubHandler(req =>
        {
            if (req.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
            {
                return new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(releaseJson, Encoding.UTF8, "application/json")
                };
            }
            throw new InvalidOperationException("modpack.zip should not be downloaded when release tag/asset unchanged.");
        });
        using var sync = new PackSyncService(paths, handler) { ProcessorCount = 16, ConfiguredMemoryGbOverride = 12, PotatoModeOverride = false };
        await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);

        var dhAfter = File.ReadAllText(dhPath);
        Assert.Contains("lodChunkRenderDistanceRadius = 384", dhAfter);
        Assert.Contains("enableAdaptiveTransferSpeed = false", dhAfter);
        Assert.Contains("playerBandwidthLimit = 8000", dhAfter);
    }

    [Fact]
    public void MigrateContent_DisablesLogGarbageCollectorWarning_OnlyInLoggingWarningSection()
    {
        const string input =
            "[common.logging.warning]\n" +
            "\tlogGarbageCollectorWarning = true\n" +
            "[client.advanced.graphics.quality]\n" +
            "\tlogGarbageCollectorWarning = true\n";

        var (updated, changed) = DistantHorizonsConfigMigration.MigrateContent(input);
        Assert.True(changed);
        Assert.Contains("[common.logging.warning]\n\tlogGarbageCollectorWarning = false\n", updated);
        Assert.Contains("[client.advanced.graphics.quality]\n\tlogGarbageCollectorWarning = true\n", updated);
        Assert.False(DistantHorizonsConfigMigration.MigrateContent(updated).Changed);
    }

    [Theory]
    [InlineData(4)]
    [InlineData(5)]
    [InlineData(6)]
    public void MigrateContent_LowHeapGuard_ClampsHeavyQualityRadiusAndThreads_AndIsIdempotent(int memoryGb)
    {
        const string heavyDefaults =
            "[client.advanced.graphics.quality]\r\n" +
            "\tlodChunkRenderDistanceRadius = 192\r\n" +
            "\thorizontalQuality = \"HIGH\"\r\n" +
            "\tverticalQuality = \"EXTREME\"\r\n" +
            "\tmaxHorizontalResolution = \"BLOCK\"\r\n" +
            "[common.multiThreading]\r\n" +
            "\tnumberOfThreads = 3\r\n" +
            "\tthreadRunTimeRatio = \"0.6\"\r\n" +
            "[common.logging.warning]\r\n" +
            "\tlogGarbageCollectorWarning = true\r\n";

        var (clamped, changed) = DistantHorizonsConfigMigration.MigrateContent(heavyDefaults, configuredMemoryGb: memoryGb);
        Assert.True(changed);
        Assert.Contains("lodChunkRenderDistanceRadius = 128\r\n", clamped);
        Assert.Contains("horizontalQuality = \"MEDIUM\"\r\n", clamped);
        Assert.Contains("verticalQuality = \"MEDIUM\"\r\n", clamped);
        Assert.Contains("maxHorizontalResolution = \"TWO_BLOCKS\"\r\n", clamped);
        Assert.Contains("numberOfThreads = 2\r\n", clamped);
        Assert.Contains("threadRunTimeRatio = \"0.35\"\r\n", clamped);
        Assert.Contains("logGarbageCollectorWarning = false\r\n", clamped);

        var (second, changedSecond) = DistantHorizonsConfigMigration.MigrateContent(clamped, configuredMemoryGb: memoryGb);
        Assert.False(changedSecond);
        Assert.Equal(clamped, second);
    }

    [Fact]
    public void MigrateContent_LowHeapGuard_PreservesAlreadyLowerSettings_AndHighHeapPreservesUserQuality()
    {
        const string alreadyLight =
            "[client.advanced.graphics.quality]\n" +
            "\tlodChunkRenderDistanceRadius = 96\n" +
            "\thorizontalQuality = \"LOW\"\n" +
            "\tverticalQuality = \"HEIGHT_MAP\"\n" +
            "\tmaxHorizontalResolution = \"CHUNK\"\n" +
            "[common.multiThreading]\n" +
            "\tnumberOfThreads = 1\n" +
            "\tthreadRunTimeRatio = \"0.25\"\n";

        var (lightOut, lightChanged) = DistantHorizonsConfigMigration.MigrateContent(alreadyLight, configuredMemoryGb: 5);
        Assert.False(lightChanged);
        Assert.Equal(alreadyLight, lightOut);

        const string highQuality =
            "[client.advanced.graphics.quality]\n" +
            "\tlodChunkRenderDistanceRadius = 192\n" +
            "\thorizontalQuality = \"HIGH\"\n" +
            "\tverticalQuality = \"HIGH\"\n" +
            "\tmaxHorizontalResolution = \"BLOCK\"\n" +
            "[common.multiThreading]\n" +
            "\tnumberOfThreads = 3\n" +
            "\tthreadRunTimeRatio = \"0.6\"\n";

        var (highOut, highChanged) = DistantHorizonsConfigMigration.MigrateContent(highQuality, configuredMemoryGb: 8);
        Assert.False(highChanged);
        Assert.Equal(highQuality, highOut);
    }

    [Fact]
    public async Task PackSync_LowHeapClient_ClampsExistingDistantHorizonsToml()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var configDir = Path.Combine(paths.GameDirectory, "config");
        Directory.CreateDirectory(configDir);
        await File.WriteAllTextAsync(
            Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"ReleaseTag":"v1.0.85","ReleaseAssetId":8501,"ReleaseFiles":[],"Mods":{}}""");

        var dhPath = Path.Combine(configDir, "DistantHorizons.toml");
        await File.WriteAllTextAsync(dhPath,
            "[client.advanced.graphics.quality]\n" +
            "\tlodChunkRenderDistanceRadius = 192\n" +
            "\thorizontalQuality = \"HIGH\"\n" +
            "\tverticalQuality = \"HIGH\"\n" +
            "\tmaxHorizontalResolution = \"BLOCK\"\n" +
            "[common.multiThreading]\n" +
            "\tnumberOfThreads = 3\n" +
            "\tthreadRunTimeRatio = \"0.6\"\n" +
            "[common.logging.warning]\n" +
            "\tlogGarbageCollectorWarning = true\n");

        var releaseJson = JsonSerializer.Serialize(new
        {
            tag_name = "v1.0.85",
            assets = new[]
            {
                new
                {
                    id = 8501L,
                    name = "modpack.zip",
                    size = 10L,
                    browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.85/modpack.zip"
                }
            }
        });

        using var handler = new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(releaseJson, Encoding.UTF8, "application/json")
        });
        using var sync = new PackSyncService(paths, handler)
        {
            ProcessorCount = 16,
            ConfiguredMemoryGbOverride = 5,
            PotatoModeOverride = false
        };
        await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);

        var dhAfter = File.ReadAllText(dhPath);
        Assert.Contains("lodChunkRenderDistanceRadius = 128", dhAfter);
        Assert.Contains("horizontalQuality = \"MEDIUM\"", dhAfter);
        Assert.Contains("verticalQuality = \"MEDIUM\"", dhAfter);
        Assert.Contains("maxHorizontalResolution = \"TWO_BLOCKS\"", dhAfter);
        Assert.Contains("numberOfThreads = 2", dhAfter);
        Assert.Contains("threadRunTimeRatio = \"0.35\"", dhAfter);
        Assert.Contains("logGarbageCollectorWarning = false", dhAfter);
    }

    private static byte[] BuildZip(Dictionary<string, string> entries)
    {
        using var ms = new MemoryStream();
        using (var zip = new ZipArchive(ms, ZipArchiveMode.Create, leaveOpen: true))
        {
            foreach (var (name, content) in entries)
            {
                var entry = zip.CreateEntry(name);
                using var w = new StreamWriter(entry.Open(), new UTF8Encoding(false));
                w.Write(content);
            }
        }
        return ms.ToArray();
    }

    private static HttpResponseMessage Route(HttpRequestMessage req, string releaseJson, byte[] zipBytes)
    {
        if (req.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
        {
            return new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(releaseJson, Encoding.UTF8, "application/json")
            };
        }
        return new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new ByteArrayContent(zipBytes)
        };
    }

    private sealed class EmptyListingClient : IModListingClient
    {
        public Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default) =>
            Task.FromResult(new ModListingFetchResult([], "etag-empty", NotModified: false));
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
