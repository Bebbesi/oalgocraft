using System.Collections.Concurrent;
using System.IO;
using System.Net;
using System.Net.Http;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class ShaderConflictGuardTests : IDisposable
{
    private readonly string _tempRoot;

    public ShaderConflictGuardTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-shader-guard-tests-" + Guid.NewGuid().ToString("N"));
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

    private static RemoteMod Mod(string name, long size, string etag) =>
        new(name, size, etag, new Uri($"https://example.r2.cloudflarestorage.com/mod/{name}"));

    [Fact]
    public void RadiantePresent_MovesIrisToDisabledShaders_AndExcludesIrisFromUpdateDiff()
    {
        var modsDir = Path.Combine(_tempRoot, "mods");
        Directory.CreateDirectory(modsDir);
        var radiantePath = Path.Combine(modsDir, "Radiante-NeoForge-26.4.jar");
        var irisPath = Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar");
        var corePath = Path.Combine(modsDir, "oalgocraft-core-1.0.0-mc26.4.jar");
        File.WriteAllBytes(radiantePath, [1, 2, 3]);
        File.WriteAllBytes(irisPath, [4, 5, 6, 7]);
        File.WriteAllBytes(corePath, [8, 9]);

        Assert.True(ShaderConflictGuard.HasRadianteInstalled(modsDir));

        var logged = new List<string>();
        var moved = ShaderConflictGuard.MoveConflictingIrisToBackup(modsDir, logged.Add);
        Assert.Single(moved);
        Assert.Equal("iris-neoforge-1.12.5+mc26.4.1.jar", moved[0]);
        Assert.Single(logged);
        Assert.Contains("moved 'iris-neoforge-1.12.5+mc26.4.1.jar'", logged[0]);
        Assert.False(File.Exists(irisPath));
        Assert.True(File.Exists(Path.Combine(modsDir, ShaderConflictGuard.DisabledShadersFolderName, "iris-neoforge-1.12.5+mc26.4.1.jar")));

        var remote = new[]
        {
            Mod("iris-neoforge-1.12.5+mc26.4.1.jar", 4, "etag-iris"),
            Mod("oalgocraft-core-1.0.0-mc26.4.jar", 2, "etag-core")
        };
        var manifest = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["oalgocraft-core-1.0.0-mc26.4.jar"] = "etag-core"
        };

        var diff = ModUpdateService.ComputeDiff(modsDir, manifest, remote);
        Assert.False(diff.HasChanges);
        Assert.Empty(diff.Added);
        Assert.Empty(diff.Updated);
        Assert.Empty(diff.Removed);
    }

    [Fact]
    public async Task RadiantePresent_PackSyncMovesExistingIrisAndNeverDownloadsIris()
    {
        var paths = CreatePaths();
        var modsDir = Path.Combine(paths.GameDirectory, "mods");
        Directory.CreateDirectory(modsDir);

        var radianteBytes = new byte[] { 10, 20, 30 };
        var irisBytes = new byte[] { 40, 50, 60, 70 };
        var alphaBytes = new byte[] { 1, 2, 3, 4, 5 };

        await File.WriteAllBytesAsync(Path.Combine(modsDir, "Radiante-NeoForge-26.4.jar"), radianteBytes);
        await File.WriteAllBytesAsync(Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar"), irisBytes);

        var listing = new[]
        {
            Mod("iris-neoforge-1.12.5+mc26.4.1.jar", irisBytes.Length, "etag-iris-1"),
            Mod("Alpha.jar", alphaBytes.Length, "etag-alpha-1")
        };
        var downloadedFiles = new ConcurrentBag<string>();
        using var handler = new StubHandler(request =>
        {
            if (request.RequestUri!.Host.Equals("api.github.com", StringComparison.OrdinalIgnoreCase))
                return new HttpResponseMessage(HttpStatusCode.NotFound);
            var file = Path.GetFileName(request.RequestUri.AbsolutePath);
            downloadedFiles.Add(file);
            return new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(alphaBytes) };
        });

        var logged = new List<string>();
        using var sync = new PackSyncService(paths, handler) { ShaderGuardLog = logged.Add };
        var result = await sync.SyncAsync(new FixedListingClient(listing), reinstall: false, new NullProgress(), CancellationToken.None);

        Assert.Single(logged);
        Assert.Contains("moved 'iris-neoforge-1.12.5+mc26.4.1.jar'", logged[0]);

        Assert.Single(downloadedFiles);
        Assert.Contains("Alpha.jar", downloadedFiles);
        Assert.DoesNotContain("iris-neoforge-1.12.5+mc26.4.1.jar", downloadedFiles);
        Assert.False(File.Exists(Path.Combine(modsDir, "iris-neoforge-1.12.5+mc26.4.1.jar")));
        Assert.True(File.Exists(Path.Combine(modsDir, ShaderConflictGuard.DisabledShadersFolderName, "iris-neoforge-1.12.5+mc26.4.1.jar")));
        Assert.True(File.Exists(Path.Combine(modsDir, "Radiante-NeoForge-26.4.jar")));
        Assert.Contains("1 mod downloaded", result.Summary);
    }

    [Fact]
    public void RadianteAbsent_AndRemovedLater_ModUpdateIncludesIrisNormally()
    {
        var modsDir = Path.Combine(_tempRoot, "mods-no-radiante");
        Directory.CreateDirectory(modsDir);
        var corePath = Path.Combine(modsDir, "oalgocraft-core-1.0.0-mc26.4.jar");
        File.WriteAllBytes(corePath, [1, 2]);

        var remote = new[]
        {
            Mod("iris-neoforge-1.12.5+mc26.4.1.jar", 4, "etag-iris"),
            Mod("oalgocraft-core-1.0.0-mc26.4.jar", 2, "etag-core")
        };
        var manifest = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["oalgocraft-core-1.0.0-mc26.4.jar"] = "etag-core"
        };

        Assert.False(ShaderConflictGuard.HasRadianteInstalled(modsDir));
        var diff = ModUpdateService.ComputeDiff(modsDir, manifest, remote);
        Assert.True(diff.HasChanges);
        Assert.Single(diff.Added);
        Assert.Equal("iris-neoforge-1.12.5+mc26.4.1.jar", diff.Added[0].Name);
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
