using System.ComponentModel;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class AzyCompanionLauncherServiceTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-azy-launch-" + Guid.NewGuid().ToString("N"));

    public AzyCompanionLauncherServiceTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try
        {
            if (Directory.Exists(_tempDir))
                Directory.Delete(_tempDir, recursive: true);
        }
        catch
        {
        }
    }

    private string CreateBrainScript(string? pidFileContent = null)
    {
        var brainDir = Path.Combine(_tempDir, AzyCompanionLauncherService.BrainSubdirectory);
        Directory.CreateDirectory(brainDir);
        var scriptPath = Path.Combine(brainDir, AzyCompanionLauncherService.ScriptFileName);
        File.WriteAllText(scriptPath, "# test stub\n");
        if (pidFileContent is not null)
        {
            var pidPath = Path.Combine(brainDir, AzyCompanionLauncherService.PidFileName);
            File.WriteAllText(pidPath, pidFileContent);
        }
        return scriptPath;
    }

    private sealed class FakeAzyProcessRunner : IAzyProcessRunner
    {
        public Dictionary<int, string?> AliveProcesses { get; } = new();
        public List<AzyProcessSnapshot> CandidateProcesses { get; } = new();
        public Exception? ListException { get; set; }
        public Exception? StartException { get; set; }
        public int NextStartedPid { get; set; } = 42420;
        public int ProbeCalls { get; private set; }
        public int ListCalls { get; private set; }
        public List<AzyProcessLaunchSpec> LaunchSpecs { get; } = new();

        public string? TryGetAliveProcessName(int processId)
        {
            ProbeCalls++;
            return AliveProcesses.TryGetValue(processId, out var name) ? name : null;
        }

        public IReadOnlyList<AzyProcessSnapshot> ListCandidateProcesses()
        {
            ListCalls++;
            if (ListException is not null) throw ListException;
            return CandidateProcesses;
        }

        public int? StartProcess(AzyProcessLaunchSpec spec)
        {
            LaunchSpecs.Add(spec);
            if (StartException is not null) throw StartException;
            return NextStartedPid;
        }
    }

    [Fact]
    public void TryEnsureStarted_ScriptMissing_ReturnsNotInstalledSilentlyWithoutCallingRunner()
    {
        var runner = new FakeAzyProcessRunner();
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.NotInstalled, result.Outcome);
        Assert.Null(result.ProcessId);
        Assert.Empty(logs);
        Assert.Equal(0, runner.ProbeCalls);
        Assert.Equal(0, runner.ListCalls);
        Assert.Empty(runner.LaunchSpecs);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("   ")]
    public void TryEnsureStarted_EmptyOrNullServerDirectory_ReturnsNotInstalledSilently(string? directory)
    {
        var runner = new FakeAzyProcessRunner();
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(directory!, logs.Add);

        Assert.Equal(AzyLaunchOutcome.NotInstalled, result.Outcome);
        Assert.Empty(logs);
        Assert.Empty(runner.LaunchSpecs);
    }

    [Fact]
    public void TryEnsureStarted_ScriptPresentAndNotRunning_LaunchesPowerShellWithExactArgsAndWorkingDir()
    {
        var scriptPath = CreateBrainScript();
        var runner = new FakeAzyProcessRunner { NextStartedPid = 31337 };
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.Started, result.Outcome);
        Assert.Equal(31337, result.ProcessId);
        var spec = Assert.Single(runner.LaunchSpecs);
        Assert.Equal("powershell.exe", spec.FileName);
        Assert.Equal(
            new[] { "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", scriptPath },
            spec.Arguments);
        Assert.Equal(Path.Combine(_tempDir, "oalgomind-brain"), spec.WorkingDirectory);
        Assert.False(spec.UseShellExecute);
        Assert.True(spec.CreateNoWindow);
        Assert.Contains(logs, l => l == "[OalgoMind] Auto-starting Azy Live Brain (oalgomind-brain\\run_azy_live.ps1)…");
    }

    [Theory]
    [InlineData("powershell")]
    [InlineData("pwsh")]
    [InlineData("PowerShell.exe")]
    public void TryEnsureStarted_LivePowerShellPidInPidFile_ReturnsAlreadyRunningAndSkipsDuplicateLaunch(string procName)
    {
        CreateBrainScript(pidFileContent: "24704\r\n");
        var runner = new FakeAzyProcessRunner();
        runner.AliveProcesses[24704] = procName;
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.AlreadyRunning, result.Outcome);
        Assert.Equal(24704, result.ProcessId);
        Assert.Empty(runner.LaunchSpecs);
        Assert.Contains(logs, l => l == "[OalgoMind] Azy Live Brain already running (PID 24704); skipping duplicate launch.");
    }

    [Fact]
    public void TryEnsureStarted_PidFileWithUtf8BomAndWhitespace_DetectsRunningProcess()
    {
        CreateBrainScript(pidFileContent: "\uFEFF  18888 \n");
        var runner = new FakeAzyProcessRunner();
        runner.AliveProcesses[18888] = "powershell";
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.AlreadyRunning, result.Outcome);
        Assert.Equal(18888, result.ProcessId);
        Assert.Empty(runner.LaunchSpecs);
    }

    [Theory]
    [InlineData("99999", null)]
    [InlineData("5555", "notepad")]
    [InlineData("5555", "java")]
    [InlineData("not-a-pid", null)]
    [InlineData("", null)]
    public void TryEnsureStarted_StaleOrRecycledPidInPidFile_StartsCompanion(string pidContent, string? aliveName)
    {
        CreateBrainScript(pidFileContent: pidContent);
        var runner = new FakeAzyProcessRunner { NextStartedPid = 54321 };
        if (aliveName is not null)
            runner.AliveProcesses[5555] = aliveName;
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.Started, result.Outcome);
        Assert.Equal(54321, result.ProcessId);
        Assert.Single(runner.LaunchSpecs);
        Assert.Contains(logs, l => l.Contains("Auto-starting Azy Live Brain", StringComparison.Ordinal));
    }

    [Theory]
    [InlineData("powershell.exe", "powershell.exe -NoProfile -File \"C:\\Server\\oalgomind-brain\\run_azy_live.ps1\"", 12345)]
    [InlineData("pwsh.exe", "pwsh -File run_azy_live.ps1", 12346)]
    [InlineData("python.exe", "python.exe -u \"C:\\Server\\oalgomind-brain\\azy_live_voice.py\"", 12347)]
    [InlineData("pythonw.exe", "pythonw.exe azy_live_voice.py", 12348)]
    [InlineData("python3.12.exe", "python3.12.exe -u azy_live_voice.py", 12349)]
    public void TryEnsureStarted_MatchingCommandLineDetected_ReturnsAlreadyRunning(
        string processName,
        string commandLine,
        int runningPid)
    {
        CreateBrainScript();
        var runner = new FakeAzyProcessRunner();
        runner.CandidateProcesses.Add(new AzyProcessSnapshot(runningPid, processName, commandLine));
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.AlreadyRunning, result.Outcome);
        Assert.Equal(runningPid, result.ProcessId);
        Assert.Empty(runner.LaunchSpecs);
        Assert.Contains(logs, l => l == $"[OalgoMind] Azy Live Brain already running (PID {runningPid}); skipping duplicate launch.");
    }

    [Fact]
    public void TryEnsureStarted_BothPythonAndPowerShellRunning_PrefersPowerShellSupervisorPid()
    {
        CreateBrainScript();
        var runner = new FakeAzyProcessRunner();
        runner.CandidateProcesses.Add(new AzyProcessSnapshot(20001, "python.exe", "python.exe -u azy_live_voice.py"));
        runner.CandidateProcesses.Add(new AzyProcessSnapshot(20002, "powershell.exe", "powershell.exe -File run_azy_live.ps1"));
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.AlreadyRunning, result.Outcome);
        Assert.Equal(20002, result.ProcessId);
        Assert.Empty(runner.LaunchSpecs);
    }

    [Fact]
    public void TryEnsureStarted_UnrelatedPowerShellAndPythonProcesses_DoesNotBlockLaunch()
    {
        CreateBrainScript();
        var runner = new FakeAzyProcessRunner { NextStartedPid = 77777 };
        runner.CandidateProcesses.Add(new AzyProcessSnapshot(1111, "powershell.exe", "powershell.exe -NoProfile"));
        runner.CandidateProcesses.Add(new AzyProcessSnapshot(2222, "python.exe", "python.exe some_other_tool.py"));
        runner.CandidateProcesses.Add(new AzyProcessSnapshot(3333, "notepad.exe", "notepad.exe run_azy_live.ps1"));
        var service = new AzyCompanionLauncherService(runner);

        var result = service.TryEnsureStarted(_tempDir);

        Assert.Equal(AzyLaunchOutcome.Started, result.Outcome);
        Assert.Equal(77777, result.ProcessId);
        Assert.Single(runner.LaunchSpecs);
    }

    [Fact]
    public void TryEnsureStarted_CommandLineProbeThrowsWmiError_FallsBackSafelyAndStarts()
    {
        CreateBrainScript();
        var runner = new FakeAzyProcessRunner
        {
            ListException = new InvalidOperationException("Simulated WMI failure"),
            NextStartedPid = 88888
        };
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.Started, result.Outcome);
        Assert.Equal(88888, result.ProcessId);
        Assert.Single(runner.LaunchSpecs);
    }

    [Fact]
    public void TryEnsureStarted_LauncherThrowsException_ReturnsFailedLogsErrorAndNeverThrows()
    {
        CreateBrainScript();
        var runner = new FakeAzyProcessRunner
        {
            StartException = new Win32Exception(2, "The system cannot find the file specified")
        };
        var service = new AzyCompanionLauncherService(runner);
        var logs = new List<string>();

        var result = service.TryEnsureStarted(_tempDir, logs.Add);

        Assert.Equal(AzyLaunchOutcome.Failed, result.Outcome);
        Assert.Null(result.ProcessId);
        Assert.NotNull(result.Message);
        Assert.Contains(logs, l => l.Contains("[OalgoMind] Failed to auto-start Azy Live Brain:", StringComparison.Ordinal)
                                && l.Contains("cannot find the file specified", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void WindowsAzyProcessRunner_ReadOnlyProbes_HandleInvalidAndCurrentPidWithoutThrowing()
    {
        var runner = new WindowsAzyProcessRunner();

        Assert.Null(runner.TryGetAliveProcessName(0));
        Assert.Null(runner.TryGetAliveProcessName(-42));
        Assert.False(string.IsNullOrWhiteSpace(runner.TryGetAliveProcessName(Environment.ProcessId)));

        var candidates = runner.ListCandidateProcesses();
        Assert.NotNull(candidates);
    }
}
