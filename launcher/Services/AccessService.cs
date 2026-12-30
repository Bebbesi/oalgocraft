using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Security;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.Json;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// What the access server says about the signed-in launcher account, and whether the admin has Play switched on
/// (when off, PlayMessage is the admin's notice for players). IsDeveloper: the admin made the account a developer.
/// </summary>
public sealed record AccessState(string User, bool HasAccess, bool PlayEnabled = true, string? PlayMessage = null,
    bool IsDeveloper = false);

/// <summary>One mod jar in the pack's R2 bucket, with a download link the server signed for a few minutes.</summary>
public sealed record RemoteMod(string Name, long Size, string ETag, Uri Url);

/// <summary>Result of fetching the remote mod listing, supporting conditional If-None-Match (304 Not Modified).</summary>
public sealed record ModListingFetchResult(IReadOnlyList<RemoteMod>? Mods, string? ETag, bool NotModified);

internal interface IModListingClient
{
    Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default);
}

/// <summary>The access server refused the request: wrong password, name taken, login expired…</summary>
public sealed class AccessDeniedException(string message, bool loginExpired = false) : Exception(message)
{
    public bool LoginExpired { get; } = loginExpired;
}

/// <summary>The access server could not be reached, or its identity did not match.</summary>
public sealed class AccessUnavailableException(string message, Exception? inner = null) : Exception(message, inner);

/// <summary>
/// Talks to the OalgoCraft access server (whitelistserver/oalgo_access.py) on port 6767: launcher accounts and
/// the whitelist. The server must show a certificate Windows trusts for its name (Let's Encrypt for
/// access.setupr.xyz), or, for a self-signed certificate, the exact one whose SHA-256 is pinned below.
/// </summary>
public sealed class AccessService : IModListingClient, IDisposable
{
    // A DNS-only record (not proxied by Cloudflare: the proxy does not forward port 6767) pointing at 16.192.193.242.
    private const string DefaultServer = "https://access.setupr.xyz:6767";

    /// <summary>
    /// Only for a self-signed certificate: its SHA-256 as the server prints it at start. Leave empty when the server
    /// has a normal (Let's Encrypt) certificate; then only a certificate Windows trusts for the name is accepted.
    /// </summary>
    private const string PinnedCertificateSha256 = "";

