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
}
