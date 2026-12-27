using System.Globalization;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace NeoForgeServerManager.Services;

public sealed record PlayerTelemetry(
    [property: JsonPropertyName("name")] string Name,
    [property: JsonPropertyName("uuid")] string Uuid,
    [property: JsonPropertyName("pingMs")] int PingMs,
    [property: JsonPropertyName("dimension")] string Dimension,
    [property: JsonPropertyName("gamemode")] string Gamemode,
    [property: JsonPropertyName("health")] float Health,
    [property: JsonPropertyName("maxHealth")] float MaxHealth,
    [property: JsonPropertyName("food")] int Food,
    [property: JsonPropertyName("xpLevel")] int XpLevel,
    [property: JsonPropertyName("x")] int X,
    [property: JsonPropertyName("y")] int Y,
    [property: JsonPropertyName("z")] int Z,
    [property: JsonPropertyName("op")] bool IsOp);

public sealed record LiveServerMetrics(
    bool Available,
    string Source,
    DateTimeOffset SampledAtUtc,
    long UptimeSec,
    double? Tps,
    double? Mspt,
    int OnlinePlayers,
    int MaxPlayers,
    int SpawnX,
    int SpawnY,
    int SpawnZ,
    IReadOnlyList<PlayerTelemetry> Players);

/// <summary>
/// Reads live TPS, MSPT, spawn coordinates, and online player telemetry (exact ping ms, dimension,
/// gamemode, HP, food, XP) from GPUCraft's atomic .oalgo-metrics.json with automatic Source RCON
/// fallback (/tick query + /list) when the JSON file is absent or stale.
/// </summary>
public static class ServerMetricsService
{
    private const string MetricsFileName = ".oalgo-metrics.json";
    private static readonly TimeSpan FreshThreshold = TimeSpan.FromSeconds(12);

    private sealed class MetricsJsonDto
    {
        [JsonPropertyName("schemaVersion")] public int SchemaVersion { get; set; }
        [JsonPropertyName("timestampMs")] public long TimestampMs { get; set; }
        [JsonPropertyName("uptimeSec")] public long UptimeSec { get; set; }
        [JsonPropertyName("tps")] public double Tps { get; set; }
        [JsonPropertyName("mspt")] public double Mspt { get; set; }
        [JsonPropertyName("onlinePlayers")] public int OnlinePlayers { get; set; }
        [JsonPropertyName("maxPlayers")] public int MaxPlayers { get; set; }
        [JsonPropertyName("spawnX")] public int SpawnX { get; set; }
        [JsonPropertyName("spawnY")] public int SpawnY { get; set; } = 80;
        [JsonPropertyName("spawnZ")] public int SpawnZ { get; set; }
        [JsonPropertyName("players")] public List<PlayerTelemetry>? Players { get; set; }
    }

    public static async Task<LiveServerMetrics> ReadAsync(string serverDirectory, bool allowRconFallback, CancellationToken ct = default)
    {
        var fromFile = TryReadJsonFile(serverDirectory);
        if (fromFile is not null) return fromFile;

        if (allowRconFallback)
        {
            var fromRcon = await TryReadViaRconAsync(serverDirectory, ct);
            if (fromRcon is not null) return fromRcon;
        }

        return new LiveServerMetrics(false, "none", DateTimeOffset.MinValue, 0, null, null, 0, 0, 0, 80, 0, Array.Empty<PlayerTelemetry>());
    }

