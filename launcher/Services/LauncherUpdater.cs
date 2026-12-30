using System.Buffers;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net.Http;
using System.Security.Cryptography;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Keeps the installed launcher itself up to date. The latest GitHub release of Bebbesi/oalgocraft carries
/// OalgoCraft-Setup.exe next to modpack.zip; GitHub publishes the SHA-256 of every release file. When the latest
/// release is at least as new as this launcher and has a different SHA-256, the update is downloaded beside this exe
/// as OalgoCraft-Update-&lt;pid&gt;-&lt;id&gt;.exe, checked against that hash, and started with --finish-update.
/// The helper waits for (and if needed terminates) every running copy of the installed launcher, atomically swaps
/// itself into place via .new/.old with rollback, updates the Windows Installed Apps version, and starts the new exe.
/// Only an installed launcher updates itself; a developer build never does.
/// </summary>
public sealed class LauncherUpdater : IDisposable
{
    private const string AssetName = "OalgoCraft-Setup.exe";
    private const string FinishArgument = "--finish-update";
    private const string UpdatePrefix = "OalgoCraft-Update";
    internal const string UpdaterExtractDirName = "OalgoCraft-Updater-Extract";
    private const long MaxUpdaterLogBytes = 512 * 1024;

    private static readonly object LogLock = new();
    private static readonly object CleanUpLock = new();
    private static CancellationTokenSource? _cleanUpCts;

    public sealed record LauncherUpdate(string Tag, Uri Url, long Size, string Sha256);

    private readonly HttpClient _http;
    private readonly GitHubReleaseClient _releaseClient;
    private readonly bool _ownsReleaseClient;

    public LauncherUpdater()
        : this(new GitHubReleaseClient(), ownsReleaseClient: true,
            new SocketsHttpHandler
            {
                ConnectTimeout = TimeSpan.FromSeconds(10),
                PooledConnectionLifetime = TimeSpan.FromMinutes(2),
                EnableMultipleHttp2Connections = true
            })
    {
    }

    /// <summary>Shares an ETag-cached GitHub release client with PackSyncService.</summary>
    public LauncherUpdater(GitHubReleaseClient releaseClient)
        : this(releaseClient, ownsReleaseClient: false,
            new SocketsHttpHandler
            {
                ConnectTimeout = TimeSpan.FromSeconds(10),
                PooledConnectionLifetime = TimeSpan.FromMinutes(2),
                EnableMultipleHttp2Connections = true
            })
    {
    }

    /// <summary>With a given handler, for tests.</summary>
    public LauncherUpdater(HttpMessageHandler handler, string? releaseCachePath = null)
    {
        _http = CreateDownloadClient(handler);
        _releaseClient = new GitHubReleaseClient(_http, ownsHttp: false, cachePath: releaseCachePath);
        _ownsReleaseClient = true;
    }

    private LauncherUpdater(GitHubReleaseClient releaseClient, bool ownsReleaseClient, HttpMessageHandler downloadHandler)
    {
        _releaseClient = releaseClient;
        _ownsReleaseClient = ownsReleaseClient;
        _http = CreateDownloadClient(downloadHandler);
    }

    private static HttpClient CreateDownloadClient(HttpMessageHandler handler)
    {
        var client = new HttpClient(handler) { Timeout = TimeSpan.FromMinutes(15) };
        client.DefaultRequestHeaders.UserAgent.ParseAdd("OalgoCraftLauncher/1.0");
        return client;
    }

    private static string CurrentExe => Environment.ProcessPath ?? "";
    private static string Folder => Path.GetDirectoryName(CurrentExe) ?? "";
    private static Version? InstalledVersion => typeof(LauncherUpdater).Assembly.GetName().Version;

    /// <summary>Tests only: redirects updater.log and default cache/state files away from %LOCALAPPDATA%.</summary>
    internal static string? DataDirectoryOverride { get; set; }

