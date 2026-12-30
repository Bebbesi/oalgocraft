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

        using var acceptCts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        var serverTask = Task.Run(async () =>
        {
            using var client = await listener.AcceptTcpClientAsync(acceptCts.Token);
            await using var stream = client.GetStream();
            var (authId, authType, pass) = await ReadPacketAsync(stream, acceptCts.Token);
            Assert.Equal(3, authType);
            if (pass != "ok")
            {
                await WritePacketAsync(stream, -1, 2, "", acceptCts.Token);
                return;
            }
            // Send an empty type=0 packet before auth response (valid Source RCON behavior).
            await WritePacketAsync(stream, authId, 0, "", acceptCts.Token);
            await WritePacketAsync(stream, authId, 2, "", acceptCts.Token);

            var (cmdId, cmdType, _) = await ReadPacketAsync(stream, acceptCts.Token);
            Assert.Equal(2, cmdType);
            var (termId, _, _) = await ReadPacketAsync(stream, acceptCts.Token);
            await WritePacketAsync(stream, cmdId, 0, "part1-", acceptCts.Token);
            await WritePacketAsync(stream, cmdId, 0, "part2", acceptCts.Token);
            await WritePacketAsync(stream, termId, 0, "Unknown request 0", acceptCts.Token);
        }, acceptCts.Token);

        var reply = await RconClient.ExecuteAsync("127.0.0.1", port, "ok", "list").WaitAsync(TimeSpan.FromSeconds(5));
        Assert.Equal("part1-part2", reply);
        await serverTask.WaitAsync(TimeSpan.FromSeconds(5));

        using var failCts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        var failServer = Task.Run(async () =>
        {
            using var client = await listener.AcceptTcpClientAsync(failCts.Token);
            await using var stream = client.GetStream();
            _ = await ReadPacketAsync(stream, failCts.Token);
            await WritePacketAsync(stream, -1, 2, "", failCts.Token);
        }, failCts.Token);

        await Assert.ThrowsAsync<UnauthorizedAccessException>(() => RconClient.ExecuteAsync("127.0.0.1", port, "bad", "list").WaitAsync(TimeSpan.FromSeconds(5)));
        await failServer.WaitAsync(TimeSpan.FromSeconds(5));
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

        // Jump straight from 10m remaining down to 20s remaining (auto-restart off so freeze check does not interfere).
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

    [Fact]
    public void ServerWatchdogService_SuppressesFreezeKillDuringGracefulStopAndActiveModdedBoot()
    {
        var now = new DateTimeOffset(2026, 12, 28, 12, 0, 0, TimeSpan.Zero);
        var wd = new ServerWatchdogService(() => now);
        var settings = new AppSettings
        {
            WatchdogEnabled = true,
            WatchdogAutoRestartOnCrash = true,
            WatchdogFreezeTimeoutSeconds = 60,
            WatchdogScheduledRestartMinutes = 30
        };

        var freezeCalls = 0;
        var gracefulCalls = 0;
        wd.OnServerStarted(30);

        // 1. Slow modded boot past 180s grace + 60s freeze timeout: active console output prevents false freeze kill.
        now = now.AddSeconds(250);
        var recentLog = now.AddSeconds(-10);
        var booting = wd.Evaluate(settings, true, false, false, _ => { }, () => gracefulCalls++, () => freezeCalls++,
            isStoppingGracefully: false, lastConsoleActivityUtc: recentLog);
        Assert.Equal("HEALTHY", booting.StateText);
        Assert.Equal(0, freezeCalls);

        // 2. Once console output goes silent past freeze timeout while still never healthy, freeze recovery fires.
        now = now.AddSeconds(70);
        var wedgedBoot = wd.Evaluate(settings, true, false, false, _ => { }, () => gracefulCalls++, () => freezeCalls++,
            isStoppingGracefully: false, lastConsoleActivityUtc: recentLog);
        Assert.Equal("FREEZE RECOVERY", wedgedBoot.StateText);
        Assert.Equal(1, freezeCalls);

        // 3. During an intentional graceful /stop saving 42 dims, unresponsive server must NEVER trigger freeze kill.
        wd.OnServerStarted(30);
        now = now.AddSeconds(30);
        wd.Evaluate(settings, true, false, true, _ => { }, () => gracefulCalls++, () => freezeCalls++,
            isStoppingGracefully: false, lastConsoleActivityUtc: now);
        wd.OnGracefulStopRequested();
        // Updating scheduled restart minutes while stopping must not reset restart/stop state.
        wd.UpdateScheduledRestartMinutes(15, serverRunning: true);
        now = now.AddSeconds(300);
        var stopping = wd.Evaluate(settings, true, false, false, _ => { }, () => gracefulCalls++, () => freezeCalls++,
            isStoppingGracefully: true, lastConsoleActivityUtc: null);
        Assert.Equal("STOPPING", stopping.StateText);
        Assert.Equal(1, freezeCalls);
        Assert.Equal(0, gracefulCalls);
    }

    [Fact]
    public void RconClient_AndServerMetrics_RespectServerIpAndSanitizeMetrics()
    {
        File.WriteAllText(Path.Combine(_tempDir, "server.properties"),
            "enable-rcon:true\nrcon.port:25590\nrcon.password=pw123\nserver-ip=192.168.1.50\n");
        var cfg = RconClient.ReadConfig(_tempDir);
        Assert.True(cfg.Enabled);
        Assert.Equal(25590, cfg.Port);
        Assert.Equal("192.168.1.50", cfg.Host);

        File.WriteAllText(Path.Combine(_tempDir, "server.properties"), "server-ip=0.0.0.0\n");
        Assert.Equal("127.0.0.1", ServerFilesService.ResolveLocalHost(ServerFilesService.ReadProperties(_tempDir)));

        File.WriteAllText(Path.Combine(_tempDir, "server.properties"), "server-ip=::\n");
        Assert.Equal("127.0.0.1", ServerFilesService.ResolveLocalHost(ServerFilesService.ReadProperties(_tempDir)));

        var freshMs = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        File.WriteAllText(Path.Combine(_tempDir, ".oalgo-metrics.json"),
            $$"""{"timestampMs":{{freshMs}},"tps":-5.0,"mspt":-1.0,"onlinePlayers":-2,"maxPlayers":-1}""");
        var parsed = ServerMetricsService.TryReadJsonFile(_tempDir);
        Assert.NotNull(parsed);
        Assert.Null(parsed!.Tps);
        Assert.Null(parsed.Mspt);
        Assert.Equal(0, parsed.OnlinePlayers);
        Assert.Equal(0, parsed.MaxPlayers);
    }

    [Fact]
    public async Task RconClient_ExecuteBatchAsync_ReusesSingleConnectionForMultipleCommands()
    {
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var port = ((IPEndPoint)listener.LocalEndpoint).Port;
        var acceptedCount = 0;

        using var batchCts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        var serverTask = Task.Run(async () =>
        {
            using var client = await listener.AcceptTcpClientAsync(batchCts.Token);
            Interlocked.Increment(ref acceptedCount);
            await using var stream = client.GetStream();

            var (authId, authType, pass) = await ReadPacketAsync(stream, batchCts.Token);
            Assert.Equal(3, authType);
            Assert.Equal("batchpw", pass);
            await WritePacketAsync(stream, authId, 2, "", batchCts.Token);

            for (var i = 0; i < 2; i++)
            {
                var (cmdId, cmdType, cmd) = await ReadPacketAsync(stream, batchCts.Token);
                Assert.Equal(2, cmdType);
                var (termId, _, _) = await ReadPacketAsync(stream, batchCts.Token);
                var payload = cmd == "tick query"
                    ? "§aAverage time per tick: 15.0 ms"
                    : "There are 1 of a max of 20 players online: Alex";
                await WritePacketAsync(stream, cmdId, 0, payload, batchCts.Token);
                await WritePacketAsync(stream, termId, 0, "Unknown request 0", batchCts.Token);
            }
        }, batchCts.Token);

        var replies = await RconClient.ExecuteBatchAsync("127.0.0.1", port, "batchpw", new[] { "tick query", "list" }).WaitAsync(TimeSpan.FromSeconds(5));
        await serverTask.WaitAsync(TimeSpan.FromSeconds(5));

        Assert.Equal(1, acceptedCount);
        Assert.Equal(2, replies.Count);
        var (tps, mspt) = ServerMetricsService.ParseTickQuery(replies[0]);
        Assert.Equal(20.0, tps);
        Assert.Equal(15.0, mspt);
        var (online, max, players) = ServerMetricsService.ParseListResponse(replies[1]);
        Assert.Equal(1, online);
        Assert.Equal(20, max);
        Assert.Single(players);
        Assert.Equal("Alex", players[0].Name);
    }

    [Fact]
    public void ServerMetricsService_SanitizesPartialPlayerJsonWithoutNullFields()
    {
        var freshMs = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        File.WriteAllText(Path.Combine(_tempDir, ".oalgo-metrics.json"),
            $$"""
            {
              "timestampMs": {{freshMs}},
              "tps": 20.0,
              "mspt": 8.0,
              "onlinePlayers": 1,
              "maxPlayers": 20,
              "players": [
                {"name": "Steve", "uuid": null, "pingMs": 22, "dimension": null, "gamemode": null, "health": -5, "maxHealth": 0},
                {"name": "   ", "dimension": "minecraft:overworld"}
              ]
            }
            """);

        var metrics = ServerMetricsService.TryReadJsonFile(_tempDir);
        Assert.NotNull(metrics);
        Assert.Single(metrics!.Players);
        var player = metrics.Players[0];
        Assert.Equal("Steve", player.Name);
        Assert.Equal("", player.Uuid);
        Assert.Equal("unknown", player.Dimension);
        Assert.Equal("unknown", player.Gamemode);
        Assert.Equal(0f, player.Health);
        Assert.Equal(20f, player.MaxHealth);
    }

    private static async Task WritePacketAsync(NetworkStream stream, int id, int type, string payload, CancellationToken ct = default)
    {
        var body = Encoding.UTF8.GetBytes(payload);
        var len = 4 + 4 + body.Length + 2;
        var buf = new byte[4 + len];
        BinaryPrimitives.WriteInt32LittleEndian(buf.AsSpan(0, 4), len);
        BinaryPrimitives.WriteInt32LittleEndian(buf.AsSpan(4, 4), id);
        BinaryPrimitives.WriteInt32LittleEndian(buf.AsSpan(8, 4), type);
        Buffer.BlockCopy(body, 0, buf, 12, body.Length);
        await stream.WriteAsync(buf, ct);
    }

    private static async Task<(int Id, int Type, string Payload)> ReadPacketAsync(NetworkStream stream, CancellationToken ct = default)
    {
        var lenBytes = new byte[4];
        await stream.ReadExactlyAsync(lenBytes, ct);
        var len = BinaryPrimitives.ReadInt32LittleEndian(lenBytes);
        if (len is < 10 or > 65536)
            throw new InvalidDataException($"Unexpected test RCON packet length: {len}");
        var data = new byte[len];
        await stream.ReadExactlyAsync(data, ct);
        return (
            BinaryPrimitives.ReadInt32LittleEndian(data.AsSpan(0, 4)),
            BinaryPrimitives.ReadInt32LittleEndian(data.AsSpan(4, 4)),
            Encoding.UTF8.GetString(data, 8, Math.Max(0, len - 10)));
    }
}
