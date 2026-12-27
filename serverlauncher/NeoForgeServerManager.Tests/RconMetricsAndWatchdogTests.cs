using System.Buffers.Binary;
using System.Net;
using System.Net.Sockets;
using System.Text;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class RconMetricsAndWatchdogTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-rcon-" + Guid.NewGuid().ToString("N"));

    public RconMetricsAndWatchdogTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try { if (Directory.Exists(_tempDir)) Directory.Delete(_tempDir, recursive: true); } catch { }
    }

    [Fact]
    public void RconClient_ReadConfig_RequiresEnabledAndPassword()
    {
        File.WriteAllText(Path.Combine(_tempDir, "server.properties"), "enable-rcon=true\nrcon.port=25588\nrcon.password=\n");
        var noPass = RconClient.ReadConfig(_tempDir);
        Assert.False(noPass.Enabled);
        Assert.Equal(25588, noPass.Port);

        File.WriteAllText(Path.Combine(_tempDir, "server.properties"), "enable-rcon=true\nrcon.port=99999\nrcon.password=secret\n");
        var valid = RconClient.ReadConfig(_tempDir);
        Assert.True(valid.Enabled);
        Assert.Equal(25575, valid.Port);
        Assert.Equal("secret", valid.Password);
    }

    [Fact]
    public async Task RconClient_ExecuteAsync_HandlesPreAuthMultiPacketAndAuthFailure()
    {
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var port = ((IPEndPoint)listener.LocalEndpoint).Port;

        var serverTask = Task.Run(async () =>
        {
            using var client = await listener.AcceptTcpClientAsync();
            await using var stream = client.GetStream();
            var (authId, authType, pass) = await ReadPacketAsync(stream);
            Assert.Equal(3, authType);
            if (pass != "ok")
            {
                await WritePacketAsync(stream, -1, 2, "");
                return;
            }
            // Send an empty type=0 packet before auth response (valid Source RCON behavior).
            await WritePacketAsync(stream, authId, 0, "");
            await WritePacketAsync(stream, authId, 2, "");

            var (cmdId, cmdType, _) = await ReadPacketAsync(stream);
            Assert.Equal(2, cmdType);
            var (termId, _, _) = await ReadPacketAsync(stream);
            await WritePacketAsync(stream, cmdId, 0, "part1-");
            await WritePacketAsync(stream, cmdId, 0, "part2");
            await WritePacketAsync(stream, termId, 0, "Unknown request 0");
        });

        var reply = await RconClient.ExecuteAsync("127.0.0.1", port, "ok", "list");
        Assert.Equal("part1-part2", reply);
        await serverTask;

        var failServer = Task.Run(async () =>
        {
            using var client = await listener.AcceptTcpClientAsync();
            await using var stream = client.GetStream();
            _ = await ReadPacketAsync(stream);
            await WritePacketAsync(stream, -1, 2, "");
        });

        await Assert.ThrowsAsync<UnauthorizedAccessException>(() => RconClient.ExecuteAsync("127.0.0.1", port, "bad", "list"));
        await failServer;
    }

    [Fact]
    public void ServerMetricsService_ParsesJsonAndRconResponses()
    {
        var freshMs = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        var path = Path.Combine(_tempDir, ".oalgo-metrics.json");
        File.WriteAllText(path, $$"""
            {"schemaVersion":1,"timestampMs":{{freshMs}},"uptimeSec":42,"tps":20.0,"mspt":7.6,"onlinePlayers":1,"maxPlayers":10,"spawnX":1,"spawnY":64,"spawnZ":-2,"players":[]}
            """);
        var fresh = ServerMetricsService.TryReadJsonFile(_tempDir);
        Assert.NotNull(fresh);
        Assert.Equal("gpucraft-json", fresh!.Source);
        Assert.Equal(20.0, fresh.Tps);
        Assert.Equal(7.6, fresh.Mspt);

        var staleMs = DateTimeOffset.UtcNow.AddSeconds(-30).ToUnixTimeMilliseconds();
        File.WriteAllText(path, $$"""{"timestampMs":{{staleMs}}}""");
        Assert.Null(ServerMetricsService.TryReadJsonFile(_tempDir));

        var (tpsFast, msptFast) = ServerMetricsService.ParseTickQuery("Average time per tick: 12.5ms (Target: 50.0ms)");
        Assert.Equal(20.0, tpsFast);
        Assert.Equal(12.5, msptFast);

        var (tpsSlow, msptSlow) = ServerMetricsService.ParseTickQuery("Average time per tick: 100.0 ms");
        Assert.Equal(10.0, tpsSlow);
        Assert.Equal(100.0, msptSlow);

        Assert.Equal((null, null), ServerMetricsService.ParseTickQuery("Average time per tick: .. ms"));

        var (online, max, players) = ServerMetricsService.ParseListResponse("There are 2 of a max of 20 players online: Steve, Alex");
        Assert.Equal(2, online);
        Assert.Equal(20, max);
        Assert.Equal(new[] { "Steve", "Alex" }, players.Select(p => p.Name).ToArray());
    }

    [Fact]
    public void ServerWatchdogService_CrashLoopFreezeAndSingleUrgentWarning()
    {
        var now = new DateTimeOffset(2026, 12, 27, 12, 0, 0, TimeSpan.Zero);
        var wd = new ServerWatchdogService(() => now);
        var settings = new AppSettings
        {
            WatchdogEnabled = true,
            WatchdogAutoRestartOnCrash = true,
            WatchdogFreezeTimeoutSeconds = 60,
            WatchdogScheduledRestartMinutes = 10
        };

        Assert.True(wd.ShouldAutoRestartAfterUnexpectedExit(settings));
        now = now.AddMinutes(1);
        Assert.True(wd.ShouldAutoRestartAfterUnexpectedExit(settings));
        now = now.AddMinutes(1);
        Assert.False(wd.ShouldAutoRestartAfterUnexpectedExit(settings));
        var tripped = wd.Evaluate(settings, false, false, false, _ => { }, () => { }, () => { });
        Assert.Equal("CRASH LOOP", tripped.StateText);

        wd.ResetCrashLoop();
        wd.OnServerStarted(10);
        var sent = new List<string>();
        var graceful = 0;
        var freeze = 0;

        // Jump straight from 10m remaining down to 20s remaining (still inside 180s grace + 60s timeout? Wait: 9m40s elapsed -> test with auto-restart off for freeze).
        var noFreezeSettings = new AppSettings
        {
            WatchdogEnabled = true,
            WatchdogAutoRestartOnCrash = false,
            WatchdogScheduledRestartMinutes = 10
        };
        now = now.AddMinutes(9).AddSeconds(40);
        wd.Evaluate(noFreezeSettings, true, false, true, sent.Add, () => graceful++, () => freeze++);
        // Only the single most urgent warning (30s) should be emitted instead of spamming 5m + 1m + 30s.
        Assert.Single(sent);
        Assert.Equal(AppSettings.DefaultWatchdogRconMessage30Sec, sent[0]);

        now = now.AddSeconds(25);
        wd.Evaluate(noFreezeSettings, true, false, true, sent.Add, () => graceful++, () => freeze++);
        Assert.Equal(1, graceful);

        // Freeze recovery after startup grace (180s) + timeout (60s)
        wd.OnServerStarted(0);
        now = now.AddSeconds(241);
        var freezeStatus = wd.Evaluate(settings, true, false, false, sent.Add, () => graceful++, () => freeze++);
        Assert.Equal("FREEZE RECOVERY", freezeStatus.StateText);
        Assert.Equal(1, freeze);

        Assert.Equal("helloworld", ServerWatchdogService.SanitizeChatMessage("  hello\r\nworld  "));
        Assert.Equal("1h 05m 03s", ServerWatchdogService.FormatDuration(new TimeSpan(1, 5, 3)));
        Assert.Equal("02m 09s", ServerWatchdogService.FormatDuration(new TimeSpan(0, 2, 9)));
    }

    private static async Task WritePacketAsync(NetworkStream stream, int id, int type, string payload)
    {
        var body = Encoding.UTF8.GetBytes(payload);
        var len = 4 + 4 + body.Length + 2;
        var buf = new byte[4 + len];
        BinaryPrimitives.WriteInt32LittleEndian(buf.AsSpan(0, 4), len);
        BinaryPrimitives.WriteInt32LittleEndian(buf.AsSpan(4, 4), id);
        BinaryPrimitives.WriteInt32LittleEndian(buf.AsSpan(8, 4), type);
        Buffer.BlockCopy(body, 0, buf, 12, body.Length);
        await stream.WriteAsync(buf);
    }

    private static async Task<(int Id, int Type, string Payload)> ReadPacketAsync(NetworkStream stream)
    {
        var lenBytes = new byte[4];
        await stream.ReadExactlyAsync(lenBytes);
        var len = BinaryPrimitives.ReadInt32LittleEndian(lenBytes);
        var data = new byte[len];
        await stream.ReadExactlyAsync(data);
        return (
            BinaryPrimitives.ReadInt32LittleEndian(data.AsSpan(0, 4)),
            BinaryPrimitives.ReadInt32LittleEndian(data.AsSpan(4, 4)),
            Encoding.UTF8.GetString(data, 8, Math.Max(0, len - 10)));
    }
}
