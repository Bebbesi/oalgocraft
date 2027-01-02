using System.ComponentModel;
using System.Diagnostics;
using System.Diagnostics.CodeAnalysis;
using System.Text;
using System.Text.Json;

namespace NeoForgeServerManager.Services;

/// <summary>
/// Cross-process, thread-agnostic, non-reentrant per-directory single-instance lock for dedicated server launches.
///
/// <para>
/// Complementing <see cref="ServerFilesService.IsServerSessionActive"/> (which detects Minecraft's <c>session.lock</c>
/// and <c>logs/latest.log</c> only after the JVM has booted far enough to open them), this lock closes the startup
/// race window immediately when Start or <c>--autostart-server</c> is invoked so two concurrent JVMs can never boot
/// in the same server directory and corrupt shared mod configs (e.g. <c>config/sky_aesthetics.json</c>).
/// </para>
/// <para>
/// Uses an exclusive-write <see cref="FileStream"/> (<see cref="FileShare.Read"/>) on
/// <c>&lt;serverDirectory&gt;\.oalgo-server.lock</c>, which has zero thread affinity (safe to acquire before async
/// awaits and release from <see cref="Process.Exited"/>), is non-reentrant even within the same process/thread, works
/// across Windows sessions and privilege levels, and is automatically released by the OS if the manager crashes.
/// When the manager detaches while leaving the server running, the live server PID and start-time ticks remain
/// recorded in the file so a subsequent manager still refuses to spawn a duplicate JVM until that process exits.
/// </para>
/// </summary>
public sealed class ServerInstanceLock : IDisposable
{
    public const string LockFileName = ".oalgo-server.lock";

    internal sealed record LockMetadata(
        int ManagerPid,
        int? ServerPid,
        long? ServerStartTimeUtcTicks,
        DateTimeOffset UpdatedUtc);

    private static readonly JsonSerializerOptions JsonOptions = new() { WriteIndented = false };
    private static readonly UTF8Encoding Utf8NoBom = new(encoderShouldEmitUTF8Identifier: false);

    private readonly object _gate = new();
    private FileStream? _stream;

    private ServerInstanceLock(string serverDirectory, string lockFilePath, FileStream stream)
    {
        ServerDirectory = serverDirectory;
        LockFilePath = lockFilePath;
        _stream = stream;
    }

    public string ServerDirectory { get; }
    public string LockFilePath { get; }

