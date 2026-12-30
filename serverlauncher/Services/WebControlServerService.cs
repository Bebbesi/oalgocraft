using System.Diagnostics;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NeoForgeServerManager.Services;

public sealed record TailscaleNetworkInfo(
    bool IsConnected,
    string? Ipv4,
    string? MagicDnsName);

public sealed record WebPanelStatusSnapshot(
    bool ServerRunning,
    bool ExternalActive,
    string StateLabel,
    string ServerDirectory,
    int HeapGigabytes,
    int OnlinePlayers,
    int MaxPlayers,
    double? Tps,
    double? Mspt,
    string CpuSummary,
    string RamSummary,
    string GpuSummary,
    string InfoPcSummary,
    IReadOnlyList<string> PlayerNames);

public sealed record WebPanelLogBatch(long LatestSeq, IReadOnlyList<string> Lines);

public sealed class WebControlServerService : IDisposable
{
    private const int MaxLogLines = 500;
    private const int MaxHeaderBytes = 16 * 1024;
    private const int MaxBodyBytes = 16 * 1024;
    private const int MaxConcurrentConnections = 16;

    private static readonly UTF8Encoding Utf8NoBom = new(encoderShouldEmitUTF8Identifier: false);
    private static readonly JsonSerializerOptions JsonOptions = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };

    private readonly object _stateLock = new();
    private readonly object _logLock = new();
    private readonly LinkedList<string> _logRing = new();
    private readonly SemaphoreSlim _connSemaphore = new(MaxConcurrentConnections, MaxConcurrentConnections);

    private long _logSeq;
    private TcpListener? _listener;
    private CancellationTokenSource? _cts;
    private Task? _acceptTask;
    private bool _disposed;

    private string _bindAddress = AppSettings.DefaultWebPanelBindAddress;
    private string _boundIpDisplay = AppSettings.DefaultWebPanelBindAddress;
    private int _port = AppSettings.DefaultWebPanelPort;
    private string _accessToken = "";
    private bool _requirePassword = true;
    private bool _readOnly;
    private static readonly object TailscaleCacheLock = new();
    private static TailscaleNetworkInfo? _cachedTailscale;
    private static DateTime _cachedTailscaleUtc = DateTime.MinValue;

    public Func<WebPanelStatusSnapshot>? StatusProvider { get; set; }
    public Func<string, Task<string>>? ActionHandler { get; set; }
    public Func<string, Task<string>>? CommandHandler { get; set; }

    public bool IsRunning
    {
        get { lock (_stateLock) return _listener is not null; }
    }

    public bool IsReadOnly
    {
        get { lock (_stateLock) return _readOnly; }
    }

    public bool RequirePassword
    {
        get { lock (_stateLock) return _requirePassword; }
    }

    public int ActivePort
    {
        get { lock (_stateLock) return _port; }
    }

    public string ActiveBindAddress
    {
        get { lock (_stateLock) return _bindAddress; }
    }

    public string ActiveBoundIpDisplay
    {
        get { lock (_stateLock) return _boundIpDisplay; }
    }

    public string ActiveLocalUrl
    {
        get
        {
            lock (_stateLock)
            {
                if (_listener is null) return "";
                if (string.Equals(_bindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal))
                    return $"http://{_boundIpDisplay}:{_port}/";
                return $"http://127.0.0.1:{_port}/";
            }
        }
    }

    public string ActiveLanUrl
    {
        get
        {
            lock (_stateLock)
            {
                if (_listener is null || !string.Equals(_bindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal))
                    return "";
                var lanIp = DetectLanIpv4();
                return string.IsNullOrWhiteSpace(lanIp) ? "" : $"http://{lanIp}:{_port}/";
            }
        }
    }

    public string ActiveTailscaleUrl
    {
        get
        {
            lock (_stateLock)
            {
                if (_listener is null) return "";
                if (string.Equals(_bindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal))
                    return $"http://{_boundIpDisplay}:{_port}/";
                if (!string.Equals(_bindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal))
                    return "";
                var ts = DetectTailscaleInfo();
                return string.IsNullOrWhiteSpace(ts.Ipv4) ? "" : $"http://{ts.Ipv4}:{_port}/";
            }
        }
    }

    public string ActiveTailscaleDnsUrl
    {
        get
        {
            lock (_stateLock)
            {
                if (_listener is null) return "";
                if (!string.Equals(_bindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal) &&
                    !string.Equals(_bindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal))
                    return "";
                var ts = DetectTailscaleInfo();
                return string.IsNullOrWhiteSpace(ts.MagicDnsName) ? "" : $"http://{ts.MagicDnsName}:{_port}/";
            }
        }
    }

    public IReadOnlyList<string> GetReachableUrls()
    {
        string bindMode;
        string boundIp;
        int port;
        bool running;
        lock (_stateLock)
        {
            running = _listener is not null;
            bindMode = _bindAddress;
            boundIp = _boundIpDisplay;
            port = _port;
        }
        if (!running) return Array.Empty<string>();

        var urls = new List<string>();
        void AddUnique(string url)
        {
            if (!string.IsNullOrWhiteSpace(url) && !urls.Contains(url, StringComparer.OrdinalIgnoreCase))
                urls.Add(url);
        }

        if (string.Equals(bindMode, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal))
        {
            AddUnique($"http://{boundIp}:{port}/");
            var ts = DetectTailscaleInfo();
            if (!string.IsNullOrWhiteSpace(ts.MagicDnsName))
                AddUnique($"http://{ts.MagicDnsName}:{port}/");
            return urls;
        }

        AddUnique($"http://localhost:{port}/");
        if (!string.Equals(bindMode, AppSettings.WebPanelBindLan, StringComparison.Ordinal))
            return urls;

        var tsInfo = DetectTailscaleInfo();
        if (!string.IsNullOrWhiteSpace(tsInfo.Ipv4))
            AddUnique($"http://{tsInfo.Ipv4}:{port}/");
        if (!string.IsNullOrWhiteSpace(tsInfo.MagicDnsName))
            AddUnique($"http://{tsInfo.MagicDnsName}:{port}/");

        foreach (var ip in DetectAllIpv4Addresses())
            AddUnique($"http://{ip}:{port}/");
        return urls;
    }

    public static bool IsTailscaleIpv4(IPAddress address)
    {
        if (address.AddressFamily != AddressFamily.InterNetwork) return false;
        var bytes = address.GetAddressBytes();
        // RFC 6598 CGNAT range 100.64.0.0/10 used by Tailscale
        return bytes.Length == 4 && bytes[0] == 100 && bytes[1] >= 64 && bytes[1] <= 127;
    }

    public static TailscaleNetworkInfo DetectTailscaleInfo(bool forceRefresh = false)
    {
        lock (TailscaleCacheLock)
        {
            if (!forceRefresh && _cachedTailscale is not null && DateTime.UtcNow - _cachedTailscaleUtc < TimeSpan.FromSeconds(15))
                return _cachedTailscale;
        }

        string? tsIp = null;
        try
        {
            foreach (var ni in NetworkInterface.GetAllNetworkInterfaces())
            {
                if (ni.OperationalStatus != OperationalStatus.Up) continue;
                var isTailscaleIface = ni.Name.Contains("Tailscale", StringComparison.OrdinalIgnoreCase) ||
                                       ni.Description.Contains("Tailscale", StringComparison.OrdinalIgnoreCase);
                foreach (var ua in ni.GetIPProperties().UnicastAddresses)
                {
                    if (!IsTailscaleIpv4(ua.Address)) continue;
                    var candidate = ua.Address.ToString();
                    if (isTailscaleIface) { tsIp = candidate; break; }
                    tsIp ??= candidate;
                }
                if (isTailscaleIface && tsIp is not null) break;
            }
        }
        catch { }

        string? dnsName = null;
        if (tsIp is not null)
        {
            try
            {
                var psi = new ProcessStartInfo
                {
                    FileName = "tailscale",
                    Arguments = "status --json",
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true
                };
                using var proc = Process.Start(psi);
                if (proc is not null)
                {
                    var stdout = proc.StandardOutput.ReadToEndAsync();
                    if (proc.WaitForExit(1500) && proc.ExitCode == 0)
                    {
                        using var doc = JsonDocument.Parse(stdout.GetAwaiter().GetResult());
                        if (doc.RootElement.TryGetProperty("Self", out var selfEl) &&
                            selfEl.TryGetProperty("DNSName", out var dnsEl) &&
                            dnsEl.ValueKind == JsonValueKind.String)
                        {
                            var raw = (dnsEl.GetString() ?? "").Trim().TrimEnd('.');
                            if (!string.IsNullOrWhiteSpace(raw)) dnsName = raw;
                        }
                    }
                    else
                    {
                        try { if (!proc.HasExited) proc.Kill(); } catch { }
                    }
                }
            }
            catch { }
        }

        var result = new TailscaleNetworkInfo(tsIp is not null, tsIp, dnsName);
        lock (TailscaleCacheLock)
        {
            _cachedTailscale = result;
            _cachedTailscaleUtc = DateTime.UtcNow;
        }
        return result;
    }

    public static IReadOnlyList<string> DetectAllIpv4Addresses()
    {
        var list = new List<string>();
        try
        {
            foreach (var ni in NetworkInterface.GetAllNetworkInterfaces())
            {
                if (ni.OperationalStatus != OperationalStatus.Up) continue;
                if (ni.NetworkInterfaceType == NetworkInterfaceType.Loopback) continue;
                foreach (var ua in ni.GetIPProperties().UnicastAddresses)
                {
                    if (ua.Address.AddressFamily != AddressFamily.InterNetwork || IPAddress.IsLoopback(ua.Address))
                        continue;
                    var addr = ua.Address.ToString();
                    if (addr.StartsWith("169.254.", StringComparison.Ordinal)) continue;
                    if (!list.Contains(addr, StringComparer.Ordinal))
                        list.Add(addr);
                }
            }
        }
        catch { }
        return list;
    }

    public static string GenerateSecureToken()
    {
        Span<byte> bytes = stackalloc byte[18];
        RandomNumberGenerator.Fill(bytes);
        return Convert.ToBase64String(bytes)
            .Replace('+', '-')
            .Replace('/', '_')
            .TrimEnd('=');
    }

    public static string? DetectLanIpv4()
    {
        try
        {
            string? fallback = null;
            foreach (var ni in NetworkInterface.GetAllNetworkInterfaces())
            {
                if (ni.OperationalStatus != OperationalStatus.Up) continue;
                if (ni.NetworkInterfaceType is NetworkInterfaceType.Loopback or NetworkInterfaceType.Tunnel) continue;
                var props = ni.GetIPProperties();
                var hasGateway = props.GatewayAddresses.Any(g => g.Address.AddressFamily == AddressFamily.InterNetwork && !IPAddress.IsLoopback(g.Address));
                foreach (var ua in props.UnicastAddresses)
                {
                    if (ua.Address.AddressFamily != AddressFamily.InterNetwork || IPAddress.IsLoopback(ua.Address))
                        continue;
                    var addr = ua.Address.ToString();
                    if (addr.StartsWith("169.254.", StringComparison.Ordinal)) continue;
                    if (hasGateway) return addr;
                    fallback ??= addr;
                }
            }
            return fallback;
        }
        catch
        {
            return null;
        }
    }

    public void RecordLogLine(string? line)
    {
        if (string.IsNullOrEmpty(line)) return;
        var clean = line.Replace("\r", "");
        lock (_logLock)
        {
            foreach (var part in clean.Split('\n'))
            {
                if (_logRing.Count >= MaxLogLines)
                    _logRing.RemoveFirst();
                _logRing.AddLast(part);
                _logSeq++;
            }
        }
    }

    public WebPanelLogBatch GetLogsAfter(long afterSeq)
    {
        lock (_logLock)
        {
            var total = _logRing.Count;
            var firstSeq = _logSeq - total;
            if (afterSeq >= _logSeq || total == 0)
                return new WebPanelLogBatch(_logSeq, Array.Empty<string>());

            var skip = afterSeq <= firstSeq ? 0 : (int)(afterSeq - firstSeq);
            var lines = _logRing.Skip(skip).ToArray();
            return new WebPanelLogBatch(_logSeq, lines);
        }
    }

    public void ApplySettings(
        bool enabled,
        string? bindAddress,
        int port,
        string? accessToken,
        bool requirePassword = true,
        bool readOnly = false)
    {
        ObjectDisposedException.ThrowIf(_disposed, this);

        var normBind = AppSettings.NormalizeWebPanelBindAddress(bindAddress);
        var normPort = port is >= 1024 and <= 65535 ? port : AppSettings.DefaultWebPanelPort;
        var normToken = (accessToken ?? "").Trim();

        if (!enabled)
        {
            Stop();
            return;
        }

        if (normBind == AppSettings.WebPanelBindLan && requirePassword && string.IsNullOrWhiteSpace(normToken))
            throw new InvalidOperationException("Per l'ascolto su Rete LAN / Tailscale (0.0.0.0) con password attiva è obbligatorio impostare una password web.");
        if (normBind == AppSettings.WebPanelBindTailscale && requirePassword && string.IsNullOrWhiteSpace(normToken))
            throw new InvalidOperationException("Con password attiva è obbligatorio impostare una password web.");

        IPAddress bindIp;
        string displayIp;
        if (normBind == AppSettings.WebPanelBindLan)
        {
            bindIp = IPAddress.Any;
            displayIp = AppSettings.WebPanelBindLan;
        }
        else if (normBind == AppSettings.WebPanelBindTailscale)
        {
            var ts = DetectTailscaleInfo(forceRefresh: true);
            if (!ts.IsConnected || string.IsNullOrWhiteSpace(ts.Ipv4) || !IPAddress.TryParse(ts.Ipv4, out var parsedTs))
                throw new InvalidOperationException("Tailscale non è connesso o non è stato rilevato alcun IP 100.64.0.0/10 attivo su questo PC.");
            bindIp = parsedTs;
            displayIp = ts.Ipv4;
        }
        else
        {
            bindIp = IPAddress.Loopback;
            displayIp = AppSettings.DefaultWebPanelBindAddress;
        }

        lock (_stateLock)
        {
            if (_listener is not null &&
                string.Equals(_bindAddress, normBind, StringComparison.Ordinal) &&
                string.Equals(_boundIpDisplay, displayIp, StringComparison.Ordinal) &&
                _port == normPort &&
                string.Equals(_accessToken, normToken, StringComparison.Ordinal) &&
                _requirePassword == requirePassword &&
                _readOnly == readOnly)
            {
                return;
            }
        }

        Stop();

        var listener = new TcpListener(bindIp, normPort);
        listener.Start();
        var boundPort = ((IPEndPoint)listener.LocalEndpoint).Port;
        var cts = new CancellationTokenSource();

        lock (_stateLock)
        {
            _listener = listener;
            _cts = cts;
            _bindAddress = normBind;
            _boundIpDisplay = displayIp;
            _port = boundPort;
            _accessToken = normToken;
            _requirePassword = requirePassword;
            _readOnly = readOnly;
            _acceptTask = Task.Run(() => AcceptLoopAsync(listener, cts.Token));
        }
    }

    public void Stop()
    {
        TcpListener? listener;
        CancellationTokenSource? cts;
        Task? acceptTask;

        lock (_stateLock)
        {
            listener = _listener;
            cts = _cts;
            acceptTask = _acceptTask;
            _listener = null;
            _cts = null;
            _acceptTask = null;
        }

        try { cts?.Cancel(); } catch { }
        try { listener?.Stop(); } catch { }
        if (acceptTask is not null)
        {
            try { acceptTask.Wait(TimeSpan.FromSeconds(2)); } catch { }
        }
        try { cts?.Dispose(); } catch { }
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        Stop();
        _connSemaphore.Dispose();
    }

    private async Task AcceptLoopAsync(TcpListener listener, CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            TcpClient? client = null;
            try
            {
                client = await listener.AcceptTcpClientAsync(ct);
            }
            catch (OperationCanceledException)
            {
                break;
            }
            catch (ObjectDisposedException)
            {
                break;
            }
            catch (SocketException)
            {
                if (ct.IsCancellationRequested) break;
                await Task.Delay(50, ct).ConfigureAwait(false);
                continue;
            }

            if (client is null) continue;
            if (!_connSemaphore.Wait(0))
            {
                try { client.Close(); } catch { }
                continue;
            }

            _ = Task.Run(async () =>
            {
                try
                {
                    await HandleClientAsync(client, ct).ConfigureAwait(false);
                }
                catch { }
                finally
                {
                    try { client.Close(); } catch { }
                    try { _connSemaphore.Release(); } catch { }
                }
            });
        }
    }

    private async Task HandleClientAsync(TcpClient client, CancellationToken ct)
    {
        client.ReceiveTimeout = 5000;
        client.SendTimeout = 5000;

        using var stream = client.GetStream();
        var (method, target, headers, body) = await ReadHttpRequestAsync(stream, ct).ConfigureAwait(false);
        if (method is null || target is null)
        {
            await WriteJsonAsync(stream, 400, "{\"ok\":false,\"error\":\"Richiesta HTTP non valida.\"}", ct).ConfigureAwait(false);
            return;
        }

        var path = target;
        var query = "";
        var qIdx = target.IndexOf('?');
        if (qIdx >= 0)
        {
            path = target[..qIdx];
            query = target[(qIdx + 1)..];
        }

        if (method == "GET" && (path == "/" || path == "/index.html"))
        {
            var html = BuildDashboardHtml(RequiresAuth(), IsReadOnly);
            await WriteResponseAsync(stream, 200, "OK", "text/html; charset=utf-8", Utf8NoBom.GetBytes(html), ct).ConfigureAwait(false);
            return;
        }

        if (path.StartsWith("/api/", StringComparison.Ordinal))
        {
            if (!IsAuthorized(headers))
            {
                await WriteJsonAsync(stream, 401, "{\"ok\":false,\"error\":\"Password web non valida o mancante.\"}", ct).ConfigureAwait(false);
                return;
            }

            if (method == "GET" && path == "/api/status")
            {
                var snap = StatusProvider?.Invoke() ?? new WebPanelStatusSnapshot(
                    false, false, "Offline", "", 12, 0, 20, null, null, "—", "—", "—", "—", Array.Empty<string>());
                var json = JsonSerializer.Serialize(new { ok = true, readOnly = IsReadOnly, data = snap }, JsonOptions);
                await WriteJsonAsync(stream, 200, json, ct).ConfigureAwait(false);
                return;
            }

            if (method == "GET" && path == "/api/logs")
            {
                var afterSeq = ParseLongQuery(query, "after", 0);
                var batch = GetLogsAfter(afterSeq);
                var json = JsonSerializer.Serialize(new { ok = true, data = batch }, JsonOptions);
                await WriteJsonAsync(stream, 200, json, ct).ConfigureAwait(false);
                return;
            }

            if (method == "POST" && path == "/api/action")
            {
                if (IsReadOnly)
                {
                    await WriteJsonAsync(stream, 403, "{\"ok\":false,\"error\":\"Modalità sola lettura (Read-Only) attiva.\"}", ct).ConfigureAwait(false);
                    return;
                }
                var action = ExtractJsonString(body, "action");
                if (string.IsNullOrWhiteSpace(action))
                {
                    await WriteJsonAsync(stream, 400, "{\"ok\":false,\"error\":\"Azione mancante.\"}", ct).ConfigureAwait(false);
                    return;
                }
                if (ActionHandler is null)
                {
                    await WriteJsonAsync(stream, 503, "{\"ok\":false,\"error\":\"Gestore azioni non disponibile.\"}", ct).ConfigureAwait(false);
                    return;
                }
                try
                {
                    var message = await ActionHandler(action.Trim().ToLowerInvariant()).ConfigureAwait(false);
                    var json = JsonSerializer.Serialize(new { ok = true, message }, JsonOptions);
                    await WriteJsonAsync(stream, 200, json, ct).ConfigureAwait(false);
                }
                catch (Exception ex)
                {
                    var json = JsonSerializer.Serialize(new { ok = false, error = ex.Message }, JsonOptions);
                    await WriteJsonAsync(stream, 400, json, ct).ConfigureAwait(false);
                }
                return;
            }

            if (method == "POST" && path == "/api/command")
            {
                if (IsReadOnly)
                {
                    await WriteJsonAsync(stream, 403, "{\"ok\":false,\"error\":\"Modalità sola lettura (Read-Only) attiva.\"}", ct).ConfigureAwait(false);
                    return;
                }
                var command = (ExtractJsonString(body, "command") ?? "").Replace('\r', ' ').Replace('\n', ' ').Trim();
                if (string.IsNullOrWhiteSpace(command) || command.Length > 512)
                {
                    await WriteJsonAsync(stream, 400, "{\"ok\":false,\"error\":\"Comando non valido (1-512 caratteri).\"}", ct).ConfigureAwait(false);
                    return;
                }
                if (CommandHandler is null)
                {
                    await WriteJsonAsync(stream, 503, "{\"ok\":false,\"error\":\"Console non disponibile.\"}", ct).ConfigureAwait(false);
                    return;
                }
                try
                {
                    var reply = await CommandHandler(command).ConfigureAwait(false);
                    var json = JsonSerializer.Serialize(new { ok = true, reply }, JsonOptions);
                    await WriteJsonAsync(stream, 200, json, ct).ConfigureAwait(false);
                }
                catch (Exception ex)
                {
                    var json = JsonSerializer.Serialize(new { ok = false, error = ex.Message }, JsonOptions);
                    await WriteJsonAsync(stream, 400, json, ct).ConfigureAwait(false);
                }
                return;
            }
        }

        await WriteJsonAsync(stream, 404, "{\"ok\":false,\"error\":\"Endpoint non trovato.\"}", ct).ConfigureAwait(false);
    }

    private bool RequiresAuth()
    {
        lock (_stateLock) return _requirePassword && !string.IsNullOrEmpty(_accessToken);
    }

    private bool IsAuthorized(Dictionary<string, string> headers)
    {
        bool requirePw;
        string expected;
        lock (_stateLock)
        {
            requirePw = _requirePassword;
            expected = _accessToken;
        }
        if (!requirePw || string.IsNullOrEmpty(expected)) return true;

        string? candidate = null;
        if (headers.TryGetValue("authorization", out var auth) &&
            auth.StartsWith("Bearer ", StringComparison.OrdinalIgnoreCase))
        {
            candidate = auth[7..].Trim();
        }
        else if (headers.TryGetValue("x-oalgo-token", out var headerToken))
        {
            candidate = headerToken.Trim();
        }

        if (string.IsNullOrEmpty(candidate)) return false;
        var a = Utf8NoBom.GetBytes(candidate);
        var b = Utf8NoBom.GetBytes(expected);
        return a.Length == b.Length && CryptographicOperations.FixedTimeEquals(a, b);
    }

    private static async Task<(string? Method, string? Target, Dictionary<string, string> Headers, string Body)> ReadHttpRequestAsync(
        NetworkStream stream,
        CancellationToken ct)
    {
        var buffer = new byte[MaxHeaderBytes];
        var filled = 0;
        var headerEnd = -1;

        while (filled < buffer.Length)
        {
            var n = await stream.ReadAsync(buffer.AsMemory(filled, buffer.Length - filled), ct).ConfigureAwait(false);
            if (n <= 0) break;
            filled += n;
            headerEnd = FindHeaderTerminator(buffer, filled);
            if (headerEnd >= 0) break;
        }

        if (headerEnd < 0)
            return (null, null, new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase), "");

        var headerText = Encoding.ASCII.GetString(buffer, 0, headerEnd);
        var lines = headerText.Split(["\r\n", "\n"], StringSplitOptions.None);
        if (lines.Length == 0)
            return (null, null, new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase), "");

        var reqParts = lines[0].Split(' ', 3, StringSplitOptions.RemoveEmptyEntries);
        if (reqParts.Length < 2)
            return (null, null, new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase), "");

        var method = reqParts[0].ToUpperInvariant();
        var target = reqParts[1];
        var headers = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        for (var i = 1; i < lines.Length; i++)
        {
            var colon = lines[i].IndexOf(':');
            if (colon <= 0) continue;
            var k = lines[i][..colon].Trim();
            var v = lines[i][(colon + 1)..].Trim();
            headers[k] = v;
        }

        var contentLength = 0;
        if (headers.TryGetValue("content-length", out var clStr) && int.TryParse(clStr, out var parsedCl))
            contentLength = Math.Clamp(parsedCl, 0, MaxBodyBytes);

        var bodyStart = headerEnd + 4;
        if (headerEnd + 2 <= filled && buffer[headerEnd] == '\n' && buffer[headerEnd + 1] == '\n')
            bodyStart = headerEnd + 2;

        var body = "";
        if (contentLength > 0)
        {
            var bodyBytes = new byte[contentLength];
            var already = Math.Max(0, Math.Min(contentLength, filled - bodyStart));
            if (already > 0)
                Buffer.BlockCopy(buffer, bodyStart, bodyBytes, 0, already);

            var pos = already;
            while (pos < contentLength)
            {
                var n = await stream.ReadAsync(bodyBytes.AsMemory(pos, contentLength - pos), ct).ConfigureAwait(false);
                if (n <= 0) break;
                pos += n;
            }
            body = Utf8NoBom.GetString(bodyBytes, 0, pos);
        }

        return (method, target, headers, body);
    }

    private static int FindHeaderTerminator(byte[] buf, int len)
    {
        for (var i = 0; i <= len - 4; i++)
        {
            if (buf[i] == '\r' && buf[i + 1] == '\n' && buf[i + 2] == '\r' && buf[i + 3] == '\n')
                return i;
        }
        return -1;
    }

    private static long ParseLongQuery(string query, string key, long fallback)
    {
        if (string.IsNullOrEmpty(query)) return fallback;
        foreach (var pair in query.Split('&', StringSplitOptions.RemoveEmptyEntries))
        {
            var eq = pair.IndexOf('=');
            if (eq <= 0) continue;
            if (!string.Equals(pair[..eq], key, StringComparison.OrdinalIgnoreCase)) continue;
            return long.TryParse(pair[(eq + 1)..], out var v) ? v : fallback;
        }
        return fallback;
    }

    private static string? ExtractJsonString(string json, string property)
    {
        if (string.IsNullOrWhiteSpace(json)) return null;
        try
        {
            using var doc = JsonDocument.Parse(json);
            if (doc.RootElement.ValueKind == JsonValueKind.Object &&
                doc.RootElement.TryGetProperty(property, out var val) &&
                val.ValueKind == JsonValueKind.String)
            {
                return val.GetString();
            }
        }
        catch { }
        return null;
    }

    private static Task WriteJsonAsync(NetworkStream stream, int statusCode, string json, CancellationToken ct)
    {
        var reason = statusCode switch
        {
            200 => "OK",
            400 => "Bad Request",
            401 => "Unauthorized",
            403 => "Forbidden",
            404 => "Not Found",
            503 => "Service Unavailable",
            _ => "Error"
        };
        return WriteResponseAsync(stream, statusCode, reason, "application/json; charset=utf-8", Utf8NoBom.GetBytes(json), ct);
    }

    private static async Task WriteResponseAsync(
        NetworkStream stream,
        int statusCode,
        string reason,
        string contentType,
        byte[] payload,
        CancellationToken ct)
    {
        var header =
            $"HTTP/1.1 {statusCode} {reason}\r\n" +
            $"Content-Type: {contentType}\r\n" +
            $"Content-Length: {payload.Length}\r\n" +
            "Cache-Control: no-store\r\n" +
            "Connection: close\r\n\r\n";
        var headerBytes = Encoding.ASCII.GetBytes(header);
        await stream.WriteAsync(headerBytes, ct).ConfigureAwait(false);
        if (payload.Length > 0)
            await stream.WriteAsync(payload, ct).ConfigureAwait(false);
    }

    private static string BuildDashboardHtml(bool requiresAuth, bool readOnly)
    {
        var authFlag = requiresAuth ? "true" : "false";
        var readOnlyFlag = readOnly ? "true" : "false";
        var roBadge = readOnly ? "<span class=\"pill\" style=\"color:var(--warn);border-color:rgba(251,191,36,.45);margin-left:8px\">SOLA LETTURA</span>" : "";
        return $$"""
<!DOCTYPE html>
<html lang="it">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OalgoCraft Server — Pannello Web</title>
<style>
  :root {
    --bg: #0f131b; --card: #171d29; --card2: #1e2636; --edge: #303c55;
    --ink: #ecf1fa; --muted: #98a6c0; --accent: #7b6dff; --good: #34d399;
    --warn: #fbbf24; --bad: #f87171;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--ink); font-family: "Segoe UI", system-ui, sans-serif; }
  .wrap { max-width: 1120px; margin: 0 auto; padding: 20px 16px 36px; }
  .top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 18px; }
  .brand { font-size: 20px; font-weight: 700; letter-spacing: .04em; }
  .pill { padding: 6px 12px; border-radius: 999px; font-size: 13px; font-weight: 600; background: var(--card2); border: 1px solid var(--edge); }
  .pill.on { color: var(--good); border-color: rgba(52,211,153,.4); }
  .pill.off { color: var(--muted); }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-bottom: 16px; }
  .tile { background: var(--card); border: 1px solid var(--edge); border-radius: 10px; padding: 12px 14px; }
  .tile .k { font-size: 11px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin-bottom: 6px; }
  .tile .v { font-size: 18px; font-weight: 700; }
  .card { background: var(--card); border: 1px solid var(--edge); border-radius: 12px; padding: 14px 16px; margin-bottom: 16px; }
  .card h2 { margin: 0 0 10px; font-size: 13px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); }
  .actions { display: flex; flex-wrap: wrap; gap: 10px; }
  button { cursor: pointer; border: 1px solid var(--edge); border-radius: 8px; padding: 9px 14px; font-weight: 600; color: var(--ink); background: var(--card2); }
  button.primary { background: var(--accent); border-color: var(--accent); }
  button.danger { background: #991b1b; border-color: #b91c1c; }
  button:disabled { opacity: .5; cursor: not-allowed; }
  pre { margin: 0; background: #0a0d13; border: 1px solid var(--edge); border-radius: 8px; padding: 12px; height: 320px; overflow: auto; font-size: 12px; line-height: 1.45; white-space: pre-wrap; word-break: break-word; }
  .cmdrow { display: flex; gap: 8px; margin-top: 10px; }
  input { flex: 1; background: #0a0d13; color: var(--ink); border: 1px solid var(--edge); border-radius: 8px; padding: 9px 12px; font-size: 14px; }
  .auth { position: fixed; inset: 0; background: rgba(9,12,18,.92); display: none; align-items: center; justify-content: center; padding: 16px; z-index: 20; }
  .authbox { width: 100%; max-width: 380px; background: var(--card); border: 1px solid var(--edge); border-radius: 12px; padding: 20px; }
  .msg { font-size: 13px; color: var(--warn); min-height: 18px; margin-top: 8px; }
  .infopc { white-space: pre-line; font-size: 13px; line-height: 1.5; }
</style>
</head>
<body>
<div class="auth" id="authModal">
  <div class="authbox">
    <h2 style="margin:0 0 8px;font-size:16px">Accesso OalgoCraft Server</h2>
    <p style="margin:0 0 12px;color:var(--muted);font-size:13px">Inserisci la password web configurata in Settings → Web Server.</p>
    <input id="tokenInput" type="password" placeholder="Password web" />
    <div style="display:flex;gap:8px;margin-top:12px">
      <button class="primary" style="flex:1" onclick="saveToken()">Accedi</button>
    </div>
    <div class="msg" id="authErr"></div>
  </div>
</div>

<div class="wrap">
  <div class="top">
    <div class="brand">OALGOCRAFT SERVER — WEB CONSOLE{{roBadge}}</div>
    <div class="pill off" id="statePill">Connessione…</div>
  </div>

  <div class="grid">
    <div class="tile"><div class="k">Giocatori</div><div class="v" id="vPlayers">—</div></div>
    <div class="tile"><div class="k">TPS / MSPT</div><div class="v" id="vTps">—</div></div>
    <div class="tile"><div class="k">CPU</div><div class="v" id="vCpu">—</div></div>
    <div class="tile"><div class="k">RAM</div><div class="v" id="vRam">—</div></div>
    <div class="tile"><div class="k">GPU</div><div class="v" id="vGpu">—</div></div>
  </div>

  <div class="card">
    <h2>Controllo Server</h2>
    <div class="actions">
      <button class="primary" onclick="sendAction('start')">Avvia Server</button>
      <button class="danger" onclick="sendAction('stop')">Ferma Server</button>
      <button onclick="sendAction('restart')">Riavvia</button>
      <button onclick="sendAction('save')">Salva Mondo</button>
      <button id="logoutBtn" style="display:none;margin-left:auto" onclick="clearToken()">Cambia Token</button>
    </div>
    <div class="msg" id="actionMsg"></div>
  </div>

  <div class="card">
    <h2>INFO PC</h2>
    <div class="infopc" id="vInfoPc">—</div>
  </div>

  <div class="card">
    <h2>Console Live</h2>
    <pre id="logBox"></pre>
    <form class="cmdrow" onsubmit="sendCmd(event)">
      <input id="cmdInput" placeholder="Comando console (es. list, say ciao, neoforge tps)" autocomplete="off" />
      <button class="primary" type="submit">Invia</button>
    </form>
  </div>
</div>

<script>
const REQUIRES_AUTH = {{authFlag}};
const READ_ONLY = {{readOnlyFlag}};
let logSeq = 0;
function getToken() { return localStorage.getItem('oalgo_web_token') || ''; }
function authHeaders() {
  const t = getToken();
  return t ? { 'Authorization': 'Bearer ' + t, 'Content-Type': 'application/json' } : { 'Content-Type': 'application/json' };
}
function showAuth(err) {
  document.getElementById('authErr').textContent = err || '';
  document.getElementById('authModal').style.display = 'flex';
}
function saveToken() {
  const val = document.getElementById('tokenInput').value.trim();
  if (!val) return;
  localStorage.setItem('oalgo_web_token', val);
  document.getElementById('authModal').style.display = 'none';
  pollAll();
}
function clearToken() {
  localStorage.removeItem('oalgo_web_token');
  showAuth('');
}
async function apiFetch(url, opts) {
  const res = await fetch(url, { ...(opts || {}), headers: authHeaders() });
  if (res.status === 401) {
    showAuth('Token non valido o mancante.');
    throw new Error('Unauthorized');
  }
  return await res.json();
}
async function pollStatus() {
  const r = await apiFetch('/api/status');
  if (!r.ok) return;
  const d = r.data;
  const pill = document.getElementById('statePill');
  pill.textContent = d.stateLabel || (d.serverRunning ? 'Online' : 'Offline');
  pill.className = 'pill ' + (d.serverRunning || d.externalActive ? 'on' : 'off');
  document.getElementById('vPlayers').textContent = d.onlinePlayers + ' / ' + d.maxPlayers;
  document.getElementById('vTps').textContent = d.tps != null ? d.tps.toFixed(1) + ' TPS' + (d.mspt != null ? ' (' + d.mspt.toFixed(1) + 'ms)' : '') : '—';
  document.getElementById('vCpu').textContent = d.cpuSummary || '—';
  document.getElementById('vRam').textContent = d.ramSummary || '—';
  document.getElementById('vGpu').textContent = d.gpuSummary || '—';
  document.getElementById('vInfoPc').textContent = d.infoPcSummary || '—';
}
async function pollLogs() {
  const r = await apiFetch('/api/logs?after=' + logSeq);
  if (!r.ok) return;
  logSeq = r.data.latestSeq || logSeq;
  if (r.data.lines && r.data.lines.length) {
    const box = document.getElementById('logBox');
    const atBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    box.textContent += (box.textContent ? '\n' : '') + r.data.lines.join('\n');
    if (atBottom) box.scrollTop = box.scrollHeight;
  }
}
async function sendAction(action) {
  const msg = document.getElementById('actionMsg');
  msg.textContent = 'Invio azione…';
  try {
    const r = await apiFetch('/api/action', { method: 'POST', body: JSON.stringify({ action }) });
    msg.textContent = r.ok ? (r.message || 'Fatto.') : (r.error || 'Errore');
    setTimeout(pollStatus, 500);
  } catch (e) { msg.textContent = e.message; }
}
async function sendCmd(ev) {
  ev.preventDefault();
  const inp = document.getElementById('cmdInput');
  const cmd = inp.value.trim();
  if (!cmd) return;
  const msg = document.getElementById('actionMsg');
  try {
    const r = await apiFetch('/api/command', { method: 'POST', body: JSON.stringify({ command: cmd }) });
    msg.textContent = r.ok ? (r.reply || 'Comando inviato.') : (r.error || 'Errore');
    if (r.ok) inp.value = '';
    setTimeout(pollLogs, 350);
  } catch (e) { msg.textContent = e.message; }
}
async function pollAll() {
  try { await Promise.all([pollStatus(), pollLogs()]); } catch {}
}
if (READ_ONLY) {
  document.querySelectorAll('.actions button').forEach(b => { if (b.id !== 'logoutBtn') b.disabled = true; });
  const ci = document.getElementById('cmdInput');
  if (ci) { ci.disabled = true; ci.placeholder = 'Modalità sola lettura attiva'; }
  const sb = document.querySelector('.cmdrow button');
  if (sb) sb.disabled = true;
}
if (REQUIRES_AUTH) {
  document.getElementById('logoutBtn').style.display = 'inline-block';
  if (!getToken()) showAuth('');
}
pollAll();
setInterval(pollStatus, 2500);
setInterval(pollLogs, 1500);
</script>
</body>
</html>
""";
    }
}
