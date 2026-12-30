using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class WebControlServerTests
{
    [Fact]
    public void AppSettings_WebPanelRoundTripAndClamping()
    {
        var tempDir = Path.Combine(Path.GetTempPath(), $"oalgo_web_settings_{Guid.NewGuid():N}");
        Directory.CreateDirectory(tempDir);
        try
        {
            var path = Path.Combine(tempDir, "settings.json");
            var original = new AppSettings
            {
                WebPanelEnabled = true,
                WebPanelRequirePassword = false,
                WebPanelReadOnly = true,
                WebPanelBindAddress = "tailscale",
                WebPanelPort = 9123,
                WebPanelAccessToken = "tok-secret-123"
            };
            SettingsStore.Save(original, path);

            var loaded = SettingsStore.Load(path);
            Assert.True(loaded.WebPanelEnabled);
            Assert.False(loaded.WebPanelRequirePassword);
            Assert.True(loaded.WebPanelReadOnly);
            Assert.Equal("tailscale", loaded.WebPanelBindAddress);
            Assert.Equal(9123, loaded.WebPanelPort);
            Assert.Equal("tok-secret-123", loaded.WebPanelAccessToken);

            // Out-of-range port & unknown bind address fall back safely
            File.WriteAllText(path, """{"WebPanelEnabled":true,"WebPanelBindAddress":"8.8.8.8","WebPanelPort":80}""");
            var sanitized = SettingsStore.Load(path);
            Assert.Equal("127.0.0.1", sanitized.WebPanelBindAddress);
            Assert.Equal(AppSettings.DefaultWebPanelPort, sanitized.WebPanelPort);
            Assert.Equal(8764, AppSettings.DefaultWebPanelPort);
            Assert.True(sanitized.WebPanelRequirePassword);
            Assert.False(sanitized.WebPanelReadOnly);
            Assert.Equal("", sanitized.WebPanelAccessToken);
        }
        finally
        {
            Directory.Delete(tempDir, recursive: true);
        }
    }

    [Fact]
    public void WebControlServer_LanBindWithoutTokenRejected()
    {
        using var svc = new WebControlServerService();
        Assert.Throws<InvalidOperationException>(() => svc.ApplySettings(true, "0.0.0.0", 0, "", requirePassword: true));
        Assert.False(svc.IsRunning);
    }

    [Theory]
    [InlineData("100.64.0.1", true)]
    [InlineData("100.127.255.254", true)]
    [InlineData("100.63.255.255", false)]
    [InlineData("100.128.0.1", false)]
    [InlineData("192.168.1.1", false)]
    [InlineData("127.0.0.1", false)]
    public void WebControlServer_IsTailscaleIpv4_ChecksCgnatRange(string ipText, bool expected)
    {
        Assert.Equal(expected, WebControlServerService.IsTailscaleIpv4(IPAddress.Parse(ipText)));
    }

    [Fact]
    public async Task WebControlServer_ReadOnlyAndOptionalPasswordEnforced()
    {
        using var svc = new WebControlServerService();
        svc.CommandHandler = cmd => Task.FromResult("ok:" + cmd);
        svc.ActionHandler = act => Task.FromResult("did:" + act);

        int freePort;
        using (var probe = new System.Net.Sockets.TcpListener(IPAddress.Loopback, 0))
        {
            probe.Start();
            freePort = ((IPEndPoint)probe.LocalEndpoint).Port;
        }

        svc.ApplySettings(true, "127.0.0.1", freePort, "", requirePassword: false, readOnly: true);
        using var http = new HttpClient { BaseAddress = new Uri(svc.ActiveLocalUrl) };

        var html = await http.GetStringAsync("/");
        Assert.Contains("SOLA LETTURA", html);

        var statusResp = await http.GetAsync("/api/status");
        Assert.Equal(HttpStatusCode.OK, statusResp.StatusCode);

        var cmdResp = await http.PostAsync("/api/command", new StringContent("{\"command\":\"list\"}", Encoding.UTF8, "application/json"));
        Assert.Equal(HttpStatusCode.Forbidden, cmdResp.StatusCode);

        var actResp = await http.PostAsync("/api/action", new StringContent("{\"action\":\"restart\"}", Encoding.UTF8, "application/json"));
        Assert.Equal(HttpStatusCode.Forbidden, actResp.StatusCode);
    }

    [Fact]
    public async Task WebControlServer_ServesDashboardStatusLogsAndAuth()
    {
        using var svc = new WebControlServerService();
        svc.StatusProvider = () => new WebPanelStatusSnapshot(
            true, false, "Online", @"C:\Server", 12, 2, 20, 20.0, 4.2, "18%", "10/32 GB", "12%", "CPU: Ryzen\nGPU: RTX", new[] { "Alex", "Steve" });
        string? capturedCommand = null;
        string? capturedAction = null;
        svc.CommandHandler = cmd => { capturedCommand = cmd; return Task.FromResult("ok:" + cmd); };
        svc.ActionHandler = act => { capturedAction = act; return Task.FromResult("did:" + act); };

        svc.RecordLogLine("[16:00:00] Server ready");

        // Bind to an ephemeral free loopback port by picking one via TcpListener first
        int freePort;
        using (var probe = new System.Net.Sockets.TcpListener(IPAddress.Loopback, 0))
        {
            probe.Start();
            freePort = ((IPEndPoint)probe.LocalEndpoint).Port;
        }

        const string token = "test-token-abc";
        svc.ApplySettings(true, "127.0.0.1", freePort, token);
        Assert.True(svc.IsRunning);
        Assert.Equal($"http://127.0.0.1:{freePort}/", svc.ActiveLocalUrl);

        using var http = new HttpClient { BaseAddress = new Uri(svc.ActiveLocalUrl) };

        // 1. Dashboard HTML matches desktop OalgoCraft Server UI + all 6 tabs + embedded backdrop assets
        var html = await http.GetStringAsync("/");
        Assert.Contains("OALGOCRAFT", html);
        Assert.Contains("OalgoCraft Dedicated Server", html);
        Assert.Contains("INFO PC", html);
        Assert.Contains("Overview", html);
        Assert.Contains("Giocatori", html);
        Assert.Contains("Spark", html);
        Assert.Contains("Mods &amp; Worlds", html);
        Assert.Contains("Settings", html);
        Assert.Contains("Web Server (Accesso tramite Pagina Web)", html);
        Assert.Contains("/assets/sky.png", html);
        Assert.Contains("#C59A47", html);
        Assert.Contains("data-cmd=\"op\" data-player=", html);
        Assert.Contains("if (!authBlocked)", html);
        Assert.Contains("execCommand('copy')", html);

        // 1b. Static pixel-art assets serve cleanly without auth
        foreach (var (assetPath, mime) in new[]
                 {
                     ("/assets/sky.png", "image/png"),
                     ("/assets/far.png", "image/png"),
                     ("/assets/near.png", "image/png"),
                     ("/favicon.ico", "image/x-icon")
                 })
        {
            var resp = await http.GetAsync(assetPath);
            Assert.Equal(HttpStatusCode.OK, resp.StatusCode);
            Assert.Equal(mime, resp.Content.Headers.ContentType?.MediaType);
            var bytes = await resp.Content.ReadAsByteArrayAsync();
            Assert.True(bytes.Length > 0);
        }

        // 2. Unauthenticated API call returns 401
        var unauth = await http.GetAsync("/api/status");
        Assert.Equal(HttpStatusCode.Unauthorized, unauth.StatusCode);

        // 3. Authenticated status + details + logs + command + action succeed
        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        var statusJson = await http.GetStringAsync("/api/status");
        Assert.Contains("\"onlinePlayers\":2", statusJson);
        Assert.Contains("CPU: Ryzen", statusJson);

        var detailsJson = await http.GetStringAsync("/api/details");
        Assert.Contains("\"worlds\"", detailsJson);

        var logsJson = await http.GetStringAsync("/api/logs?after=0");
        Assert.Contains("Server ready", logsJson);

        var cmdResp = await http.PostAsync("/api/command", new StringContent("{\"command\":\"list\"}", Encoding.UTF8, "application/json"));
        Assert.Equal(HttpStatusCode.OK, cmdResp.StatusCode);
        Assert.Equal("list", capturedCommand);

        var actResp = await http.PostAsync("/api/action", new StringContent("{\"action\":\"save\"}", Encoding.UTF8, "application/json"));
        Assert.Equal(HttpStatusCode.OK, actResp.StatusCode);
        Assert.Equal("save", capturedAction);

        svc.Stop();
        Assert.False(svc.IsRunning);
    }

    [Fact]
    public void WebControlServer_RingBufferWrapsAndSlicesAccurately()
    {
        using var svc = new WebControlServerService();
        for (var i = 1; i <= 620; i++)
            svc.RecordLogLine($"line-{i}");

        var all = svc.GetLogsAfter(0);
        Assert.Equal(620, all.LatestSeq);
        Assert.Equal(500, all.Lines.Count);
        Assert.Equal("line-121", all.Lines[0]);
        Assert.Equal("line-620", all.Lines[^1]);

        var tail = svc.GetLogsAfter(615);
        Assert.Equal(620, tail.LatestSeq);
        Assert.Equal(new[] { "line-616", "line-617", "line-618", "line-619", "line-620" }, tail.Lines);

        var none = svc.GetLogsAfter(620);
        Assert.Equal(620, none.LatestSeq);
        Assert.Empty(none.Lines);
    }

    [Fact]
    public async Task WebControlServer_SupportsETag304_Oversized413_AndSseStream()
    {
        using var svc = new WebControlServerService();
        svc.StatusProvider = () => new WebPanelStatusSnapshot(
            true, false, "Online", @"C:\Server", 12, 1, 20, 20.0, 5.0, "10%", "8/32 GB", "5%", "CPU: Test", new[] { "Alex" });
        svc.RecordLogLine("initial-line");

        int freePort;
        using (var probe = new System.Net.Sockets.TcpListener(IPAddress.Loopback, 0))
        {
            probe.Start();
            freePort = ((IPEndPoint)probe.LocalEndpoint).Port;
        }

        const string token = "sse-test-token";
        svc.ApplySettings(true, "127.0.0.1", freePort, token);
        using var http = new HttpClient { BaseAddress = new Uri(svc.ActiveLocalUrl) };

        // Unauthenticated SSE returns 401
        using (var unauthSse = await http.GetAsync("/api/stream"))
            Assert.Equal(HttpStatusCode.Unauthorized, unauthSse.StatusCode);

        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);

        // /api/status returns ETag and honors If-None-Match -> 304 Not Modified
        string statusETag;
        using (var r1 = await http.GetAsync("/api/status"))
        {
            Assert.Equal(HttpStatusCode.OK, r1.StatusCode);
            Assert.NotNull(r1.Headers.ETag);
            statusETag = r1.Headers.ETag!.ToString();
        }
        using (var req = new HttpRequestMessage(HttpMethod.Get, "/api/status"))
        {
            req.Headers.TryAddWithoutValidation("If-None-Match", statusETag);
            using var r2 = await http.SendAsync(req);
            Assert.Equal(HttpStatusCode.NotModified, r2.StatusCode);
        }

        // Static asset ETag -> 304 Not Modified
        string assetETag;
        using (var a1 = await http.GetAsync("/favicon.ico"))
        {
            Assert.Equal(HttpStatusCode.OK, a1.StatusCode);
            Assert.NotNull(a1.Headers.ETag);
            assetETag = a1.Headers.ETag!.ToString();
        }
        using (var req = new HttpRequestMessage(HttpMethod.Get, "/favicon.ico"))
        {
            req.Headers.TryAddWithoutValidation("If-None-Match", assetETag);
            using var a2 = await http.SendAsync(req);
            Assert.Equal(HttpStatusCode.NotModified, a2.StatusCode);
        }

        // Oversized POST body rejected with 413 instead of silent truncation
        var bigJson = "{\"command\":\"" + new string('a', 20_000) + "\"}";
        using (var bigResp = await http.PostAsync("/api/command", new StringContent(bigJson, Encoding.UTF8, "application/json")))
            Assert.Equal(HttpStatusCode.RequestEntityTooLarge, bigResp.StatusCode);

        // SSE stream pushes initial status + initial log + live log event and releases slot cleanly
        using var sseCts = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        using (var sseResp = await http.GetAsync("/api/stream?after=0", HttpCompletionOption.ResponseHeadersRead, sseCts.Token))
        {
            Assert.Equal(HttpStatusCode.OK, sseResp.StatusCode);
            Assert.Equal("text/event-stream", sseResp.Content.Headers.ContentType?.MediaType);
            await using var stream = await sseResp.Content.ReadAsStreamAsync(sseCts.Token);
            using var reader = new StreamReader(stream, Encoding.UTF8);

            var initialBuf = new StringBuilder();
            while (!initialBuf.ToString().Contains("initial-line", StringComparison.Ordinal))
            {
                var line = await reader.ReadLineAsync(sseCts.Token);
                Assert.NotNull(line);
                initialBuf.AppendLine(line);
            }
            Assert.Contains("event: status", initialBuf.ToString());
            Assert.Contains("event: logs", initialBuf.ToString());

            svc.RecordLogLine("live-pushed-line");
            var liveBuf = new StringBuilder();
            while (!liveBuf.ToString().Contains("live-pushed-line", StringComparison.Ordinal))
            {
                var line = await reader.ReadLineAsync(sseCts.Token);
                Assert.NotNull(line);
                liveBuf.AppendLine(line);
            }
        }

        // Non-blocking cached URL helper returns cleanly
        Assert.NotEmpty(svc.GetCachedReachableUrls());
        svc.Stop();
        Assert.Equal(0, svc.ActiveSseClients);
    }
}
