using System.Diagnostics;
using System.Globalization;
using System.Management;

namespace NeoForgeServerManager.Services;

public enum AzyLaunchOutcome
{
    NotInstalled,
    AlreadyRunning,
    Started,
    Failed
}

public sealed record AzyLaunchResult(
    AzyLaunchOutcome Outcome,
    int? ProcessId = null,
    string? Message = null);

public sealed record AzyProcessSnapshot(
    int ProcessId,
    string ProcessName,
    string? CommandLine);

public sealed record AzyProcessLaunchSpec(
    string FileName,
    IReadOnlyList<string> Arguments,
    string WorkingDirectory,
    bool UseShellExecute,
    bool CreateNoWindow);

public interface IAzyProcessRunner
{
    /// <summary>
    /// Returns the process name (e.g. "powershell", "pwsh") if the process with <paramref name="processId"/>
    /// is currently alive, or <c>null</c> if it has exited, does not exist, or cannot be inspected.
    /// </summary>
    string? TryGetAliveProcessName(int processId);

    /// <summary>
    /// Read-only enumeration of running PowerShell and Python processes with their command lines.
    /// Must never throw on WMI/CIM errors and must never terminate or modify any process.
    /// </summary>
    IReadOnlyList<AzyProcessSnapshot> ListCandidateProcesses();

    /// <summary>
    /// Starts the companion process described by <paramref name="spec"/> and returns its PID if available.
    /// </summary>
    int? StartProcess(AzyProcessLaunchSpec spec);
}

public sealed class WindowsAzyProcessRunner : IAzyProcessRunner
{
    private const string CandidateProcessQuery =
        "SELECT ProcessId, Name, CommandLine FROM Win32_Process " +
        "WHERE Name = 'powershell.exe' OR Name = 'pwsh.exe' OR Name LIKE 'python%.exe'";

    public string? TryGetAliveProcessName(int processId)
    {
        if (processId <= 0) return null;
        try
        {
            using var process = Process.GetProcessById(processId);
            return process.HasExited ? null : process.ProcessName;
        }
        catch
        {
            return null;
        }
    }

    public IReadOnlyList<AzyProcessSnapshot> ListCandidateProcesses()
    {
        var list = new List<AzyProcessSnapshot>();
        try
        {
            using var searcher = new ManagementObjectSearcher(CandidateProcessQuery);
            using var results = searcher.Get();
            foreach (ManagementObject obj in results)
            using (obj)
            {
                try
                {
                    var rawPid = obj["ProcessId"];
                    if (rawPid is null) continue;
                    if (!int.TryParse(rawPid.ToString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var pid) || pid <= 0)
                        continue;
                    var name = obj["Name"]?.ToString()?.Trim();
                    if (string.IsNullOrEmpty(name)) continue;
                    var cmdLine = obj["CommandLine"]?.ToString();
                    list.Add(new AzyProcessSnapshot(pid, name, cmdLine));
                }
                catch
                {
                    // Never fail on an individual protected or transiently exited process entry.
                }
            }
        }
        catch
        {
            // Never throw on WMI/CIM errors.
        }
        return list;
    }

    public int? StartProcess(AzyProcessLaunchSpec spec)
    {
        var psi = new ProcessStartInfo
        {
            FileName = spec.FileName,
            WorkingDirectory = spec.WorkingDirectory,
            UseShellExecute = spec.UseShellExecute,
            CreateNoWindow = spec.CreateNoWindow
        };
        foreach (var arg in spec.Arguments)
            psi.ArgumentList.Add(arg);

        using var process = Process.Start(psi)
            ?? throw new InvalidOperationException($"Failed to launch '{spec.FileName}'.");
        try
        {
            return process.Id;
        }
        catch
        {
            return null;
        }
    }
}

/// <summary>
/// Automatically ensures the optional OalgoMind Azy Live Brain companion script
/// (<c>oalgomind-brain\run_azy_live.ps1</c>) is running whenever the dedicated server starts,
/// with a read-only duplicate-launch guard and full exception isolation.
/// </summary>
public sealed class AzyCompanionLauncherService
{
    public const string BrainSubdirectory = "oalgomind-brain";
    public const string ScriptFileName = "run_azy_live.ps1";
    public const string VoiceScriptFileName = "azy_live_voice.py";
    public const string PidFileName = "_azy_live.pid";

    public static string RelativeScriptPath { get; } = Path.Combine(BrainSubdirectory, ScriptFileName);
    public static string RelativePidPath { get; } = Path.Combine(BrainSubdirectory, PidFileName);

    private readonly IAzyProcessRunner _processRunner;
    private readonly object _launchGate = new();

    public AzyCompanionLauncherService(IAzyProcessRunner? processRunner = null)
    {
        _processRunner = processRunner ?? new WindowsAzyProcessRunner();
    }