    public static string UpdaterDataDirectory => DataDirectoryOverride is { Length: > 0 } overridden
        ? overridden
        : SelfInstaller.TestRoot is { } test
            ? Path.Combine(test, "OalgoCraftLauncher")
            : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "OalgoCraftLauncher");

    public static string UpdaterLogPath => Path.Combine(UpdaterDataDirectory, "updater.log");

    internal static string UpdaterExtractDirectory => Path.Combine(Path.GetTempPath(), UpdaterExtractDirName);

    public static bool IsFinishUpdateArgs(string[] args) =>
        args.Length >= 2 && string.Equals(args[0], FinishArgument, StringComparison.OrdinalIgnoreCase);

    internal static void Log(string message)
    {
        try
        {
            var path = UpdaterLogPath;
            var dir = Path.GetDirectoryName(path);
            if (!string.IsNullOrWhiteSpace(dir))
                Directory.CreateDirectory(dir);
            lock (LogLock)
            {
                if (File.Exists(path) && new FileInfo(path).Length >= MaxUpdaterLogBytes)
                {
                    var oldPath = path + ".old";
                    File.Move(path, oldPath, overwrite: true);
                }
                File.AppendAllText(path,
                    $"{DateTimeOffset.UtcNow:O} [PID {Environment.ProcessId}] {message}{Environment.NewLine}");
            }
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }

    /// <summary>Cancels any in-flight background CleanUp() loop before staging or launching a new update helper.</summary>
    internal static void CancelCleanUp()
    {
        CancellationTokenSource? cts;
        lock (CleanUpLock)
        {
            cts = _cleanUpCts;
            _cleanUpCts = null;
        }
        if (cts is null)
            return;
        try
        {
            cts.Cancel();
        }
        catch (ObjectDisposedException)
        {
        }
    }

    /// <summary>
    /// Deletes staged update files (.exe/.part/.new/.old) and stale single-file extraction folders left by
    /// previous updates. Call at start; the helper may still be closing, so it retries.
    /// </summary>
    public static void CleanUp()
    {
        var folder = Folder;
        var currentExe = CurrentExe;
        var tempRoot = Path.GetTempPath();

        CancelCleanUp();
        var cts = new CancellationTokenSource();
        lock (CleanUpLock)
        {
            _cleanUpCts = cts;
        }
        var ct = cts.Token;

        _ = Task.Run(async () =>
        {
            try
            {
                if (!string.IsNullOrEmpty(folder) && Directory.Exists(folder))
                {
                    string[] stale;
                    try
                    {
                        stale = EnumerateStaleUpdateFiles(folder, currentExe).ToArray();
                    }
                    catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
                    {
                        stale = [];
                    }

                    foreach (var path in stale)
                    {
                        if (ct.IsCancellationRequested)
                            return;
                        for (var attempt = 0; attempt < 20 && File.Exists(path) && !ct.IsCancellationRequested; attempt++)
                        {
                            try
                            {
                                File.Delete(path);
                            }
                            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
                            {
                                await Task.Delay(500, ct);
                            }
                        }
                    }
                }

                for (var attempt = 0; attempt < 20 && !ct.IsCancellationRequested; attempt++)
                {
                    var remaining = PruneStaleExtractDirectories(tempRoot, ct);
                    if (remaining == 0 || ct.IsCancellationRequested)
                        break;
                    await Task.Delay(500, ct);
                }
            }
            catch (OperationCanceledException)
            {
            }
            finally
            {
                lock (CleanUpLock)
                {
                    if (ReferenceEquals(_cleanUpCts, cts))
                        _cleanUpCts = null;
                }
                cts.Dispose();
            }
        });
    }

    internal static IEnumerable<string> EnumerateStaleUpdateFiles(string folder, string? currentExe)
    {
        var patterns = new[]
        {
            $"{UpdatePrefix}*.exe",
            $"{UpdatePrefix}*.part",
            $"{SelfInstaller.ExeName}*.old",
            $"{SelfInstaller.ExeName}*.new"
        };
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var pattern in patterns)
        {
            foreach (var path in Directory.EnumerateFiles(folder, pattern))
            {
                if (!string.IsNullOrEmpty(currentExe) &&
                    string.Equals(path, currentExe, StringComparison.OrdinalIgnoreCase))
                    continue;
                if (seen.Add(path))
                    yield return path;
            }
        }
    }

    private static bool HasRunningUpdaterProcess()
    {
        var myPid = Environment.ProcessId;
        foreach (var proc in Process.GetProcesses())
        {
            using (proc)
            {
                if (proc.Id == myPid)
                    continue;
                try
                {
                    if (proc.ProcessName.StartsWith(UpdatePrefix, StringComparison.OrdinalIgnoreCase))
                        return true;
                }
                catch (Exception exception) when (exception is InvalidOperationException
                                                      or System.ComponentModel.Win32Exception
                                                      or NotSupportedException)
                {
                }
            }
        }
        return false;
    }

    /// <summary>
    /// Removes the dedicated updater bundle extract folder and any legacy %TEMP%\.net\OalgoCraft-Update* folders.
    /// Skips deletion when cancelled or while an update helper process is running.
    /// Returns the number of matching directories that could not yet be deleted (still in use).
    /// </summary>
    internal static int PruneStaleExtractDirectories(
        string tempRoot,
        CancellationToken ct = default,
        Func<bool>? hasRunningUpdater = null)
    {
        if (ct.IsCancellationRequested)
            return 0;

        var updaterActive = (hasRunningUpdater ?? HasRunningUpdaterProcess)();
        var remaining = 0;
        var candidates = new List<string>();
        if (!updaterActive)
            candidates.Add(Path.Combine(tempRoot, UpdaterExtractDirName));

        var dotnetRoot = Path.Combine(tempRoot, ".net");
        if (!updaterActive && Directory.Exists(dotnetRoot))
        {
            try
            {
                candidates.AddRange(Directory.EnumerateDirectories(dotnetRoot, $"{UpdatePrefix}*"));
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
            }
        }

        foreach (var dir in candidates)
        {
            if (ct.IsCancellationRequested)
                return 0;
            if (!Directory.Exists(dir))
                continue;
            try
            {
                Directory.Delete(dir, recursive: true);
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                if (Directory.Exists(dir))
                    remaining++;
            }
        }
        return remaining;
    }

    /// <summary>
    /// Second half of an update, run by the downloaded OalgoCraft-Update-*.exe: drains and terminates every
    /// running copy of the installed launcher, atomically swaps itself into place, updates the Installed Apps
    /// version, and launches the updated exe. True when these arguments asked for that (the app then shuts down).
    /// </summary>
    public static bool FinishUpdate(string[] args)
    {
        if (!IsFinishUpdateArgs(args))
            return false;

        var target = Path.Combine(Folder, SelfInstaller.ExeName);
        Log($"FinishUpdate starting: source='{CurrentExe}', target='{target}', arg='{args[1]}'.");
        try
        {
            var parentPid = int.TryParse(args[1], out var parsed) ? parsed : (int?)null;
            WaitForLauncherProcesses(target, parentPid);

            AtomicReplaceFile(CurrentExe, target, expectedSha256: null, maxAttempts: 60, retryDelayMs: 500, log: Log);
            SelfInstaller.UpdateInstalledVersion();

            // Clear the updater-only extract directory so the restarted launcher does not inherit it.
            var extractEnv = Environment.GetEnvironmentVariable("DOTNET_BUNDLE_EXTRACT_BASE_DIR");
            if (!string.IsNullOrWhiteSpace(extractEnv))
            {
                try
                {
                    if (string.Equals(
                            Path.GetFullPath(extractEnv).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar),
                            Path.GetFullPath(UpdaterExtractDirectory).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar),
                            StringComparison.OrdinalIgnoreCase))
                    {
                        Environment.SetEnvironmentVariable("DOTNET_BUNDLE_EXTRACT_BASE_DIR", null);
                    }
                }
                catch (Exception exception) when (exception is ArgumentException or IOException or NotSupportedException)
                {
                }
            }

            Log($"FinishUpdate swap succeeded; restarting '{target}'.");
            Process.Start(new ProcessStartInfo(target) { UseShellExecute = true, WorkingDirectory = Folder });
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException
                                              or InvalidDataException or System.ComponentModel.Win32Exception)
        {
            Log($"FinishUpdate FAILED: {exception.GetType().Name}: {exception.Message}");
            System.Windows.MessageBox.Show(
                "The OalgoCraft Launcher could not finish updating:\n" + exception.Message +
                "\n\nOpen the launcher again to retry, or download OalgoCraft-Setup.exe again.",
                "Launcher update", System.Windows.MessageBoxButton.OK, System.Windows.MessageBoxImage.Error);
        }
        return true;
    }

    /// <summary>
    /// Atomically replaces <paramref name="targetPath"/> with <paramref name="sourcePath"/> by staging a .new copy,
    /// verifying its SHA-256, moving the old target aside to .old, and swapping .new into place with automatic
    /// rollback to .old if the second move fails.
    /// </summary>
    internal static void AtomicReplaceFile(
        string sourcePath,
        string targetPath,
        string? expectedSha256 = null,
        int maxAttempts = 60,
        int retryDelayMs = 500,
        Action<string>? log = null,
        Action<string, string>? moveFile = null)
    {
        var normalizedTarget = Path.GetFullPath(targetPath);
        var dir = Path.GetDirectoryName(normalizedTarget);
        if (!string.IsNullOrWhiteSpace(dir))
            Directory.CreateDirectory(dir);

        var expected = string.IsNullOrWhiteSpace(expectedSha256) ? HashFile(sourcePath) : expectedSha256;
        var stagedNew = normalizedTarget + ".new";
        var stagedReady = false;

        for (var copyAttempt = 0; ; copyAttempt++)
        {
            try
            {
                File.Copy(sourcePath, stagedNew, overwrite: true);
                stagedReady = true;
                break;
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException && copyAttempt < 5)
            {
                if (copyAttempt == 2)
                    stagedNew = $"{normalizedTarget}.{Environment.ProcessId}.new";
                Thread.Sleep(Math.Min(250, Math.Max(10, retryDelayMs)));
            }
        }

        if (!stagedReady)
            throw new IOException($"Could not stage replacement file '{stagedNew}'.");

        var swapSucceeded = false;
        try
        {
            var stagedHash = HashFile(stagedNew);
            if (!stagedHash.Equals(expected, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException(
                    $"Staged launcher binary failed SHA-256 verification (expected {expected}, got {stagedHash}).");
            }

            var mover = moveFile ?? ((src, dst) => File.Move(src, dst, overwrite: true));
            var defaultBackup = normalizedTarget + ".old";

            for (var attempt = 0; ; attempt++)
            {
                try
                {
                    if (!File.Exists(normalizedTarget))
                    {
                        mover(stagedNew, normalizedTarget);
                        swapSucceeded = true;
                        break;
                    }

                    var backup = defaultBackup;
                    if (File.Exists(backup))
                    {
                        TryDeleteFile(backup);
                        if (File.Exists(backup))
                            backup = $"{normalizedTarget}.{Environment.ProcessId}.{attempt}.old";
                    }

                    mover(normalizedTarget, backup);
                    try
                    {
                        mover(stagedNew, normalizedTarget);
                    }
                    catch (Exception swapEx)
                    {
                        log?.Invoke($"Swap move to '{normalizedTarget}' failed ({swapEx.Message}); rolling back '{backup}'.");
                        try
                        {
                            if (!File.Exists(normalizedTarget) && File.Exists(backup))
                                mover(backup, normalizedTarget);
                        }
                        catch (Exception rollbackEx) when (rollbackEx is IOException or UnauthorizedAccessException)
                        {
                            log?.Invoke($"Rollback failed: {rollbackEx.Message}");
                        }
                        throw;
                    }

                    swapSucceeded = true;
                    TryDeleteFile(backup);
                    break;
                }
                catch (Exception exception) when (exception is IOException or UnauthorizedAccessException && attempt < maxAttempts)
                {
                    if (attempt == 0 || attempt % 10 == 0)
                        log?.Invoke($"Swap retry {attempt + 1}/{maxAttempts} for '{normalizedTarget}': {exception.Message}");
                    if (retryDelayMs > 0)
                        Thread.Sleep(retryDelayMs);
                }
            }
        }
        finally
        {
            if (!swapSucceeded)
                TryDeleteFile(stagedNew);
        }
    }

    internal enum ProcessMatchStatus
    {
        NoMatch,
        Match,
        Exited,
        AccessDenied
    }

    internal interface ILauncherProcessHandle : IDisposable
    {
        int Id { get; }
        bool HasExited { get; }
        ProcessMatchStatus CheckTarget(string normalizedTargetExe);
        bool WaitForExit(int milliseconds);
        void Kill();
    }

    internal interface IProcessInspector
    {
        ILauncherProcessHandle? GetById(int pid);
        IReadOnlyList<ILauncherProcessHandle> GetByName(string processName);
        bool IsStillRunning(int pid);
    }

    private sealed class SystemLauncherProcessHandle(Process process) : ILauncherProcessHandle
    {
        public int Id => process.Id;

        public bool HasExited
        {
            get
            {
                try
                {
                    return process.HasExited;
                }
                catch (Exception exception) when (exception is InvalidOperationException
                                                      or System.ComponentModel.Win32Exception
                                                      or NotSupportedException)
                {
                    return false;
                }
            }
        }

        public ProcessMatchStatus CheckTarget(string normalizedTargetExe) =>
            MatchProcessNameFirst(
                getProcessName: () => process.ProcessName,
                normalizedTargetExe: normalizedTargetExe,
                getModulePath: () => process.MainModule?.FileName,
                hasExited: () => HasExited);

        public bool WaitForExit(int milliseconds)
        {
            try
            {
                return process.WaitForExit(milliseconds);
            }
            catch (Exception exception) when (exception is InvalidOperationException or System.ComponentModel.Win32Exception)
            {
                return HasExited;
            }
        }

        public void Kill() => process.Kill(entireProcessTree: false);

        public void Dispose() => process.Dispose();
    }

    private sealed class SystemProcessInspector : IProcessInspector
    {
        public ILauncherProcessHandle? GetById(int pid)
        {
            try
            {
                return new SystemLauncherProcessHandle(Process.GetProcessById(pid));
            }
            catch (ArgumentException)
            {
                return null;
            }
        }

        public IReadOnlyList<ILauncherProcessHandle> GetByName(string processName) =>
            Process.GetProcessesByName(processName).Select(p => (ILauncherProcessHandle)new SystemLauncherProcessHandle(p)).ToArray();

        public bool IsStillRunning(int pid)
        {
            try
            {
                using var proc = Process.GetProcessById(pid);
                return !proc.HasExited;
            }
            catch (ArgumentException)
            {
                return false;
            }
            catch (Exception exception) when (exception is InvalidOperationException or System.ComponentModel.Win32Exception)
            {
                return true;
            }
        }
    }

    /// <summary>
    /// Verifies the process name (which does not require PROCESS_VM_READ) before inspecting MainModule so a recycled
    /// PID belonging to an unrelated elevated/system process returns NoMatch instead of AccessDenied.
    /// </summary>
    internal static ProcessMatchStatus MatchProcessNameFirst(
        Func<string?> getProcessName,
        string normalizedTargetExe,
        Func<string?> getModulePath,
        Func<bool> hasExited)
    {
        var expectedName = Path.GetFileNameWithoutExtension(normalizedTargetExe);
        try
        {
            var procName = getProcessName();
            if (string.IsNullOrWhiteSpace(procName) ||
                !string.Equals(procName, expectedName, StringComparison.OrdinalIgnoreCase))
                return ProcessMatchStatus.NoMatch;
        }
        catch (InvalidOperationException)
        {
            return ProcessMatchStatus.Exited;
        }
        catch (System.ComponentModel.Win32Exception)
        {
            return hasExited() ? ProcessMatchStatus.Exited : ProcessMatchStatus.AccessDenied;
        }
        catch (NotSupportedException)
        {
            return ProcessMatchStatus.NoMatch;
        }

        try
        {
            if (hasExited())
                return ProcessMatchStatus.Exited;
            var fileName = getModulePath();
            if (string.IsNullOrWhiteSpace(fileName))
                return ProcessMatchStatus.NoMatch;
            return string.Equals(Path.GetFullPath(fileName), normalizedTargetExe, StringComparison.OrdinalIgnoreCase)
                ? ProcessMatchStatus.Match
                : ProcessMatchStatus.NoMatch;
        }
        catch (InvalidOperationException)
        {
            return ProcessMatchStatus.Exited;
        }
        catch (System.ComponentModel.Win32Exception)
        {
            return hasExited() ? ProcessMatchStatus.Exited : ProcessMatchStatus.AccessDenied;
        }
        catch (NotSupportedException)
        {
            return ProcessMatchStatus.NoMatch;
        }
    }

    internal static bool HasRunningLauncherAt(string targetExe)
    {
        var normalizedTarget = Path.GetFullPath(targetExe);
        var myPid = Environment.ProcessId;
        var processName = Path.GetFileNameWithoutExtension(normalizedTarget);
        var inspector = new SystemProcessInspector();
        foreach (var proc in inspector.GetByName(processName))
        {
            using (proc)
            {
                if (proc.Id == myPid)
                    continue;
                var status = proc.CheckTarget(normalizedTarget);
                if (status is ProcessMatchStatus.Match or ProcessMatchStatus.AccessDenied)
                    return true;
            }
        }
        return false;
    }

    private static void WaitForLauncherProcesses(string targetExe, int? parentPid) =>
        WaitForLauncherProcessesCore(targetExe, parentPid, Environment.ProcessId, new SystemProcessInspector(),
            parentWaitMs: 20_000, siblingWaitMs: 15_000, killWaitMs: 10_000, accessDeniedWaitMs: 2_000, log: Log);

    internal static void WaitForLauncherProcessesCore(
        string targetExe,
        int? parentPid,
        int myPid,
        IProcessInspector inspector,
        int parentWaitMs = 20_000,
        int siblingWaitMs = 15_000,
        int killWaitMs = 10_000,
        int accessDeniedWaitMs = 2_000,
        Action<string>? log = null)
    {
        var normalizedTarget = Path.GetFullPath(targetExe);
        var blockedPids = new HashSet<int>();

        void DrainHandle(ILauncherProcessHandle proc, int waitMs, string role)
        {
            var status = proc.CheckTarget(normalizedTarget);
            if (status is ProcessMatchStatus.NoMatch or ProcessMatchStatus.Exited)
                return;

            if (status == ProcessMatchStatus.AccessDenied)
            {
                log?.Invoke($"Access denied inspecting {role} PID {proc.Id}; waiting {accessDeniedWaitMs} ms.");
                if (!proc.WaitForExit(accessDeniedWaitMs) && !proc.HasExited)
                    blockedPids.Add(proc.Id);
                return;
            }

            log?.Invoke($"Waiting for {role} launcher PID {proc.Id} (up to {waitMs} ms)...");
            if (proc.WaitForExit(waitMs))
                return;

            log?.Invoke($"{role} launcher PID {proc.Id} still running; terminating.");
            try
            {
                proc.Kill();
                if (!proc.WaitForExit(killWaitMs) && !proc.HasExited)
                    blockedPids.Add(proc.Id);
            }
            catch (Exception exception) when (exception is InvalidOperationException)
            {
                // Exited while being killed.
            }
            catch (Exception exception) when (exception is UnauthorizedAccessException
                                                  or System.ComponentModel.Win32Exception
                                                  or NotSupportedException)
            {
                log?.Invoke($"Could not terminate {role} launcher PID {proc.Id}: {exception.Message}");
                if (!proc.HasExited)
                    blockedPids.Add(proc.Id);
            }
        }

        if (parentPid is { } pid && pid != myPid)
        {
            using var parent = inspector.GetById(pid);
            if (parent is not null)
                DrainHandle(parent, parentWaitMs, "parent");
        }

        var processName = Path.GetFileNameWithoutExtension(normalizedTarget);
        foreach (var proc in inspector.GetByName(processName))
        {
            using (proc)
            {
                if (proc.Id == myPid || proc.Id == parentPid)
                    continue;
                DrainHandle(proc, siblingWaitMs, "sibling");
            }
        }

        var stillBlocked = blockedPids.Where(inspector.IsStillRunning).OrderBy(id => id).ToArray();
        if (stillBlocked.Length > 0)
        {
            var pidList = string.Join(", ", stillBlocked);
            log?.Invoke($"Update blocked by running launcher PID(s): {pidList}.");
            throw new UnauthorizedAccessException(
                $"Another OalgoCraft Launcher process is still running and could not be closed (PID: {pidList}). " +
                "Close it in Task Manager and retry.");
        }
    }

    /// <summary>Parses a release tag such as "v1.0.6" or "1.0.6-rc1" into a normalized 4-part Version.</summary>
    public static Version? ParseReleaseVersion(string? tag)
    {
        if (string.IsNullOrWhiteSpace(tag))
            return null;
        var span = tag.Trim();
        if (span.StartsWith('v') || span.StartsWith('V'))
            span = span[1..];
        var suffixIdx = span.IndexOfAny(['-', '+']);
        if (suffixIdx >= 0)
            span = span[..suffixIdx];
        var parts = span.Split('.');
        if (parts.Length < 2 || parts.Length > 4)
            return null;
        var nums = new int[4];
        for (var i = 0; i < parts.Length; i++)
        {
            if (!int.TryParse(parts[i], NumberStyles.None, CultureInfo.InvariantCulture, out nums[i]))
                return null;
        }
        return new Version(nums[0], nums[1], nums[2], nums[3]);
    }

    public static Version? NormalizeVersion(Version? version) => version is null
        ? null
        : new Version(
            Math.Max(0, version.Major),
            Math.Max(0, version.Minor),
            Math.Max(0, version.Build),
            Math.Max(0, version.Revision));

    /// <summary>
    /// True when the remote release has a different SHA-256 and is not an older version than the installed launcher
    /// (prevents downgrading a newer local build while still updating matching or newer versions whose binary changed).
    /// </summary>
    public static bool IsUpdateCandidate(Version? localVersion, string? remoteTag, string localSha256, string remoteSha256)
    {
        if (string.IsNullOrWhiteSpace(localSha256) || string.IsNullOrWhiteSpace(remoteSha256))
            return false;
        if (localSha256.Equals(remoteSha256, StringComparison.OrdinalIgnoreCase))
            return false;
        if (NormalizeVersion(localVersion) is { } local && ParseReleaseVersion(remoteTag) is { } remote && remote < local)
            return false;
        return true;
    }

    /// <summary>
    /// The newer launcher, or null when this one is current, newer than the latest release, the release has no
    /// launcher, this is not an installed launcher, or GitHub cannot be asked right now. Never throws for network
    /// problems: an update can wait.
    /// </summary>
    public Task<LauncherUpdate?> CheckAsync(CancellationToken ct) =>
        CheckAsync(forceRefresh: false, ct);

    public async Task<LauncherUpdate?> CheckAsync(bool forceRefresh, CancellationToken ct) =>
        (await CheckWithStatusAsync(forceRefresh, ct)).Update;

    internal async Task<(LauncherUpdate? Update, bool Succeeded)> CheckWithStatusAsync(bool forceRefresh, CancellationToken ct)
    {
        if (!SelfInstaller.IsRunningInstalled)
            return (null, true);
        return await CheckForExeWithStatusAsync(CurrentExe, InstalledVersion, forceRefresh, ct);
    }

    internal async Task<LauncherUpdate?> CheckForExeAsync(
        string currentExePath,
        Version? localVersion,
        bool forceRefresh,
        CancellationToken ct) =>
        (await CheckForExeWithStatusAsync(currentExePath, localVersion, forceRefresh, ct)).Update;

    internal async Task<(LauncherUpdate? Update, bool Succeeded)> CheckForExeWithStatusAsync(
        string currentExePath,
        Version? localVersion,
        bool forceRefresh,
        CancellationToken ct)
    {
        try
        {
            var result = await _releaseClient.GetLatestReleaseAsync(forceRefresh, ct);
            if (result.Release is not { Assets: not null } release)
                return (null, false);

            foreach (var asset in release.Assets)
            {
                if (asset is null || !string.Equals(asset.Name, AssetName, StringComparison.OrdinalIgnoreCase))
                    continue;
                if (string.IsNullOrWhiteSpace(asset.Digest) ||
                    !asset.Digest.StartsWith("sha256:", StringComparison.OrdinalIgnoreCase))
                    return (null, true); // no published hash: nothing to compare with or to check the download against
                var sha256 = asset.Digest["sha256:".Length..].Trim();
                if (!IsSha256Hex(sha256))
                    return (null, true);
                if (!Uri.TryCreate(asset.BrowserDownloadUrl, UriKind.Absolute, out var url))
                    return (null, true);
                if (!GitHubReleaseClient.IsTrustedGitHubDownloadUri(url))
                    return (null, true);

                var mine = await Task.Run(() => HashFile(currentExePath), ct);
                if (!IsUpdateCandidate(localVersion, release.TagName, mine, sha256))
                {
                    if (!mine.Equals(sha256, StringComparison.OrdinalIgnoreCase))
                        Log($"Skipping release {release.TagName}: older than installed version {localVersion}.");
                    return (null, true);
                }

                Log($"Update available: tag={release.TagName}, size={asset.Size}, fromCache={result.FromCache}, notModified={result.NotModified}.");
                return (new LauncherUpdate(release.TagName, url, asset.Size, sha256), true);
            }
            return (null, true);
        }
        catch (Exception exception) when (exception is HttpRequestException or TaskCanceledException
                                              or KeyNotFoundException or InvalidOperationException or IOException)
        {
            return (null, false);
        }
    }

    internal static bool IsSha256Hex(string? value)
    {
        if (string.IsNullOrEmpty(value) || value.Length != 64)
            return false;
        foreach (var c in value)
        {
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')))
                return false;
        }
        return true;
    }

    /// <summary>Downloads and checks the update and starts it to replace this launcher. The caller then closes.</summary>
    public async Task ApplyAsync(LauncherUpdate update, IProgress<string> progress, CancellationToken ct)
    {
        // Stop any background startup CleanUp() loop so it cannot race on UpdaterExtractDirectory or staged files.
        CancelCleanUp();

        var stamp = $"{Environment.ProcessId}-{Guid.NewGuid().ToString("N")[..8]}";
        var partPath = Path.Combine(Folder, $"{UpdatePrefix}-{stamp}.part");
        var stagedExe = Path.Combine(Folder, $"{UpdatePrefix}-{stamp}.exe");
        Log($"ApplyAsync starting: tag={update.Tag}, staged='{stagedExe}'.");
        var buffer = ArrayPool<byte>.Shared.Rent(1 << 16);
        try
        {
            using var sha256 = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
            using (var response = await _http.GetAsync(update.Url, HttpCompletionOption.ResponseHeadersRead, ct))
            {
                response.EnsureSuccessStatusCode();
                var expectedSize = update.Size > 0 ? update.Size : response.Content.Headers.ContentLength ?? 0;
                await using var source = await response.Content.ReadAsStreamAsync(ct);
                await using var target = new FileStream(partPath, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 16, true);
                long total = 0, reported = 0;
                int read;
                while ((read = await source.ReadAsync(buffer.AsMemory(0, 1 << 16), ct)) > 0)
                {
                    sha256.AppendData(buffer, 0, read);
                    await target.WriteAsync(buffer.AsMemory(0, read), ct);
                    total += read;
                    if (total - reported >= 1 << 20)
                    {
                        reported = total;
                        progress.Report(expectedSize > 0
                            ? $"Updating the launcher… {Math.Min(100, total * 100 / expectedSize)}%"
                            : $"Updating the launcher… {total >> 20} MB");
                    }
                }
                if (total == 0 || (update.Size > 0 && total != update.Size))
                    throw new InvalidDataException(
                        $"The launcher update arrived incomplete ({total} of {update.Size} bytes). Try again later.");
            }

            if (!Convert.ToHexString(sha256.GetHashAndReset()).Equals(update.Sha256, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("The launcher update did not match its published checksum. Try again later.");

            File.Move(partPath, stagedExe, overwrite: true);
        }
        catch (HttpRequestException exception)
        {
            Log($"ApplyAsync download failed: {exception.Message}");
            TryDeleteFile(partPath);
            TryDeleteFile(stagedExe);
            throw new InvalidOperationException("The launcher update could not be downloaded. Check your internet connection.", exception);
        }
        catch (Exception exception)
        {
            Log($"ApplyAsync failed: {exception.GetType().Name}: {exception.Message}");
            TryDeleteFile(partPath);
            TryDeleteFile(stagedExe);
            throw;
        }
        finally
        {
            ArrayPool<byte>.Shared.Return(buffer);
        }

        // UseShellExecute=false with no redirected streams does not inherit standard handles and lets us direct
        // single-file native extraction to a dedicated folder that CleanUp() removes instead of leaking %TEMP%\.net\.
        var startInfo = new ProcessStartInfo(stagedExe, $"{FinishArgument} {Environment.ProcessId}")
        {
            UseShellExecute = false,
            WorkingDirectory = Folder
        };
        startInfo.Environment["DOTNET_BUNDLE_EXTRACT_BASE_DIR"] = UpdaterExtractDirectory;
        using var helper = Process.Start(startInfo)
            ?? throw new InvalidOperationException("The launcher update helper could not be started. Try again later.");
        Log($"ApplyAsync started helper PID={helper.Id} with extractDir='{UpdaterExtractDirectory}'.");
    }

    internal static void TryDeleteFile(string path)
    {
        try
        {
            if (File.Exists(path))
                File.Delete(path);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }

    internal static string HashFile(string path)
    {
        using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read,
            bufferSize: 1 << 16, FileOptions.SequentialScan);
        return Convert.ToHexString(SHA256.HashData(stream));
    }

    public void Dispose()
    {
        if (_ownsReleaseClient)
            _releaseClient.Dispose();
        _http.Dispose();
    }
}

/// <summary>
/// Tracks launcher self-update checks across the lifetime of the window so updates found while the user is busy,
/// playing, or in a modal dialog are deferred rather than dropped, and periodic/focus rechecks catch releases
/// published after startup or after a transient network failure.
/// </summary>
internal sealed class LauncherUpdatePromptCoordinator
{
    public static readonly TimeSpan RecheckInterval = TimeSpan.FromMinutes(10);
    public static readonly TimeSpan FailedRetryInterval = TimeSpan.FromMinutes(1);

    private readonly Func<DateTimeOffset> _utcNow;
    private readonly object _lock = new();
    private DateTimeOffset _lastCheckUtc = DateTimeOffset.MinValue;
    private DateTimeOffset _lastAttemptUtc = DateTimeOffset.MinValue;
    private bool _hasAttempted;
    private string? _declinedSha256;
    private LauncherUpdater.LauncherUpdate? _deferred;

    public LauncherUpdatePromptCoordinator(Func<DateTimeOffset>? utcNow = null)
    {
        _utcNow = utcNow ?? (() => DateTimeOffset.UtcNow);
    }

    public bool HasDeferredPrompt
    {
        get { lock (_lock) return _deferred is not null; }
    }

    public bool ShouldRecheckOnFocus()
    {
        lock (_lock)
        {
            if (!_hasAttempted)
                return false;
            var now = _utcNow();
            if (_lastCheckUtc == DateTimeOffset.MinValue)
                return (now - _lastAttemptUtc) >= FailedRetryInterval;
            return (now - _lastCheckUtc) >= RecheckInterval;
        }
    }

    public void RecordAttempt(bool succeeded)
    {
        var now = _utcNow();
        lock (_lock)
        {
            _hasAttempted = true;
            _lastAttemptUtc = now;
            if (succeeded)
                _lastCheckUtc = now;
        }
    }

    public bool ShouldPromptNowOrDefer(
        LauncherUpdater.LauncherUpdate? update,
        bool isBusy,
        bool isGameRunning,
        bool isDialogOpen)
    {
        lock (_lock)
        {
            if (update is null)
            {
                _deferred = null;
                return false;
            }
            if (IsDeclinedLocked(update.Sha256))
            {
                _deferred = null;
                return false;
            }
            if (isBusy || isGameRunning || isDialogOpen)
            {
                _deferred = update;
                return false;
            }
            _deferred = null;
            return true;
        }
    }

    public LauncherUpdater.LauncherUpdate? TryTakeDeferredPrompt(bool isBusy, bool isGameRunning, bool isDialogOpen)
    {
        lock (_lock)
        {
            if (isBusy || isGameRunning || isDialogOpen || _deferred is null)
                return null;
            var update = _deferred;
            _deferred = null;
            return IsDeclinedLocked(update.Sha256) ? null : update;
        }
    }

    public void RecordDeclined(string sha256)
    {
        lock (_lock)
        {
            _declinedSha256 = sha256;
            _deferred = null;
        }
    }

    private bool IsDeclinedLocked(string sha256) =>
        !string.IsNullOrWhiteSpace(_declinedSha256) &&
        string.Equals(_declinedSha256, sha256, StringComparison.OrdinalIgnoreCase);
}
