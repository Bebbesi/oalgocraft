using System.Buffers.Binary;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;

namespace NeoForgeServerManager.Services;

public sealed record ServerStatus(int OnlinePlayers, int MaxPlayers, string? Version, string? Description);

public static class ServerStatusService
{
    public static async Task<ServerStatus> QueryLocalAsync(string serverDirectory, CancellationToken cancellationToken = default)
    {
        var port = 25565;
        var properties = ServerFilesService.ReadProperties(serverDirectory);
        var hostIp = ServerFilesService.ResolveLocalHost(properties);
        if (properties.TryGetValue("server-port", out var rawPort) && int.TryParse(rawPort, out var parsed) && parsed is > 0 and <= 65535) port = parsed;

        using var client = new TcpClient { NoDelay = true };
        await client.ConnectAsync(hostIp, port, cancellationToken);
        await using var stream = client.GetStream();
        var handshake = new List<byte>();
        WriteVarInt(handshake, 0);
        WriteVarInt(handshake, 778); // Minecraft 26.4 protocol version
        var host = Encoding.UTF8.GetBytes(hostIp);
        WriteVarInt(handshake, host.Length);
        handshake.AddRange(host);
        handshake.Add((byte)(port >> 8));
        handshake.Add((byte)(port & 0xFF));
        WriteVarInt(handshake, 1);
        var packet = new List<byte>(handshake.Count + 8);
        WriteVarInt(packet, handshake.Count);
        packet.AddRange(handshake);
        WriteVarInt(packet, 1);
        packet.Add(0);
        await stream.WriteAsync(packet.ToArray(), cancellationToken);

        var responseLength = await ReadVarIntAsync(stream, cancellationToken);
        if (responseLength is <= 0 or > 1_000_000) throw new InvalidDataException("Invalid server status response length.");
        var response = new byte[responseLength];
        await stream.ReadExactlyAsync(response, cancellationToken);
        var index = 0;
        var packetId = ReadVarInt(response, ref index);
        if (packetId != 0) throw new InvalidDataException("Unexpected server status packet.");
        var jsonLength = ReadVarInt(response, ref index);
        if (jsonLength < 0 || index + jsonLength > response.Length) throw new InvalidDataException("Invalid server status JSON length.");
        using var document = JsonDocument.Parse(response.AsMemory(index, jsonLength));
        var root = document.RootElement;
        var online = 0;
        var maximum = 0;
        string? versionName = null;
        string? description = null;
        if (root.TryGetProperty("players", out var players) && players.ValueKind == JsonValueKind.Object)
        {
            if (players.TryGetProperty("online", out var o) && o.ValueKind == JsonValueKind.Number && o.TryGetInt32(out var oi)) online = oi;
            if (players.TryGetProperty("max", out var m) && m.ValueKind == JsonValueKind.Number && m.TryGetInt32(out var mi)) maximum = mi;
        }
        if (root.TryGetProperty("version", out var version) && version.ValueKind == JsonValueKind.Object &&
            version.TryGetProperty("name", out var name) && name.ValueKind == JsonValueKind.String) versionName = name.GetString();
        if (root.TryGetProperty("description", out var desc))
        {
            description = desc.ValueKind == JsonValueKind.String ? desc.GetString() : FlattenText(desc);
        }
        return new ServerStatus(online, maximum, versionName, description);
    }

    internal static string FlattenText(JsonElement value, int depth = 0)
    {
        if (depth >= 16) return "";
        if (value.ValueKind == JsonValueKind.Object)
        {
            var text = value.TryGetProperty("text", out var element) && element.ValueKind == JsonValueKind.String ? element.GetString() : "";
            var extra = value.TryGetProperty("extra", out var children) && children.ValueKind == JsonValueKind.Array
                ? string.Concat(children.EnumerateArray().Select(c => FlattenText(c, depth + 1))) : "";
            return text + extra;
        }
        if (value.ValueKind == JsonValueKind.Array) return string.Concat(value.EnumerateArray().Select(c => FlattenText(c, depth + 1)));
        return value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" : "";
    }

    private static void WriteVarInt(List<byte> destination, int value)
    {
        var current = unchecked((uint)value);
        while ((current & ~0x7Fu) != 0)
        {
            destination.Add((byte)((current & 0x7F) | 0x80));
            current >>= 7;
        }
        destination.Add((byte)current);
    }

    private static int ReadVarInt(byte[] bytes, ref int index)
    {
        var result = 0;
        var shift = 0;
        byte current;
        do
        {
            if (index >= bytes.Length || shift >= 35) throw new InvalidDataException("Invalid VarInt in server response.");
            current = bytes[index++];
            result |= (current & 0x7F) << shift;
            shift += 7;
        } while ((current & 0x80) != 0);
        return result;
    }

    private static async Task<int> ReadVarIntAsync(NetworkStream stream, CancellationToken cancellationToken)
    {
        var result = 0;
        var shift = 0;
        var one = System.Buffers.ArrayPool<byte>.Shared.Rent(1);
        try
        {
            while (true)
            {
                await stream.ReadExactlyAsync(one.AsMemory(0, 1), cancellationToken);
                var current = one[0];
                result |= (current & 0x7F) << shift;
                if ((current & 0x80) == 0) return result;
                shift += 7;
                if (shift >= 35) throw new InvalidDataException("Invalid VarInt in server response.");
            }
        }
        finally
        {
            System.Buffers.ArrayPool<byte>.Shared.Return(one);
        }
    }
}
