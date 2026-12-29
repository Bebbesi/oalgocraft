using System.IO.Compression;
using System.Text.Json;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class WatchdogTests
{
    private sealed class FakePowerController : ISystemPowerController
    {
        public TimeSpan SystemUptime { get; set; } = TimeSpan.FromHours(5) + TimeSpan.FromMinutes(12);
        public bool AutostartRegistered { get; private set; }
        public string? LastAutostartExe { get; private set; }
        public int RebootCalls { get; private set; }
        public int LastRebootDelaySeconds { get; private set; }
        public string? LastRebootComment { get; private set; }
        public int CancelCalls { get; private set; }

        public TimeSpan GetSystemUptime() => SystemUptime;
        public bool IsAutostartRegistered() => AutostartRegistered;

        public void SetAutostartRegistered(bool enabled, string exePath)
        {
            AutostartRegistered = enabled;
            LastAutostartExe = enabled ? FormatAutostartCommand(exePath) : null;
        }

        public string FormatAutostartCommand(string exePath)
            => $"\"{(exePath ?? "").Trim().Trim('"')}\" {DrakeWatchdogService.AutostartArg}";

        public void ScheduleWindowsReboot(int delaySeconds, string comment)
        {
            RebootCalls++;
            LastRebootDelaySeconds = delaySeconds;
            LastRebootComment = comment;
        }

        public void CancelWindowsReboot()
        {
            CancelCalls++;
        }
    }

    [Fact]
    public void AppSettings_Defaults_DrakeWatchdogIsDisabled()
    {
        var defaults = new AppSettings();
        Assert.True(defaults.WatchdogEnabled);
        Assert.True(defaults.WatchdogAutoRestartOnCrash);
        Assert.False(defaults.WatchdogDrakeEnabled);
        Assert.Equal(0, defaults.WatchdogDrakeRestartMinutes);
        Assert.True(defaults.WatchdogDrakeRconWarnings);
        Assert.True(defaults.WatchdogDrakeWindowsAutostart);
    }

    [Fact]
    public void AppSettings_JsonRoundTrip_PreservesAllWatchdogFields()
    {
        var original = new AppSettings
        {
            WatchdogEnabled = true,
            WatchdogAutoRestartOnCrash = false,
            WatchdogFreezeTimeoutSeconds = 240,
            WatchdogScheduledRestartMinutes = 360,
            WatchdogDrakeEnabled = true,
            WatchdogDrakeRestartMinutes = 1440,
            WatchdogDrakeRconWarnings = false,
            WatchdogDrakeWindowsAutostart = true
        };

        var json = JsonSerializer.Serialize(original);
        var restored = JsonSerializer.Deserialize<AppSettings>(json);

        Assert.NotNull(restored);
        Assert.Equal(original.WatchdogEnabled, restored!.WatchdogEnabled);
        Assert.Equal(original.WatchdogAutoRestartOnCrash, restored.WatchdogAutoRestartOnCrash);
        Assert.Equal(original.WatchdogFreezeTimeoutSeconds, restored.WatchdogFreezeTimeoutSeconds);
        Assert.Equal(original.WatchdogScheduledRestartMinutes, restored.WatchdogScheduledRestartMinutes);
        Assert.Equal(original.WatchdogDrakeEnabled, restored.WatchdogDrakeEnabled);
        Assert.Equal(original.WatchdogDrakeRestartMinutes, restored.WatchdogDrakeRestartMinutes);
        Assert.Equal(original.WatchdogDrakeRconWarnings, restored.WatchdogDrakeRconWarnings);
        Assert.Equal(original.WatchdogDrakeWindowsAutostart, restored.WatchdogDrakeWindowsAutostart);
    }

    [Theory]
    [InlineData(new[] { "--autostart-server" }, true)]
    [InlineData(new[] { "--foo", "--AUTOSTART-SERVER" }, true)]
    [InlineData(new[] { "--other" }, false)]
    [InlineData(new string[0], false)]
    public void HasAutostartArg_DetectsCliFlagCaseInsensitively(string[] args, bool expected)
    {
        Assert.Equal(expected, DrakeWatchdogService.HasAutostartArg(args));
    }

    [Fact]
    public void WindowsPowerController_FormatsAutostartRegistryCommand()
    {
        var controller = new WindowsSystemPowerController();
        var cmd = controller.FormatAutostartCommand(@"C:\OalgoCraft\OalgoCraft.Server.exe");
        Assert.Equal("\"C:\\OalgoCraft\\OalgoCraft.Server.exe\" --autostart-server", cmd);
    }

    [Fact]
    public async Task DrakeWatchdog_GracefulStopAndReboot_SavesStopsRegistersAutostartAndReboots()
    {
        var power = new FakePowerController();
        var now = new DateTimeOffset(2026, 12, 24, 19, 0, 0, TimeSpan.Zero);
        var drake = new DrakeWatchdogService(power, () => now);

        var commands = new List<string>();
        var serverRunning = true;

        var ok = await drake.ExecuteGracefulStopAndRebootAsync(
            isServerRunning: () => serverRunning,
            sendServerCommandAsync: cmd =>
            {
                commands.Add(cmd);
                if (cmd == "stop") serverRunning = false;
                return Task.CompletedTask;
            },
            exePath: @"C:\OalgoCraft\OalgoCraft.Server.exe",
            flushDelayMs: 1,
            stopTimeoutMs: 500,
            pollIntervalMs: 5,
            rebootDelaySeconds: 15);

        Assert.True(ok);
        Assert.Equal(new[] { "save-all", "stop" }, commands);
        Assert.False(serverRunning);
        Assert.True(power.AutostartRegistered);
        Assert.Equal("\"C:\\OalgoCraft\\OalgoCraft.Server.exe\" --autostart-server", power.LastAutostartExe);
        Assert.Equal(1, power.RebootCalls);
        Assert.Equal(15, power.LastRebootDelaySeconds);
        Assert.Contains("Watchdog Drake", power.LastRebootComment);
    }

    [Fact]
    public void DrakeWatchdog_Evaluate_SendsRconWarningsAndTriggersRebootAtZero()
    {
        var power = new FakePowerController { SystemUptime = TimeSpan.FromHours(3) };
        var now = new DateTimeOffset(2026, 12, 24, 19, 0, 0, TimeSpan.Zero);
        var drake = new DrakeWatchdogService(power, () => now);
        var settings = new AppSettings
        {
            WatchdogDrakeEnabled = true,
            WatchdogDrakeRestartMinutes = 10,
            WatchdogDrakeRconWarnings = true
        };

        var warnings = new List<string>();
        var rebootTriggered = 0;

        // T=0: armed & healthy (10m remaining)
        var s0 = drake.Evaluate(settings, warnings.Add, () => { rebootTriggered++; return Task.CompletedTask; });
        Assert.Equal("HEALTHY", s0.StateText);
        Assert.Equal(TimeSpan.FromHours(3), s0.SystemUptime);
        Assert.Equal(TimeSpan.FromMinutes(10), s0.NextScheduledRestartIn);
        Assert.Empty(warnings);

        // T=5m: 5-minute warning
        now = now.AddMinutes(5);
        drake.Evaluate(settings, warnings.Add, () => { rebootTriggered++; return Task.CompletedTask; });
        Assert.Single(warnings);

        // T=9m50s: 1m, 30s, 10s warnings
        now = now.AddMinutes(4).AddSeconds(50);
        drake.Evaluate(settings, warnings.Add, () => { rebootTriggered++; return Task.CompletedTask; });
        Assert.Equal(4, warnings.Count);
        Assert.Equal(0, rebootTriggered);

        // T=10m01s: triggers graceful stop + reboot
        now = now.AddSeconds(11);
        var sEnd = drake.Evaluate(settings, warnings.Add, () => { rebootTriggered++; return Task.CompletedTask; });
        Assert.Equal("REBOOTING", sEnd.StateText);
        Assert.True(sEnd.IsRebootActive);
        Assert.Equal(1, rebootTriggered);

        // Cancel pending reboot
        drake.CancelPendingReboot(settings);
        Assert.Equal(1, power.CancelCalls);
        Assert.False(drake.IsRebootInProgress);
    }

    [Fact]
    public void DrakeWatchdog_Disabled_NeverTriggersReboot()
    {
        var power = new FakePowerController();
        var now = new DateTimeOffset(2026, 12, 24, 19, 0, 0, TimeSpan.Zero);
        var drake = new DrakeWatchdogService(power, () => now);
        var settings = new AppSettings { WatchdogDrakeEnabled = false, WatchdogDrakeRestartMinutes = 5 };

        var triggered = false;
        var st = drake.Evaluate(settings, _ => { }, () => { triggered = true; return Task.CompletedTask; });
        Assert.Equal("DISABLED", st.StateText);
        Assert.Null(st.NextScheduledRestartIn);
        Assert.False(triggered);
        Assert.Equal(0, power.RebootCalls);
    }

    [Fact]
    public void OalgoCraftWatchdog_ZeroRegression_HealthyAndCrashLoopBreaker()
    {
        var wd = new ServerWatchdogService();
        var settings = new AppSettings
        {
            WatchdogEnabled = true,
            WatchdogAutoRestartOnCrash = true,
            WatchdogScheduledRestartMinutes = 60
        };
        wd.OnServerStarted(60);

        var st = wd.Evaluate(settings, true, false, true, _ => { }, () => { }, () => { });
        Assert.Equal("HEALTHY", st.StateText);
        Assert.NotNull(st.Uptime);
        Assert.NotNull(st.NextScheduledRestartIn);

        Assert.True(wd.ShouldAutoRestartAfterUnexpectedExit(settings));
        Assert.True(wd.ShouldAutoRestartAfterUnexpectedExit(settings));
        Assert.False(wd.ShouldAutoRestartAfterUnexpectedExit(settings)); // 3rd crash trips breaker
    }

    [Fact]
    public void AppSettings_Custom5TimerMessages_RoundTripAndNullFallbackAndEmptySkip()
    {
        var settings = new AppSettings
        {
            WatchdogMsg300s = "Custom 5m",
            WatchdogMsg60s = "   ", // explicitly cleared -> skip
            WatchdogMsg30s = null, // missing in old settings.json -> default
            WatchdogMsg10s = "Custom 10s",
            WatchdogMsg0s = "Custom 0s",
            WatchdogDrakeMsg300s = "Drake 5m",
            WatchdogDrakeMsg60s = "",
            WatchdogDrakeMsg30s = null,
            WatchdogDrakeMsg10s = "Drake 10s",
            WatchdogDrakeMsg0s = "Drake 0s"
        };

        var json = JsonSerializer.Serialize(settings);
        var restored = JsonSerializer.Deserialize<AppSettings>(json)!;

        Assert.False(restored.WatchdogDrakeEnabled);
        Assert.Equal("Custom 5m", restored.ResolveOalgoMessage(300));
        Assert.Null(restored.ResolveOalgoMessage(60));
        Assert.Equal(AppSettings.DefaultOalgoMsg30s, restored.ResolveOalgoMessage(30));
        Assert.Equal("Custom 10s", restored.ResolveOalgoMessage(10));
        Assert.Equal("Custom 0s", restored.ResolveOalgoMessage(0));

        Assert.Equal("Drake 5m", restored.ResolveDrakeMessage(300));
        Assert.Null(restored.ResolveDrakeMessage(60));
        Assert.Equal(AppSettings.DefaultDrakeMsg30s, restored.ResolveDrakeMessage(30));
        Assert.Equal("Drake 10s", restored.ResolveDrakeMessage(10));
        Assert.Equal("Drake 0s", restored.ResolveDrakeMessage(0));
    }

    [Fact]
    public void DrakeWatchdog_UsesCustom5TimerMessages_AndSkipsClearedTimers()
    {
        var power = new FakePowerController();
        var now = new DateTimeOffset(2026, 12, 24, 20, 0, 0, TimeSpan.Zero);
        var drake = new DrakeWatchdogService(power, () => now);
        var settings = new AppSettings
        {
            WatchdogDrakeEnabled = true,
            WatchdogDrakeRestartMinutes = 10,
            WatchdogDrakeRconWarnings = true,
            WatchdogDrakeMsg300s = "CUSTOM_DRAKE_5M",
            WatchdogDrakeMsg60s = "", // skip
            WatchdogDrakeMsg30s = "CUSTOM_DRAKE_30S",
            WatchdogDrakeMsg10s = "CUSTOM_DRAKE_10S",
            WatchdogDrakeMsg0s = "CUSTOM_DRAKE_NOW"
        };

        var sent = new List<string>();
        drake.Evaluate(settings, sent.Add, () => Task.CompletedTask);
        now = now.AddMinutes(9).AddSeconds(50); // triggers 300s, skips 60s, triggers 30s & 10s
        drake.Evaluate(settings, sent.Add, () => Task.CompletedTask);
        now = now.AddSeconds(11); // triggers 0s
        drake.Evaluate(settings, sent.Add, () => Task.CompletedTask);

        Assert.Equal(new[] { "CUSTOM_DRAKE_5M", "CUSTOM_DRAKE_30S", "CUSTOM_DRAKE_10S", "CUSTOM_DRAKE_NOW" }, sent);
    }

    [Fact]
    public void ServerPropertiesSchema_CoversAllMc264KeysAndDynamicExtras()
    {
        Assert.True(ServerPropertiesSchema.KnownProperties.Count >= 68);
        var required = new[]
        {
            "motd", "server-port", "max-players", "online-mode", "white-list", "status-heartbeat-interval",
            "level-name", "level-seed", "level-type", "difficulty", "gamemode", "pause-when-empty-seconds",
            "view-distance", "simulation-distance", "region-file-compression", "sync-chunk-writes",
            "op-permission-level", "function-permission-level", "enforce-secure-profile", "bug-report-link",
            "enable-rcon", "rcon.port", "rcon.password", "management-server-enabled", "management-server-secret",
            "require-resource-pack", "resource-pack", "resource-pack-sha1"
        };
        foreach (var k in required)
            Assert.True(ServerPropertiesSchema.IsKnownKey(k), $"Missing key in schema: {k}");

        var live = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["server-port"] = "25565",
            ["custom-mod-flag"] = "hello"
        };
        var groups = ServerPropertiesSchema.BuildGroups(live);
        var extraGroup = groups.Single(g => g.Category == ServerPropertiesSchema.CatExtra);
        Assert.Single(extraGroup.Properties);
        Assert.Equal("custom-mod-flag", extraGroup.Properties[0].Key);
    }

    [Fact]
    public void ServerFilesService_ReadAndUpdateProperties_AtomicPreservesEscapingAndSeed()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_props_test_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try
        {
            var path = Path.Combine(dir, "server.properties");
            File.WriteAllText(path,
                "#Minecraft server properties\r\n" +
                "level-name=world\r\n" +
                "level-seed=\r\n" +
                "level-type=minecraft\\:normal\r\n" +
                "server-port=25565\r\n");

            var props = ServerFilesService.ReadProperties(dir);
            Assert.Equal(@"minecraft\:normal", props["level-type"]);
            Assert.Equal("", props["level-seed"]);

            ServerFilesService.UpdateProperties(dir, new Dictionary<string, string>
            {
                ["level-seed"] = "-884682964410704425",
                ["motd"] = "OalgoCraft Live",
                ["view-distance"] = "12"
            });

            var raw = File.ReadAllText(path);
            Assert.Contains("#Minecraft server properties", raw);
            Assert.Contains(@"level-type=minecraft\:normal", raw);
            Assert.Contains("server-port=25565", raw);
            Assert.False(File.Exists(path + ".tmp"));

            var reread = ServerFilesService.ReadProperties(dir);
            Assert.Equal("-884682964410704425", reread["level-seed"]);
            Assert.Equal(@"minecraft\:normal", reread["level-type"]);
            Assert.Equal("OalgoCraft Live", reread["motd"]);
            Assert.Equal("12", reread["view-distance"]);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public void ServerPropertiesSchema_EveryPropertyHasNonEmptyItalianDescription()
    {
        Assert.True(ServerPropertiesSchema.All.Count >= 72);
        foreach (var prop in ServerPropertiesSchema.All)
        {
            Assert.False(string.IsNullOrWhiteSpace(prop.Description), $"Missing description for {prop.Key}");
        }

        var extraGroups = ServerPropertiesSchema.BuildGroups(new Dictionary<string, string> { ["my-custom-prop"] = "1" });
        var extra = extraGroups.Single(g => g.Category == ServerPropertiesSchema.CatExtra).Properties.Single();
        Assert.Equal(ServerPropertiesSchema.ExtraPropertyDescription, extra.Description);
    }

    [Fact]
    public void DrakeHardwareInfo_FormatsCpuGpuRamAndMotherboardCleanly()
    {
        Assert.Equal("AMD Ryzen 7 9700X", DrakeHardwareInfo.FormatCpuName("AMD Ryzen 7 9700X 8-Core Processor"));
        Assert.Equal("Intel Core i9-14900K", DrakeHardwareInfo.FormatCpuName("Intel(R) Core(TM) i9-14900K CPU @ 3.20GHz"));

        // Discrete NVIDIA GPU preferred over iGPU
        Assert.Equal("NVIDIA GeForce GTX 1080 Ti",
            DrakeHardwareInfo.SelectGpuName("NVIDIA GeForce GTX 1080 Ti", new[] { "AMD Radeon(TM) Graphics" }));
        Assert.Equal("NVIDIA GeForce RTX 4090",
            DrakeHardwareInfo.SelectGpuName("No NVIDIA GPU detected", new[] { "AMD Radeon(TM) Graphics", "NVIDIA GeForce RTX 4090" }));

        // RAM formatting
        Assert.Equal("32 GB @ 4800 MHz", DrakeHardwareInfo.FormatRamSpec(31.8, 4800));
        Assert.Equal("64 GB", DrakeHardwareInfo.FormatRamSpec(63.9, null));

        // Motherboard manufacturer deduplication
        Assert.Equal("SAPPHIRE PURE B850A WIFI 7",
            DrakeHardwareInfo.FormatMotherboardName("SAPPHIRE Technology Limited", "SAPPHIRE PURE B850A WIFI 7"));
        Assert.Equal("ASUS ROG STRIX B650E",
            DrakeHardwareInfo.FormatMotherboardName("ASUS", "ROG STRIX B650E"));

        var text = DrakeHardwareInfo.FormatInfoDrakeText(
            new DrakeHardwareSpec("AMD Ryzen 7 9700X", "NVIDIA GeForce GTX 1080 Ti", "32 GB @ 4800 MHz", "SAPPHIRE PURE B850A WIFI 7"));
        Assert.Contains("CPU: AMD Ryzen 7 9700X", text);
        Assert.Contains("GPU: NVIDIA GeForce GTX 1080 Ti", text);
        Assert.Contains("RAM: 32 GB @ 4800 MHz", text);
        Assert.Contains("MB: SAPPHIRE PURE B850A WIFI 7", text);
    }

    [Fact]
    public void SidebarMetricsText_IncludesLiveGpuUtilizationWhenOnlineAndOffline()
    {
        var host = new HostSnapshot(
            "AMD Ryzen 7 9700X", 8, 16, 10.0, 12.0, 32.0,
            "NVIDIA GeForce GTX 1080 Ti", "12%", "48°C", "1600 MHz", "1024 / 11264 MiB", "45 W", "572.00", "6.1", "55°C", "");
        var live = new LiveServerMetrics(true, "gpucraft-json", DateTimeOffset.UtcNow, 1, 20.0, 2.4, 1, 20, 0, 80, 0, Array.Empty<PlayerTelemetry>());
        var srv = new ServerResources(8.0, 7.3, true);

        var onlineText = DrakeHardwareInfo.FormatSidebarMetricsText(true, live, srv, host, null);
        Assert.Contains("TPS 20.0", onlineText);
        Assert.Contains("Giocatori: 1 / 20", onlineText);
        Assert.Contains("CPU 8%", onlineText);
        Assert.Contains("GPU: 12% · 48°C", onlineText);

        var offlineText = DrakeHardwareInfo.FormatSidebarMetricsText(false, live, srv, host, null);
        Assert.Contains("Server offline", offlineText);
        Assert.Contains("GPU: 12% · 48°C", offlineText);
    }

    [Fact]
    public void SparkService_StripFormattingAndExtractUrl_WorkOnMinecraftAndAnsiLines()
    {
        var mcLine = "§8[§e⚡§8] §7Profiler results: §bhttps://spark.lucko.me/AbCd1234_-x §r";
        Assert.Equal("[⚡] Profiler results: https://spark.lucko.me/AbCd1234_-x ", SparkService.StripFormatting(mcLine));
        Assert.True(SparkService.TryExtractSparkUrl(mcLine, out var url1));
        Assert.Equal("https://spark.lucko.me/AbCd1234_-x", url1);

        var ansiLine = "\x1b[32m[spark]\x1b[0m Uploaded to https://spark.lucko.me/Zz99Test";
        Assert.True(SparkService.TryExtractSparkUrl(ansiLine, out var url2));
        Assert.Equal("https://spark.lucko.me/Zz99Test", url2);

        Assert.False(SparkService.TryExtractSparkUrl("No link here https://example.com/foo", out _));
    }

    [Theory]
    [InlineData(SparkProfilerPreset.Manual, "spark profiler start")]
    [InlineData(SparkProfilerPreset.Seconds30, "spark profiler start --timeout 30")]
    [InlineData(SparkProfilerPreset.Minutes1, "spark profiler start --timeout 60")]
    [InlineData(SparkProfilerPreset.Minutes5, "spark profiler start --timeout 300")]
    [InlineData(SparkProfilerPreset.TicksOver50Ms, "spark profiler start --only-ticks-over 50")]
    [InlineData(SparkProfilerPreset.TicksOver100Ms, "spark profiler start --only-ticks-over 100")]
    public void SparkService_BuildProfilerStartCommand_MatchesAll6Presets(SparkProfilerPreset preset, string expected)
    {
        Assert.Equal(expected, SparkService.BuildProfilerStartCommand(preset));
    }

    [Fact]
    public void SparkService_ParseTpsAndHealthOutput_HandlesStandardAndEmptyFormats()
    {
        var tpsRaw = """
            §8[§e⚡§8] §7TPS from last 5s, 10s, 1m, 5m, 15m:
            §8> §a20.0, 20.0, 20.0, 20.0, 20.0
            §8[§e⚡§8] §7Tick durations (min/med/95%ile/max ms) from last 10s, 1m:
            §8> §a1.2/2.1/3.4/8.1; 1.1/2.0/3.2/9.5
            §8[§e⚡§8] §7CPU usage from last 10s, 1m, 15m:
            §8> §a4%, 3%, 3% (system)
            §8> §a2%, 2%, 2% (process)
            """;
        var tps = SparkService.ParseTpsOutput(tpsRaw);
        Assert.Equal("20.0, 20.0, 20.0, 20.0, 20.0", tps.TpsSummary);
        Assert.Contains("1.2/2.1/3.4/8.1", tps.TickDurationSummary);
        Assert.Contains("(system)", tps.CpuSummary);
        Assert.Contains("(process)", tps.CpuSummary);

        var healthRaw = tpsRaw + "\nMemory usage:\n> 4.2 GB / 8.0 GB (52%)";
        var health = SparkService.ParseHealthOutput(healthRaw);
        Assert.Equal("4.2 GB / 8.0 GB (52%)", health.MemorySummary);
        Assert.Equal("20.0, 20.0, 20.0, 20.0, 20.0", health.TpsSummary);

        // Malformed/empty never throws
        var empty = SparkService.ParseHealthOutput("unexpected text");
        Assert.Null(empty.TpsSummary);
        Assert.Null(empty.MemorySummary);
    }

    [Fact]
    public void SparkReportHistory_PersistsAtomicallyDeduplicatesAndCapsAt30()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_spark_hist_" + Guid.NewGuid().ToString("N"));
        var path = Path.Combine(dir, "spark-history.json");
        try
        {
            var hist = new SparkReportHistory(path);
            for (var i = 1; i <= 35; i++)
                hist.AddOrPromote("Profiler", $"https://spark.lucko.me/rep{i}", DateTimeOffset.UtcNow.AddMinutes(i));

            Assert.Equal(SparkReportHistory.MaxEntries, hist.Entries.Count);
            Assert.Equal("https://spark.lucko.me/rep35", hist.Entries[0].Url);

            // Promote an existing URL to top without duplicating
            hist.AddOrPromote("Heap", "https://spark.lucko.me/rep20");
            Assert.Equal(SparkReportHistory.MaxEntries, hist.Entries.Count);
            Assert.Equal("https://spark.lucko.me/rep20", hist.Entries[0].Url);
            Assert.Equal("Heap", hist.Entries[0].Kind);
            Assert.False(File.Exists(path + ".tmp"));

            // Reload from disk
            var reloaded = new SparkReportHistory(path);
            Assert.Equal(SparkReportHistory.MaxEntries, reloaded.Entries.Count);
            Assert.Equal("https://spark.lucko.me/rep20", reloaded.Entries[0].Url);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public void SparkService_StripLogPrefixIsSparkLineAndReadLogDelta_CaptureAsyncWorkerOutput()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_spark_delta_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(dir, "logs"));
        try
        {
            var logPath = Path.Combine(dir, "logs", "latest.log");
            File.WriteAllText(logPath, "[24dic2026 21:00:00.000] [Server thread/INFO] [minecraft/DedicatedServer]: Done (6.0s)!\r\n");
            var offset = SparkService.GetLatestLogLength(dir);
            Assert.True(offset > 0);

            // Simulate async spark-worker-pool output arriving after command
            var asyncLines =
                "[24dic2026 21:00:01.100] [spark-worker-pool-1-thread-1/INFO] [net.minecraft.server.MinecraftServer/]: [⚡] TPS from last 5s, 10s, 1m, 5m, 15m:\r\n" +
                "[24dic2026 21:00:01.101] [spark-worker-pool-1-thread-1/INFO] [net.minecraft.server.MinecraftServer/]: > 20.0, 20.0, 20.0, 20.0, 20.0\r\n" +
                "[24dic2026 21:00:01.102] [spark-worker-pool-1-thread-1/INFO] [net.minecraft.server.MinecraftServer/]: Memory usage:\r\n" +
                "[24dic2026 21:00:01.103] [spark-worker-pool-1-thread-1/INFO] [net.minecraft.server.MinecraftServer/]: > 5.4 GB / 12.0 GB (45%)\r\n" +
                "[24dic2026 21:00:01.104] [Server thread/INFO] [net.minecraft.server.MinecraftServer/]: Unrelated chat message\r\n" +
                "[24dic2026 21:00:01.200] [spark-worker-pool-1-thread-1/INFO] [net.minecraft.server.MinecraftServer/]: [⚡] Profiler results: https://spark.lucko.me/LiveAsync99\r\n";
            File.AppendAllText(logPath, asyncLines);

            var delta = SparkService.ReadLogDelta(dir, offset);
            var sparkOnly = delta.Where(SparkService.IsSparkConsoleLine).Select(SparkService.StripLogPrefix).ToArray();
            Assert.Equal(5, sparkOnly.Length);
            Assert.DoesNotContain(sparkOnly, l => l.Contains("Unrelated chat"));

            var combined = string.Join("\n", sparkOnly);
            var health = SparkService.ParseHealthOutput(combined);
            Assert.Equal("20.0, 20.0, 20.0, 20.0, 20.0", health.TpsSummary);
            Assert.Equal("5.4 GB / 12.0 GB (45%)", health.MemorySummary);
            Assert.True(SparkService.TryExtractSparkUrl(combined, out var url));
            Assert.Equal("https://spark.lucko.me/LiveAsync99", url);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public void SimpleBackups_ReadAndSaveConfig_PreservesCommentsAndSectionsAtomically()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_sb_cfg_" + Guid.NewGuid().ToString("N"));
        var sbDir = Path.Combine(dir, "config", "simplebackups");
        Directory.CreateDirectory(sbDir);
        try
        {
            var commonPath = Path.Combine(sbDir, "common.toml");
            var serverPath = Path.Combine(sbDir, "server.toml");
            File.WriteAllText(commonPath,
                "#Keep this root comment!\r\n" +
                "enabled = true\r\n" +
                "backupType = \"INCREMENTAL\"\r\n" +
                "timer = 120\r\n" +
                "maxDiskSize = \"5 GB\"\r\n" +
                "outputPath = \"simplebackups\"\r\n" +
                "backupFormat = \"ZIP\"\r\n" +
                "\r\n" +
                "[error_handling]\r\n" +
                "\t#Keep error comment\r\n" +
                "\tcollectErrors = true\r\n" +
                "\tdeleteUnfinishedBackup = true\r\n" +
                "\r\n" +
                "[to_ignore]\r\n" +
                "\tignore_temp_files = true\r\n" +
                "\tignored_paths = [\"logs\"]\r\n" +
                "\tignored_files = []\r\n" +
                "\tignored_files_regex = \"\"\r\n" +
                "\r\n" +
                "[mod_compat]\r\n" +
                "\tmc2discord = true\r\n" +
                "\tonlyFavorites = false\r\n");
            File.WriteAllText(serverPath,
                "#Server comment\r\n" +
                "commandsCheatsDisabled = false\r\n" +
                "messagesForEveryone = true\r\n");

            var cfg = SimpleBackupsService.ReadConfig(dir);
            Assert.True(cfg.CommonExists);
            Assert.True(cfg.ServerExists);
            Assert.Equal("INCREMENTAL", cfg.BackupType);
            Assert.Equal(120, cfg.Timer);
            Assert.Equal("5 GB", cfg.MaxDiskSize);
            Assert.Equal("logs", cfg.IgnoredPaths);

            cfg.Timer = 60;
            cfg.MaxDiskSize = "12 GB";
            cfg.IgnoredPaths = "logs, data/cache";
            cfg.CollectErrors = false;
            cfg.MessagesForEveryone = false;
            SimpleBackupsService.SaveConfig(dir, cfg);

            var rawCommon = File.ReadAllText(commonPath);
            Assert.Contains("#Keep this root comment!", rawCommon);
            Assert.Contains("#Keep error comment", rawCommon);
            Assert.Contains("timer = 60", rawCommon);
            Assert.Contains("maxDiskSize = \"12 GB\"", rawCommon);
            Assert.Contains("\tcollectErrors = false", rawCommon);
            Assert.Contains("\tignored_paths = [\"logs\", \"data/cache\"]", rawCommon);
            Assert.False(File.Exists(commonPath + ".tmp"));

            var reread = SimpleBackupsService.ReadConfig(dir);
            Assert.Equal(60, reread.Timer);
            Assert.Equal("12 GB", reread.MaxDiskSize);
            Assert.Equal("logs, data/cache", reread.IgnoredPaths);
            Assert.False(reread.CollectErrors);
            Assert.False(reread.MessagesForEveryone);

            // Invalid maxDiskSize throws
            reread.MaxDiskSize = "500XB";
            Assert.Throws<InvalidOperationException>(() => SimpleBackupsService.SaveConfig(dir, reread));
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public void SimpleBackups_ScanChains_ComputesExactRestoreSequencesForIncrementalDifferentialFull()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_sb_scan_" + Guid.NewGuid().ToString("N"));
        try
        {
            void MakeChain(string world, string chain, string type, string[] children)
            {
                var cdir = Path.Combine(dir, "simplebackups", world, chain);
                Directory.CreateDirectory(cdir);
                File.WriteAllBytes(Path.Combine(cdir, "full.zip"), new byte[] { 1, 2, 3 });
                foreach (var ch in children)
                    File.WriteAllBytes(Path.Combine(cdir, ch), new byte[] { 4, 5 });
                var meta = JsonSerializer.Serialize(new
                {
                    backupType = type,
                    fullBackup = "full.zip",
                    children,
                    lastUpdated = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                    format = "ZIP"
                });
                File.WriteAllText(Path.Combine(cdir, "metadata.json"), meta);
            }

            MakeChain("world", "2026-12-24_10-00-00", "INCREMENTAL", new[] { "child-0001.zip", "child-0002.zip" });
            MakeChain("world", "2026-12-24_12-00-00", "DIFFERENTIAL", new[] { "child-0001.zip", "child-0002.zip" });
            MakeChain("world", "2026-12-24_14-00-00", "FULL_BACKUPS", Array.Empty<string>());

            var inv = SimpleBackupsService.ScanChains(dir, new SimpleBackupsConfig());
            Assert.Equal(3, inv.Chains.Count);
            Assert.Equal(7, inv.RestorePoints.Count);

            var incChild2 = inv.RestorePoints.Single(p => p.ChainName == "2026-12-24_10-00-00" && p.SnapshotName == "child-0002.zip");
            Assert.Equal(new[] { "full.zip", "child-0001.zip", "child-0002.zip" }, incChild2.RestoreSequencePaths.Select(Path.GetFileName).ToArray());

            var diffChild2 = inv.RestorePoints.Single(p => p.ChainName == "2026-12-24_12-00-00" && p.SnapshotName == "child-0002.zip");
            Assert.Equal(new[] { "full.zip", "child-0002.zip" }, diffChild2.RestoreSequencePaths.Select(Path.GetFileName).ToArray());

            var fullOnly = inv.RestorePoints.Single(p => p.ChainName == "2026-12-24_14-00-00" && p.SnapshotName == "full.zip");
            Assert.Equal(new[] { "full.zip" }, fullOnly.RestoreSequencePaths.Select(Path.GetFileName).ToArray());
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public async Task SimpleBackups_RestorePointAsync_OverlaysIncrementalCreatesPreRestoreAndBlocksZipSlip()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_sb_restore_" + Guid.NewGuid().ToString("N"));
        try
        {
            // Create existing live world
            var liveWorld = Path.Combine(dir, "world");
            Directory.CreateDirectory(liveWorld);
            File.WriteAllText(Path.Combine(liveWorld, "level.dat"), "OLD_LIVE_WORLD");

            // Create incremental chain: full.zip + child-0001.zip
            var chainDir = Path.Combine(dir, "simplebackups", "world", "2026-12-24_20-00-00");
            Directory.CreateDirectory(chainDir);
            var fullZip = Path.Combine(chainDir, "full.zip");
            var childZip = Path.Combine(chainDir, "child-0001.zip");

            using (var z = ZipFile.Open(fullZip, ZipArchiveMode.Create))
            {
                using (var w = new StreamWriter(z.CreateEntry("world/level.dat").Open())) w.Write("FULL_V1");
                using (var w = new StreamWriter(z.CreateEntry("world/base.txt").Open())) w.Write("BASE_ONLY");
            }
            using (var z = ZipFile.Open(childZip, ZipArchiveMode.Create))
            {
                using (var w = new StreamWriter(z.CreateEntry("world/level.dat").Open())) w.Write("CHILD_V2");
            }

            var pt = new BackupRestorePoint(
                "world", "2026-12-24_20-00-00", chainDir, "child-0001.zip", childZip,
                "INCREMENTAL", "ZIP", false, 100, DateTimeOffset.UtcNow,
                new[] { fullZip, childZip }, null);

            var safetyDir = await SimpleBackupsService.RestorePointAsync(dir, pt);
            Assert.NotNull(safetyDir);
            Assert.True(Directory.Exists(safetyDir));
            Assert.Equal("OLD_LIVE_WORLD", File.ReadAllText(Path.Combine(safetyDir!, "level.dat")));
            Assert.Equal("CHILD_V2", File.ReadAllText(Path.Combine(liveWorld, "level.dat")));
            Assert.Equal("BASE_ONLY", File.ReadAllText(Path.Combine(liveWorld, "base.txt")));

            // Zip-slip rejection
            var evilZip = Path.Combine(chainDir, "evil.zip");
            using (var z = ZipFile.Open(evilZip, ZipArchiveMode.Create))
            {
                using var w = new StreamWriter(z.CreateEntry("world/../../escaped.txt").Open());
                w.Write("PWN");
            }
            var evilPt = pt with { RestoreSequencePaths = new[] { evilZip } };
            await Assert.ThrowsAsync<InvalidDataException>(() => SimpleBackupsService.RestorePointAsync(dir, evilPt));

            // Non-ZIP rejection
            var zstdPt = pt with { Format = "ZSTD" };
            await Assert.ThrowsAsync<NotSupportedException>(() => SimpleBackupsService.RestorePointAsync(dir, zstdPt));
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public void SimpleBackups_LogParserAndStorageSizeParser_WorkCleanly()
    {
        Assert.True(SimpleBackupsService.TryParseStorageSize("5 GB", out var gb5));
        Assert.Equal(5L * 1024 * 1024 * 1024, gb5);
        Assert.True(SimpleBackupsService.TryParseStorageSize("512 MB", out var mb512));
        Assert.Equal(512L * 1024 * 1024, mb512);
        Assert.False(SimpleBackupsService.TryParseStorageSize("invalid", out _));

        Assert.True(SimpleBackupsService.TryParseSimpleBackupsLogLine(
            "[24dic2026 21:00:00.000] [SimpleBackups/INFO] [de.melanx.simplebackups.SimpleBackups/]: Backup started...", out var e1));
        Assert.True(e1.IsRunning);
        Assert.False(e1.IsCompleted);

        Assert.True(SimpleBackupsService.TryParseSimpleBackupsLogLine(
            "[24dic2026 21:00:05.000] [SimpleBackups/INFO] [de.melanx.simplebackups.SimpleBackups/]: Backup completed in 5.2s", out var e2));
        Assert.True(e2.IsCompleted);
        Assert.False(e2.IsError);
    }

    [Fact]
    public async Task DrakeWatchdog_CancelInterruptsDelayImmediatelyAndPreventsDuplicateReboot()
    {
        var power = new FakePowerController();
        var now = new DateTimeOffset(2026, 12, 24, 21, 0, 0, TimeSpan.Zero);
        var drake = new DrakeWatchdogService(power, () => now);
        var settings = new AppSettings { WatchdogDrakeEnabled = true, WatchdogDrakeRestartMinutes = 60 };

        var saveAllSent = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var commands = new List<string>();
        var firstRun = drake.ExecuteGracefulStopAndRebootAsync(
            isServerRunning: () => true,
            sendServerCommandAsync: cmd =>
            {
                commands.Add(cmd);
                if (cmd == "save-all") saveAllSent.TrySetResult();
                return Task.CompletedTask;
            },
            exePath: @"C:\OalgoCraft\OalgoCraft.Server.exe",
            flushDelayMs: 10000,
            stopTimeoutMs: 5000,
            pollIntervalMs: 50);

        await saveAllSent.Task;
        var sw = System.Diagnostics.Stopwatch.StartNew();
        drake.CancelPendingReboot(settings);
        var ok = await firstRun;
        sw.Stop();

        Assert.False(ok);
        Assert.True(sw.ElapsedMilliseconds < 2000, $"Cancel should interrupt flush delay immediately (took {sw.ElapsedMilliseconds}ms)");
        Assert.Equal(new[] { "save-all" }, commands);
        Assert.Equal(0, power.RebootCalls);
    }

    [Fact]
    public async Task DrakeWatchdog_FaultedTriggerCallback_ResetsRebootInProgress()
    {
        var power = new FakePowerController();
        var now = new DateTimeOffset(2026, 12, 24, 21, 0, 0, TimeSpan.Zero);
        var drake = new DrakeWatchdogService(power, () => now);
        var settings = new AppSettings { WatchdogDrakeEnabled = true, WatchdogDrakeRestartMinutes = 1 };

        drake.Evaluate(settings, _ => { }, () => Task.CompletedTask);
        now = now.AddMinutes(2);
        drake.Evaluate(settings, _ => { }, () => Task.FromException(new InvalidOperationException("boom")));
        await Task.Delay(50);

        Assert.False(drake.IsRebootInProgress);
    }

    [Fact]
    public void SparkService_TryFindLatestSparkUrlInLog_SeeksTailOfLargeLog()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_spark_tail_" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(dir, "logs"));
        try
        {
            var logPath = Path.Combine(dir, "logs", "latest.log");
            using (var writer = new StreamWriter(logPath, append: false, new System.Text.UTF8Encoding(false)))
            {
                writer.WriteLine("[INFO] Old link https://spark.lucko.me/OldLink001");
                var filler = "[12:00:00] [Server thread/INFO]: " + new string('X', 200);
                for (var i = 0; i < 3000; i++)
                    writer.WriteLine(filler);
                writer.WriteLine("[12:30:00] [spark-worker-pool-1-thread-1/INFO]: [⚡] https://spark.lucko.me/TailLink999");
            }

            Assert.True(new FileInfo(logPath).Length > 600_000);
            var url = SparkService.TryFindLatestSparkUrlInLog(dir, maxLines: 50);
            Assert.Equal("https://spark.lucko.me/TailLink999", url);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public void SimpleBackups_TomlInlineCommentsAndMultilineArrays_RoundTripCleanly()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_sb_toml_" + Guid.NewGuid().ToString("N"));
        var sbDir = Path.Combine(dir, "config", "simplebackups");
        Directory.CreateDirectory(sbDir);
        try
        {
            var commonPath = Path.Combine(sbDir, "common.toml");
            File.WriteAllText(commonPath,
                "enabled = true # inline bool comment\r\n" +
                "backupType = \"DIFFERENTIAL\" # inline string comment\r\n" +
                "timer = 45 # every 45 min\r\n" +
                "maxDiskSize = \"8 GB\" # quota\r\n" +
                "outputPath = \"simplebackups\"\r\n" +
                "backupFormat = \"ZIP\"\r\n" +
                "\r\n" +
                "[to_ignore]\r\n" +
                "\tignored_paths = [\r\n" +
                "\t\t\"logs\",\r\n" +
                "\t\t\"data/cache\" # trailing item comment\r\n" +
                "\t]\r\n" +
                "\tignored_files_regex = \"^temp#keep$\" # keep hash inside quotes\r\n");

            var cfg = SimpleBackupsService.ReadConfig(dir);
            Assert.True(cfg.Enabled);
            Assert.Equal("DIFFERENTIAL", cfg.BackupType);
            Assert.Equal(45, cfg.Timer);
            Assert.Equal("8 GB", cfg.MaxDiskSize);
            Assert.Equal("logs, data/cache", cfg.IgnoredPaths);
            Assert.Equal("^temp#keep$", cfg.IgnoredFilesRegex);

            cfg.IgnoredPaths = "logs, cache/tmp";
            SimpleBackupsService.SaveConfig(dir, cfg);

            var raw = File.ReadAllText(commonPath);
            Assert.Contains("\tignored_paths = [\"logs\", \"cache/tmp\"]", raw);
            Assert.DoesNotContain("data/cache", raw);
            // Verify no orphaned closing bracket left from the old multi-line array
            var lines = File.ReadAllLines(commonPath);
            Assert.DoesNotContain(lines, l => l.Trim() == "]");

            var reread = SimpleBackupsService.ReadConfig(dir);
            Assert.Equal("logs, cache/tmp", reread.IgnoredPaths);
            Assert.Equal("^temp#keep$", reread.IgnoredFilesRegex);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public void SimpleBackups_ScanChains_SkipsBrokenIncrementalChildrenAndTraversal()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_sb_broken_" + Guid.NewGuid().ToString("N"));
        try
        {
            // Case 1: INCREMENTAL chain missing middle child-0001.zip -> child-0002.zip must NOT be emitted
            var c1 = Path.Combine(dir, "simplebackups", "world", "chain-missing-middle");
            Directory.CreateDirectory(c1);
            File.WriteAllBytes(Path.Combine(c1, "full.zip"), new byte[] { 1, 2 });
            File.WriteAllBytes(Path.Combine(c1, "child-0002.zip"), new byte[] { 3, 4 });
            File.WriteAllText(Path.Combine(c1, "metadata.json"), JsonSerializer.Serialize(new
            {
                backupType = "INCREMENTAL",
                fullBackup = "full.zip",
                children = new[] { "child-0001.zip", "child-0002.zip" },
                format = "ZIP"
            }));

            // Case 2: INCREMENTAL chain missing full.zip -> no broken child restore points
            var c2 = Path.Combine(dir, "simplebackups", "world", "chain-missing-full");
            Directory.CreateDirectory(c2);
            File.WriteAllBytes(Path.Combine(c2, "child-0001.zip"), new byte[] { 3, 4 });
            File.WriteAllText(Path.Combine(c2, "metadata.json"), JsonSerializer.Serialize(new
            {
                backupType = "INCREMENTAL",
                fullBackup = "full.zip",
                children = new[] { "child-0001.zip" },
                format = "ZIP"
            }));

            // Case 3: Path traversal in metadata.json fullBackup -> rejected
            var c3 = Path.Combine(dir, "simplebackups", "world", "chain-traversal");
            Directory.CreateDirectory(c3);
            File.WriteAllBytes(Path.Combine(dir, "simplebackups", "outside.zip"), new byte[] { 9 });
            File.WriteAllText(Path.Combine(c3, "metadata.json"), JsonSerializer.Serialize(new
            {
                backupType = "FULL_BACKUPS",
                fullBackup = "../../outside.zip",
                children = Array.Empty<string>(),
                format = "ZIP"
            }));

            var inv = SimpleBackupsService.ScanChains(dir, new SimpleBackupsConfig());
            var c1Chain = inv.Chains.Single(c => c.ChainName == "chain-missing-middle");
            Assert.Single(c1Chain.RestorePoints);
            Assert.Equal("full.zip", c1Chain.RestorePoints[0].SnapshotName);

            var c2Chain = inv.Chains.Single(c => c.ChainName == "chain-missing-full");
            Assert.Empty(c2Chain.RestorePoints);

            var c3Chain = inv.Chains.Single(c => c.ChainName == "chain-traversal");
            Assert.Empty(c3Chain.RestorePoints);
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }

    [Fact]
    public async Task SimpleBackups_RestorePointAsync_HandlesFlatWorldArchiveAndExpansionLimitAndRollback()
    {
        var dir = Path.Combine(Path.GetTempPath(), "oalgo_sb_flat_" + Guid.NewGuid().ToString("N"));
        try
        {
            var liveWorld = Path.Combine(dir, "world");
            Directory.CreateDirectory(liveWorld);
            File.WriteAllText(Path.Combine(liveWorld, "level.dat"), "ORIGINAL_WORLD");

            var chainDir = Path.Combine(dir, "simplebackups", "world", "flat-chain");
            Directory.CreateDirectory(chainDir);
            var flatZip = Path.Combine(chainDir, "full.zip");
            using (var z = ZipFile.Open(flatZip, ZipArchiveMode.Create))
            {
                using (var w = new StreamWriter(z.CreateEntry("level.dat").Open())) w.Write("FLAT_RESTORED");
                using (var w = new StreamWriter(z.CreateEntry("region/r.0.0.mca").Open())) w.Write("REGION_DATA");
            }

            var pt = new BackupRestorePoint(
                "world", "flat-chain", chainDir, "full.zip", flatZip,
                "FULL_BACKUPS", "ZIP", true, 100, DateTimeOffset.UtcNow,
                new[] { flatZip }, null);

            var safety = await SimpleBackupsService.RestorePointAsync(dir, pt);
            Assert.NotNull(safety);
            Assert.Equal("ORIGINAL_WORLD", File.ReadAllText(Path.Combine(safety!, "level.dat")));
            Assert.Equal("FLAT_RESTORED", File.ReadAllText(Path.Combine(liveWorld, "level.dat")));
            Assert.Equal("REGION_DATA", File.ReadAllText(Path.Combine(liveWorld, "region", "r.0.0.mca")));
            Assert.False(Directory.Exists(Path.Combine(dir, "region")));

            // Exceeding expansion limit fails BEFORE touching liveWorld
            var bigZip = Path.Combine(chainDir, "big.zip");
            using (var z = ZipFile.Open(bigZip, ZipArchiveMode.Create))
            {
                using var w = new StreamWriter(z.CreateEntry("world/payload.bin").Open());
                w.Write(new string('A', 4096));
            }
            var bigPt = pt with { RestoreSequencePaths = new[] { bigZip } };
            await Assert.ThrowsAsync<InvalidDataException>(() =>
                SimpleBackupsService.RestorePointAsync(dir, bigPt, maxExpandedBytes: 1024));
            Assert.Equal("FLAT_RESTORED", File.ReadAllText(Path.Combine(liveWorld, "level.dat")));
        }
        finally
        {
            try { Directory.Delete(dir, true); } catch { }
        }
    }
}
