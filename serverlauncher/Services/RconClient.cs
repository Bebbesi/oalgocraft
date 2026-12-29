using System.Buffers.Binary;
using System.Net.Sockets;
using System.Text;

namespace NeoForgeServerManager.Services;

public sealed record RconConfig(bool Enabled, int Port, string Password, string Host = "127.0.0.1");

/// <summary>
/// Minimal, allocation-light Source RCON client for fallback metrics (/tick query, /list)
/// and sending admin commands when the server is running outside the manager process.
/// </summary>
public static class RconClient
{
    public static RconConfig ReadConfig(string serverDirectory)
    {
        try
        {
            var props = ServerFilesService.ReadProperties(serverDirectory);
            var enabled = props.TryGetValue("enable-rcon", out var en) && en.Equals("true", StringComparison.OrdinalIgnoreCase);
            var port = props.TryGetValue("rcon.port", out var p) && int.TryParse(p, out var parsed) && parsed is > 0 and <= 65535 ? parsed : 25575;
            var password = props.GetValueOrDefault("rcon.password", "");
            var host = ServerFilesService.ResolveLocalHost(props);
            return new RconConfig(enabled && !string.IsNullOrEmpty(password), port, password, host);
        }
        catch
        {
            return new RconConfig(false, 25575, "", "127.0.0.1");
        }
    }

    public static async Task<string?> ExecuteAsync(string serverDirectory, string command, CancellationToken cancellationToken = default)
    {
        var cfg = ReadConfig(serverDirectory);
        if (!cfg.Enabled) return null;
        return await ExecuteAsync(cfg.Host, cfg.Port, cfg.Password, command, cancellationToken);
    }

    public static async Task<string?> ExecuteAsync(string host, int port, string password, string command, CancellationToken cancellationToken = default)
    {
        var replies = await ExecuteBatchAsync(host, port, password, new[] { command }, cancellationToken);
        return replies.Count > 0 ? replies[0] : "";
    }

    public static async Task<IReadOnlyList<string>?> ExecuteBatchAsync(
        string serverDirectory,
        IReadOnlyList<string> commands,
        CancellationToken cancellationToken = default)
    {
        var cfg = ReadConfig(serverDirectory);
        if (!cfg.Enabled) return null;
        return await ExecuteBatchAsync(cfg.Host, cfg.Port, cfg.Password, commands, cancellationToken);
    }

    public static async Task<IReadOnlyList<string>> ExecuteBatchAsync(
        string host,
        int port,
        string password,
        IReadOnlyList<string> commands,
        CancellationToken cancellationToken = default)
    {
        if (commands.Count == 0) return Array.Empty<string>();

        using var timeoutCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeoutCts.CancelAfter(TimeSpan.FromSeconds(5));
        var ct = timeoutCts.Token;

        using var client = new TcpClient { NoDelay = true };
        await client.ConnectAsync(host, port, ct);
        await using var stream = client.GetStream();
        var lenBytes = new byte[4];

        const int authId = 101;
        await WritePacketAsync(stream, authId, 3, password, ct);
        while (true)
        {
            var (respId, respType, _) = await ReadPacketAsync(stream, lenBytes, ct);
            if (respId == -1) throw new UnauthorizedAccessException("RCON authentication failed.");
            if (respType == 2)
            {
                if (respId != authId) throw new UnauthorizedAccessException("RCON authentication response mismatch.");
                break;
            }
        }

        var results = new string[commands.Count];
        var nextId = 102;
        for (var i = 0; i < commands.Count; i++)
        {
            var cmdId = nextId++;
            var termId = nextId++;
            await WritePacketAsync(stream, cmdId, 2, commands[i], ct);
            await WritePacketAsync(stream, termId, 0, "", ct);
            var builder = new StringBuilder();
            while (true)
            {
                var (id, _, payload) = await ReadPacketAsync(stream, lenBytes, ct);
                if (id == termId) break;
                if (id == cmdId) builder.Append(payload);
            }
            results[i] = builder.ToString();
        }
        return results;
    }

    private static async Task WritePacketAsync(NetworkStream stream, int requestId, int type, string payload, CancellationToken ct)
    {
        var body = Encoding.UTF8.GetBytes(payload);
        var packetLength = 4 + 4 + body.Length + 2;
        var buffer = new byte[4 + packetLength];
        BinaryPrimitives.WriteInt32LittleEndian(buffer.AsSpan(0, 4), packetLength);
        BinaryPrimitives.WriteInt32LittleEndian(buffer.AsSpan(4, 4), requestId);
        BinaryPrimitives.WriteInt32LittleEndian(buffer.AsSpan(8, 4), type);
        Buffer.BlockCopy(body, 0, buffer, 12, body.Length);
        buffer[^2] = 0;
        buffer[^1] = 0;
        await stream.WriteAsync(buffer, ct);
        await stream.FlushAsync(ct);
    }

    private static async Task<(int Id, int Type, string Payload)> ReadPacketAsync(NetworkStream stream, byte[] lenBytes, CancellationToken ct)
    {
        await stream.ReadExactlyAsync(lenBytes, ct);
        var len = BinaryPrimitives.ReadInt32LittleEndian(lenBytes);
        if (len is < 10 or > 1_048_576) throw new InvalidDataException($"Invalid RCON packet length {len}.");
        var data = new byte[len];
        await stream.ReadExactlyAsync(data, ct);
        var id = BinaryPrimitives.ReadInt32LittleEndian(data.AsSpan(0, 4));
        var type = BinaryPrimitives.ReadInt32LittleEndian(data.AsSpan(4, 4));
        var payloadLen = Math.Max(0, len - 10);
        var payload = Encoding.UTF8.GetString(data, 8, payloadLen);
        return (id, type, payload);
    }
}
