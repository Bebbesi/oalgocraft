using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class ModernFixConfigMigrationTests : IDisposable
{
    private readonly string _tempRoot;

    public ModernFixConfigMigrationTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-modernfix-migration-tests-" + Guid.NewGuid().ToString("N"));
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
    public void MigrateContent_FixesStaleDynamicResourcesObsoleteClimateKeyAndNpeFlags_PreservesCommentsAndCrlf()
    {
        const string stale =
            "# Legacy ModernFix config\r\n" +
            "stability_level=BETA\r\n" +
            "mixin.perf.dynamic_resources=true\r\n" +
            "mixin.perf.deduplicate_climate_parameters=true\r\n" +
            "mixin.bugfix.chunk_deadlock=true\r\n" +
            "mixin.perf.release_protochunks=true\r\n" +
            "mixin.perf.compact_bit_storage=true\r\n";

        var (updated, changed) = ModernFixConfigMigration.MigrateContent(stale);
        Assert.True(changed);
        Assert.Contains("# Legacy ModernFix config\r\n", updated);
        Assert.Contains("stability_level=BETA\r\n", updated);
        Assert.Contains("mixin.perf.dynamic_resources=false\r\n", updated);
        Assert.DoesNotContain("deduplicate_climate_parameters", updated);
        Assert.Contains("mixin.bugfix.chunk_deadlock=false\r\n", updated);
        Assert.Contains("mixin.perf.release_protochunks=false\r\n", updated);
        Assert.Contains("mixin.perf.compact_bit_storage=true\r\n", updated);

        // Idempotent second pass makes zero changes and returns same string instance
        var (second, changedSecond) = ModernFixConfigMigration.MigrateContent(updated);
        Assert.False(changedSecond);
        Assert.Same(updated, second);
    }

    [Fact]
    public void MigrateContent_AppendsDynamicResourcesFalse_WhenMissingFromExistingFile()
    {
        const string withoutDynamic =
            "# Custom\n" +
            "mixin.perf.compact_bit_storage=true";

        var (updated, changed) = ModernFixConfigMigration.MigrateContent(withoutDynamic);
        Assert.True(changed);
        Assert.Equal("# Custom\nmixin.perf.compact_bit_storage=true\nmixin.perf.dynamic_resources=false\n", updated);

        var (second, changedSecond) = ModernFixConfigMigration.MigrateContent(updated);
        Assert.False(changedSecond);
        Assert.Same(updated, second);
    }

    [Fact]
    public void MigrateContent_LeavesCompliantRepoConfigUntouched()
    {
        const string compliant =
            "# OalgoCraft 26.4 surgical ModernFix configuration\n" +
            "stability_level=BETA\n" +
            "mixin.perf.dynamic_resources=false\n" +
            "mixin.bugfix.chunk_deadlock=false\n" +
            "mixin.perf.release_protochunks=false\n" +
            "mixin.perf.compact_bit_storage=true\n";

        var (result, changed) = ModernFixConfigMigration.MigrateContent(compliant);
        Assert.False(changed);
        Assert.Same(compliant, result);
    }

    [Fact]
    public void MigrateFile_UpdatesReadOnlyStaleFileAtomically_AndHandlesMissingFile()
    {
        var missingPath = Path.Combine(_tempRoot, "missing.properties");
        Assert.False(ModernFixConfigMigration.MigrateFile(missingPath));

        var path = Path.Combine(_tempRoot, "modernfix-mixins.properties");
        File.WriteAllText(path,
            "mixin.perf.dynamic_resources=true\nmixin.perf.deduplicate_climate_parameters=true\n",
            new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
        File.SetAttributes(path, FileAttributes.ReadOnly);

        Assert.True(ModernFixConfigMigration.MigrateFile(path));
        var content = File.ReadAllText(path);
        Assert.Equal("mixin.perf.dynamic_resources=false\n", content);
        Assert.Empty(Directory.GetFiles(_tempRoot, "*.tmp"));

        Assert.False(ModernFixConfigMigration.MigrateFile(path));
    }

    [Fact]
    public async Task PackSync_MigratesStaleModernFixProperties_EvenWhenReleaseTagUnchanged()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var configDir = Path.Combine(paths.GameDirectory, "config");
        Directory.CreateDirectory(configDir);
        await File.WriteAllTextAsync(
            Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"ReleaseTag":"v1.0.85","ReleaseAssetId":9001,"ReleaseFiles":[],"Mods":{}}""");

        var mfPath = Path.Combine(configDir, "modernfix-mixins.properties");
        await File.WriteAllTextAsync(mfPath,
            "mixin.perf.dynamic_resources=true\nmixin.perf.deduplicate_climate_parameters=true\n");

        var releaseJson = JsonSerializer.Serialize(new
        {
            tag_name = "v1.0.85",
            assets = new[]
            {
                new
                {
                    id = 9001L,
                    name = "modpack.zip",
                    size = 10L,
                    browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.85/modpack.zip"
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
        using var sync = new PackSyncService(paths, handler)
        {
            ProcessorCount = 16,
            ConfiguredMemoryGbOverride = 12,
            PotatoModeOverride = false
        };
        await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);

        var migrated = File.ReadAllText(mfPath);
        Assert.Contains("mixin.perf.dynamic_resources=false", migrated);
        Assert.DoesNotContain("deduplicate_climate_parameters", migrated);
    }

    [Fact]
    public void ApplyPreLaunchConfigGuards_FixesStaleModernFixAndLowHeapDh_AndSkipsDhInPotatoMode()
    {
        var gameDir = Path.Combine(_tempRoot, "game");
        var configDir = Path.Combine(gameDir, "config");
        Directory.CreateDirectory(configDir);

        var mfPath = Path.Combine(configDir, "modernfix-mixins.properties");
        var dhPath = Path.Combine(configDir, "DistantHorizons.toml");
        File.WriteAllText(mfPath, "mixin.perf.dynamic_resources=true\n");
        const string dhInitial =
            "[client.advanced.graphics.quality]\n" +
            "\tlodChunkRenderDistanceRadius = 192\n" +
            "\thorizontalQuality = \"HIGH\"\n" +
            "\tverticalQuality = \"HIGH\"\n" +
            "\tmaxHorizontalResolution = \"BLOCK\"\n" +
            "[common.multiThreading]\n" +
            "\tnumberOfThreads = 3\n" +
            "\tthreadRunTimeRatio = \"0.6\"\n" +
            "[common.logging.warning]\n" +
            "\tlogGarbageCollectorWarning = true\n";
        File.WriteAllText(dhPath, dhInitial);

        // In Potato Mode, ModernFix is still fixed while DistantHorizons.toml is left untouched.
        MinecraftLaunchService.ApplyPreLaunchConfigGuards(gameDir, potatoMode: true, configuredMemoryGb: 5);
        Assert.Equal("mixin.perf.dynamic_resources=false\n", File.ReadAllText(mfPath));
        Assert.Equal(dhInitial, File.ReadAllText(dhPath));

        // In Normal Mode with <= 6 GB heap, DistantHorizons.toml is clamped to memory-safe values.
        MinecraftLaunchService.ApplyPreLaunchConfigGuards(gameDir, potatoMode: false, configuredMemoryGb: 5);
        var dhAfter = File.ReadAllText(dhPath);
        Assert.Contains("lodChunkRenderDistanceRadius = 128", dhAfter);
        Assert.Contains("horizontalQuality = \"MEDIUM\"", dhAfter);
        Assert.Contains("verticalQuality = \"MEDIUM\"", dhAfter);
        Assert.Contains("maxHorizontalResolution = \"TWO_BLOCKS\"", dhAfter);
        Assert.Contains("numberOfThreads = 2", dhAfter);
        Assert.Contains("threadRunTimeRatio = \"0.35\"", dhAfter);
        Assert.Contains("logGarbageCollectorWarning = false", dhAfter);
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
