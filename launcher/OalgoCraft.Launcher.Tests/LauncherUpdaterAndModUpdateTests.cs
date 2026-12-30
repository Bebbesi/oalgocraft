using System.IO;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class LauncherUpdaterAndModUpdateTests : IDisposable
{
    private readonly string _tempRoot;

    public LauncherUpdaterAndModUpdateTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-updater-tests-" + Guid.NewGuid().ToString("N"));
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
    public async Task GitHubReleaseClient_ForceRefreshOmitsIfNoneMatch_AndDropsStaleCacheMissingDigest()
    {
        var cachePath = Path.Combine(_tempRoot, "github-release-cache.json");
        // Simulate an older disk cache written without asset digests; keeping its ETag would cause 304 responses
        // to hide launcher updates indefinitely.
        File.WriteAllText(cachePath, """
            {
              "ETag": "\"old-etag\"",
              "Release": {
                "TagName": "v1.0.40",
                "Assets": [
                  {
                    "Id": 10,
                    "Name": "OalgoCraft-Setup.exe",
                    "Size": 100,
                    "Digest": "",
                    "BrowserDownloadUrl": "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.40/OalgoCraft-Setup.exe"
                  }
                ]
              }
            }
            """);

        var sha = new string('a', 64);
        var freshJson = $$"""
            {
              "tag_name": "v1.0.40",
              "assets": [
                {
                  "id": 10,
                  "name": "OalgoCraft-Setup.exe",
                  "size": 100,
                  "digest": "sha256:{{sha}}",
                  "browser_download_url": "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.40/OalgoCraft-Setup.exe"
                }
              ]
            }
            """;

        var seenIfNoneMatch = new List<string?>();
        using var handler = new StubHandler(req =>
        {
            var inm = req.Headers.TryGetValues("If-None-Match", out var vals) ? vals.FirstOrDefault() : null;
            seenIfNoneMatch.Add(inm);
            var resp = new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(freshJson, Encoding.UTF8, "application/json")
            };
            resp.Headers.TryAddWithoutValidation("ETag", "\"fresh-etag\"");
            return resp;
        });

        using var client = new GitHubReleaseClient(handler, cachePath, memoryTtl: TimeSpan.FromMinutes(5));
        // 1. First fetch must NOT send stale old-etag because cached asset lacked digest.
        var first = await client.GetLatestReleaseAsync(forceRefresh: false, CancellationToken.None);
        Assert.NotNull(first.Release);
        Assert.Equal($"sha256:{sha}", first.Release!.Assets[0].Digest);
        Assert.Null(seenIfNoneMatch[0]);

        // 2. Force refresh must ALSO omit If-None-Match to bypass conditional 304 caches.
        var forced = await client.GetLatestReleaseAsync(forceRefresh: true, CancellationToken.None);
        Assert.NotNull(forced.Release);
        Assert.Equal(2, seenIfNoneMatch.Count);
        Assert.Null(seenIfNoneMatch[1]);
    }

    [Fact]
    public async Task GitHubReleaseClient_IgnoresCorruptDiskCacheWithNullAssets()
    {
        var cachePath = Path.Combine(_tempRoot, "corrupt-cache.json");
        File.WriteAllText(cachePath, """{"ETag":"\"bad\"","Release":{"TagName":"v1.0.40","Assets":null}}""");

        using var handler = new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent("""{"tag_name":"v1.0.41","assets":[]}""", Encoding.UTF8, "application/json")
        });
        using var client = new GitHubReleaseClient(handler, cachePath);
        var result = await client.GetLatestReleaseAsync(forceRefresh: false, CancellationToken.None);
        Assert.NotNull(result.Release);
        Assert.Equal("v1.0.41", result.Release!.TagName);
        Assert.Empty(result.Release.Assets);
    }

    [Fact]
    public async Task LauncherUpdater_TrimsDigestWhitespace_AndReportsFailureStatusOnNetworkError()
    {
        var fakeExe = Path.Combine(_tempRoot, "OalgoCraft Launcher.exe");
        File.WriteAllBytes(fakeExe, Encoding.UTF8.GetBytes("old-binary"));
        var remoteSha = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes("new-binary"))).ToLowerInvariant();
        var releaseJson = $$"""
            {
              "tag_name": "v1.0.41",
              "assets": [
                {
                  "id": 99,
                  "name": "OalgoCraft-Setup.exe",
                  "size": 10,
                  "digest": "sha256: {{remoteSha}}  ",
                  "browser_download_url": "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.41/OalgoCraft-Setup.exe"
                }
              ]
            }
            """;

        using (var okHandler = new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(releaseJson, Encoding.UTF8, "application/json")
        }))
        using (var updater = new LauncherUpdater(okHandler))
        {
            var (update, succeeded) = await updater.CheckForExeWithStatusAsync(
                fakeExe, new Version(1, 0, 26, 0), forceRefresh: false, CancellationToken.None);
            Assert.True(succeeded);
            Assert.NotNull(update);
            Assert.Equal(remoteSha, update!.Sha256);
        }

        using (var failHandler = new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.Forbidden)))
        using (var updater = new LauncherUpdater(failHandler))
        {
            var (update, succeeded) = await updater.CheckForExeWithStatusAsync(
                fakeExe, new Version(1, 0, 26, 0), forceRefresh: false, CancellationToken.None);
            Assert.False(succeeded);
            Assert.Null(update);
        }
    }

    [Fact]
    public void LauncherUpdatePromptCoordinator_DefersWhileBusy_RetriesOnFailure_AndRespectsDecline()
    {
        var now = new DateTimeOffset(2026, 12, 28, 12, 0, 0, TimeSpan.Zero);
        var coord = new LauncherUpdatePromptCoordinator(() => now);
        Assert.False(coord.ShouldRecheckOnFocus());

        // Failed startup attempt triggers retry on focus after FailedRetryInterval (1 min).
        coord.RecordAttempt(succeeded: false);
        Assert.False(coord.ShouldRecheckOnFocus());
        now = now.AddSeconds(61);
        Assert.True(coord.ShouldRecheckOnFocus());

        // Successful attempt waits full RecheckInterval (10 min).
        coord.RecordAttempt(succeeded: true);
        Assert.False(coord.ShouldRecheckOnFocus());
        now = now.AddMinutes(10);
        Assert.True(coord.ShouldRecheckOnFocus());

        // Update discovered while busy is deferred (not dropped), then delivered once idle.
        var update1 = new LauncherUpdater.LauncherUpdate("v1.0.41",
            new Uri("https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.41/OalgoCraft-Setup.exe"),
            100, new string('b', 64));
        Assert.False(coord.ShouldPromptNowOrDefer(update1, isBusy: true, isGameRunning: false, isDialogOpen: false));
        Assert.True(coord.HasDeferredPrompt);
        Assert.Null(coord.TryTakeDeferredPrompt(isBusy: true, isGameRunning: false, isDialogOpen: false));
        var taken = coord.TryTakeDeferredPrompt(isBusy: false, isGameRunning: false, isDialogOpen: false);
        Assert.Equal(update1, taken);

        // Declining update1 suppresses re-prompting update1, but a newer SHA prompts immediately.
        coord.RecordDeclined(update1.Sha256);
        Assert.False(coord.ShouldPromptNowOrDefer(update1, isBusy: false, isGameRunning: false, isDialogOpen: false));
        var update2 = update1 with { Tag = "v1.0.42", Sha256 = new string('c', 64) };
        Assert.True(coord.ShouldPromptNowOrDefer(update2, isBusy: false, isGameRunning: false, isDialogOpen: false));
    }

    [Fact]
    public async Task ModUpdateService_RetriesOnFocusAfterStartupFailure_AndNormalizesETags()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Directory.CreateDirectory(modsDir);
        File.WriteAllBytes(Path.Combine(modsDir, "Alpha.jar"), [1, 2, 3, 4]);
        File.WriteAllText(Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"Mods":{"Alpha.jar":"\"ABC123\""}}""");

        var now = new DateTimeOffset(2026, 12, 28, 12, 0, 0, TimeSpan.Zero);
        var failFirst = true;
        var client = new CallbackListingClient(() =>
        {
            if (failFirst)
            {
                failFirst = false;
                throw new AccessUnavailableException("temporary outage");
            }
            return new ModListingFetchResult(
                [new RemoteMod("Alpha.jar", 4, "abc123", new Uri("https://example.r2.cloudflarestorage.com/mod/Alpha.jar"))],
                "\"list-etag-1\"", NotModified: false);
        });

        using var service = new ModUpdateService(paths, client, new ModUpdateStateStore(null), () => now);
        Assert.False(service.ShouldRecheckOnFocus());

        // Startup check fails -> ShouldRecheckOnFocus must become true after FailedRecheckInterval (not stuck false forever).
        Assert.Null(await service.CheckForUpdatesAsync(forceFetch: false, CancellationToken.None));
        Assert.False(service.ShouldRecheckOnFocus());
        now = now.AddMinutes(1);
        Assert.True(service.ShouldRecheckOnFocus());

        // Retry succeeds -> quoted uppercase vs unquoted lowercase ETag matches cleanly (no phantom update).
        var diff = await service.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None);
        Assert.NotNull(diff);
        Assert.False(diff!.HasChanges);
        Assert.False(service.ShouldRecheckOnFocus());
        now = now.AddMinutes(10);
        Assert.True(service.ShouldRecheckOnFocus());
    }

    [Fact]
    public async Task ModUpdateService_RefreshLocalDiff_ReflectsRadianteAddedOrRemovedWithoutNetwork()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Directory.CreateDirectory(modsDir);
        File.WriteAllBytes(Path.Combine(modsDir, "Core.jar"), [1, 2]);
        File.WriteAllText(Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
            """{"Mods":{"Core.jar":"etag-core"}}""");

        var remote = new[]
        {
            new RemoteMod("Core.jar", 2, "etag-core", new Uri("https://example.r2.cloudflarestorage.com/mod/Core.jar")),
            new RemoteMod("iris-neoforge-1.12.5.jar", 4, "etag-iris", new Uri("https://example.r2.cloudflarestorage.com/mod/iris.jar"))
        };
        var client = new CallbackListingClient(() => new ModListingFetchResult(remote, "\"e1\"", NotModified: false));
        using var service = new ModUpdateService(paths, client, new ModUpdateStateStore(null));

        var initial = await service.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None);
        Assert.NotNull(initial);
        Assert.Single(initial!.Added);

        // User adds Radiante via Custom Mods -> RefreshLocalDiff hides Iris without calling the server,
        // while AllRemoteListing still lists Iris so CustomModsService knows it belongs to the pack.
        File.WriteAllBytes(Path.Combine(modsDir, "Radiante-26.4.jar"), [9, 9]);
        var refreshed = service.RefreshLocalDiff();
        Assert.NotNull(refreshed);
        Assert.False(refreshed!.HasChanges);
        Assert.Equal(1, client.Calls);
        Assert.Contains(refreshed.AllRemoteListing!, m => m.Name == "iris-neoforge-1.12.5.jar");
    }

    [Fact]
    public async Task ModUpdateService_ResetForChannelChange_ForgetsTheListingAndDropsARunningCheck()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        Directory.CreateDirectory(Path.Combine(paths.GameDirectory, "mods"));
        ModUpdateService? service = null;
        var switchDuringCheck = false;
        var client = new CallbackListingClient(() =>
        {
            if (switchDuringCheck)
                service!.ResetForChannelChange();
            return new ModListingFetchResult(
                [new RemoteMod("Main.jar", 2, "e", new Uri("https://example.r2.cloudflarestorage.com/mod/Main.jar"))],
                "\"e1\"", NotModified: false);
        });
        service = new ModUpdateService(paths, client, new ModUpdateStateStore(null));
        using (service)
        {
            Assert.NotNull(await service.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None));
            service.ResetForChannelChange();
            Assert.Null(service.LatestDiff);

            switchDuringCheck = true;
            Assert.Null(await service.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None));
            Assert.Null(service.LatestDiff);
        }
    }

    [Theory]
    [InlineData("2026-12-20T00:00:00Z", "2026-12-21T00:00:00Z", "v2-beta")] // a newer pre-release wins
    [InlineData("2026-12-22T00:00:00Z", "2026-12-21T00:00:00Z", "v2")]      // a newer stable release wins
    public async Task GitHubReleaseClient_WithPrereleases_TakesTheNewestReleaseWithAModpack(
        string stableDate, string prereleaseDate, string expected)
    {
        static string Release(string tag, string published, bool prerelease, string asset, bool draft = false) => $$"""
            {"tag_name":"{{tag}}","published_at":"{{published}}","draft":{{(draft ? "true" : "false")}},
             "prerelease":{{(prerelease ? "true" : "false")}},
             "assets":[{"id":1,"name":"{{asset}}","size":10,"digest":"sha256:aa",
                        "browser_download_url":"https://github.com/Bebbesi/oalgocraft/releases/download/{{tag}}/{{asset}}"}]}
            """;
        var list = "[" + string.Join(",",
            Release("draft", "2026-12-30T00:00:00Z", false, "modpack.zip", draft: true),
            Release("no-pack", "2026-12-29T00:00:00Z", true, "OalgoCraft-Setup.exe"),
            Release("v2", stableDate, false, "modpack.zip"),
            Release("v2-beta", prereleaseDate, true, "modpack.zip"),
            Release("v1", "2026-12-01T00:00:00Z", false, "modpack.zip")) + "]";
        var asked = new List<string>();
        using var handler = new StubHandler(request =>
        {
            asked.Add(request.RequestUri!.AbsolutePath);
            return new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(request.RequestUri.AbsolutePath.EndsWith("/latest", StringComparison.Ordinal)
                    ? Release("v2", stableDate, false, "modpack.zip") : list, Encoding.UTF8, "application/json")
            };
        });

        using var newest = new GitHubReleaseClient(handler, includePrereleases: true);
        Assert.Equal(expected, (await newest.GetLatestReleaseAsync(false, CancellationToken.None)).Release!.TagName);
        using var stable = new GitHubReleaseClient(handler);
        Assert.Equal("v2", (await stable.GetLatestReleaseAsync(false, CancellationToken.None)).Release!.TagName);
        Assert.EndsWith("/releases", asked[0]);
        Assert.EndsWith("/releases/latest", asked[1]);
        Assert.NotEqual(GitHubReleaseClient.DefaultCachePath, GitHubReleaseClient.DevelopmentCachePath);
    }

    [Fact]
    public void GitHubReleaseClient_ParseNewestRelease_Utf8BytesMatchesNewestWithModpack()
    {
        var json = """
            [
              {"tag_name":"no-pack","published_at":"2026-12-30T00:00:00Z","draft":false,
               "assets":[{"id":1,"name":"OalgoCraft-Setup.exe","size":10,"digest":"sha256:aa","browser_download_url":"https://github.com/Bebbesi/oalgocraft/releases/download/no-pack/OalgoCraft-Setup.exe"}]},
              {"tag_name":"v1.0.72","published_at":"2026-12-29T12:00:00Z","draft":false,
               "assets":[{"id":2,"name":"modpack.zip","size":20,"digest":"sha256:bb","browser_download_url":"https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.72/modpack.zip"}]}
            ]
            """;
        var parsed = GitHubReleaseClient.ParseNewestRelease(Encoding.UTF8.GetBytes(json));
        Assert.NotNull(parsed);
        Assert.Equal("v1.0.72", parsed!.TagName);
        Assert.Single(parsed.Assets);
    }

    [Fact]
    public void LauncherUpdater_DataDirectoryIsIsolatedFromLocalAppDataInTests()
    {
        var liveDir = Path.GetFullPath(Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "OalgoCraftLauncher"));
        var testDir = Path.GetFullPath(LauncherUpdater.UpdaterDataDirectory);
        Assert.NotEqual(liveDir, testDir, StringComparer.OrdinalIgnoreCase);

        LauncherUpdater.Log("isolated-test-entry");
        Assert.StartsWith(testDir, Path.GetFullPath(LauncherUpdater.UpdaterLogPath), StringComparison.OrdinalIgnoreCase);
        Assert.True(File.Exists(LauncherUpdater.UpdaterLogPath));
    }

    [Fact]
    public async Task ModUpdateService_ConcurrentCheckAndDispose_NeverThrowsObjectDisposedException()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        Directory.CreateDirectory(Path.Combine(paths.GameDirectory, "mods"));

        for (var iteration = 0; iteration < 25; iteration++)
        {
            var entered = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            var client = new AsyncCallbackListingClient(async ct =>
            {
                entered.TrySetResult();
                await Task.Delay(Timeout.Infinite, ct);
                return new ModListingFetchResult([], null, NotModified: false);
            });
            var service = new ModUpdateService(paths, client, new ModUpdateStateStore(null));
            var inFlight = service.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None);
            var waiter = service.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None);
            await entered.Task.WaitAsync(TimeSpan.FromSeconds(5));
            service.Dispose();
            var afterDispose = service.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None);

            Assert.Null(await inFlight);
            Assert.Null(await waiter);
            Assert.Null(await afterDispose);
        }
    }

    [Fact]
    public async Task GitHubReleaseClient_ConcurrentFetchAndDispose_NeverThrowsObjectDisposedException()
    {
        for (var iteration = 0; iteration < 25; iteration++)
        {
            var entered = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            using var handler = new AsyncStubHandler(async (_, ct) =>
            {
                entered.TrySetResult();
                await Task.Delay(Timeout.Infinite, ct);
                return new HttpResponseMessage(HttpStatusCode.OK);
            });
            var client = new GitHubReleaseClient(handler, cachePath: null);
            var inFlight = client.GetLatestReleaseAsync(forceRefresh: true, CancellationToken.None);
            var waiter = client.GetLatestReleaseAsync(forceRefresh: true, CancellationToken.None);
            await entered.Task.WaitAsync(TimeSpan.FromSeconds(5));
            client.Dispose();
            var afterDispose = client.GetLatestReleaseAsync(forceRefresh: true, CancellationToken.None);

            Assert.Null((await inFlight).Release);
            Assert.Null((await waiter).Release);
            Assert.Null((await afterDispose).Release);
        }
    }

    [Fact]
    public async Task ModUpdateService_RefreshLocalDiff_IgnoresStaleResetGeneration()
    {
        var paths = new LauncherPaths(_tempRoot, developerCopy: false);
        Directory.CreateDirectory(Path.Combine(paths.GameDirectory, "mods"));
        var client = new CallbackListingClient(() => new ModListingFetchResult(
            [new RemoteMod("Dev.jar", 2, "e", new Uri("https://example.r2.cloudflarestorage.com/mod/Dev.jar"))],
            "\"e1\"", NotModified: false));
        using var service = new ModUpdateService(paths, client, new ModUpdateStateStore(null));
        Assert.NotNull(await service.CheckForUpdatesAsync(forceFetch: true, CancellationToken.None));
        service.ResetForChannelChange();
        Assert.Null(service.RefreshLocalDiff());
        Assert.Null(service.LatestDiff);
    }

    private sealed class AsyncStubHandler(Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> respond) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct) =>
            respond(request, ct);
    }

    private sealed class AsyncCallbackListingClient(Func<CancellationToken, Task<ModListingFetchResult>> callback) : IModListingClient
    {
        public Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default) =>
            callback(ct);
    }

    private sealed class StubHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct) =>
            Task.FromResult(respond(request));
    }

    private sealed class CallbackListingClient(Func<ModListingFetchResult> callback) : IModListingClient
    {
        public int Calls { get; private set; }

        public Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default)
        {
            Calls++;
            return Task.FromResult(callback());
        }
    }
}
