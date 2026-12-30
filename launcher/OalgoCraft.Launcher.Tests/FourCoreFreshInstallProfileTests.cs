using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class FourCoreFreshInstallProfileTests : IDisposable
{
    private readonly string _tempRoot;

    public FourCoreFreshInstallProfileTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-4core-profile-tests-" + Guid.NewGuid().ToString("N"));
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
    public void ApplyFourCoreFreshInstallProfile_EmptyDirOn8Threads_SeedsAllThreeConfigs()
    {
        ClientSetupService.ApplyFourCoreFreshInstallProfile(_tempRoot, processorCount: 8);

        var sodiumNode = JsonNode.Parse(File.ReadAllText(Path.Combine(_tempRoot, "config", "sodium-options.json")))!.AsObject();
        var perf = sodiumNode["performance"]!.AsObject();
        Assert.Equal(2, perf["chunk_builder_threads"]!.GetValue<int>());
        Assert.Equal("ONE_FRAME", perf["chunk_build_defer_mode"]!.GetValue<string>());

        var dhText = File.ReadAllText(Path.Combine(_tempRoot, "config", "DistantHorizons.toml"));
        Assert.Contains("lodChunkRenderDistanceRadius = 96", dhText);
        Assert.Contains("horizontalQuality = \"MEDIUM\"", dhText);
        Assert.Contains("verticalQuality = \"MEDIUM\"", dhText);
        Assert.Contains("maxHorizontalResolution = \"TWO_BLOCKS\"", dhText);
        Assert.Contains("enableSsao = false", dhText);
        Assert.Contains("enableAntiAliasing = false", dhText);
        Assert.Contains("enableAutoUpdater = false", dhText);
        Assert.Contains("enableSilentUpdates = false", dhText);
        Assert.Contains("generatorPlan = \"CHUNKS_ONLY\"", dhText);
        Assert.Contains("numberOfThreads = 2", dhText);
        Assert.Contains("threadRunTimeRatio = \"0.35\"", dhText);
        Assert.Contains("chunkGeneratorMode = \"PRE_EXISTING_ONLY\"", dhText);
        Assert.Contains("playerBandwidthLimit = 25000", dhText);
        Assert.Contains("globalBandwidthLimit = 60000", dhText);
        Assert.Contains("enableAdaptiveTransferSpeed = false", dhText);

        var optionsLines = File.ReadAllLines(Path.Combine(_tempRoot, "options.txt"));
        Assert.Contains("renderDistance:8", optionsLines);
        Assert.Contains("simulationDistance:6", optionsLines);
        Assert.Contains("entityDistanceScaling:0.75", optionsLines);
        Assert.Contains("biomeBlendRadius:1", optionsLines);
        Assert.Contains("mipmapLevels:2", optionsLines);
    }

    [Fact]
    public void ApplyFourCoreFreshInstallProfile_HighCoreHost_DoesNothing()
    {
        ClientSetupService.ApplyFourCoreFreshInstallProfile(_tempRoot, processorCount: 16);

        Assert.False(File.Exists(Path.Combine(_tempRoot, "config", "sodium-options.json")));
        Assert.False(File.Exists(Path.Combine(_tempRoot, "config", "DistantHorizons.toml")));
        Assert.False(File.Exists(Path.Combine(_tempRoot, "options.txt")));
    }

    [Fact]
    public void ApplyFourCoreFreshInstallProfile_NeverOverwritesExistingUserFiles()
    {
        var configDir = Path.Combine(_tempRoot, "config");
        Directory.CreateDirectory(configDir);

        const string customSodium = "{\"performance\":{\"chunk_builder_threads\":6}}\n";
        const string customDh = "lodChunkRenderDistanceRadius = 256\nnumberOfThreads = 4\n";
        const string customOptions = "renderDistance:24\nsimulationDistance:12\n";

        var sodiumPath = Path.Combine(configDir, "sodium-options.json");
        var dhPath = Path.Combine(configDir, "DistantHorizons.toml");
        var optionsPath = Path.Combine(_tempRoot, "options.txt");

        File.WriteAllText(sodiumPath, customSodium);
        File.WriteAllText(dhPath, customDh);
        File.WriteAllText(optionsPath, customOptions);

        ClientSetupService.ApplyFourCoreFreshInstallProfile(_tempRoot, processorCount: 8);

        Assert.Equal(customSodium, File.ReadAllText(sodiumPath));
        Assert.Equal(customDh, File.ReadAllText(dhPath));
        Assert.Equal(customOptions, File.ReadAllText(optionsPath));
    }

    [Fact]
    public async Task PackSync_FreshInstallOn4CoreHost_TunesFreshPackConfigsAndPreservesUserEditsOnUpdate()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var zipV1 = BuildZip(new Dictionary<string, string>
        {
            ["config/sodium-options.json"] = """
                {
                  "performance": {
                    "chunk_builder_threads": 0,
                    "chunk_build_defer_mode": "ALWAYS",
                    "use_no_error_g_l_context": true
                  }
                }
                """,
            ["config/DistantHorizons.toml"] = """
                _version = 6
                [client.advanced.graphics.quality]
                				lodChunkRenderDistanceRadius = 192
                				horizontalQuality = "HIGH"
                verticalQuality = "HIGH"
                				maxHorizontalResolution = "BLOCK"
                				enableSsao = false
                [common.worldGenerator]
                		chunkGeneratorMode = "INTERNAL_SERVER"
                [common.multiThreading]
                		numberOfThreads = 4
                		threadRunTimeRatio = "0.75"
                """,
            ["config/defaultoptions/options.txt"] =
                "renderDistance:12\nsimulationDistance:8\nentityDistanceScaling:0.85\ndarkMojangStudiosBackground:true\nmipmapLevels:4\n",
        });

        var releaseJsonV1 = BuildReleaseJson("v1.0.22", assetId: 2001, zipV1.Length);
        using (var handler1 = new StubHandler(req => Route(req, releaseJsonV1, zipV1)))
        using (var sync1 = new PackSyncService(paths, handler1) { ProcessorCount = 8 })
        {
            await sync1.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);
        }

        // Fresh 4-core install tuned sodium-options.json while preserving pack keys
        var sodiumNode = JsonNode.Parse(File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "sodium-options.json")))!.AsObject();
        var perf = sodiumNode["performance"]!.AsObject();
        Assert.Equal(2, perf["chunk_builder_threads"]!.GetValue<int>());
        Assert.Equal("ONE_FRAME", perf["chunk_build_defer_mode"]!.GetValue<string>());
        Assert.True(perf["use_no_error_g_l_context"]!.GetValue<bool>());

        // Fresh 4-core install tuned DistantHorizons.toml while preserving other keys
        var dhText = File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "DistantHorizons.toml"));
        Assert.Contains("lodChunkRenderDistanceRadius = 96", dhText);
        Assert.Contains("horizontalQuality = \"MEDIUM\"", dhText);
        Assert.Contains("verticalQuality = \"MEDIUM\"", dhText);
        Assert.Contains("maxHorizontalResolution = \"TWO_BLOCKS\"", dhText);
        Assert.Contains("numberOfThreads = 2", dhText);
        Assert.Contains("threadRunTimeRatio = \"0.35\"", dhText);
        Assert.Contains("chunkGeneratorMode = \"PRE_EXISTING_ONLY\"", dhText);
        Assert.Contains("enableSsao = false", dhText);

        // Fresh 4-core install seeded options.txt from defaultoptions with 4-core overrides
        var optionsLines = File.ReadAllLines(Path.Combine(paths.GameDirectory, "options.txt"));
        Assert.Contains("renderDistance:8", optionsLines);
        Assert.Contains("simulationDistance:6", optionsLines);
        Assert.Contains("entityDistanceScaling:0.75", optionsLines);
        Assert.Contains("biomeBlendRadius:1", optionsLines);
        Assert.Contains("mipmapLevels:2", optionsLines);
        Assert.Contains("darkMojangStudiosBackground:true", optionsLines);

        // User customizes settings; subsequent pack update must NEVER overwrite them
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, "options.txt"), "renderDistance:16\n");
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, "config", "DistantHorizons.toml"), "lodChunkRenderDistanceRadius = 128\n");
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, "config", "sodium-options.json"), "{\"performance\":{\"chunk_builder_threads\":4}}\n");

        var releaseJsonV2 = BuildReleaseJson("v1.0.22", assetId: 2002, zipV1.Length);
        using (var handler2 = new StubHandler(req => Route(req, releaseJsonV2, zipV1)))
        using (var sync2 = new PackSyncService(paths, handler2) { ProcessorCount = 8 })
        {
            await sync2.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);
        }

        Assert.Equal("renderDistance:16\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "options.txt")));
        Assert.Equal("lodChunkRenderDistanceRadius = 128\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "DistantHorizons.toml")));
        Assert.Equal("{\"performance\":{\"chunk_builder_threads\":4}}\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "sodium-options.json")));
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

    private static string BuildReleaseJson(string tag, long assetId, long size) =>
        JsonSerializer.Serialize(new
        {
            tag_name = tag,
            assets = new[]
            {
                new
                {
                    id = assetId,
                    name = "modpack.zip",
                    size,
                    browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.22/modpack.zip"
                }
            }
        });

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
