using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text.Json;

namespace OalgoCraft.Launcher.Services;

public sealed record GitHubReleaseAsset(long Id, string Name, long Size, string Digest, string BrowserDownloadUrl);

public sealed record GitHubReleaseInfo(string TagName, IReadOnlyList<GitHubReleaseAsset> Assets);

public sealed record GitHubReleaseFetchResult(
    GitHubReleaseInfo? Release,
    HttpStatusCode? StatusCode,
    bool FromCache,
    bool NotModified,
    string? NetworkError);

/// <summary>
/// Shared, ETag-aware client for the latest GitHub release of Bebbesi/oalgocraft.
/// Reuses one response between launcher self-update checks and modpack sync, and sends If-None-Match so
/// unchanged checks return 304 Not Modified without consuming GitHub's unauthenticated rate limit.
/// </summary>
public sealed class GitHubReleaseClient : IDisposable
{
    public const string Repository = "Bebbesi/oalgocraft";
    private static readonly Uri LatestReleaseUri = new($"https://api.github.com/repos/{Repository}/releases/latest");

    private readonly HttpClient _http;
    private readonly bool _ownsHttp;
    private readonly string? _cachePath;
    private readonly TimeSpan _memoryTtl;
    private readonly SemaphoreSlim _gate = new(1, 1);

    private bool _diskLoaded;
    private string? _etag;
    private GitHubReleaseInfo? _cached;
    private DateTimeOffset _lastValidatedUtc = DateTimeOffset.MinValue;

    public GitHubReleaseClient()
        : this(
            CreateDefaultHttpClient(new SocketsHttpHandler { ConnectTimeout = TimeSpan.FromSeconds(10) }),
            ownsHttp: true,
            cachePath: DefaultCachePath,
            memoryTtl: TimeSpan.FromSeconds(10))
    {
    }

    /// <summary>With a given handler and optional disk cache path, for tests.</summary>
    public GitHubReleaseClient(HttpMessageHandler handler, string? cachePath = null, TimeSpan? memoryTtl = null)
        : this(CreateDefaultHttpClient(handler), ownsHttp: true, cachePath: cachePath, memoryTtl: memoryTtl)
    {
    }

    internal GitHubReleaseClient(HttpClient http, bool ownsHttp, string? cachePath = null, TimeSpan? memoryTtl = null)
    {
        _http = http;
        _ownsHttp = ownsHttp;
        _cachePath = cachePath;
        _memoryTtl = memoryTtl ?? TimeSpan.FromSeconds(10);
    }

    public static string DefaultCachePath =>
        Path.Combine(LauncherUpdater.UpdaterDataDirectory, "github-release-cache.json");

    /// <summary>True only for HTTPS URLs hosted on github.com or a subdomain of github.com.</summary>
    public static bool IsTrustedGitHubDownloadUri(Uri? uri) =>
        uri is not null
        && uri.Scheme == Uri.UriSchemeHttps
        && (uri.Host.Equals("github.com", StringComparison.OrdinalIgnoreCase)
            || uri.Host.EndsWith(".github.com", StringComparison.OrdinalIgnoreCase));