    internal static string NormalizeDirectory(string serverDirectory) =>
        Path.GetFullPath(serverDirectory).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);

    internal static string GetLockFilePath(string serverDirectory) =>
        Path.Combine(NormalizeDirectory(serverDirectory), LockFileName);

    /// <summary>
    /// Attempts to acquire the exclusive per-directory launch lock for <paramref name="serverDirectory"/>.
    /// Returns <c>false</c> with a user-actionable <paramref name="conflictReason"/> when another manager is
    /// currently starting/running a server or when a previously detached server process for this folder is still alive.
    /// </summary>
    public static bool TryAcquire(
        string serverDirectory,
        [NotNullWhen(true)] out ServerInstanceLock? acquiredLock,
        out string? conflictReason)
    {
        acquiredLock = null;
        conflictReason = null;

        if (string.IsNullOrWhiteSpace(serverDirectory))
        {
            conflictReason = "Server folder path is empty.";
            return false;
        }

        string fullDir;
        try
        {
            fullDir = NormalizeDirectory(serverDirectory);
        }
        catch (Exception ex) when (ex is ArgumentException or NotSupportedException or PathTooLongException)
        {
            conflictReason = $"Invalid server folder path: {ex.Message}";
            return false;
        }

        if (!Directory.Exists(fullDir))
        {
            conflictReason = "The selected server folder does not exist.";
            return false;
        }

        var lockPath = Path.Combine(fullDir, LockFileName);
        TryClearReadOnly(lockPath);

        FileStream stream;
        try
        {
            stream = new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.Read);
        }
        catch (IOException)
        {
            conflictReason = FormatActiveLockConflict(TryReadMetadataShared(lockPath));
            return false;
        }
        catch (UnauthorizedAccessException)
        {
            conflictReason = FormatActiveLockConflict(TryReadMetadataShared(lockPath));
            return false;
        }

        try
        {
            var existing = ReadMetadataFromStream(stream);
            if (existing?.ServerPid is > 0 && IsLiveMatchingProcess(existing.ServerPid.Value, existing.ServerStartTimeUtcTicks))
            {
                conflictReason =
                    $"Another OalgoCraft server process (PID {existing.ServerPid.Value}) is already running in this folder. Shut it down before starting another instance.";
                stream.Dispose();
                return false;
            }

            WriteMetadataToStream(stream, new LockMetadata(
                ManagerPid: Environment.ProcessId,
                ServerPid: null,
                ServerStartTimeUtcTicks: null,
                UpdatedUtc: DateTimeOffset.UtcNow));

            acquiredLock = new ServerInstanceLock(fullDir, lockPath, stream);
            return true;
        }
        catch
        {
            stream.Dispose();
            throw;
        }
    }

    /// <summary>
    /// Returns <c>true</c> if <paramref name="serverDirectory"/> currently has an active launch/running lock held
    /// or references a still-live detached server process. Never creates or mutates the lock file.
    /// </summary>
    public static bool IsActive(string serverDirectory)
    {
        if (string.IsNullOrWhiteSpace(serverDirectory))
            return false;

        string lockPath;
        try
        {
            var fullDir = NormalizeDirectory(serverDirectory);
            if (!Directory.Exists(fullDir))
                return false;
            lockPath = Path.Combine(fullDir, LockFileName);
        }
        catch (Exception ex) when (ex is ArgumentException or NotSupportedException or PathTooLongException)
        {
            return false;
        }

        if (!File.Exists(lockPath))
            return false;

        try
        {
            using var probe = new FileStream(lockPath, FileMode.Open, FileAccess.ReadWrite, FileShare.Read);
            var existing = ReadMetadataFromStream(probe);
            return existing?.ServerPid is > 0 &&
                   IsLiveMatchingProcess(existing.ServerPid.Value, existing.ServerStartTimeUtcTicks);
        }
        catch (FileNotFoundException)
        {
            return false;
        }
        catch (DirectoryNotFoundException)
        {
            return false;
        }
        catch (IOException)
        {
            return true;
        }
        catch (UnauthorizedAccessException)
        {
            return true;
        }
    }

    /// <summary>Records the launched server process identity while holding the exclusive lock.</summary>
    public void RecordRunningServer(Process serverProcess)
    {
        ArgumentNullException.ThrowIfNull(serverProcess);
        int pid;
        long? startTicks = null;
        try
        {
            pid = serverProcess.Id;
            try
            {
                startTicks = serverProcess.StartTime.ToUniversalTime().Ticks;
            }
            catch (Exception ex) when (ex is InvalidOperationException or Win32Exception or NotSupportedException)
            {
            }
        }
        catch (Exception ex) when (ex is InvalidOperationException or ObjectDisposedException)
        {
            return;
        }

        RecordRunningServer(pid, startTicks);
    }

    internal void RecordRunningServer(int serverPid, long? serverStartTimeUtcTicks)
    {
        lock (_gate)
        {
            if (_stream is null)
                return;
            try
            {
                WriteMetadataToStream(_stream, new LockMetadata(
                    ManagerPid: Environment.ProcessId,
                    ServerPid: serverPid,
                    ServerStartTimeUtcTicks: serverStartTimeUtcTicks,
                    UpdatedUtc: DateTimeOffset.UtcNow));
            }
            catch (Exception ex) when (ex is IOException or ObjectDisposedException)
            {
            }
        }
    }

    /// <summary>Clears the lock metadata before releasing the OS handle (clean exit or aborted start).</summary>
    public void ClearAndDispose()
    {
        FileStream? stream;
        lock (_gate)
        {
            stream = _stream;
            _stream = null;
        }
        if (stream is null)
            return;

        try
        {
            stream.Seek(0, SeekOrigin.Begin);
            stream.SetLength(0);
            stream.Flush();
        }
        catch (Exception ex) when (ex is IOException or ObjectDisposedException)
        {
        }
        finally
        {
            stream.Dispose();
        }
    }

    /// <summary>
    /// Releases the manager's OS handle while preserving the live <c>ServerPid</c> metadata on disk
    /// (used when the manager detaches and leaves the Minecraft server running).
    /// </summary>
    public void DisposeKeepMetadata()
    {
        FileStream? stream;
        lock (_gate)
        {
            stream = _stream;
            _stream = null;
        }
        stream?.Dispose();
    }

    public void Dispose() => ClearAndDispose();

    internal static bool IsLiveMatchingProcess(int pid, long? expectedStartTimeUtcTicks)
    {
        if (pid <= 0)
            return false;
        try
        {
            using var process = Process.GetProcessById(pid);
            if (process.HasExited)
                return false;
            if (expectedStartTimeUtcTicks.HasValue)
            {
                var actualTicks = process.StartTime.ToUniversalTime().Ticks;
                return Math.Abs(actualTicks - expectedStartTimeUtcTicks.Value) <= TimeSpan.TicksPerSecond;
            }
            return true;
        }
        catch (ArgumentException)
        {
            return false;
        }
        catch (InvalidOperationException)
        {
            return false;
        }
        catch (Win32Exception)
        {
            // Process exists with matching PID, but access to its StartTime was denied (e.g. elevated process): fail safe.
            return true;
        }
    }

    private static string FormatActiveLockConflict(LockMetadata? metadata)
    {
        if (metadata?.ServerPid is > 0)
            return $"Another OalgoCraft server process (PID {metadata.ServerPid.Value}) is already running in this folder. Shut it down before starting another instance.";
        if (metadata?.ManagerPid is > 0)
            return $"Another OalgoCraft Server Manager (PID {metadata.ManagerPid}) is already starting or running a server in this folder. Wait for it or shut it down before starting another instance.";
        return "Another OalgoCraft server instance is already starting or running in this folder. Shut it down before starting another instance.";
    }

    internal static LockMetadata? TryReadMetadataShared(string lockPath)
    {
        try
        {
            if (!File.Exists(lockPath))
                return null;
            using var stream = new FileStream(lockPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            return ReadMetadataFromStream(stream);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or JsonException)
        {
            return null;
        }
    }

    private static LockMetadata? ReadMetadataFromStream(FileStream stream)
    {
        try
        {
            if (stream.Length == 0)
                return null;
            stream.Seek(0, SeekOrigin.Begin);
            using var reader = new StreamReader(stream, Utf8NoBom, detectEncodingFromByteOrderMarks: true, bufferSize: 1024, leaveOpen: true);
            var text = reader.ReadToEnd().Trim();
            if (text.Length == 0)
                return null;
            return JsonSerializer.Deserialize<LockMetadata>(text, JsonOptions);
        }
        catch (Exception ex) when (ex is IOException or JsonException)
        {
            return null;
        }
    }

    private static void WriteMetadataToStream(FileStream stream, LockMetadata metadata)
    {
        var payload = Utf8NoBom.GetBytes(JsonSerializer.Serialize(metadata, JsonOptions));
        stream.Seek(0, SeekOrigin.Begin);
        stream.SetLength(0);
        stream.Write(payload, 0, payload.Length);
        stream.Flush();
    }

    private static void TryClearReadOnly(string path)
    {
        try
        {
            if (!File.Exists(path))
                return;
            var attrs = File.GetAttributes(path);
            if (!attrs.HasFlag(FileAttributes.ReparsePoint) && attrs.HasFlag(FileAttributes.ReadOnly))
                File.SetAttributes(path, attrs & ~FileAttributes.ReadOnly);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or FileNotFoundException)
        {
        }
    }
}
