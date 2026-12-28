using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class OptionsTxtMigrationTests : IDisposable
{
    private readonly string _tempRoot;

    public OptionsTxtMigrationTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-options-migration-tests-" + Guid.NewGuid().ToString("N"));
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
    public void MigrateContent_EmptyResourcePacksAndMissingCutoutLeaves_EnablesBundledPacksAndPreservesKeybinds()
    {
        const string input =
            "version:4325\r\n" +
            "renderDistance:12\r\n" +
            "resourcePacks:[]\r\n" +
            "key_key.jump:key.keyboard.space\r\n" +
            "key_key.voice_chat:key.keyboard.v\r\n";

        var (first, changedFirst) = OptionsTxtMigration.MigrateContent(input);
        Assert.True(changedFirst);
        Assert.Contains("resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\r\n", first);
        Assert.Contains("cutoutLeaves:true\r\n", first);
        Assert.Contains("renderDistance:12\r\n", first);
        Assert.Contains("key_key.jump:key.keyboard.space\r\n", first);
        Assert.Contains("key_key.voice_chat:key.keyboard.v\r\n", first);

        // Idempotent: second pass reports zero changes and identical text.
        var (second, changedSecond) = OptionsTxtMigration.MigrateContent(first);
        Assert.False(changedSecond);
        Assert.Equal(first, second);
    }

    [Fact]
    public void MigrateContent_PreservesUserResourcePacksAndPriorityOrder()
    {
        const string input =
            "resourcePacks:[\"vanilla\",\"mod_resources\",\"file/MyCustomPack.zip\"]\n" +
            "cutoutLeaves:false\n" +
            "lang:it_it\n";

        var (updated, changed) = OptionsTxtMigration.MigrateContent(input);
        Assert.True(changed);
        Assert.Contains("resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\",\"file/MyCustomPack.zip\"]\n", updated);
        Assert.Contains("cutoutLeaves:true\n", updated);
        Assert.Contains("lang:it_it\n", updated);

        var (second, changedSecond) = OptionsTxtMigration.MigrateContent(updated);
        Assert.False(changedSecond);
        Assert.Equal(updated, second);
    }

    [Fact]
    public void MigrateContent_InsertsBetterLeavesBeforeExistingOalgoCraftUi()
    {
        const string input =
            "resourcePacks:[\"vanilla\",\"mod_resources\",\"file/OalgoCraft-UI\"]\n" +
            "cutoutLeaves:true\n";

        var (updated, changed) = OptionsTxtMigration.MigrateContent(input);
        Assert.True(changed);
        Assert.Equal(
            "resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\n" +
            "cutoutLeaves:true\n",
            updated);
    }

    [Fact]
    public void MigrateContent_InsertsOalgoCraftUiAfterExistingBetterLeaves()
    {
        const string input =
            "resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/UserTop.zip\"]\n" +
            "cutoutLeaves:true\n";

        var (updated, changed) = OptionsTxtMigration.MigrateContent(input);
        Assert.True(changed);
        Assert.Equal(
            "resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\",\"file/UserTop.zip\"]\n" +
            "cutoutLeaves:true\n",
            updated);
    }

    [Fact]
    public void MigrateContent_HandlesMissingResourcePacksLine_AndNoTrailingNewline()
    {
        const string input = "renderDistance:10";

        var (updated, changed) = OptionsTxtMigration.MigrateContent(input);
        Assert.True(changed);
        Assert.Equal(
            "renderDistance:10\n" +
            "resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\n" +
            "cutoutLeaves:true\n",
            updated);
    }

    [Fact]
    public void MigrateContent_MalformedResourcePacksJson_IsLeftUntouchedWhileSettingCutoutLeaves()
    {
        const string input =
            "resourcePacks:[not-valid-json\n" +
            "cutoutLeaves:false\n";

        var (updated, changed) = OptionsTxtMigration.MigrateContent(input);
        Assert.True(changed);
        Assert.Equal(
            "resourcePacks:[not-valid-json\n" +
            "cutoutLeaves:true\n",
            updated);

        var (second, changedSecond) = OptionsTxtMigration.MigrateContent(updated);
        Assert.False(changedSecond);
        Assert.Equal(updated, second);
    }

    [Fact]
    public void MigrateContent_EmptyRequiredPackIds_DoesNotAddResourcePacksButSetsCutoutLeaves()
    {
        const string input = "renderDistance:8\n";
        var (updated, changed) = OptionsTxtMigration.MigrateContent(input, []);
        Assert.True(changed);
        Assert.Equal("renderDistance:8\ncutoutLeaves:true\n", updated);
    }

    [Fact]
    public void GetAvailablePackIds_DetectsFoldersAndZips_AndIgnoresMissingPacks()
    {
        var rpDir = Path.Combine(_tempRoot, "resourcepacks");
        Assert.Empty(OptionsTxtMigration.GetAvailablePackIds(_tempRoot));

        Directory.CreateDirectory(Path.Combine(rpDir, "Better-Leaves"));
        File.WriteAllText(Path.Combine(rpDir, "OalgoCraft-UI.zip"), "");

        var found = OptionsTxtMigration.GetAvailablePackIds(_tempRoot);
        Assert.Equal(["file/Better-Leaves", "file/OalgoCraft-UI.zip"], found);
    }

    [Fact]
    public void MigrateFile_WritesUtf8WithoutBom_HandlesMissingFile_AndReportsSuccess()
    {
        var missingPath = Path.Combine(_tempRoot, "missing.txt");
        Assert.False(OptionsTxtMigration.MigrateFile(missingPath, OptionsTxtMigration.DefaultPackIds, out var missingSucceeded));
        Assert.False(missingSucceeded);

        var optionsPath = Path.Combine(_tempRoot, "options.txt");
        File.WriteAllText(optionsPath, "resourcePacks:[]\n", new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));

        Assert.True(OptionsTxtMigration.MigrateFile(optionsPath, OptionsTxtMigration.DefaultPackIds, out var firstSucceeded));
        Assert.True(firstSucceeded);
        Assert.False(File.Exists(optionsPath + ".tmp"));

        var bytes = File.ReadAllBytes(optionsPath);
        Assert.False(bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF);
        var text = Encoding.UTF8.GetString(bytes);
        Assert.Contains("resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\n", text);
        Assert.Contains("cutoutLeaves:true\n", text);

        // Second call makes no change, but still reports succeeded=true.
        Assert.False(OptionsTxtMigration.MigrateFile(optionsPath, OptionsTxtMigration.DefaultPackIds, out var secondSucceeded));
        Assert.True(secondSucceeded);
    }

    [Fact]
    public async Task PackSync_MigratesExistingOptionsOnce_EvenWhenReleaseUnchanged_ThenRespectsUserDisabling()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        Directory.CreateDirectory(Path.Combine(paths.GameDirectory, "resourcepacks", "Better-Leaves"));
        Directory.CreateDirectory(Path.Combine(paths.GameDirectory, "resourcepacks", "OalgoCraft-UI"));
        await File.WriteAllTextAsync(
            Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"ReleaseTag":"v1.0.26","ReleaseAssetId":6001,"ReleaseFiles":[],"Mods":{}}""");

        var optionsPath = Path.Combine(paths.GameDirectory, "options.txt");
        await File.WriteAllTextAsync(optionsPath,
            "renderDistance:14\nresourcePacks:[]\nkey_key.attack:key.mouse.left\n",
            new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));

        var releaseJson = JsonSerializer.Serialize(new
        {
            tag_name = "v1.0.26",
            assets = new[]
            {
                new
                {
                    id = 6001L,
                    name = "modpack.zip",
                    size = 10L,
                    browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.26/modpack.zip"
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
            throw new InvalidOperationException("modpack.zip should not be downloaded when release is unchanged.");
        });

        using var sync = new PackSyncService(paths, handler) { ProcessorCount = 16 };
        await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);

        var migrated = await File.ReadAllTextAsync(optionsPath);
        Assert.Contains("resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\n", migrated);
        Assert.Contains("cutoutLeaves:true\n", migrated);
        Assert.Contains("renderDistance:14\n", migrated);
        Assert.Contains("key_key.attack:key.mouse.left\n", migrated);

        // User intentionally disables Better-Leaves and cutoutLeaves after migration.
        const string userOverride = "renderDistance:14\nresourcePacks:[\"vanilla\",\"mod_resources\"]\ncutoutLeaves:false\n";
        await File.WriteAllTextAsync(optionsPath, userOverride, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));

        await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);
        Assert.Equal(userOverride, await File.ReadAllTextAsync(optionsPath));
    }

    [Fact]
    public async Task PackSync_FreshHighCoreInstall_DoesNotPrematurelyCreateOptionsTxt_AndMigratesAfterFirstLaunch()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var zipBytes = BuildZip(new Dictionary<string, string>
        {
            ["config/defaultoptions/options.txt"] =
                "resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\ncutoutLeaves:true\n",
            ["resourcepacks/Better-Leaves/pack.mcmeta"] = "{\"pack\":{\"pack_format\":15}}",
            ["resourcepacks/OalgoCraft-UI/pack.mcmeta"] = "{\"pack\":{\"pack_format\":104}}",
        });
        var releaseJson = JsonSerializer.Serialize(new
        {
            tag_name = "v1.0.27",
            assets = new[]
            {
                new
                {
                    id = 7001L,
                    name = "modpack.zip",
                    size = (long)zipBytes.Length,
                    browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.27/modpack.zip"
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
            return new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new ByteArrayContent(zipBytes)
            };
        });

        using var sync = new PackSyncService(paths, handler) { ProcessorCount = 16 };
        await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);

        var optionsPath = Path.Combine(paths.GameDirectory, "options.txt");
        // Leave fresh options.txt absent so Default Options can apply options.txt + keybindings.txt on first launch.
        Assert.False(File.Exists(optionsPath));

        // Simulate a first launch that left options.txt with empty resourcePacks and no cutoutLeaves.
        await File.WriteAllTextAsync(optionsPath, "resourcePacks:[]\n", new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));

        await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);
        var after = await File.ReadAllTextAsync(optionsPath);
        Assert.Contains("resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\n", after);
        Assert.Contains("cutoutLeaves:true\n", after);
    }

    [Fact]
    public async Task PackSync_FreshFourCoreInstall_SeedsBundledPacksAndCutoutLeavesFromDefaultOptions()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var zipBytes = BuildZip(new Dictionary<string, string>
        {
            ["config/defaultoptions/options.txt"] =
                "renderDistance:12\nresourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]\ncutoutLeaves:true\n",
            ["resourcepacks/Better-Leaves/pack.mcmeta"] = "{\"pack\":{\"pack_format\":15}}",
            ["resourcepacks/OalgoCraft-UI/pack.mcmeta"] = "{\"pack\":{\"pack_format\":104}}",
        });
        var releaseJson = JsonSerializer.Serialize(new
        {
            tag_name = "v1.0.27",
            assets = new[]
            {
                new
                {
                    id = 7002L,
                    name = "modpack.zip",
                    size = (long)zipBytes.Length,
                    browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.27/modpack.zip"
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
            return new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new ByteArrayContent(zipBytes)
            };
        });

        using var sync = new PackSyncService(paths, handler) { ProcessorCount = 8 };
        await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);

        var lines = await File.ReadAllLinesAsync(Path.Combine(paths.GameDirectory, "options.txt"));
        Assert.Contains("renderDistance:8", lines);
        Assert.Contains("resourcePacks:[\"vanilla\",\"mod_resources\",\"file/Better-Leaves\",\"file/OalgoCraft-UI\"]", lines);
        Assert.Contains("cutoutLeaves:true", lines);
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