    private static HttpClient CreateDefaultHttpClient(HttpMessageHandler handler)
    {
        var client = new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(30) };
        client.DefaultRequestHeaders.UserAgent.ParseAdd("OalgoCraftLauncher/1.0");
        return client;
    }

    public async Task<GitHubReleaseFetchResult> GetLatestReleaseAsync(bool forceRefresh, CancellationToken ct)
    {
        await _gate.WaitAsync(ct);
        try
        {
            EnsureDiskCacheLoaded();

            var now = DateTimeOffset.UtcNow;
            if (!forceRefresh && _cached is not null && (now - _lastValidatedUtc) < _memoryTtl)
            {
                return new GitHubReleaseFetchResult(_cached, StatusCode: null, FromCache: true, NotModified: false, NetworkError: null);
            }

            using var request = new HttpRequestMessage(HttpMethod.Get, LatestReleaseUri);
            request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/vnd.github+json"));
            request.Headers.Add("X-GitHub-Api-Version", "2022-11-28");
            if (!forceRefresh && !string.IsNullOrWhiteSpace(_etag) && _cached is not null)
                request.Headers.TryAddWithoutValidation("If-None-Match", _etag);

            try
            {
                using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
                cts.CancelAfter(TimeSpan.FromSeconds(20));
                using var response = await _http.SendAsync(request, cts.Token);

                if (response.StatusCode == HttpStatusCode.NotModified && _cached is not null)
                {
                    _lastValidatedUtc = DateTimeOffset.UtcNow;
                    return new GitHubReleaseFetchResult(_cached, HttpStatusCode.NotModified, FromCache: true, NotModified: true, NetworkError: null);
                }

                if (!response.IsSuccessStatusCode)
                {
                    return new GitHubReleaseFetchResult(null, response.StatusCode, FromCache: false, NotModified: false, NetworkError: null);
                }

                var body = await response.Content.ReadAsStringAsync(cts.Token);
                var parsed = ParseReleaseJson(body);
                var etag = response.Headers.ETag?.ToString();
                if (string.IsNullOrWhiteSpace(etag) && response.Headers.TryGetValues("ETag", out var values))
                    etag = values.FirstOrDefault();

                _cached = parsed;
                _etag = string.IsNullOrWhiteSpace(etag) ? null : etag;
                _lastValidatedUtc = DateTimeOffset.UtcNow;
                SaveDiskCache();
                return new GitHubReleaseFetchResult(parsed, response.StatusCode, FromCache: false, NotModified: false, NetworkError: null);
            }
            catch (Exception exception) when (exception is HttpRequestException or TaskCanceledException or JsonException
                                                  or KeyNotFoundException or InvalidOperationException && !ct.IsCancellationRequested)
            {
                return new GitHubReleaseFetchResult(null, StatusCode: null, FromCache: false, NotModified: false, NetworkError: exception.Message);
            }
        }
        finally
        {
            _gate.Release();
        }
    }

    internal static GitHubReleaseInfo ParseReleaseJson(string json)
    {
        using var document = JsonDocument.Parse(json);
        var root = document.RootElement;
        var tag = root.GetProperty("tag_name").GetString() ?? "";
        var assets = new List<GitHubReleaseAsset>();
        if (root.TryGetProperty("assets", out var assetsElement) && assetsElement.ValueKind == JsonValueKind.Array)
        {
            foreach (var asset in assetsElement.EnumerateArray())
            {
                var id = asset.TryGetProperty("id", out var idEl) && idEl.TryGetInt64(out var parsedId) ? parsedId : 0L;
                var name = asset.TryGetProperty("name", out var nameEl) ? nameEl.GetString() ?? "" : "";
                var size = asset.TryGetProperty("size", out var sizeEl) && sizeEl.TryGetInt64(out var parsedSize) ? parsedSize : 0L;
                var digest = asset.TryGetProperty("digest", out var digestEl) ? digestEl.GetString() ?? "" : "";
                var url = asset.TryGetProperty("browser_download_url", out var urlEl) ? urlEl.GetString() ?? "" : "";
                assets.Add(new GitHubReleaseAsset(id, name, size, digest, url));
            }
        }
        return new GitHubReleaseInfo(tag, assets);
    }

    private sealed class DiskCacheEntry
    {
        public string? ETag { get; set; }
        public GitHubReleaseInfo? Release { get; set; }
    }

    private void EnsureDiskCacheLoaded()
    {
        if (_diskLoaded)
            return;
        _diskLoaded = true;
        if (string.IsNullOrWhiteSpace(_cachePath) || !File.Exists(_cachePath))
            return;
        try
        {
            var entry = JsonSerializer.Deserialize<DiskCacheEntry>(File.ReadAllText(_cachePath));
            if (entry?.Release is { Assets: not null } release && !string.IsNullOrWhiteSpace(release.TagName))
            {
                _cached = release;
                // Only keep the ETag when cached assets include digests; an older cache written without digests
                // would otherwise receive 304 Not Modified and hide launcher/modpack updates until the next release.
                var hasMissingDigest = release.Assets.Any(a =>
                    a is null || string.IsNullOrWhiteSpace(a.Digest) ||
                    !a.Digest.StartsWith("sha256:", StringComparison.OrdinalIgnoreCase));
                _etag = hasMissingDigest || string.IsNullOrWhiteSpace(entry.ETag) ? null : entry.ETag.Trim();
            }
        }
        catch (Exception exception) when (exception is IOException or JsonException or UnauthorizedAccessException)
        {
        }
    }

    private void SaveDiskCache()
    {
        if (string.IsNullOrWhiteSpace(_cachePath) || _cached is null)
            return;
        var temporary = $"{_cachePath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            var dir = Path.GetDirectoryName(_cachePath);
            if (!string.IsNullOrWhiteSpace(dir))
                Directory.CreateDirectory(dir);
            var payload = JsonSerializer.Serialize(new DiskCacheEntry { ETag = _etag, Release = _cached });
            File.WriteAllText(temporary, payload);
            File.Move(temporary, _cachePath, overwrite: true);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            try
            {
                if (File.Exists(temporary))
                    File.Delete(temporary);
            }
            catch (Exception cleanupEx) when (cleanupEx is IOException or UnauthorizedAccessException)
            {
            }
        }
    }

    public void Dispose()
    {
        _gate.Dispose();
        if (_ownsHttp)
            _http.Dispose();
    }
}
