using System.Text.Json;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class ServerOptAndLifecycleTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-opt-" + Guid.NewGuid().ToString("N"));

    public ServerOptAndLifecycleTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try { if (Directory.Exists(_tempDir)) Directory.Delete(_tempDir, recursive: true); } catch { }
    }

    private sealed class NoopPower : ISystemPowerController
    {
        public int RebootCalls { get; private set; }
        public int CancelCalls { get; private set; }
        public TimeSpan GetSystemUptime() => TimeSpan.FromHours(1);
        public bool IsAutostartRegistered() => true;
        public void SetAutostartRegistered(bool enabled, string exePath) { }
        public string FormatAutostartCommand(string exePath) => $"\"{exePath}\" --autostart-server";
        public void ScheduleWindowsReboot(int delaySeconds, string comment) => RebootCalls++;
        public void CancelWindowsReboot() => CancelCalls++;
    }

    [Fact]
    public async Task DrakeWatchdog_CancelBeforeExecuteEnters_AbortsReboot()
    {
        var power = new NoopPower();
        var now = new DateTimeOffset(2026, 12, 30, 12, 0, 0, TimeSpan.Zero);
        var drake = new DrakeWatchdogService(power, () => now);
        var settings = new AppSettings { WatchdogDrakeEnabled = true, WatchdogDrakeRestartMinutes = 1 };

        drake.Evaluate(settings, _ => { }, () => Task.CompletedTask);
        now = now.AddMinutes(2);

        // Evaluate sets pending CTS; simulate user clicking Cancel BEFORE ExecuteGracefulStopAndRebootAsync enters.
        var triggerGate = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        Task<bool>? execTask = null;
        drake.Evaluate(settings, _ => { }, () =>
        {
            execTask = triggerGate.Task.ContinueWith(_ => drake.ExecuteGracefulStopAndRebootAsync(
                isServerRunning: () => false,
                sendServerCommandAsync: _ => Task.CompletedTask,
                exePath: @"C:\OalgoCraft\OalgoCraft.Server.exe")).Unwrap();
            return execTask;
        });

        drake.CancelPendingReboot(settings);
        triggerGate.SetResult();
        var ranReboot = await execTask!;

        Assert.False(ranReboot);
        Assert.Equal(0, power.RebootCalls);
        Assert.False(drake.IsRebootInProgress);
    }

    [Fact]
    public async Task DrakeWatchdog_AbortOnStopTimeout_RefusesToRebootOverLiveServer()
    {
        var power = new NoopPower();
        var drake = new DrakeWatchdogService(power);
        var logs = new List<string>();

        var ok = await drake.ExecuteGracefulStopAndRebootAsync(
            isServerRunning: () => true,
            sendServerCommandAsync: _ => Task.CompletedTask,
            exePath: @"C:\OalgoCraft\OalgoCraft.Server.exe",
            log: logs.Add,
            flushDelayMs: 5,
            stopTimeoutMs: 40,
            pollIntervalMs: 10,
            abortRebootOnStopTimeout: true,
            hasSaveCompleted: () => true);

        Assert.False(ok);
        Assert.Equal(0, power.RebootCalls);
        Assert.False(drake.IsRebootInProgress);
        Assert.Contains(logs, l => l.Contains("ANNULLATO", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void ServerWatchdog_CancelGracefulStop_ResumesFreezeDetection()
    {
        var now = new DateTimeOffset(2026, 12, 30, 12, 0, 0, TimeSpan.Zero);
        var wd = new ServerWatchdogService(() => now);
        var settings = new AppSettings { WatchdogEnabled = true, WatchdogAutoRestartOnCrash = true, WatchdogFreezeTimeoutSeconds = 60 };

        wd.OnServerStarted(0);
        wd.OnGracefulStopRequested();
        var stopping = wd.Evaluate(settings, true, false, true, _ => { }, () => { }, () => { }, isStoppingGracefully: true);
        Assert.Equal("STOPPING", stopping.StateText);

        wd.CancelGracefulStop();
        now = now.AddSeconds(260);
        var freezeTriggered = false;
        var frozen = wd.Evaluate(settings, true, false, false, _ => { }, () => { }, () => freezeTriggered = true, isStoppingGracefully: false);
        Assert.True(freezeTriggered);
        Assert.Equal("FREEZE RECOVERY", frozen.StateText);
    }

    [Fact]
    public void SimpleBackups_FindAssociatedLog_DeleteChainReadOnly_AndTomlCaseInsensitive()
    {
        var chainDir = Path.Combine(_tempDir, "simplebackups", "world", "chain1");
        Directory.CreateDirectory(chainDir);
        var siblingLog = Path.Combine(chainDir, "other.log");
        File.WriteAllText(siblingLog, "wrong log");
        Assert.Null(SimpleBackupsService.FindAssociatedLog(chainDir, "snap1.zip"));

        var exactLog = Path.Combine(chainDir, "snap1.log");
        File.WriteAllText(exactLog, "exact log");
        Assert.Equal(exactLog, SimpleBackupsService.FindAssociatedLog(chainDir, "snap1.zip"));

        File.SetAttributes(exactLog, FileAttributes.ReadOnly);
        var chain = new BackupChainInfo("world", "chain1", chainDir, "INCREMENTAL", "ZIP", 10, DateTimeOffset.UtcNow, Array.Empty<BackupRestorePoint>());
        SimpleBackupsService.DeleteChain(_tempDir, new SimpleBackupsConfig { OutputPath = "simplebackups" }, chain);
        Assert.False(Directory.Exists(chainDir));

        var cfgDir = Path.Combine(_tempDir, "config", "simplebackups");
        Directory.CreateDirectory(cfgDir);
        var common = Path.Combine(cfgDir, "common.toml");
        File.WriteAllText(common, "backupformat = \"ZIP\"\ntimer = 60\n");
        var cfg = SimpleBackupsService.ReadConfig(_tempDir);
        cfg.BackupFormat = "ZSTD";
        SimpleBackupsService.SaveConfig(_tempDir, cfg);
        var lines = File.ReadAllLines(common);
        Assert.Single(lines, l => l.Contains("backupformat", StringComparison.OrdinalIgnoreCase));
        Assert.Contains(lines, l => l.Contains("\"ZSTD\"", StringComparison.Ordinal));
    }

    [Fact]
    public void ServerStatusService_FlattenText_CapsDeepRecursion()
    {
        var json = string.Concat(Enumerable.Repeat("{\"extra\":[", 24)) + "\"leaf\"" + string.Concat(Enumerable.Repeat("]}", 24));
        using var doc = JsonDocument.Parse(json);
        var result = ServerStatusService.FlattenText(doc.RootElement);
        Assert.Equal("", result);
    }

    [Fact]
    public void ServerProcessService_Detach_IsSafeAndClearsRunningState()
    {
        using var svc = new ServerProcessService();
        svc.OutputReceived += _ => { };
        svc.RunningChanged += _ => { };
        svc.Detach();
        Assert.False(svc.IsRunning);
        Assert.Null(svc.ProcessId);
        Assert.False(svc.TryRequestStop());
    }

    [Fact]
    public void ServerResourceSampler_NullPid_ResetsCleanly()
    {
        var sampler = new ServerResourceSampler();
        var res = sampler.Sample(null);
        Assert.False(res.Available);
        Assert.Equal(0d, res.CpuPercent);
        Assert.Equal(0d, res.MemoryGb);
    }
}
