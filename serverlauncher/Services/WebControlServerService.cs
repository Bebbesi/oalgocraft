using System.Buffers;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace NeoForgeServerManager.Services;

public sealed record TailscaleNetworkInfo(
    bool IsConnected,
    string? Ipv4,
    string? MagicDnsName);

public sealed record WebPanelDetailsSnapshot(
    string? ActiveWorld,
    string? LevelSeed,
    IReadOnlyList<string> Worlds,
    IReadOnlyList<string> Mods,
    IReadOnlyList<string> Ops,
    IReadOnlyList<string> Whitelist,
    IReadOnlyList<string> Banned);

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
    IReadOnlyList<string> PlayerNames,
    string CpuTemp = "—",
    string GpuTemp = "—",
    string GpuMemory = "—",
    string HardwareSummary = "—",
    string WatchdogOalgoState = "—",
    string WatchdogOalgoDetail = "",
    int ScheduledRestartMinutes = 0,
    string WatchdogDrakeState = "—",
    string WatchdogDrakeDetail = "",
    int WatchdogDrakeMinutes = 0,
    string CudaSummary = "—",
    string JavaPath = "java",
    bool EulaAccepted = true);

public sealed record WebPanelLogBatch(long LatestSeq, IReadOnlyList<string> Lines);

public sealed class WebControlServerService : IDisposable
{
    private const int MaxLogLines = 500;
    private const int MaxHeaderBytes = 16 * 1024;
    private const int MaxBodyBytes = 16 * 1024;
    private const int MaxConcurrentConnections = 16;
    private const int MaxConcurrentSseConnections = 8;
    private const int RequestTimeoutMs = 5000;
    private const int SseStatusIntervalMs = 2500;
    private const int SseLogCoalesceMs = 120;
    private const int SseKeepAliveMs = 15000;
    private const int MaxPooledResponseBytes = 64 * 1024;