    private static readonly string Folder = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "OalgoCraftLauncher");

    private readonly HttpClient _http;
    private readonly Uri _server;
    private readonly string _loginFile;
    private readonly AsyncLocal<bool> _certificateRejected = new();

    public AccessService()
    {
        _server = new Uri(ServerAddress());
        // One saved login per server, so a test server never mixes with the real one.
        var suffix = _server.ToString() == DefaultServer + "/" ? "" : $"-{_server.Host}-{_server.Port}";
        _loginFile = Path.Combine(Folder, $"access{suffix}.json");
        var handler = new SocketsHttpHandler
        {
            ConnectTimeout = TimeSpan.FromSeconds(8),
            PooledConnectionLifetime = TimeSpan.FromMinutes(2),
            EnableMultipleHttp2Connections = true,
            AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate | DecompressionMethods.Brotli,
            SslOptions = new SslClientAuthenticationOptions { RemoteCertificateValidationCallback = CheckCertificate },
            UseProxy = false,
            AllowAutoRedirect = false
        };
        _http = new HttpClient(handler) { BaseAddress = _server, Timeout = TimeSpan.FromSeconds(15) };
        _http.DefaultRequestHeaders.UserAgent.ParseAdd("OalgoCraftLauncher/1.0");
    }

    private static string ServerAddress()
    {
#if DEBUG
        // Debug builds only, for testing against a server on this computer. Release builds always use the real one.
        var custom = Environment.GetEnvironmentVariable("OALGOCRAFT_ACCESS_URL");
        if (!string.IsNullOrWhiteSpace(custom))
            return custom.Trim();
#endif
        return DefaultServer;
    }

    /// <summary>The launcher account name saved on this computer, or null.</summary>
    public string? SavedUser => LoadLogin()?.User;

    public bool HasSavedLogin => LoadLogin() is not null;

    /// <summary>The bucket the mods come from. The server refuses Development to accounts that are not developers.</summary>
    public PackChannel Channel { get; set; } = PackChannel.Main;

    // ------------------------------------------------------------------ requests

    public Task<AccessState> RegisterAsync(string username, string password, CancellationToken ct = default) =>
        SignInAsync("api/register", username, password, ct);

    public Task<AccessState> LoginAsync(string username, string password, CancellationToken ct = default) =>
        SignInAsync("api/login", username, password, ct);

    /// <summary>Asks the server, every time, whether the saved login still has access. Never answers from a cache.</summary>
    public async Task<AccessState> CheckAsync(CancellationToken ct = default)
    {
        var login = LoadLogin() ?? throw new AccessDeniedException("Log in to continue.", loginExpired: true);
        using var request = new HttpRequestMessage(HttpMethod.Get, "api/me");
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", login.Token);
        using var document = await SendAsync(request, ct, nullOnUnauthorized: true);
        if (document is null)
        {
            ForgetLogin();
            throw new AccessDeniedException("Your login has expired. Log in again.", loginExpired: true);
        }
        return ReadState(document.RootElement);
    }

    /// <summary>
    /// The mod jars in the pack's R2 bucket. Whitelisted accounts only: the server checks access again and signs each
    /// download link for 15 minutes, so this launcher never holds a key to the bucket.
    /// </summary>
    public async Task<IReadOnlyList<RemoteMod>> GetModFilesAsync(CancellationToken ct = default)
    {
        var result = await GetModListingAsync(ifNoneMatch: null, ct);
        return result.Mods ?? [];
    }

    /// <summary>
    /// Fetches the remote mod listing, optionally sending If-None-Match so a server supporting ETag can answer
    /// 304 Not Modified without resending the full listing.
    /// </summary>
    public async Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default)
    {
        var login = LoadLogin() ?? throw new AccessDeniedException("Log in to continue.", loginExpired: true);
        var channel = Channel;
        using var request = new HttpRequestMessage(HttpMethod.Get, ModListingPath(channel));
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", login.Token);
        if (!string.IsNullOrWhiteSpace(ifNoneMatch))
            request.Headers.TryAddWithoutValidation("If-None-Match", ifNoneMatch);

        HttpResponseMessage response;
        byte[]? bodyBytes = null;
        string? etag = null;
        HttpStatusCode statusCode;
        bool isSuccess;
        try
        {
            _certificateRejected.Value = false;
            response = await _http.SendAsync(request, ct);
            using (response)
            {
                statusCode = response.StatusCode;
                isSuccess = response.IsSuccessStatusCode;
                etag = response.Headers.ETag?.ToString();
                if (string.IsNullOrWhiteSpace(etag) && response.Headers.TryGetValues("ETag", out var etagValues))
                    etag = etagValues.FirstOrDefault();

                if (statusCode == HttpStatusCode.NotModified)
                    return new ModListingFetchResult(null, string.IsNullOrWhiteSpace(etag) ? ifNoneMatch : etag, NotModified: true);

                bodyBytes = await response.Content.ReadAsByteArrayAsync(ct);
            }
        }
        catch (Exception exception) when (exception is HttpRequestException or IOException or TaskCanceledException && !ct.IsCancellationRequested)
        {
            if (_certificateRejected.Value)
                throw new AccessUnavailableException(
                    "The OalgoCraft server did not prove it is the real one: its security certificate is not valid. " +
                    "Nothing was sent. Tell the server owner; it usually means the certificate expired or the " +
                    "connection is being intercepted.", exception);
            throw new AccessUnavailableException(
                "The launcher could not reach the OalgoCraft server. Check your internet connection and try again.",
                exception);
        }

        JsonDocument? document = null;
        try
        {
            document = JsonDocument.Parse(bodyBytes);
        }
        catch (JsonException)
        {
        }

        if (isSuccess && document is not null)
        {
            using (document)
            {
                CheckListingChannel(document.RootElement, channel);
                return new ModListingFetchResult(ParseModFiles(document.RootElement),
                    string.IsNullOrWhiteSpace(etag) ? null : etag, NotModified: false);
            }
        }

        var message = document is not null && document.RootElement.ValueKind == JsonValueKind.Object &&
                      document.RootElement.TryGetProperty("error", out var e) && e.ValueKind == JsonValueKind.String
            ? e.GetString()!
            : null;
        document?.Dispose();

        if (statusCode == HttpStatusCode.Unauthorized)
        {
            ForgetLogin();
            throw new AccessDeniedException("Your login has expired. Log in again.", loginExpired: true);
        }
        if ((int)statusCode >= 500 || message is null)
            throw new AccessUnavailableException(message ??
                $"The OalgoCraft server had a problem ({(int)statusCode}). Try again in a minute.");
        throw new AccessDeniedException(message);
    }

    internal static string ModListingPath(PackChannel channel) =>
        channel == PackChannel.Development ? "api/mods?channel=development" : "api/mods";

    /// <summary>A server without channels ignores the question and lists the main bucket: never take that for Development.</summary>
    internal static void CheckListingChannel(JsonElement root, PackChannel channel)
    {
        if (channel != PackChannel.Development)
            return;
        if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("channel", out var c) ||
            c.ValueKind != JsonValueKind.String || c.GetString() != "development")
            throw new AccessUnavailableException("The OalgoCraft server does not have the Development channel yet.");
    }

    internal static IReadOnlyList<RemoteMod> ParseModFiles(JsonElement root)
    {
        var mods = new List<RemoteMod>();
        if (root.ValueKind != JsonValueKind.Object ||
            !root.TryGetProperty("files", out var files) || files.ValueKind != JsonValueKind.Array)
            throw new AccessUnavailableException("The OalgoCraft server sent an answer the launcher does not understand.");
        foreach (var file in files.EnumerateArray())
        {
            if (file.ValueKind != JsonValueKind.Object ||
                !file.TryGetProperty("name", out var nameEl) || nameEl.ValueKind != JsonValueKind.String ||
                !file.TryGetProperty("url", out var urlEl) || urlEl.ValueKind != JsonValueKind.String ||
                !file.TryGetProperty("size", out var sizeEl) || sizeEl.ValueKind != JsonValueKind.Number || !sizeEl.TryGetInt64(out var size) || size < 0 ||
                !file.TryGetProperty("etag", out var etagEl) || etagEl.ValueKind != JsonValueKind.String)
                throw new AccessUnavailableException("The OalgoCraft server sent an answer the launcher does not understand.");

            var name = nameEl.GetString() ?? "";
            var url = Uri.TryCreate(urlEl.GetString(), UriKind.Absolute, out var u) ? u : null;
            // Download links may only point at Cloudflare R2 over HTTPS.
            if (url is null || url.Scheme != Uri.UriSchemeHttps ||
                !url.Host.EndsWith(".r2.cloudflarestorage.com", StringComparison.OrdinalIgnoreCase))
                continue;
            mods.Add(new RemoteMod(name, size, etagEl.GetString() ?? "", url));
        }
        return mods;
    }

    public async Task LogoutAsync()
    {
        var login = LoadLogin();
        ForgetLogin();
        if (login is null)
            return;
        try
        {
            using var request = new HttpRequestMessage(HttpMethod.Post, "api/logout");
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", login.Token);
            using var cts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
            using var _ = await _http.SendAsync(request, cts.Token);
        }
        catch
        {
            // Logged out on this computer either way; the server token expires by itself.
        }
    }

    private async Task<AccessState> SignInAsync(string path, string username, string password, CancellationToken ct)
    {
        var body = JsonSerializer.Serialize(new { username, password });
        using var request = new HttpRequestMessage(HttpMethod.Post, path)
        {
            Content = new StringContent(body, Encoding.UTF8, "application/json")
        };
        using var document = (await SendAsync(request, ct))!;
        var root = document.RootElement;
        var token = root.ValueKind == JsonValueKind.Object &&
                    root.TryGetProperty("token", out var t) && t.ValueKind == JsonValueKind.String
            ? t.GetString()
            : null;
        if (string.IsNullOrEmpty(token))
            throw new AccessUnavailableException("The OalgoCraft server sent an answer the launcher does not understand.");
        var state = ReadState(root);
        SaveLogin(state.User, token);
        return state;
    }

    /// <summary>The JSON answer, or null for 401. Other refusals throw AccessDeniedException with the server's words.</summary>
    private async Task<JsonDocument?> SendAsync(HttpRequestMessage request, CancellationToken ct, bool nullOnUnauthorized = false)
    {
        byte[] bodyBytes;
        HttpStatusCode statusCode;
        bool isSuccess;
        try
        {
            _certificateRejected.Value = false;
            using var response = await _http.SendAsync(request, ct);
            statusCode = response.StatusCode;
            isSuccess = response.IsSuccessStatusCode;
            bodyBytes = await response.Content.ReadAsByteArrayAsync(ct);
        }
        catch (Exception exception) when (exception is HttpRequestException or IOException or TaskCanceledException && !ct.IsCancellationRequested)
        {
            if (_certificateRejected.Value)
                throw new AccessUnavailableException(
                    "The OalgoCraft server did not prove it is the real one: its security certificate is not valid. " +
                    "Nothing was sent. Tell the server owner; it usually means the certificate expired or the " +
                    "connection is being intercepted.", exception);
            throw new AccessUnavailableException(
                "The launcher could not reach the OalgoCraft server. Check your internet connection and try again.",
                exception);
        }

        JsonDocument? document = null;
        try
        {
            document = JsonDocument.Parse(bodyBytes);
        }
        catch (JsonException)
        {
        }

        if (isSuccess && document is not null)
            return document;

        var message = document is not null && document.RootElement.ValueKind == JsonValueKind.Object &&
                      document.RootElement.TryGetProperty("error", out var e) && e.ValueKind == JsonValueKind.String
            ? e.GetString()!
            : null;
        document?.Dispose();

        if (statusCode == HttpStatusCode.Unauthorized && nullOnUnauthorized)
            return null;
        if ((int)statusCode >= 500 || message is null)
            throw new AccessUnavailableException(message ??
                $"The OalgoCraft server had a problem ({(int)statusCode}). Try again in a minute.");
        throw new AccessDeniedException(message);
    }

    internal static AccessState ReadState(JsonElement root)
    {
        var user = root.ValueKind == JsonValueKind.Object &&
                   root.TryGetProperty("user", out var u) && u.ValueKind == JsonValueKind.String
            ? u.GetString()
            : null;
        var access = root.ValueKind == JsonValueKind.Object &&
                     root.TryGetProperty("access", out var a) && a.ValueKind == JsonValueKind.True;
        if (string.IsNullOrEmpty(user))
            throw new AccessUnavailableException("The OalgoCraft server sent an answer the launcher does not understand.");
        // Only an explicit "enabled": false turns Play off, so a server without the switch leaves Play on.
        var playEnabled = true;
        string? playMessage = null;
        if (root.TryGetProperty("play", out var play) && play.ValueKind == JsonValueKind.Object)
        {
            playEnabled = !(play.TryGetProperty("enabled", out var e) && e.ValueKind == JsonValueKind.False);
            if (play.TryGetProperty("message", out var m) && m.ValueKind == JsonValueKind.String)
                playMessage = m.GetString();
        }
        var developer = root.TryGetProperty("developer", out var d) && d.ValueKind == JsonValueKind.True;
        return new AccessState(user, access, playEnabled,
            string.IsNullOrWhiteSpace(playMessage) ? "Play is not available right now. Please come back later." : playMessage.Trim(),
            developer);
    }

    // ------------------------------------------------------------------ certificate pin

    private bool CheckCertificate(object sender, X509Certificate? certificate, X509Chain? chain, SslPolicyErrors errors)
    {
        bool ok;
        if (PinnedCertificateSha256.Length > 0)
        {
            // Self-signed server: accept exactly the pinned certificate and nothing else.
            var seen = certificate is null ? "" : Convert.ToHexString(SHA256.HashData(certificate.GetRawCertData()));
            ok = CryptographicOperations.FixedTimeEquals(
                Encoding.ASCII.GetBytes(PinnedCertificateSha256.Replace(":", "").ToUpperInvariant()),
                Encoding.ASCII.GetBytes(seen));
        }
        else
        {
            // Normal certificate: Windows checks the chain, the dates and the name (access.setupr.xyz).
            ok = errors == SslPolicyErrors.None;
        }

        _certificateRejected.Value = !ok;
        return ok;
    }

    // ------------------------------------------------------------------ saved login (token protected with DPAPI)

    private sealed record SavedLogin(string User, string Token);

    private SavedLogin? LoadLogin()
    {
        try
        {
            if (!File.Exists(_loginFile))
                return null;
            using var document = JsonDocument.Parse(File.ReadAllText(_loginFile));
            var user = document.RootElement.GetProperty("user").GetString();
            var token = document.RootElement.GetProperty("token").GetString();
            if (string.IsNullOrEmpty(user) || string.IsNullOrEmpty(token))
                return null;
            return new SavedLogin(user, AccountStore.Unprotect(token));
        }
        catch
        {
            return null;
        }
    }

    private void SaveLogin(string user, string token)
    {
        Directory.CreateDirectory(Folder);
        var temporary = _loginFile + ".tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(new { user, token = AccountStore.Protect(token) }));
        File.Move(temporary, _loginFile, overwrite: true);
    }

    private void ForgetLogin()
    {
        try
        {
            if (File.Exists(_loginFile))
                File.Delete(_loginFile);
        }
        catch
        {
        }
    }

    public void Dispose() => _http.Dispose();
}