    public static LiveServerMetrics? TryReadJsonFile(string serverDirectory)
    {
        try
        {
            var path = Path.Combine(serverDirectory, MetricsFileName);
            if (!File.Exists(path)) return null;
            using var fs = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            var dto = JsonSerializer.Deserialize<MetricsJsonDto>(fs);
            if (dto is null || dto.TimestampMs <= 0) return null;
            var ts = DateTimeOffset.FromUnixTimeMilliseconds(dto.TimestampMs);
            if (DateTimeOffset.UtcNow - ts > FreshThreshold) return null;
            double? tps = double.IsFinite(dto.Tps) && dto.Tps >= 0 ? dto.Tps : null;
            double? mspt = double.IsFinite(dto.Mspt) && dto.Mspt >= 0 ? dto.Mspt : null;
            var players = dto.Players ?? new List<PlayerTelemetry>();
            return new LiveServerMetrics(
                true,
                "gpucraft-json",
                ts,
                dto.UptimeSec,
                tps,
                mspt,
                Math.Max(0, dto.OnlinePlayers),
                Math.Max(0, dto.MaxPlayers),
                dto.SpawnX,
                dto.SpawnY,
                dto.SpawnZ,
                players);
        }
        catch
        {
            return null;
        }
    }

    internal static (double? Tps, double? Mspt) ParseTickQuery(string? tickText)
    {
        if (string.IsNullOrWhiteSpace(tickText)) return (null, null);
        var avgMatch = Regex.Match(tickText, @"Average time per tick:\s*([0-9.]+)\s*ms", RegexOptions.IgnoreCase);
        if (!avgMatch.Success ||
            !double.TryParse(avgMatch.Groups[1].Value, NumberStyles.Float, CultureInfo.InvariantCulture, out var parsedMspt) ||
            !double.IsFinite(parsedMspt) ||
            parsedMspt < 0)
        {
            return (null, null);
        }
        var tps = parsedMspt <= 50.0 ? 20.0 : Math.Max(0.1, 1000.0 / parsedMspt);
        return (tps, parsedMspt);
    }

    internal static (int Online, int Max, List<PlayerTelemetry> Players) ParseListResponse(string? listText)
    {
        var players = new List<PlayerTelemetry>();
        int online = 0, max = 0;
        if (string.IsNullOrWhiteSpace(listText)) return (online, max, players);
        var countMatch = Regex.Match(listText, @"There are\s+(\d+)\s+of a max of\s+(\d+)\s+players online:(.*)", RegexOptions.IgnoreCase | RegexOptions.Singleline);
        if (!countMatch.Success) return (online, max, players);
        int.TryParse(countMatch.Groups[1].Value, out online);
        int.TryParse(countMatch.Groups[2].Value, out max);
        var namesPart = countMatch.Groups[3].Value.Trim();
        if (!string.IsNullOrEmpty(namesPart))
        {
            foreach (var rawName in namesPart.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
            {
                var clean = rawName.Trim();
                if (!string.IsNullOrEmpty(clean))
                    players.Add(new PlayerTelemetry(clean, "", -1, "unknown", "unknown", 20f, 20f, 20, 0, 0, 80, 0, false));
            }
        }
        return (online, max, players);
    }

    private static async Task<LiveServerMetrics?> TryReadViaRconAsync(string serverDirectory, CancellationToken ct)
    {
        try
        {
            var cfg = RconClient.ReadConfig(serverDirectory);
            if (!cfg.Enabled) return null;

            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
            timeout.CancelAfter(TimeSpan.FromMilliseconds(3500));

            string? tickText = null;
            try
            {
                tickText = await RconClient.ExecuteAsync(cfg.Host, cfg.Port, cfg.Password, "tick query", timeout.Token);
            }
            catch (UnauthorizedAccessException) { return null; }
            catch (OperationCanceledException) when (ct.IsCancellationRequested || timeout.IsCancellationRequested) { return null; }
            catch { }

            string? listText = null;
            try
            {
                listText = await RconClient.ExecuteAsync(cfg.Host, cfg.Port, cfg.Password, "list", timeout.Token);
            }
            catch (UnauthorizedAccessException) { return null; }
            catch { }

            var (tps, mspt) = ParseTickQuery(tickText);
            var (online, max, players) = ParseListResponse(listText);
            if (mspt is null && listText is null) return null;
            return new LiveServerMetrics(true, "rcon", DateTimeOffset.UtcNow, 0, tps, mspt, online, max, 0, 80, 0, players);
        }
        catch
        {
            return null;
        }
    }
}