    public AzyLaunchResult TryEnsureStarted(string serverDirectory, Action<string>? log = null)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(serverDirectory))
                return new AzyLaunchResult(AzyLaunchOutcome.NotInstalled);

            var brainDir = Path.GetFullPath(Path.Combine(serverDirectory, BrainSubdirectory));
            var scriptPath = Path.GetFullPath(Path.Combine(serverDirectory, RelativeScriptPath));
            if (!File.Exists(scriptPath))
                return new AzyLaunchResult(AzyLaunchOutcome.NotInstalled);

            var pidPath = Path.GetFullPath(Path.Combine(serverDirectory, RelativePidPath));

            lock (_launchGate)
            {
                var runningPid = FindRunningAzyPid(pidPath);
                if (runningPid is { } existingPid)
                {
                    var alreadyMsg = $"[OalgoMind] Azy Live Brain already running (PID {existingPid}); skipping duplicate launch.";
                    SafeLog(log, alreadyMsg);
                    return new AzyLaunchResult(AzyLaunchOutcome.AlreadyRunning, existingPid, alreadyMsg);
                }

                var spec = new AzyProcessLaunchSpec(
                    FileName: "powershell.exe",
                    Arguments: new[]
                    {
                        "-NoProfile",
                        "-ExecutionPolicy", "Bypass",
                        "-WindowStyle", "Hidden",
                        "-File", scriptPath
                    },
                    WorkingDirectory: brainDir,
                    UseShellExecute: false,
                    CreateNoWindow: true);

                var startedPid = _processRunner.StartProcess(spec);
                var startMsg = "[OalgoMind] Auto-starting Azy Live Brain (oalgomind-brain\\run_azy_live.ps1)…";
                SafeLog(log, startMsg);
                return new AzyLaunchResult(AzyLaunchOutcome.Started, startedPid, startMsg);
            }
        }
        catch (Exception ex)
        {
            var errMsg = $"[OalgoMind] Failed to auto-start Azy Live Brain: {ex.Message}";
            SafeLog(log, errMsg);
            return new AzyLaunchResult(AzyLaunchOutcome.Failed, null, errMsg);
        }
    }

    private int? FindRunningAzyPid(string pidPath)
    {
        if (TryReadPidFile(pidPath) is { } filePid)
        {
            try
            {
                var aliveName = _processRunner.TryGetAliveProcessName(filePid);
                if (IsPowerShellProcessName(aliveName))
                    return filePid;
            }
            catch
            {
                // Fall through to read-only command-line probe.
            }
        }

        IReadOnlyList<AzyProcessSnapshot> candidates;
        try
        {
            candidates = _processRunner.ListCandidateProcesses();
        }
        catch
        {
            return null;
        }

        if (candidates is null || candidates.Count == 0)
            return null;

        var currentPid = Environment.ProcessId;
        int? pythonMatchPid = null;

        foreach (var proc in candidates)
        {
            if (proc is null || proc.ProcessId <= 0 || proc.ProcessId == currentPid)
                continue;
            if (!IsAzyCommandLine(proc.CommandLine))
                continue;

            if (IsPowerShellProcessName(proc.ProcessName))
                return proc.ProcessId;

            if (pythonMatchPid is null && IsPythonProcessName(proc.ProcessName))
                pythonMatchPid = proc.ProcessId;
        }

        return pythonMatchPid;
    }

    internal static int? TryReadPidFile(string pidPath)
    {
        try
        {
            if (!File.Exists(pidPath)) return null;
            var raw = File.ReadAllText(pidPath).Trim().TrimStart('\uFEFF').Trim();
            if (int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out var pid) && pid > 0)
                return pid;
        }
        catch
        {
            // Ignore transient IO errors on PID file.
        }
        return null;
    }

    internal static bool IsPowerShellProcessName(string? processName)
    {
        var normalized = NormalizeProcessName(processName);
        return normalized.Equals("powershell", StringComparison.OrdinalIgnoreCase)
            || normalized.Equals("pwsh", StringComparison.OrdinalIgnoreCase);
    }

    internal static bool IsPythonProcessName(string? processName)
    {
        var normalized = NormalizeProcessName(processName);
        return normalized.StartsWith("python", StringComparison.OrdinalIgnoreCase);
    }

    internal static bool IsAzyCommandLine(string? commandLine)
    {
        if (string.IsNullOrWhiteSpace(commandLine)) return false;
        return commandLine.Contains(ScriptFileName, StringComparison.OrdinalIgnoreCase)
            || commandLine.Contains(VoiceScriptFileName, StringComparison.OrdinalIgnoreCase);
    }

    private static string NormalizeProcessName(string? processName)
    {
        if (string.IsNullOrWhiteSpace(processName)) return string.Empty;
        var trimmed = processName.Trim();
        if (trimmed.EndsWith(".exe", StringComparison.OrdinalIgnoreCase))
            trimmed = trimmed[..^4];
        return trimmed;
    }

    private static void SafeLog(Action<string>? log, string message)
    {
        try
        {
            log?.Invoke(message);
        }
        catch
        {
            // Logging errors must never escape Azy startup isolation.
        }
    }
}
