using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class UserSettingsGuardTests : IDisposable
{
    private readonly string _tempRoot;

    public UserSettingsGuardTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-user-settings-tests-" + Guid.NewGuid().ToString("N"));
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

    [Theory]
    [InlineData("options.txt", true)]
    [InlineData("OPTIONS.TXT", true)]
    [InlineData("config/DistantHorizons.toml", true)]
    [InlineData(@"config\DistantHorizons.toml", true)]
    [InlineData("config/sodium-options.json", true)]
    [InlineData("config/sodium-extra-options.json", true)]
    [InlineData("config/iris.properties", true)]
    [InlineData("config/radiante/settings.json", true)]
    [InlineData("config/entity_texture_features.json", true)]
    [InlineData("config/entity_model_features.json", true)]
    [InlineData("config/journeymap-client.toml", true)]
    [InlineData("journeymap/config/6.0/journeymap.core.config", true)]
    [InlineData("config/inventoryprofilesnext/inventoryprofiles.json", true)]
    [InlineData("config/jei/bookmarks.json", true)]
    [InlineData("config/xaerominimap.txt", true)]
    [InlineData("config/sound_physics_remastered/soundphysics.properties", true)]
    [InlineData("config/ambientsounds-client.json", true)]
    [InlineData("config/immediatelyfast.json", true)]
    [InlineData("config/voicechat/voicechat-client.properties", true)]
    [InlineData("config/oalgocraft/ages.json", false)]
    [InlineData("config/modernfix-mixins.properties", false)]
    [InlineData("config/inventoryprofilesnext/integrationHints/oalgocraft.json", false)]
    [InlineData("config/serilum/collective.json", false)]
    [InlineData("kubejs/server_scripts/recipes.js", false)]
    public void IsPreservedUserConfig_ClassifiesPathsAccurately(string path, bool expected)
    {
        Assert.Equal(expected, UserSettingsGuard.IsPreservedUserConfig(path));
    }

    [Fact]
    public async Task PackSync_SeedsFreshDefaults_AndNeverOverwritesOrPrunesExistingUserSettings()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var zipV1 = BuildZip(new Dictionary<string, string>
        {
            ["options.txt"] = "renderDistance:12\n",
            ["config/DistantHorizons.toml"] = "lodChunkRenderDistanceRadius = 64\n",
            ["config/sodium-options.json"] = "{\"quality\": \"default\"}\n",
            ["config/iris.properties"] = "shaderPack=Bliss.zip\n",
            ["config/oalgocraft/ages.json"] = "{\"version\": 1}\n",
        });

        var releaseJsonV1 = BuildReleaseJson("v1.0.22", assetId: 1001, zipV1.Length);
        using (var handler1 = new StubHandler(req => Route(req, releaseJsonV1, zipV1)))
        using (var sync1 = new PackSyncService(paths, handler1) { ProcessorCount = 16 })
        {
            await sync1.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);
        }

        // Fresh install received curated defaults
        Assert.Equal("renderDistance:12\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "options.txt")));
        Assert.Equal("lodChunkRenderDistanceRadius = 64\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "DistantHorizons.toml")));
        Assert.Equal("{\"version\": 1}\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "oalgocraft", "ages.json")));

        // User customizes video, DH, Sodium, and Iris settings
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, "options.txt"), "renderDistance:20\n");
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, "config", "DistantHorizons.toml"), "lodChunkRenderDistanceRadius = 256\n");
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, "config", "sodium-options.json"), "{\"quality\": \"custom\"}\n");
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, "config", "iris.properties"), "shaderPack=Custom.zip\n");

        // Pack updates to v2 (different assetId; modifies defaults AND drops iris.properties from zip)
        var zipV2 = BuildZip(new Dictionary<string, string>
        {
            ["options.txt"] = "renderDistance:8\n",
            ["config/DistantHorizons.toml"] = "lodChunkRenderDistanceRadius = 32\n",
            ["config/sodium-options.json"] = "{\"quality\": \"v2-default\"}\n",
            ["config/oalgocraft/ages.json"] = "{\"version\": 2}\n",
        });
        var releaseJsonV2 = BuildReleaseJson("v1.0.22", assetId: 1002, zipV2.Length);
        using (var handler2 = new StubHandler(req => Route(req, releaseJsonV2, zipV2)))
        using (var sync2 = new PackSyncService(paths, handler2) { ProcessorCount = 16 })
        {
            await sync2.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);
        }

        // All user-customized files preserved intact (never overwritten and never pruned!)
        Assert.Equal("renderDistance:20\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "options.txt")));
        Assert.Equal("lodChunkRenderDistanceRadius = 256\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "DistantHorizons.toml")));
        Assert.Equal("{\"quality\": \"custom\"}\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "sodium-options.json")));
        Assert.Equal("shaderPack=Custom.zip\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "iris.properties")));
        // Non-user pack config updated cleanly to v2
        Assert.Equal("{\"version\": 2}\n", File.ReadAllText(Path.Combine(paths.GameDirectory, "config", "oalgocraft", "ages.json")));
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