    private static readonly UTF8Encoding Utf8NoBom = new(encoderShouldEmitUTF8Identifier: false);
    private static readonly JsonSerializerOptions JsonOptions = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };
    private static readonly TimeSpan NetworkCacheTtl = TimeSpan.FromSeconds(10);
    private static readonly TimeSpan TailscaleDnsPositiveTtl = TimeSpan.FromSeconds(30);
    private static readonly TimeSpan TailscaleDnsNegativeTtl = TimeSpan.FromSeconds(120);

    private readonly record struct NetworkSnapshot(
        string? LanIpv4,
        string? TailscaleIpv4,
        bool TailscaleInterfaceUp,
        IReadOnlyList<string> AllIpv4,
        DateTime ExpiresUtc);

    private readonly record struct CachedAsset(byte[] Bytes, string ETag);
    private readonly record struct ListenerState(bool Running, string BindAddress, string BoundIpDisplay, int Port);

    private readonly object _stateLock = new();
    private readonly object _logLock = new();
    private readonly string[] _logRing = new string[MaxLogLines];
    private int _logHead;
    private int _logCount;
    private long _logSeq;
    private TaskCompletionSource<bool> _logSignal = new(TaskCreationOptions.RunContinuationsAsynchronously);

    private readonly SemaphoreSlim _connSemaphore = new(MaxConcurrentConnections, MaxConcurrentConnections);
    private readonly SemaphoreSlim _sseSemaphore = new(MaxConcurrentSseConnections, MaxConcurrentSseConnections);
    private int _activeSseClients;

    private TcpListener? _listener;
    private CancellationTokenSource? _cts;
    private Task? _acceptTask;
    private int _disposed;

    private string _bindAddress = AppSettings.DefaultWebPanelBindAddress;
    private string _boundIpDisplay = AppSettings.DefaultWebPanelBindAddress;
    private int _port = AppSettings.DefaultWebPanelPort;
    private string _accessToken = "";
    private bool _requirePassword = true;
    private bool _readOnly;

    private static readonly object NetworkCacheLock = new();
    private static NetworkSnapshot? _cachedNetwork;
    private static readonly object TailscaleCacheLock = new();
    private static readonly SemaphoreSlim TailscaleProbeGate = new(1, 1);
    private static TailscaleNetworkInfo? _cachedTailscale;
    private static string? _cachedTailscaleDnsForIp;
    private static string? _cachedTailscaleDnsName;
    private static DateTime _cachedTailscaleDnsExpiresUtc = DateTime.MinValue;
    private static DateTime _cachedTailscaleExpiresUtc = DateTime.MinValue;
    private static int _tailscaleRefreshInFlight;

    private static readonly ConcurrentDictionary<string, CachedAsset?> EmbeddedAssetCache = new(StringComparer.Ordinal);
    private static readonly ConcurrentDictionary<(bool Auth, bool ReadOnly, string Mc, string Neo), byte[]> DashboardHtmlCache = new();

    public Func<WebPanelStatusSnapshot>? StatusProvider { get; set; }
    public Func<WebPanelDetailsSnapshot>? DetailsProvider { get; set; }
    public Func<string, Task<string>>? ActionHandler { get; set; }
    public Func<string, Task<string>>? CommandHandler { get; set; }

    public int ActiveSseClients => Volatile.Read(ref _activeSseClients);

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
            var s = GetListenerState();
            if (!s.Running) return "";
            if (string.Equals(s.BindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal))
                return $"http://{s.BoundIpDisplay}:{s.Port}/";
            return $"http://127.0.0.1:{s.Port}/";
        }
    }

    public string ActiveLanUrl
    {
        get
        {
            var s = GetListenerState();
            if (!s.Running || !string.Equals(s.BindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal))
                return "";
            var lanIp = GetNetworkSnapshot().LanIpv4;
            return string.IsNullOrWhiteSpace(lanIp) ? "" : $"http://{lanIp}:{s.Port}/";
        }
    }

    public string ActiveTailscaleUrl
    {
        get
        {
            var s = GetListenerState();
            if (!s.Running) return "";
            if (string.Equals(s.BindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal))
                return $"http://{s.BoundIpDisplay}:{s.Port}/";
            if (!string.Equals(s.BindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal))
                return "";
            var ts = DetectTailscaleInfo();
            return string.IsNullOrWhiteSpace(ts.Ipv4) ? "" : $"http://{ts.Ipv4}:{s.Port}/";
        }
    }

    public string ActiveTailscaleDnsUrl
    {
        get
        {
            var s = GetListenerState();
            if (!s.Running) return "";
            if (!string.Equals(s.BindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal) &&
                !string.Equals(s.BindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal))
                return "";
            var ts = DetectTailscaleInfo();
            return string.IsNullOrWhiteSpace(ts.MagicDnsName) ? "" : $"http://{ts.MagicDnsName}:{s.Port}/";
        }
    }

    private ListenerState GetListenerState()
    {
        lock (_stateLock)
            return new ListenerState(_listener is not null, _bindAddress, _boundIpDisplay, _port);
    }

    public IReadOnlyList<string> GetReachableUrls()
        => BuildReachableUrls(GetListenerState(), DetectTailscaleInfo(), GetNetworkSnapshot());

    public IReadOnlyList<string> GetCachedReachableUrls()
        => BuildReachableUrls(GetListenerState(), GetCachedTailscaleInfo(), GetNetworkSnapshot());

    private static IReadOnlyList<string> BuildReachableUrls(
        ListenerState state,
        TailscaleNetworkInfo tsInfo,
        NetworkSnapshot net)
    {
        if (!state.Running) return Array.Empty<string>();

        var urls = new List<string>(4);
        static void AddUnique(List<string> target, string url)
        {
            if (!string.IsNullOrWhiteSpace(url) && !target.Contains(url, StringComparer.OrdinalIgnoreCase))
                target.Add(url);
        }

        if (string.Equals(state.BindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal))
        {
            AddUnique(urls, $"http://{state.BoundIpDisplay}:{state.Port}/");
            if (!string.IsNullOrWhiteSpace(tsInfo.MagicDnsName))
                AddUnique(urls, $"http://{tsInfo.MagicDnsName}:{state.Port}/");
            return urls;
        }

        AddUnique(urls, $"http://localhost:{state.Port}/");
        if (!string.Equals(state.BindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal))
            return urls;

        if (!string.IsNullOrWhiteSpace(tsInfo.Ipv4))
            AddUnique(urls, $"http://{tsInfo.Ipv4}:{state.Port}/");
        if (!string.IsNullOrWhiteSpace(tsInfo.MagicDnsName))
            AddUnique(urls, $"http://{tsInfo.MagicDnsName}:{state.Port}/");

        for (var i = 0; i < net.AllIpv4.Count; i++)
            AddUnique(urls, $"http://{net.AllIpv4[i]}:{state.Port}/");
        return urls;
    }

    public static bool IsTailscaleIpv4(IPAddress address)
    {
        if (address.AddressFamily != AddressFamily.InterNetwork) return false;
        var bytes = address.GetAddressBytes();
        // RFC 6598 CGNAT range 100.64.0.0/10 used by Tailscale
        return bytes.Length == 4 && bytes[0] == 100 && bytes[1] >= 64 && bytes[1] <= 127;
    }

    /// <summary>Returns the cached Tailscale state without ever spawning a subprocess on the caller's thread.</summary>
    public static TailscaleNetworkInfo GetCachedTailscaleInfo()
    {
        lock (TailscaleCacheLock)
        {
            if (_cachedTailscale is not null && DateTime.UtcNow < _cachedTailscaleExpiresUtc)
                return _cachedTailscale;
        }
        var net = GetNetworkSnapshot();
        lock (TailscaleCacheLock)
        {
            var dns = string.Equals(_cachedTailscaleDnsForIp, net.TailscaleIpv4, StringComparison.Ordinal)
                ? _cachedTailscaleDnsName
                : null;
            return new TailscaleNetworkInfo(net.TailscaleIpv4 is not null, net.TailscaleIpv4, dns);
        }
    }

    /// <summary>Triggers a non-blocking background refresh of Tailscale DNS metadata if cache is stale.</summary>
    public static bool TryScheduleTailscaleRefresh(Action<TailscaleNetworkInfo>? onUpdated = null)
    {
        lock (TailscaleCacheLock)
        {
            if (_cachedTailscale is not null && DateTime.UtcNow < _cachedTailscaleExpiresUtc)
                return false;
        }
        if (Interlocked.CompareExchange(ref _tailscaleRefreshInFlight, 1, 0) != 0)
            return false;
        _ = Task.Run(() =>
        {
            try
            {
                var info = DetectTailscaleInfo(forceRefresh: false);
                onUpdated?.Invoke(info);
            }
            catch { }
            finally
            {
                Interlocked.Exchange(ref _tailscaleRefreshInFlight, 0);
            }
        });
        return true;
    }

    public static TailscaleNetworkInfo DetectTailscaleInfo(bool forceRefresh = false)
    {
        var now = DateTime.UtcNow;
        if (!forceRefresh)
        {
            lock (TailscaleCacheLock)
            {
                if (_cachedTailscale is not null && now < _cachedTailscaleExpiresUtc)
                    return _cachedTailscale;
            }
        }

        // Prevent concurrent callers from stampede-spawning tailscale.exe.
        var entered = TailscaleProbeGate.Wait(forceRefresh ? TimeSpan.FromSeconds(3) : TimeSpan.FromMilliseconds(50));
        if (!entered)
            return GetCachedTailscaleInfo();

        try
        {
            now = DateTime.UtcNow;
            if (!forceRefresh)
            {
                lock (TailscaleCacheLock)
                {
                    if (_cachedTailscale is not null && now < _cachedTailscaleExpiresUtc)
                        return _cachedTailscale;
                }
            }

            var net = GetNetworkSnapshot(forceRefresh);
            var tsIp = net.TailscaleIpv4;
            string? dnsName = null;
            var dnsTtl = TailscaleDnsNegativeTtl;

            if (tsIp is not null)
            {
                bool reuseCachedDns;
                lock (TailscaleCacheLock)
                {
                    reuseCachedDns = !forceRefresh &&
                                     string.Equals(_cachedTailscaleDnsForIp, tsIp, StringComparison.Ordinal) &&
                                     now < _cachedTailscaleDnsExpiresUtc;
                    if (reuseCachedDns) dnsName = _cachedTailscaleDnsName;
                }

                if (!reuseCachedDns)
                {
                    dnsName = QueryTailscaleDnsName();
                    dnsTtl = dnsName is not null ? TailscaleDnsPositiveTtl : TailscaleDnsNegativeTtl;
                    lock (TailscaleCacheLock)
                    {
                        _cachedTailscaleDnsForIp = tsIp;
                        _cachedTailscaleDnsName = dnsName;
                        _cachedTailscaleDnsExpiresUtc = DateTime.UtcNow.Add(dnsTtl);
                    }
                }
                else
                {
                    dnsTtl = TailscaleDnsPositiveTtl;
                }
            }
            else
            {
                lock (TailscaleCacheLock)
                {
                    _cachedTailscaleDnsForIp = null;
                    _cachedTailscaleDnsName = null;
                    _cachedTailscaleDnsExpiresUtc = DateTime.UtcNow.Add(NetworkCacheTtl);
                }
            }

            var result = new TailscaleNetworkInfo(tsIp is not null, tsIp, dnsName);
            lock (TailscaleCacheLock)
            {
                _cachedTailscale = result;
                // Re-check NICs every NetworkCacheTtl; DNS CLI query uses its own longer backoff.
                _cachedTailscaleExpiresUtc = DateTime.UtcNow.Add(tsIp is not null ? TimeSpan.FromSeconds(15) : NetworkCacheTtl);
            }
            return result;
        }
        finally
        {
            TailscaleProbeGate.Release();
        }
    }

    private static string? QueryTailscaleDnsName()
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
            if (proc is null) return null;
            var stdout = proc.StandardOutput.ReadToEndAsync();
            var stderr = proc.StandardError.ReadToEndAsync();
            if (proc.WaitForExit(1500) && proc.ExitCode == 0)
            {
                HostMonitorService.ObserveFaults(stderr);
                using var doc = JsonDocument.Parse(stdout.GetAwaiter().GetResult());
                if (doc.RootElement.TryGetProperty("Self", out var selfEl) &&
                    selfEl.TryGetProperty("DNSName", out var dnsEl) &&
                    dnsEl.ValueKind == JsonValueKind.String)
                {
                    var raw = (dnsEl.GetString() ?? "").Trim().TrimEnd('.');
                    if (!string.IsNullOrWhiteSpace(raw)) return raw;
                }
            }
            else
            {
                try { if (!proc.HasExited) proc.Kill(entireProcessTree: true); } catch { }
                HostMonitorService.ObserveFaults(stdout, stderr);
            }
        }
        catch { }
        return null;
    }

    private static NetworkSnapshot GetNetworkSnapshot(bool forceRefresh = false)
    {
        var now = DateTime.UtcNow;
        if (!forceRefresh)
        {
            lock (NetworkCacheLock)
            {
                if (_cachedNetwork is { } cached && now < cached.ExpiresUtc)
                    return cached;
            }
        }

        string? lanWithGateway = null;
        string? lanFallback = null;
        string? tsIfaceIp = null;
        string? tsFallbackIp = null;
        var allIpv4 = new List<string>();

        try
        {
            foreach (var ni in NetworkInterface.GetAllNetworkInterfaces())
            {
                if (ni.OperationalStatus != OperationalStatus.Up) continue;
                if (ni.NetworkInterfaceType == NetworkInterfaceType.Loopback) continue;

                var isTunnel = ni.NetworkInterfaceType == NetworkInterfaceType.Tunnel;
                var isTailscaleIface = ni.Name.Contains("Tailscale", StringComparison.OrdinalIgnoreCase) ||
                                       ni.Description.Contains("Tailscale", StringComparison.OrdinalIgnoreCase);
                var props = ni.GetIPProperties();
                var hasGateway = !isTunnel && props.GatewayAddresses.Any(g =>
                    g.Address.AddressFamily == AddressFamily.InterNetwork && !IPAddress.IsLoopback(g.Address));

                foreach (var ua in props.UnicastAddresses)
                {
                    if (ua.Address.AddressFamily != AddressFamily.InterNetwork || IPAddress.IsLoopback(ua.Address))
                        continue;
                    var addr = ua.Address.ToString();
                    if (addr.StartsWith("169.254.", StringComparison.Ordinal)) continue;

                    if (!allIpv4.Contains(addr, StringComparer.Ordinal))
                        allIpv4.Add(addr);

                    if (!isTunnel)
                    {
                        if (hasGateway && lanWithGateway is null) lanWithGateway = addr;
                        else lanFallback ??= addr;
                    }

                    if (IsTailscaleIpv4(ua.Address))
                    {
                        if (isTailscaleIface) tsIfaceIp ??= addr;
                        else tsFallbackIp ??= addr;
                    }
                }
            }
        }
        catch { }

        var snap = new NetworkSnapshot(
            lanWithGateway ?? lanFallback,
            tsIfaceIp ?? tsFallbackIp,
            tsIfaceIp is not null,
            allIpv4.Count == 0 ? Array.Empty<string>() : allIpv4.ToArray(),
            DateTime.UtcNow.Add(NetworkCacheTtl));
        lock (NetworkCacheLock)
            _cachedNetwork = snap;
        return snap;
    }

    public static IReadOnlyList<string> DetectAllIpv4Addresses() => GetNetworkSnapshot().AllIpv4;

    public static string GenerateSecureToken()
    {
        Span<byte> bytes = stackalloc byte[18];
        RandomNumberGenerator.Fill(bytes);
        return Convert.ToBase64String(bytes)
            .Replace('+', '-')
            .Replace('/', '_')
            .TrimEnd('=');
    }

    public static string? DetectLanIpv4() => GetNetworkSnapshot().LanIpv4;

    public void RecordLogLine(string? line)
    {
        if (string.IsNullOrEmpty(line)) return;
        TaskCompletionSource<bool>? toSignal = null;
        var span = line.AsSpan();
        lock (_logLock)
        {
            while (true)
            {
                var nl = span.IndexOf('\n');
                var part = nl >= 0 ? span[..nl] : span;
                if (part.Length > 0 && part[^1] == '\r')
                    part = part[..^1];
                var clean = part.IndexOf('\r') >= 0 ? part.ToString().Replace("\r", "") : part.ToString();

                if (_logCount < MaxLogLines)
                {
                    var idx = (_logHead + _logCount) % MaxLogLines;
                    _logRing[idx] = clean;
                    _logCount++;
                }
                else
                {
                    _logRing[_logHead] = clean;
                    _logHead = (_logHead + 1) % MaxLogLines;
                }
                _logSeq++;

                if (nl < 0) break;
                span = span[(nl + 1)..];
            }

            toSignal = _logSignal;
            _logSignal = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        }
        toSignal.TrySetResult(true);
    }

    public WebPanelLogBatch GetLogsAfter(long afterSeq)
    {
        lock (_logLock)
        {
            var total = _logCount;
            var firstSeq = _logSeq - total;
            if (afterSeq >= _logSeq || total == 0)
                return new WebPanelLogBatch(_logSeq, Array.Empty<string>());

            var skip = afterSeq <= firstSeq ? 0 : (int)(afterSeq - firstSeq);
            var count = total - skip;
            if (count <= 0)
                return new WebPanelLogBatch(_logSeq, Array.Empty<string>());

            var lines = new string[count];
            var start = (_logHead + skip) % MaxLogLines;
            var firstChunk = Math.Min(count, MaxLogLines - start);
            Array.Copy(_logRing, start, lines, 0, firstChunk);
            if (firstChunk < count)
                Array.Copy(_logRing, 0, lines, firstChunk, count - firstChunk);
            return new WebPanelLogBatch(_logSeq, lines);
        }
    }

    private Task WaitForLogAfterAsync(long afterSeq, CancellationToken ct)
    {
        Task waitTask;
        lock (_logLock)
        {
            if (_logSeq > afterSeq) return Task.CompletedTask;
            waitTask = _logSignal.Task;
        }
        return ct.CanBeCanceled ? waitTask.WaitAsync(ct) : waitTask;
    }

    public void ApplySettings(
        bool enabled,
        string? bindAddress,
        int port,
        string? accessToken,
        bool requirePassword = true,
        bool readOnly = false)
    {
        ObjectDisposedException.ThrowIf(Volatile.Read(ref _disposed) != 0, this);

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
        if (Interlocked.Exchange(ref _disposed, 1) != 0) return;
        Stop();
        // _connSemaphore and _sseSemaphore never access AvailableWaitHandle (no OS kernel handle allocated);
        // intentionally left undisposed so in-flight HTTP/SSE client tasks never race ObjectDisposedException.
    }

    private async Task AcceptLoopAsync(TcpListener listener, CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            TcpClient? client = null;
            try
            {
                client = await listener.AcceptTcpClientAsync(ct).ConfigureAwait(false);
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
                try { await Task.Delay(50, ct).ConfigureAwait(false); } catch (OperationCanceledException) { break; }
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
                var holdingConnSlot = true;
                var holdingSseSlot = false;
                try
                {
                    client.NoDelay = true;
                    await HandleClientAsync(
                        client,
                        ct,
                        onUpgradeToSse: () =>
                        {
                            if (!_sseSemaphore.Wait(0)) return false;
                            holdingSseSlot = true;
                            Interlocked.Increment(ref _activeSseClients);
                            if (holdingConnSlot)
                            {
                                holdingConnSlot = false;
                                try { _connSemaphore.Release(); } catch { }
                            }
                            return true;
                        }).ConfigureAwait(false);
                }
                catch { }
                finally
                {
                    try { client.Close(); } catch { }
                    if (holdingSseSlot)
                    {
                        Interlocked.Decrement(ref _activeSseClients);
                        try { _sseSemaphore.Release(); } catch { }
                    }
                    if (holdingConnSlot)
                    {
                        try { _connSemaphore.Release(); } catch { }
                    }
                }
            });
        }
    }

    private async Task HandleClientAsync(TcpClient client, CancellationToken serverCt, Func<bool> onUpgradeToSse)
    {
        using var reqCts = CancellationTokenSource.CreateLinkedTokenSource(serverCt);
        reqCts.CancelAfter(RequestTimeoutMs);
        var ct = reqCts.Token;

        using var stream = client.GetStream();
        var (method, target, headers, body, tooLarge) = await ReadHttpRequestAsync(stream, ct).ConfigureAwait(false);
        if (tooLarge)
        {
            await WriteJsonAsync(stream, 413, "{\"ok\":false,\"error\":\"Richiesta troppo grande.\"}"u8, ct).ConfigureAwait(false);
            await FlushAndDrainForCloseAsync(client, stream, ct).ConfigureAwait(false);
            return;
        }
        if (method is null || target is null)
        {
            await WriteJsonAsync(stream, 400, "{\"ok\":false,\"error\":\"Richiesta HTTP non valida.\"}"u8, ct).ConfigureAwait(false);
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
            var payload = GetCachedDashboardHtmlBytes(RequiresAuth(), IsReadOnly, PackPlatform.Minecraft, PackPlatform.NeoForge);
            await WriteResponseAsync(stream, 200, "OK", "text/html; charset=utf-8", payload, ct).ConfigureAwait(false);
            return;
        }

        if (method == "GET")
        {
            var asset = path switch
            {
                "/assets/sky.png" => ("OalgoCraft.Assets.sky.png", "image/png"),
                "/assets/far.png" => ("OalgoCraft.Assets.far.png", "image/png"),
                "/assets/near.png" => ("OalgoCraft.Assets.near.png", "image/png"),
                "/favicon.ico" => ("OalgoCraft.Assets.oalgocraft.ico", "image/x-icon"),
                _ => ((string?)null, "")
            };
            if (asset.Item1 is not null)
            {
                var cached = LoadEmbeddedAsset(asset.Item1);
                if (cached is { } hit)
                {
                    if (IfNoneMatchHit(headers, hit.ETag))
                    {
                        await WriteNotModifiedAsync(stream, hit.ETag, "public, max-age=86400", ct).ConfigureAwait(false);
                        return;
                    }
                    await WriteResponseAsync(stream, 200, "OK", asset.Item2, hit.Bytes, ct,
                        cacheControl: "public, max-age=86400", eTag: hit.ETag).ConfigureAwait(false);
                    return;
                }
            }
        }

        if (path.StartsWith("/api/", StringComparison.Ordinal))
        {
            if (!IsAuthorized(headers))
            {
                await WriteJsonAsync(stream, 401, "{\"ok\":false,\"error\":\"Password web non valida o mancante.\"}"u8, ct).ConfigureAwait(false);
                return;
            }

            if (method == "GET" && path == "/api/stream")
            {
                if (!onUpgradeToSse())
                {
                    await WriteJsonAsync(stream, 503, "{\"ok\":false,\"error\":\"Limite connessioni live SSE raggiunto.\"}"u8, ct).ConfigureAwait(false);
                    return;
                }
                var afterSeq = ParseLongQuery(query, "after", 0);
                // Cancel the short REST timeout before entering the long-lived SSE loop (each write uses its own timeout).
                reqCts.Dispose();
                await HandleSseClientAsync(stream, afterSeq, serverCt).ConfigureAwait(false);
                return;
            }

            if (method == "GET" && path == "/api/status")
            {
                var jsonBytes = BuildStatusPayloadBytes();
                var eTag = ComputeWeakETag(jsonBytes);
                if (IfNoneMatchHit(headers, eTag))
                {
                    await WriteNotModifiedAsync(stream, eTag, "no-store", ct).ConfigureAwait(false);
                    return;
                }
                await WriteResponseAsync(stream, 200, "OK", "application/json; charset=utf-8", jsonBytes, ct,
                    cacheControl: "no-store", eTag: eTag).ConfigureAwait(false);
                return;
            }

            if (method == "GET" && path == "/api/details")
            {
                var details = DetailsProvider?.Invoke() ?? new WebPanelDetailsSnapshot(
                    null, null, Array.Empty<string>(), Array.Empty<string>(), Array.Empty<string>(), Array.Empty<string>(), Array.Empty<string>());
                var jsonBytes = JsonSerializer.SerializeToUtf8Bytes(new { ok = true, data = details }, JsonOptions);
                await WriteJsonAsync(stream, 200, jsonBytes, ct).ConfigureAwait(false);
                return;
            }

            if (method == "GET" && path == "/api/logs")
            {
                var afterSeq = ParseLongQuery(query, "after", 0);
                var batch = GetLogsAfter(afterSeq);
                var jsonBytes = JsonSerializer.SerializeToUtf8Bytes(new { ok = true, data = batch }, JsonOptions);
                await WriteJsonAsync(stream, 200, jsonBytes, ct).ConfigureAwait(false);
                return;
            }

            if (method == "POST" && path == "/api/action")
            {
                if (IsReadOnly)
                {
                    await WriteJsonAsync(stream, 403, "{\"ok\":false,\"error\":\"Modalità sola lettura (Read-Only) attiva.\"}"u8, ct).ConfigureAwait(false);
                    return;
                }
                var action = ExtractJsonString(body, "action");
                if (string.IsNullOrWhiteSpace(action))
                {
                    await WriteJsonAsync(stream, 400, "{\"ok\":false,\"error\":\"Azione mancante.\"}"u8, ct).ConfigureAwait(false);
                    return;
                }
                if (ActionHandler is null)
                {
                    await WriteJsonAsync(stream, 503, "{\"ok\":false,\"error\":\"Gestore azioni non disponibile.\"}"u8, ct).ConfigureAwait(false);
                    return;
                }
                try
                {
                    var message = await ActionHandler(action.Trim().ToLowerInvariant()).ConfigureAwait(false);
                    var jsonBytes = JsonSerializer.SerializeToUtf8Bytes(new { ok = true, message }, JsonOptions);
                    await WriteJsonAsync(stream, 200, jsonBytes, ct).ConfigureAwait(false);
                }
                catch (Exception ex)
                {
                    var jsonBytes = JsonSerializer.SerializeToUtf8Bytes(new { ok = false, error = ex.Message }, JsonOptions);
                    await WriteJsonAsync(stream, 400, jsonBytes, ct).ConfigureAwait(false);
                }
                return;
            }

            if (method == "POST" && path == "/api/command")
            {
                if (IsReadOnly)
                {
                    await WriteJsonAsync(stream, 403, "{\"ok\":false,\"error\":\"Modalità sola lettura (Read-Only) attiva.\"}"u8, ct).ConfigureAwait(false);
                    return;
                }
                var command = (ExtractJsonString(body, "command") ?? "").Replace('\r', ' ').Replace('\n', ' ').Trim();
                if (string.IsNullOrWhiteSpace(command) || command.Length > 512)
                {
                    await WriteJsonAsync(stream, 400, "{\"ok\":false,\"error\":\"Comando non valido (1-512 caratteri).\"}"u8, ct).ConfigureAwait(false);
                    return;
                }
                if (CommandHandler is null)
                {
                    await WriteJsonAsync(stream, 503, "{\"ok\":false,\"error\":\"Console non disponibile.\"}"u8, ct).ConfigureAwait(false);
                    return;
                }
                try
                {
                    var reply = await CommandHandler(command).ConfigureAwait(false);
                    var jsonBytes = JsonSerializer.SerializeToUtf8Bytes(new { ok = true, reply }, JsonOptions);
                    await WriteJsonAsync(stream, 200, jsonBytes, ct).ConfigureAwait(false);
                }
                catch (Exception ex)
                {
                    var jsonBytes = JsonSerializer.SerializeToUtf8Bytes(new { ok = false, error = ex.Message }, JsonOptions);
                    await WriteJsonAsync(stream, 400, jsonBytes, ct).ConfigureAwait(false);
                }
                return;
            }
        }

        await WriteJsonAsync(stream, 404, "{\"ok\":false,\"error\":\"Endpoint non trovato.\"}"u8, ct).ConfigureAwait(false);
    }

    private byte[] BuildStatusPayloadBytes()
    {
        var state = GetListenerState();
        var readOnly = IsReadOnly;
        var requirePassword = RequirePassword;
        var snap = StatusProvider?.Invoke() ?? new WebPanelStatusSnapshot(
            false, false, "Offline", "", 12, 0, 20, null, null, "—", "—", "—", "—", Array.Empty<string>());

        var needsTailscale = string.Equals(state.BindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal) ||
                             string.Equals(state.BindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal);
        var ts = needsTailscale ? GetCachedTailscaleInfo() : new TailscaleNetworkInfo(false, null, null);
        if (needsTailscale) TryScheduleTailscaleRefresh();

        var net = string.Equals(state.BindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal)
            ? GetNetworkSnapshot()
            : new NetworkSnapshot(null, ts.Ipv4, ts.IsConnected, Array.Empty<string>(), DateTime.MaxValue);

        var tsUrl = string.Equals(state.BindAddress, AppSettings.WebPanelBindTailscale, StringComparison.Ordinal)
            ? $"http://{state.BoundIpDisplay}:{state.Port}/"
            : (string.Equals(state.BindAddress, AppSettings.WebPanelBindLan, StringComparison.Ordinal) && !string.IsNullOrWhiteSpace(ts.Ipv4)
                ? $"http://{ts.Ipv4}:{state.Port}/"
                : "");
        var tsDnsUrl = needsTailscale && !string.IsNullOrWhiteSpace(ts.MagicDnsName)
            ? $"http://{ts.MagicDnsName}:{state.Port}/"
            : "";

        return JsonSerializer.SerializeToUtf8Bytes(new
        {
            ok = true,
            readOnly,
            requirePassword,
            bindMode = state.BindAddress,
            boundDisplay = $"{state.BoundIpDisplay}:{state.Port}",
            port = state.Port,
            reachableUrls = BuildReachableUrls(state, ts, net),
            tailscaleIp = ts.Ipv4,
            tailscaleIpUrl = tsUrl,
            tailscaleDnsUrl = tsDnsUrl,
            data = snap
        }, JsonOptions);
    }

    private static readonly byte[] SseEventStatus = "status"u8.ToArray();
    private static readonly byte[] SseEventLogs = "logs"u8.ToArray();
    private static readonly byte[] SseKeepAliveBytes = ": ping\n\n"u8.ToArray();
    private static readonly byte[] SseHeadersBytes = Encoding.ASCII.GetBytes(
        "HTTP/1.1 200 OK\r\n" +
        "Content-Type: text/event-stream; charset=utf-8\r\n" +
        "Cache-Control: no-cache, no-transform\r\n" +
        "X-Accel-Buffering: no\r\n" +
        "Connection: keep-alive\r\n\r\n");

    private async Task HandleSseClientAsync(NetworkStream stream, long afterSeq, CancellationToken serverCt)
    {
        await WriteWithTimeoutAsync(stream, SseHeadersBytes, serverCt).ConfigureAwait(false);

        byte[] lastStatusBytes = BuildStatusPayloadBytes();
        await WriteSseEventAsync(stream, SseEventStatus, lastStatusBytes, serverCt).ConfigureAwait(false);

        var logSeq = afterSeq;
        var initialLogs = GetLogsAfter(logSeq);
        logSeq = initialLogs.LatestSeq;
        if (initialLogs.Lines.Count > 0)
        {
            var logBytes = JsonSerializer.SerializeToUtf8Bytes(new { ok = true, data = initialLogs }, JsonOptions);
            await WriteSseEventAsync(stream, SseEventLogs, logBytes, serverCt).ConfigureAwait(false);
        }

        var nextStatusTick = Environment.TickCount64 + SseStatusIntervalMs;
        var nextKeepAliveTick = Environment.TickCount64 + SseKeepAliveMs;

        while (!serverCt.IsCancellationRequested)
        {
            var nowTick = Environment.TickCount64;
            var waitMs = (int)Math.Clamp(Math.Min(nextStatusTick, nextKeepAliveTick) - nowTick, 25, SseStatusIntervalMs);

            var wokeForLog = false;
            try
            {
                using var waitCts = CancellationTokenSource.CreateLinkedTokenSource(serverCt);
                waitCts.CancelAfter(waitMs);
                await WaitForLogAfterAsync(logSeq, waitCts.Token).ConfigureAwait(false);
                wokeForLog = !serverCt.IsCancellationRequested;
            }
            catch (OperationCanceledException) when (!serverCt.IsCancellationRequested) { }
            catch (OperationCanceledException) { break; }

            if (serverCt.IsCancellationRequested) break;

            if (wokeForLog)
            {
                // Coalesce bursty boot/tick log output into fewer SSE frames.
                try { await Task.Delay(SseLogCoalesceMs, serverCt).ConfigureAwait(false); }
                catch (OperationCanceledException) { break; }
            }

            var sentAnything = false;
            var logs = GetLogsAfter(logSeq);
            if (logs.Lines.Count > 0)
            {
                logSeq = logs.LatestSeq;
                var logBytes = JsonSerializer.SerializeToUtf8Bytes(new { ok = true, data = logs }, JsonOptions);
                await WriteSseEventAsync(stream, SseEventLogs, logBytes, serverCt).ConfigureAwait(false);
                sentAnything = true;
            }

            nowTick = Environment.TickCount64;
            if (nowTick >= nextStatusTick)
            {
                nextStatusTick = nowTick + SseStatusIntervalMs;
                var currentStatus = BuildStatusPayloadBytes();
                if (!lastStatusBytes.AsSpan().SequenceEqual(currentStatus))
                {
                    lastStatusBytes = currentStatus;
                    await WriteSseEventAsync(stream, SseEventStatus, currentStatus, serverCt).ConfigureAwait(false);
                    sentAnything = true;
                }
            }

            if (sentAnything)
            {
                nextKeepAliveTick = Environment.TickCount64 + SseKeepAliveMs;
            }
            else if (Environment.TickCount64 >= nextKeepAliveTick)
            {
                nextKeepAliveTick = Environment.TickCount64 + SseKeepAliveMs;
                await WriteWithTimeoutAsync(stream, SseKeepAliveBytes, serverCt).ConfigureAwait(false);
            }
        }
    }

    private static async Task WriteSseEventAsync(NetworkStream stream, byte[] eventName, byte[] jsonData, CancellationToken serverCt)
    {
        // Format: "event: <name>\ndata: <json>\n\n"
        var total = 7 + eventName.Length + 7 + jsonData.Length + 2;
        var rented = ArrayPool<byte>.Shared.Rent(total);
        try
        {
            var pos = 0;
            "event: "u8.CopyTo(rented.AsSpan(pos)); pos += 7;
            eventName.CopyTo(rented.AsSpan(pos)); pos += eventName.Length;
            "\ndata: "u8.CopyTo(rented.AsSpan(pos)); pos += 7;
            jsonData.CopyTo(rented.AsSpan(pos)); pos += jsonData.Length;
            rented[pos++] = (byte)'\n';
            rented[pos++] = (byte)'\n';
            await WriteWithTimeoutAsync(stream, rented.AsMemory(0, pos), serverCt).ConfigureAwait(false);
        }
        finally
        {
            ArrayPool<byte>.Shared.Return(rented);
        }
    }

    private static async Task WriteWithTimeoutAsync(NetworkStream stream, ReadOnlyMemory<byte> data, CancellationToken serverCt)
    {
        using var writeCts = CancellationTokenSource.CreateLinkedTokenSource(serverCt);
        writeCts.CancelAfter(RequestTimeoutMs);
        await stream.WriteAsync(data, writeCts.Token).ConfigureAwait(false);
        await stream.FlushAsync(writeCts.Token).ConfigureAwait(false);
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

    private static async Task<(string? Method, string? Target, Dictionary<string, string> Headers, string Body, bool TooLarge)> ReadHttpRequestAsync(
        NetworkStream stream,
        CancellationToken ct)
    {
        var buffer = ArrayPool<byte>.Shared.Rent(MaxHeaderBytes);
        try
        {
            var filled = 0;
            var headerEnd = -1;

            while (filled < MaxHeaderBytes)
            {
                var n = await stream.ReadAsync(buffer.AsMemory(filled, MaxHeaderBytes - filled), ct).ConfigureAwait(false);
                if (n <= 0) break;
                filled += n;
                headerEnd = FindHeaderTerminator(buffer, filled);
                if (headerEnd >= 0) break;
            }

            if (headerEnd < 0)
                return (null, null, new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase), "", false);

            var headerText = Encoding.ASCII.GetString(buffer, 0, headerEnd);
            var lines = headerText.Split(["\r\n", "\n"], StringSplitOptions.None);
            if (lines.Length == 0)
                return (null, null, new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase), "", false);

            var reqParts = lines[0].Split(' ', 3, StringSplitOptions.RemoveEmptyEntries);
            if (reqParts.Length < 2)
                return (null, null, new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase), "", false);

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
            {
                if (parsedCl < 0 || parsedCl > MaxBodyBytes)
                    return (method, target, headers, "", true);
                contentLength = parsedCl;
            }

            var bodyStart = headerEnd + 4;
            var body = "";
            if (contentLength > 0)
            {
                var bodyBuf = ArrayPool<byte>.Shared.Rent(contentLength);
                try
                {
                    var already = Math.Max(0, Math.Min(contentLength, filled - bodyStart));
                    if (already > 0)
                        Buffer.BlockCopy(buffer, bodyStart, bodyBuf, 0, already);

                    var pos = already;
                    while (pos < contentLength)
                    {
                        var n = await stream.ReadAsync(bodyBuf.AsMemory(pos, contentLength - pos), ct).ConfigureAwait(false);
                        if (n <= 0) break;
                        pos += n;
                    }
                    body = Utf8NoBom.GetString(bodyBuf, 0, pos);
                }
                finally
                {
                    ArrayPool<byte>.Shared.Return(bodyBuf);
                }
            }

            return (method, target, headers, body, false);
        }
        finally
        {
            ArrayPool<byte>.Shared.Return(buffer);
        }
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
        var span = query.AsSpan();
        while (!span.IsEmpty)
        {
            var amp = span.IndexOf('&');
            var pair = amp >= 0 ? span[..amp] : span;
            span = amp >= 0 ? span[(amp + 1)..] : default;

            var eq = pair.IndexOf('=');
            if (eq <= 0) continue;
            if (!pair[..eq].Equals(key.AsSpan(), StringComparison.OrdinalIgnoreCase)) continue;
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

    private static string ComputeWeakETag(ReadOnlySpan<byte> payload)
    {
        Span<byte> hash = stackalloc byte[32];
        SHA256.HashData(payload, hash);
        return $"W/\"{Convert.ToHexString(hash[..8])}\"";
    }

    private static bool IfNoneMatchHit(Dictionary<string, string> headers, string eTag)
    {
        if (!headers.TryGetValue("if-none-match", out var raw) || string.IsNullOrWhiteSpace(raw))
            return false;
        var candidate = raw.Trim();
        return string.Equals(candidate, eTag, StringComparison.Ordinal) ||
               string.Equals(candidate, "*", StringComparison.Ordinal);
    }

    private static byte[] GetCachedDashboardHtmlBytes(bool requiresAuth, bool readOnly, string mcVersion, string neoVersion)
        => DashboardHtmlCache.GetOrAdd((requiresAuth, readOnly, mcVersion, neoVersion), static key =>
            Utf8NoBom.GetBytes(WebDashboardHtml.Build(key.Auth, key.ReadOnly, key.Mc, key.Neo)));

    private static Task WriteJsonAsync(NetworkStream stream, int statusCode, ReadOnlySpan<byte> utf8Json, CancellationToken ct)
        => WriteJsonAsync(stream, statusCode, utf8Json.ToArray(), ct);

    private static Task WriteJsonAsync(NetworkStream stream, int statusCode, byte[] utf8Json, CancellationToken ct)
    {
        var reason = statusCode switch
        {
            200 => "OK",
            400 => "Bad Request",
            401 => "Unauthorized",
            403 => "Forbidden",
            404 => "Not Found",
            413 => "Payload Too Large",
            503 => "Service Unavailable",
            _ => "Error"
        };
        return WriteResponseAsync(stream, statusCode, reason, "application/json; charset=utf-8", utf8Json, ct);
    }

    private static CachedAsset? LoadEmbeddedAsset(string resourceName)
        => EmbeddedAssetCache.GetOrAdd(resourceName, static name =>
        {
            try
            {
                using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(name);
                if (stream is null) return null;
                using var ms = new MemoryStream(stream.CanSeek ? (int)stream.Length : 4096);
                stream.CopyTo(ms);
                var bytes = ms.ToArray();
                return new CachedAsset(bytes, ComputeWeakETag(bytes));
            }
            catch
            {
                return null;
            }
        });

    private static async Task WriteNotModifiedAsync(
        NetworkStream stream,
        string eTag,
        string cacheControl,
        CancellationToken ct)
    {
        var header =
            $"HTTP/1.1 304 Not Modified\r\n" +
            $"ETag: {eTag}\r\n" +
            $"Cache-Control: {cacheControl}\r\n" +
            "Connection: close\r\n\r\n";
        var headerBytes = Encoding.ASCII.GetBytes(header);
        await stream.WriteAsync(headerBytes, ct).ConfigureAwait(false);
    }

    private static async Task WriteResponseAsync(
        NetworkStream stream,
        int statusCode,
        string reason,
        string contentType,
        byte[] payload,
        CancellationToken ct,
        string cacheControl = "no-store",
        string? eTag = null)
    {
        var eTagHeader = eTag is null ? "" : $"ETag: {eTag}\r\n";
        var header =
            $"HTTP/1.1 {statusCode} {reason}\r\n" +
            $"Content-Type: {contentType}\r\n" +
            $"Content-Length: {payload.Length}\r\n" +
            eTagHeader +
            $"Cache-Control: {cacheControl}\r\n" +
            "Connection: close\r\n\r\n";
        var headerByteCount = Encoding.ASCII.GetByteCount(header);
        var combinedLength = headerByteCount + payload.Length;

        if (combinedLength <= MaxPooledResponseBytes)
        {
            var rented = ArrayPool<byte>.Shared.Rent(combinedLength);
            try
            {
                Encoding.ASCII.GetBytes(header, rented.AsSpan(0, headerByteCount));
                if (payload.Length > 0)
                    payload.CopyTo(rented.AsSpan(headerByteCount));
                await stream.WriteAsync(rented.AsMemory(0, combinedLength), ct).ConfigureAwait(false);
            }
            finally
            {
                ArrayPool<byte>.Shared.Return(rented);
            }
            return;
        }

        var headerBytes = Encoding.ASCII.GetBytes(header);
        await stream.WriteAsync(headerBytes, ct).ConfigureAwait(false);
        if (payload.Length > 0)
            await stream.WriteAsync(payload, ct).ConfigureAwait(false);
    }

    private static async Task FlushAndDrainForCloseAsync(TcpClient client, NetworkStream stream, CancellationToken ct)
    {
        try
        {
            await stream.FlushAsync(ct).ConfigureAwait(false);
            client.Client.Shutdown(SocketShutdown.Send);
        }
        catch { return; }

        using var drainCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        drainCts.CancelAfter(250);
        var buf = ArrayPool<byte>.Shared.Rent(4096);
        try
        {
            var remaining = 65_536;
            while (remaining > 0)
            {
                var n = await stream.ReadAsync(buf.AsMemory(0, Math.Min(buf.Length, remaining)), drainCts.Token).ConfigureAwait(false);
                if (n <= 0) break;
                remaining -= n;
            }
        }
        catch { }
        finally
        {
            ArrayPool<byte>.Shared.Return(buf);
        }
    }
}
