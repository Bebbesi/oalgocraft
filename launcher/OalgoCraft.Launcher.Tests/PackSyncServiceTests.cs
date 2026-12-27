using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Text;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class PackSyncServiceTests : IDisposable
{
    private readonly string _tempRoot;

    public PackSyncServiceTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-packsync-tests-" + Guid.NewGuid().ToString("N"));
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

    private LauncherPaths CreatePaths() => new(_tempRoot, developerCopy: false);

    private static RemoteMod Mod(string name, long size, string etag, string pathSegment) =>
        new(name, size, etag, new Uri($"https://example.r2.cloudflarestorage.com/mod/{pathSegment}"));

    private static HttpResponseMessage GitHubNotFound() => new(HttpStatusCode.NotFound);

    private static HttpResponseMessage BytesResponse(byte[] payload) => new(HttpStatusCode.OK)
    {
        Content = new ByteArrayContent(payload)
    };

    [Fact]
    public async Task SyncAsync_RetriesOnceAndSucceeds_WhenModChangesSizeMidSync()
    {
        var paths = CreatePaths();
        var alphaBytes = Enumerable.Repeat((byte)'A', 128).ToArray();
        var ironsNewBytes = Enumerable.Repeat((byte)'I', 250).ToArray();

        // Listing 1 advertises the stale 200-byte IronsSpellbooks jar while R2 already serves the new 250-byte jar.
        // Listing 2 (fetched after InvalidDataException) advertises the fresh 250-byte jar and new ETag.
        var listing1 = new[]
        {
            Mod("Alpha.jar", alphaBytes.Length, "etag-alpha-1", "alpha-v1.jar"),
            Mod("IronsSpellbooks-Suite-26.4.jar", 200, "etag-irons-1", "irons.jar")
        };
        var listing2 = new[]
        {
            Mod("Alpha.jar", alphaBytes.Length, "etag-alpha-1", "alpha-v1.jar"),
            Mod("IronsSpellbooks-Suite-26.4.jar", ironsNewBytes.Length, "etag-irons-2", "irons.jar")
        };

        var listingClient = new SequenceModListingClient(listing1, listing2);
        var downloadCounts = new ConcurrentDictionary<string, int>(StringComparer.OrdinalIgnoreCase);

        using var handler = new StubHttpMessageHandler(async (request, ct) =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return GitHubNotFound();

            var file = Path.GetFileName(request.RequestUri.AbsolutePath);
            var count = downloadCounts.AddOrUpdate(file, 1, (_, existing) => existing + 1);
            if (file == "alpha-v1.jar")
                return BytesResponse(alphaBytes);
            if (file == "irons.jar")
            {
                // Wait until Alpha.jar finishes writing to disk and persisting to manifest before triggering the mismatch.
                if (count == 1)
                {
                    var deadline = DateTime.UtcNow.AddSeconds(5);
                    while (DateTime.UtcNow < deadline &&
                           !PackSyncService.LoadInstalledMods(paths.GameDirectory).ContainsKey("Alpha.jar"))
                    {
                        await Task.Delay(10, ct);
                    }
                }
                return BytesResponse(ironsNewBytes);
            }
            return new HttpResponseMessage(HttpStatusCode.NotFound);
        });

        var reports = new ConcurrentQueue<string>();
        var progress = new SyncProgress(reports);

        using var sync = new PackSyncService(paths, handler);
        var result = await sync.SyncAsync(listingClient, reinstall: false, progress, CancellationToken.None);

        Assert.Equal(2, listingClient.CallCount);
        Assert.Equal(1, downloadCounts["alpha-v1.jar"]);
        Assert.Equal(2, downloadCounts["irons.jar"]);
        Assert.Contains(reports, r => r.Contains("refreshing", StringComparison.OrdinalIgnoreCase));

        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Assert.Equal(alphaBytes, await File.ReadAllBytesAsync(Path.Combine(modsDir, "Alpha.jar")));
        Assert.Equal(ironsNewBytes, await File.ReadAllBytesAsync(Path.Combine(modsDir, "IronsSpellbooks-Suite-26.4.jar")));
        Assert.Empty(Directory.GetFiles(modsDir, "*.part"));

        var installed = PackSyncService.LoadInstalledMods(paths.GameDirectory);
        Assert.Equal("etag-alpha-1", installed["Alpha.jar"]);
        Assert.Equal("etag-irons-2", installed["IronsSpellbooks-Suite-26.4.jar"]);
        Assert.NotNull(result.SyncedMods);
        Assert.Equal(listing2, result.SyncedMods);
        Assert.Contains("2 mods downloaded", result.Summary);
    }

    [Fact]
    public async Task SyncAsync_RepairRetriesOnce_SkipsAlreadyRepairedModsAndRepairsRemaining()
    {
        var paths = CreatePaths();
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Directory.CreateDirectory(modsDir);

        var alphaFresh = Enumerable.Repeat((byte)'A', 120).ToArray();
        var betaNew = Enumerable.Repeat((byte)'B', 240).ToArray();
        var gammaFresh = Enumerable.Repeat((byte)'G', 150).ToArray();

        // Pre-seed corrupt jars of identical byte lengths and a matching prior manifest entry for Gamma.jar
        // so Repair must still repair Gamma.jar on retry while skipping Alpha.jar (already repaired in attempt 1).
        await File.WriteAllBytesAsync(Path.Combine(modsDir, "Alpha.jar"), Enumerable.Repeat((byte)'X', alphaFresh.Length).ToArray());
        await File.WriteAllBytesAsync(Path.Combine(modsDir, "Beta.jar"), Enumerable.Repeat((byte)'X', 200).ToArray());
        await File.WriteAllBytesAsync(Path.Combine(modsDir, "Gamma.jar"), Enumerable.Repeat((byte)'X', gammaFresh.Length).ToArray());
        await File.WriteAllTextAsync(
            Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"Mods":{"Gamma.jar":"etag-gamma-1"}}""");

        var listing1 = new[]
        {
            Mod("Alpha.jar", alphaFresh.Length, "etag-alpha-1", "alpha.jar"),
            Mod("Beta.jar", 200, "etag-beta-1", "beta.jar"),
            Mod("Gamma.jar", gammaFresh.Length, "etag-gamma-1", "gamma.jar")
        };
        var listing2 = new[]
        {
            Mod("Alpha.jar", alphaFresh.Length, "etag-alpha-1", "alpha.jar"),
            Mod("Beta.jar", betaNew.Length, "etag-beta-2", "beta.jar"),
            Mod("Gamma.jar", gammaFresh.Length, "etag-gamma-1", "gamma.jar")
        };

        var listingClient = new SequenceModListingClient(listing1, listing2);
        var downloadCounts = new ConcurrentDictionary<string, int>(StringComparer.OrdinalIgnoreCase);
        var alphaSaved = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);

        using var handler = new StubHttpMessageHandler(async (request, ct) =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return GitHubNotFound();

            var file = Path.GetFileName(request.RequestUri.AbsolutePath);
            var count = downloadCounts.AddOrUpdate(file, 1, (_, existing) => existing + 1);
            if (file == "alpha.jar")
            {
                return BytesResponse(alphaFresh);
            }
            if (file == "beta.jar")
            {
                if (count == 1)
                {
                    // Wait briefly until Alpha.jar has been saved to disk so attempt 1 has a completed mod.
                    var deadline = DateTime.UtcNow.AddSeconds(5);
                    while (DateTime.UtcNow < deadline &&
                           !PackSyncService.LoadInstalledMods(paths.GameDirectory).ContainsKey("Alpha.jar"))
                    {
                        await Task.Delay(10, ct);
                    }
                    alphaSaved.TrySetResult();
                }
                return BytesResponse(betaNew);
            }
            if (file == "gamma.jar")
            {
                if (count == 1)
                {
                    // Hold Gamma.jar on attempt 1 until Beta.jar's InvalidDataException cancels attempt 1.
                    await Task.Delay(TimeSpan.FromSeconds(30), ct);
                }
                return BytesResponse(gammaFresh);
            }
            return new HttpResponseMessage(HttpStatusCode.NotFound);
        });

        using var sync = new PackSyncService(paths, handler);
        var result = await sync.SyncAsync(listingClient, reinstall: true, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None);

        Assert.Equal(2, listingClient.CallCount);
        Assert.Equal(1, downloadCounts["alpha.jar"]);
        Assert.Equal(2, downloadCounts["beta.jar"]);
        Assert.Equal(alphaFresh, await File.ReadAllBytesAsync(Path.Combine(modsDir, "Alpha.jar")));
        Assert.Equal(betaNew, await File.ReadAllBytesAsync(Path.Combine(modsDir, "Beta.jar")));
        Assert.Equal(gammaFresh, await File.ReadAllBytesAsync(Path.Combine(modsDir, "Gamma.jar")));
        Assert.Equal(listing2, result.SyncedMods);
        Assert.Contains("3 mods downloaded", result.Summary);
    }

    [Fact]
    public async Task SyncAsync_ThrowsInvalidDataException_WhenSizeMismatchPersistsAfterOneRetry()
    {
        var paths = CreatePaths();
        var badBytes = Encoding.UTF8.GetBytes("wrong-size-payload");
        var staleListing = new[]
        {
            Mod("Broken.jar", 9999, "etag-broken-1", "broken.jar")
        };

        var listingClient = new SequenceModListingClient(staleListing, staleListing, staleListing);
        using var handler = new StubHttpMessageHandler((request, _) =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return Task.FromResult(GitHubNotFound());
            return Task.FromResult(BytesResponse(badBytes));
        });

        using var sync = new PackSyncService(paths, handler);
        var ex = await Assert.ThrowsAsync<InvalidDataException>(() =>
            sync.SyncAsync(listingClient, reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None));

        Assert.Contains("Broken.jar arrived incomplete", ex.Message);
        Assert.Equal(2, listingClient.CallCount);
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Assert.False(File.Exists(Path.Combine(modsDir, "Broken.jar")));
        Assert.Empty(Directory.GetFiles(modsDir, "*.part"));
    }

    [Fact]
    public async Task SyncAsync_RejectsSameLengthCorruptJar_WhenSinglePartMd5EtagMismatches()
    {
        var paths = CreatePaths();
        var goodBytes = Encoding.UTF8.GetBytes("valid-mod-payload");
        var badBytes = Encoding.UTF8.GetBytes("BAD!!-mod-payload");
        Assert.Equal(goodBytes.Length, badBytes.Length);
        var goodMd5 = Convert.ToHexString(System.Security.Cryptography.MD5.HashData(goodBytes)).ToLowerInvariant();
        var listing = new[]
        {
            Mod("Mod.jar", goodBytes.Length, $"\"{goodMd5}\"", "mod.jar")
        };

        var listingClient = new SequenceModListingClient(listing, listing);
        using var handler = new StubHttpMessageHandler((request, _) =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return Task.FromResult(GitHubNotFound());
            return Task.FromResult(BytesResponse(badBytes));
        });

        using var sync = new PackSyncService(paths, handler);
        var ex = await Assert.ThrowsAsync<InvalidDataException>(() =>
            sync.SyncAsync(listingClient, reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None));

        Assert.Contains("MD5 verification", ex.Message);
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Assert.False(File.Exists(Path.Combine(modsDir, "Mod.jar")));
        Assert.Empty(Directory.GetFiles(modsDir, "*.part"));
    }

    [Fact]
    public async Task SyncAsync_RejectsModpackZip_WhenSha256DigestMismatches()
    {
        var paths = CreatePaths();
        var badZip = Encoding.UTF8.GetBytes("not-the-published-zip");
        var expectedSha = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(Encoding.UTF8.GetBytes("published-zip-content"))).ToLowerInvariant();
        var releaseJson = $$"""
            {
              "tag_name": "v9.9.9",
              "assets": [
                {
                  "id": 42,
                  "name": "modpack.zip",
                  "size": {{badZip.Length}},
                  "digest": "sha256:{{expectedSha}}",
                  "browser_download_url": "https://github.com/Bebbesi/oalgocraft/releases/download/v9.9.9/modpack.zip"
                }
              ]
            }
            """;

        var listingClient = new SequenceModListingClient([]);
        using var handler = new StubHttpMessageHandler((request, _) =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(releaseJson, Encoding.UTF8, "application/json")
                });
            return Task.FromResult(BytesResponse(badZip));
        });

        using var sync = new PackSyncService(paths, handler);
        var ex = await Assert.ThrowsAsync<InvalidDataException>(() =>
            sync.SyncAsync(listingClient, reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None));

        Assert.Contains("SHA-256 verification", ex.Message);
        Assert.False(File.Exists(Path.Combine(paths.GameDirectory, ".oalgocraft-install.json")));
    }

    [Fact]
    public async Task SyncAsync_KeepsLockedRemovedModInManifest_AndDeletesOnNextSync()
    {
        var paths = CreatePaths();
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Directory.CreateDirectory(modsDir);
        var stalePath = Path.Combine(modsDir, "StaleOld.jar");
        await File.WriteAllBytesAsync(stalePath, Encoding.UTF8.GetBytes("old-jar"));
        await File.WriteAllTextAsync(
            Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"Mods":{"StaleOld.jar":"etag-stale-1"}}""");

        var listingClient = new SequenceModListingClient([[]]);
        using var handler = new StubHttpMessageHandler((request, _) =>
            Task.FromResult(request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase)
                ? GitHubNotFound()
                : new HttpResponseMessage(HttpStatusCode.NotFound)));

        using var sync = new PackSyncService(paths, handler);
        using (new FileStream(stalePath, FileMode.Open, FileAccess.Read, FileShare.None))
        {
            var first = await sync.SyncAsync(listingClient, reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None);
            Assert.DoesNotContain("removed", first.Summary, StringComparison.OrdinalIgnoreCase);
            Assert.True(File.Exists(stalePath));
            Assert.True(PackSyncService.LoadInstalledMods(paths.GameDirectory).ContainsKey("StaleOld.jar"));
        }

        var second = await sync.SyncAsync(listingClient, reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None);
        Assert.Contains("1 old mod removed", second.Summary);
        Assert.False(File.Exists(stalePath));
        Assert.False(PackSyncService.LoadInstalledMods(paths.GameDirectory).ContainsKey("StaleOld.jar"));
    }

    [Fact]
    public async Task SyncAsync_CanonicalizesDotDotZipPathsBeforeApplyingGuards()
    {
        var paths = CreatePaths();
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Directory.CreateDirectory(modsDir);
        await File.WriteAllBytesAsync(Path.Combine(modsDir, "Radiante-NeoForge-26.4.jar"), [1, 2, 3]);
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, "options.txt"), "renderDistance:20\n");
        const string originalManifest = """{"ReleaseTag":"v1","ReleaseAssetId":1,"ReleaseFiles":[],"Mods":{"Keep.jar":"etag-k"}}""";
        await File.WriteAllTextAsync(Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"), originalManifest);

        byte[] zipBytes;
        using (var ms = new MemoryStream())
        {
            using (var zip = new System.IO.Compression.ZipArchive(ms, System.IO.Compression.ZipArchiveMode.Create, leaveOpen: true))
            {
                using (var w = new StreamWriter(zip.CreateEntry("config/../mods/iris-neoforge.jar").Open()))
                    w.Write("iris");
                using (var w = new StreamWriter(zip.CreateEntry("config/../options.txt").Open()))
                    w.Write("renderDistance:4\n");
                using (var w = new StreamWriter(zip.CreateEntry("config/../.oalgocraft-install.json").Open()))
                    w.Write("""{"Mods":{}}""");
            }
            zipBytes = ms.ToArray();
        }
        var sha = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(zipBytes)).ToLowerInvariant();
        var releaseJson = $$"""
            {"tag_name":"v2","assets":[{"id":2,"name":"modpack.zip","size":{{zipBytes.Length}},
             "digest":"sha256:{{sha}}",
             "browser_download_url":"https://github.com/Bebbesi/oalgocraft/releases/download/v2/modpack.zip"}]}
            """;

        using var handler = new StubHttpMessageHandler((request, _) =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(releaseJson, Encoding.UTF8, "application/json")
                });
            return Task.FromResult(BytesResponse(zipBytes));
        });

        using var sync = new PackSyncService(paths, handler) { ProcessorCount = 16 };
        await sync.SyncAsync(new SequenceModListingClient([]), reinstall: false, new SyncProgress(new ConcurrentQueue<string>()),
            CancellationToken.None, syncMods: false);

        Assert.False(File.Exists(Path.Combine(modsDir, "iris-neoforge.jar")));
        Assert.Equal("renderDistance:20\n", await File.ReadAllTextAsync(Path.Combine(paths.GameDirectory, "options.txt")));
        Assert.True(PackSyncService.LoadInstalledMods(paths.GameDirectory).ContainsKey("Keep.jar"));
    }

    [Fact]
    public async Task SyncAsync_RetriesWithFreshListing_WhenPresignedUrlReturns403MidSync()
    {
        var paths = CreatePaths();
        var alphaBytes = Enumerable.Repeat((byte)'A', 64).ToArray();
        var betaBytes = Enumerable.Repeat((byte)'B', 96).ToArray();

        var listing1 = new[]
        {
            Mod("Alpha.jar", alphaBytes.Length, "etag-a", "alpha-t1.jar"),
            Mod("Beta.jar", betaBytes.Length, "etag-b", "beta-expired.jar")
        };
        var listing2 = new[]
        {
            Mod("Alpha.jar", alphaBytes.Length, "etag-a", "alpha-t2.jar"),
            Mod("Beta.jar", betaBytes.Length, "etag-b", "beta-fresh.jar")
        };

        var listingClient = new SequenceModListingClient(listing1, listing2);
        var hits = new ConcurrentDictionary<string, int>(StringComparer.OrdinalIgnoreCase);

        using var handler = new StubHttpMessageHandler(async (request, ct) =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return GitHubNotFound();
            var file = Path.GetFileName(request.RequestUri.AbsolutePath);
            hits.AddOrUpdate(file, 1, (_, c) => c + 1);
            if (file == "alpha-t1.jar")
                return BytesResponse(alphaBytes);
            if (file == "beta-expired.jar")
            {
                var deadline = DateTime.UtcNow.AddSeconds(5);
                while (DateTime.UtcNow < deadline &&
                       !PackSyncService.LoadInstalledMods(paths.GameDirectory).ContainsKey("Alpha.jar"))
                {
                    await Task.Delay(10, ct);
                }
                return new HttpResponseMessage(HttpStatusCode.Forbidden);
            }
            if (file == "beta-fresh.jar")
                return BytesResponse(betaBytes);
            return new HttpResponseMessage(HttpStatusCode.NotFound);
        });

        using var sync = new PackSyncService(paths, handler);
        var result = await sync.SyncAsync(listingClient, reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None);

        Assert.Equal(2, listingClient.CallCount);
        Assert.Equal(1, hits["alpha-t1.jar"]);
        Assert.False(hits.ContainsKey("alpha-t2.jar"));
        Assert.Equal(1, hits["beta-expired.jar"]);
        Assert.Equal(1, hits["beta-fresh.jar"]);
        Assert.Equal(betaBytes, await File.ReadAllBytesAsync(Path.Combine(paths.GameDirectory, "mods", "Beta.jar")));
        Assert.Contains("2 mods downloaded", result.Summary);
    }

    [Fact]
    public async Task SyncAsync_RetriesLockedDeletedReleaseFileOnNextSyncWithoutNewRelease_AndPrunesEmptyFolder()
    {
        var paths = CreatePaths();
        var zipV1 = BuildZip(new Dictionary<string, string>
        {
            ["options.txt"] = "renderDistance:12\n",
            ["scripts/patch_jei_lower_bookmarks.py"] = "# obsolete script\n",
            ["config/pack.toml"] = "v = 1\n"
        });
        var zipV2 = BuildZip(new Dictionary<string, string>
        {
            ["options.txt"] = "renderDistance:8\n",
            ["config/pack.toml"] = "v = 2\n"
        });
        var sha1 = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(zipV1)).ToLowerInvariant();
        var sha2 = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(zipV2)).ToLowerInvariant();
        var rel1 = $$"""{"tag_name":"v1.0.39","assets":[{"id":1,"name":"modpack.zip","size":{{zipV1.Length}},"digest":"sha256:{{sha1}}","browser_download_url":"https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.39/modpack.zip"}]}""";
        var rel2 = $$"""{"tag_name":"v1.0.40","assets":[{"id":2,"name":"modpack.zip","size":{{zipV2.Length}},"digest":"sha256:{{sha2}}","browser_download_url":"https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.40/modpack.zip"}]}""";

        var currentRel = rel1;
        var currentZip = zipV1;
        var zipDownloads = 0;
        StubHttpMessageHandler CreateHandler() => new((request, _) =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(currentRel, Encoding.UTF8, "application/json")
                });
            Interlocked.Increment(ref zipDownloads);
            return Task.FromResult(BytesResponse(currentZip));
        });

        using (var handler1 = CreateHandler())
        using (var sync1 = new PackSyncService(paths, handler1) { ProcessorCount = 16 })
        {
            await sync1.SyncAsync(new SequenceModListingClient([]), reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None, syncMods: false);
        }

        // User edits options.txt and marks config/pack.toml read-only.
        var optionsPath = Path.Combine(paths.GameDirectory, "options.txt");
        await File.WriteAllTextAsync(optionsPath, "renderDistance:20\n");
        var packToml = Path.Combine(paths.GameDirectory, "config", "pack.toml");
        File.SetAttributes(packToml, FileAttributes.ReadOnly);
        var obsoleteScript = Path.Combine(paths.GameDirectory, "scripts", "patch_jei_lower_bookmarks.py");
        Assert.True(File.Exists(obsoleteScript));

        // Update to v1.0.40 while obsolete script is temporarily locked.
        currentRel = rel2;
        currentZip = zipV2;
        using var handler2 = CreateHandler();
        using var sync2 = new PackSyncService(paths, handler2) { ProcessorCount = 16 };
        using (new FileStream(obsoleteScript, FileMode.Open, FileAccess.Read, FileShare.None))
        {
            await sync2.SyncAsync(new SequenceModListingClient([]), reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None, syncMods: false);
            Assert.True(File.Exists(obsoleteScript));
            Assert.Equal("v = 2\n", await File.ReadAllTextAsync(packToml));
            Assert.Equal("renderDistance:20\n", await File.ReadAllTextAsync(optionsPath));
        }

        // Next sync has the SAME release tag/assetId -> must NOT re-download zip, yet MUST delete the queued file & empty dir!
        var downloadsBefore = Volatile.Read(ref zipDownloads);
        await sync2.SyncAsync(new SequenceModListingClient([]), reinstall: false, new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None, syncMods: false);
        Assert.Equal(downloadsBefore, Volatile.Read(ref zipDownloads));
        Assert.False(File.Exists(obsoleteScript));
        Assert.False(Directory.Exists(Path.Combine(paths.GameDirectory, "scripts")));
        Assert.Equal("renderDistance:20\n", await File.ReadAllTextAsync(optionsPath));
    }

    [Fact]
    public async Task SyncAsync_CleansOrphanedPartFiles_AndDeletesReadOnlyStaleJar()
    {
        var paths = CreatePaths();
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Directory.CreateDirectory(modsDir);
        var orphanPart = Path.Combine(modsDir, "Interrupted.jar.part");
        var roStale = Path.Combine(modsDir, "OldReadOnly.jar");
        await File.WriteAllBytesAsync(orphanPart, [1, 2, 3]);
        await File.WriteAllBytesAsync(roStale, [4, 5, 6]);
        File.SetAttributes(roStale, FileAttributes.ReadOnly);
        await File.WriteAllTextAsync(
            Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"Mods":{"OldReadOnly.jar":"etag-ro"}}""");

        using var handler = new StubHttpMessageHandler((request, _) =>
            Task.FromResult(request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase)
                ? GitHubNotFound()
                : new HttpResponseMessage(HttpStatusCode.NotFound)));

        using var sync = new PackSyncService(paths, handler);
        var result = await sync.SyncAsync(new SequenceModListingClient([[]]), reinstall: false,
            new SyncProgress(new ConcurrentQueue<string>()), CancellationToken.None);

        Assert.False(File.Exists(orphanPart));
        Assert.False(File.Exists(roStale));
        Assert.Contains("1 old mod removed", result.Summary);
    }

    private static byte[] BuildZip(Dictionary<string, string> entries)
    {
        using var ms = new MemoryStream();
        using (var zip = new System.IO.Compression.ZipArchive(ms, System.IO.Compression.ZipArchiveMode.Create, leaveOpen: true))
        {
            foreach (var (name, content) in entries)
            {
                using var w = new StreamWriter(zip.CreateEntry(name).Open(), new UTF8Encoding(false));
                w.Write(content);
            }
        }
        return ms.ToArray();
    }

    private sealed class SequenceModListingClient(params IReadOnlyList<RemoteMod>[] listings) : IModListingClient
    {
        private int _calls;
        public int CallCount => Volatile.Read(ref _calls);

        public Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default)
        {
            var index = Interlocked.Increment(ref _calls) - 1;
            var listing = listings[Math.Min(index, listings.Length - 1)];
            return Task.FromResult(new ModListingFetchResult(listing, $"listing-etag-{index + 1}", NotModified: false));
        }
    }

    private sealed class StubHttpMessageHandler(
        Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> responder) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            responder(request, cancellationToken);
    }

    private sealed class SyncProgress(ConcurrentQueue<string> reports) : IProgress<string>
    {
        public void Report(string value) => reports.Enqueue(value);
    }
}
