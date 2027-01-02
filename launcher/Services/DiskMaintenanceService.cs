using System.Buffers;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32.SafeHandles;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Best-effort disk-space maintenance for the client instance: log rotation, hardlinking the
/// NeoForge profile copy of the vanilla client jar, and pruning stale caches/temp files before
/// launch. Every cleanup step catches I/O and permission errors so a locked file never blocks play.
/// </summary>
internal static class DiskMaintenanceService
{
    internal const long MaxLogBytes = 5L * 1024 * 1024; // 5 MiB
    internal const int MaxRotatedLogFiles = 2;
    private const int MaxJijScanDepth = 2;
    private const int KeepModlistHistory = 5;
    private const int KeepCrashReports = 10;
    private const int KeepHsErrLogs = 5;
    private const string JijScanStampName = ".scan-stamp";
    private const string JijScanStampVersion = "v1";
    private const int JijInMemoryThresholdBytes = 512 * 1024; // spill nested jars >512 KiB to DeleteOnClose temp file (zero LOH)
    private static readonly TimeSpan JijMinAge = TimeSpan.FromMinutes(1);

    private static readonly Regex CrashAssistantJarRegex = new(
        @"^(\d+)_.*_(?:mod|app)\.jar$",
        RegexOptions.IgnoreCase | RegexOptions.CultureInvariant | RegexOptions.Compiled);

    private static readonly Regex NumberedBackupRegex = new(
        @"-\d+(\.[^.]+)$",
        RegexOptions.CultureInvariant | RegexOptions.Compiled);

    internal static string RotatedLogPath(string logPath, int index)
    {
        var ext = Path.GetExtension(logPath);
        if (string.IsNullOrEmpty(ext))
            return $"{logPath}.{index}";
        var stem = logPath[..^ext.Length];
        return $"{stem}.{index}{ext}";
    }

    internal static void RotateLauncherLog(string logPath, bool force = false)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(logPath) || !File.Exists(logPath))
                return;
            if (!force && new FileInfo(logPath).Length <= MaxLogBytes)
                return;

            var oldest = RotatedLogPath(logPath, MaxRotatedLogFiles);
            if (File.Exists(oldest))
                File.Delete(oldest);

            for (var i = MaxRotatedLogFiles - 1; i >= 1; i--)
            {
                var src = RotatedLogPath(logPath, i);
                if (File.Exists(src))
                    File.Move(src, RotatedLogPath(logPath, i + 1), overwrite: true);
            }

            File.Move(logPath, RotatedLogPath(logPath, 1), overwrite: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
        }
    }

    internal static void RotateLauncherLogSafe(string logPath)
    {
        try { RotateLauncherLog(logPath, force: false); }
        catch { }
    }

    /// <summary>
    /// Ensures <paramref name="clientJar"/> points to <paramref name="vanillaJar"/> via an NTFS
    /// hardlink when possible (saving ~40 MiB), falling back to a regular file copy on
    /// cross-volume/non-NTFS filesystems or non-Windows platforms. Existing independent copies
    /// with matching length are upgraded in place only after the temporary hardlink succeeds.
    /// </summary>
    internal static void EnsureClientJarLinkedOrCopied(string vanillaJar, string clientJar)
    {
        if (File.Exists(clientJar) && File.Exists(vanillaJar) &&
            new FileInfo(clientJar).Length == new FileInfo(vanillaJar).Length)
        {
            if (OperatingSystem.IsWindows() && !AreSameFile(vanillaJar, clientJar))
                TryReplaceWithHardLink(vanillaJar, clientJar);
            return;
        }

        if (!File.Exists(vanillaJar))
            throw new FileNotFoundException("The Minecraft client jar is missing from this project.", vanillaJar);

        Directory.CreateDirectory(Path.GetDirectoryName(clientJar)!);
        if (OperatingSystem.IsWindows() && TryReplaceWithHardLink(vanillaJar, clientJar))
            return;

        File.Copy(vanillaJar, clientJar, overwrite: true);
    }

    internal static bool AreSameFile(string pathA, string pathB)
    {
        if (!OperatingSystem.IsWindows())
            return false;
        try
        {
            using var handleA = File.OpenHandle(pathA, FileMode.Open, FileAccess.Read,
                FileShare.ReadWrite | FileShare.Delete);
            using var handleB = File.OpenHandle(pathB, FileMode.Open, FileAccess.Read,
                FileShare.ReadWrite | FileShare.Delete);
            return GetFileInformationByHandle(handleA, out var infoA) &&
                   GetFileInformationByHandle(handleB, out var infoB) &&
                   infoA.VolumeSerialNumber == infoB.VolumeSerialNumber &&
                   infoA.FileIndexHigh == infoB.FileIndexHigh &&
                   infoA.FileIndexLow == infoB.FileIndexLow;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    private static bool TryReplaceWithHardLink(string target, string linkPath)
    {
        var tmp = $"{linkPath}.link.{Environment.ProcessId}.tmp";
        try
        {
            if (File.Exists(tmp))
                File.Delete(tmp);
            if (!CreateHardLinkW(tmp, target, IntPtr.Zero))
                return false;
            File.Move(tmp, linkPath, overwrite: true);
            return true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return false;
        }
        finally
        {
            try
            {
                if (File.Exists(tmp))
                    File.Delete(tmp);
            }
            catch { }
        }
    }

    internal static void CleanPreLaunch(string clientRoot, string gameDirectory, string neoForgeVersion,
        string? tempRootOverride = null)
    {
        RunBestEffort(() => DeprecatedModCleanup.PurgeFromGameDirectory(gameDirectory, tempRootOverride: tempRootOverride));
        RunBestEffort(() => PruneJijCache(clientRoot, gameDirectory, neoForgeVersion));
        RunBestEffort(() => CleanOrphanedJnaNatives(Path.Combine(clientRoot, "natives", "jna")));
        RunBestEffort(() => CleanCrashAssistant(Path.Combine(gameDirectory, "local", "crash_assistant")));
        RunBestEffort(() => PruneNewestFiles(Path.Combine(gameDirectory, "crash-reports"), "*.txt", KeepCrashReports));
        RunBestEffort(() => PruneNewestFiles(gameDirectory, "hs_err_pid*.log", KeepHsErrLogs));
        RunBestEffort(() => CleanConfigBackups(Path.Combine(gameDirectory, "config")));
        RunBestEffort(() => AotCacheService.CleanOrphanedTempFiles(clientRoot));
    }

    internal static void PruneJijCache(string clientRoot, string gameDirectory, string neoForgeVersion)
    {
        var jijRoot = Path.Combine(gameDirectory, ".cache", "jij");
        if (!Directory.Exists(jijRoot))
            return;

        var modsDir = Path.Combine(gameDirectory, "mods");
        if (!Directory.Exists(modsDir))
            return;

        // Collect prune candidates first so a fresh/empty .cache/jij or recently-extracted entries
        // skip opening and hashing 130+ mod jars altogether.
        var cutoff = DateTime.UtcNow - JijMinAge;
        var candidates = new List<(string Dir, string Name)>();
        foreach (var dir in Directory.EnumerateDirectories(jijRoot))
        {
            var name = Path.GetFileName(dir);
            if (!IsSha256Hex(name))
                continue;
            try
            {
                var dirInfo = new DirectoryInfo(dir);
                if (dirInfo.LastWriteTimeUtc >= cutoff)
                    continue;
                var recentlyTouched = false;
                foreach (var file in dirInfo.EnumerateFiles("*", SearchOption.AllDirectories))
                {
                    if (file.LastWriteTimeUtc >= cutoff)
                    {
                        recentlyTouched = true;
                        break;
                    }
                }
                if (!recentlyTouched)
                    candidates.Add((dir, name));
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
            }
        }
        if (candidates.Count == 0)
            return;

        var jarsToInspect = new List<FileInfo>();
        jarsToInspect.AddRange(new DirectoryInfo(modsDir).EnumerateFiles("*.jar"));

        // Preserve extracted JiJ caches for mods temporarily parked by Potato Mode or Radiante
        // so toggling those modes back off does not force NeoForge to re-extract them.
        foreach (var parkedFolder in new[] { PotatoModeService.DisabledModsFolderName, ShaderConflictGuard.DisabledShadersFolderName })
        {
            var parkedDir = Path.Combine(modsDir, parkedFolder);
            if (Directory.Exists(parkedDir))
                jarsToInspect.AddRange(new DirectoryInfo(parkedDir).EnumerateFiles("*.jar"));
        }

        if (!string.IsNullOrWhiteSpace(neoForgeVersion))
        {
            var nfUniversal = new FileInfo(Path.Combine(clientRoot, "libraries", "net", "neoforged", "neoforge",
                neoForgeVersion, $"neoforge-{neoForgeVersion}-universal.jar"));
            if (nfUniversal.Exists)
                jarsToInspect.Add(nfUniversal);
        }

        var stampPath = Path.Combine(jijRoot, JijScanStampName);
        var jarsFingerprint = ComputeOuterJarsFingerprint(jarsToInspect);
        HashSet<string>? active = TryLoadJijScanStamp(stampPath, jarsFingerprint);
        if (active is null)
        {
            active = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var activeLock = new object();
            var readErrors = 0;

            Parallel.ForEach(
                jarsToInspect,
                new ParallelOptions { MaxDegreeOfParallelism = Math.Clamp(Environment.ProcessorCount, 1, 8) },
                () => new HashSet<string>(StringComparer.OrdinalIgnoreCase),
                (jarInfo, _, localSet) =>
                {
                    if (!CollectNestedJarHashesFromFile(jarInfo.FullName, localSet))
                        Interlocked.Increment(ref readErrors);
                    return localSet;
                },
                localSet =>
                {
                    if (localSet.Count == 0)
                        return;
                    lock (activeLock)
                        active.UnionWith(localSet);
                });

            // Only prune when every inspected outer jar opened cleanly and at least one JiJ hash was found.
            if (readErrors > 0 || active.Count == 0)
                return;

            SaveJijScanStamp(stampPath, jarsFingerprint, active);
        }
        else if (active.Count == 0)
        {
            return;
        }

        foreach (var (dir, name) in candidates)
        {
            if (active.Contains(name))
                continue;
            try
            {
                Directory.Delete(dir, recursive: true);
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
            }
        }
    }

    private static string ComputeOuterJarsFingerprint(List<FileInfo> jars)
    {
        var sb = new StringBuilder(jars.Count * 96);
        foreach (var jar in jars.OrderBy(j => j.FullName, StringComparer.OrdinalIgnoreCase))
        {
            sb.Append(jar.FullName)
              .Append('|').Append(jar.Length)
              .Append('|').Append(jar.LastWriteTimeUtc.Ticks)
              .Append('\n');
        }
        return Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(sb.ToString()))).ToLowerInvariant();
    }

    private static HashSet<string>? TryLoadJijScanStamp(string stampPath, string expectedFingerprint)
    {
        try
        {
            if (!File.Exists(stampPath))
                return null;
            using var reader = new StreamReader(stampPath, Encoding.UTF8);
            var version = reader.ReadLine();
            var fingerprint = reader.ReadLine();
            if (!string.Equals(version, JijScanStampVersion, StringComparison.Ordinal) ||
                !string.Equals(fingerprint, expectedFingerprint, StringComparison.OrdinalIgnoreCase))
                return null;

            var hashes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            string? line;
            while ((line = reader.ReadLine()) is not null)
            {
                if (IsSha256Hex(line))
                    hashes.Add(line);
            }
            return hashes;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    private static void SaveJijScanStamp(string stampPath, string fingerprint, HashSet<string> hashes)
    {
        var tempPath = $"{stampPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            using (var writer = new StreamWriter(tempPath, append: false, new UTF8Encoding(false)))
            {
                writer.WriteLine(JijScanStampVersion);
                writer.WriteLine(fingerprint);
                foreach (var hash in hashes.OrderBy(x => x, StringComparer.OrdinalIgnoreCase))
                    writer.WriteLine(hash);
            }
            File.Move(tempPath, stampPath, overwrite: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            TryDeleteFile(tempPath);
        }
    }

    private static bool CollectNestedJarHashesFromFile(string jarPath, HashSet<string> active)
    {
        try
        {
            using var stream = new FileStream(jarPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite,
                bufferSize: 1 << 16, FileOptions.SequentialScan);
            using var archive = new ZipArchive(stream, ZipArchiveMode.Read, leaveOpen: false);
            CollectNestedJarHashes(archive, active, depth: 1);
            return true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidDataException)
        {
            return false;
        }
    }

    private static void CollectNestedJarHashes(ZipArchive archive, HashSet<string> active, int depth)
    {
        foreach (var entry in archive.Entries)
        {
            var name = entry.FullName;
            if (!name.EndsWith(".jar", StringComparison.OrdinalIgnoreCase))
                continue;
            if (!name.StartsWith("META-INF/jarjar/", StringComparison.OrdinalIgnoreCase) &&
                !name.StartsWith("META-INF/jars/", StringComparison.OrdinalIgnoreCase))
                continue;

            using var entryStream = entry.Open();
            using var sha = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
            var buf = ArrayPool<byte>.Shared.Rent(64 * 1024);
            Stream? spool = null;
            try
            {
                if (depth >= MaxJijScanDepth)
                {
                    // Leaf nested jars do not need to be buffered at all: stream straight into SHA-256.
                    int read;
                    while ((read = entryStream.Read(buf, 0, 64 * 1024)) > 0)
                        sha.AppendData(buf, 0, read);
                    active.Add(Convert.ToHexString(sha.GetHashAndReset()).ToLowerInvariant());
                    continue;
                }

                // Stream into a small SOH MemoryStream up to 512 KiB; spill to DeleteOnClose temp file above
                // that threshold to avoid multi-MiB Large Object Heap allocations across parallel workers.
                spool = entry.Length > JijInMemoryThresholdBytes
                    ? CreateSpoolFileStream()
                    : new MemoryStream(entry.Length > 0 ? (int)entry.Length : 16 * 1024);

                int bytesRead;
                while ((bytesRead = entryStream.Read(buf, 0, 64 * 1024)) > 0)
                {
                    sha.AppendData(buf, 0, bytesRead);
                    if (spool is MemoryStream ms && ms.Length + bytesRead > JijInMemoryThresholdBytes)
                    {
                        var diskSpool = CreateSpoolFileStream();
                        ms.Position = 0;
                        ms.CopyTo(diskSpool);
                        ms.Dispose();
                        spool = diskSpool;
                    }
                    spool.Write(buf, 0, bytesRead);
                }

                active.Add(Convert.ToHexString(sha.GetHashAndReset()).ToLowerInvariant());
                try
                {
                    spool.Position = 0;
                    using var nested = new ZipArchive(spool, ZipArchiveMode.Read, leaveOpen: true);
                    CollectNestedJarHashes(nested, active, depth + 1);
                }
                catch (InvalidDataException)
                {
                }
            }
            finally
            {
                spool?.Dispose();
                ArrayPool<byte>.Shared.Return(buf);
            }
        }
    }

    private static FileStream CreateSpoolFileStream() =>
        new(Path.Combine(Path.GetTempPath(), $"oalgo-jij-{Environment.ProcessId}-{Guid.NewGuid():N}.tmp"),
            FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None, 64 * 1024,
            FileOptions.DeleteOnClose | FileOptions.SequentialScan);

    private static bool IsSha256Hex(string value)
    {
        if (value.Length != 64)
            return false;
        foreach (var c in value)
        {
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')))
                return false;
        }
        return true;
    }

    internal static void CleanOrphanedJnaNatives(string jnaDir)
    {
        if (!Directory.Exists(jnaDir))
            return;
        foreach (var marker in Directory.EnumerateFiles(jnaDir, "jna*.dll.x"))
        {
            var dllPath = marker[..^2];
            if (File.Exists(dllPath))
                TryDeleteFile(dllPath);
            if (!File.Exists(dllPath))
                TryDeleteFile(marker);
        }
    }

    internal static void CleanCrashAssistant(string crashAssistantDir)
    {
        if (!Directory.Exists(crashAssistantDir))
            return;

        PruneNewestFiles(Path.Combine(crashAssistantDir, "modlist_history"), "*.json", KeepModlistHistory);

        foreach (var file in Directory.EnumerateFiles(crashAssistantDir, "*.jar"))
        {
            var match = CrashAssistantJarRegex.Match(Path.GetFileName(file));
            if (match.Success && int.TryParse(match.Groups[1].Value, out var pid) && IsDeadJavaPid(pid))
                TryDeleteFile(file);
        }
    }

    private static bool IsDeadJavaPid(int pid)
    {
        if (pid <= 0)
            return true;
        try
        {
            using var process = Process.GetProcessById(pid);
            if (process.HasExited)
                return true;
            var name = process.ProcessName;
            return !name.Equals("java", StringComparison.OrdinalIgnoreCase) &&
                   !name.Equals("javaw", StringComparison.OrdinalIgnoreCase);
        }
        catch (ArgumentException)
        {
            return true;
        }
        catch
        {
            return false;
        }
    }

    internal static void PruneNewestFiles(string directory, string searchPattern, int keepCount)
    {
        if (!Directory.Exists(directory))
            return;
        var files = new DirectoryInfo(directory)
            .GetFiles(searchPattern)
            .OrderByDescending(f => f.LastWriteTimeUtc)
            .Skip(keepCount);
        foreach (var file in files)
            TryDeleteFile(file.FullName);
    }

    internal static void CleanConfigBackups(string configDir)
    {
        if (!Directory.Exists(configDir))
            return;
        var options = new EnumerationOptions
        {
            RecurseSubdirectories = true,
            IgnoreInaccessible = true,
            AttributesToSkip = FileAttributes.ReparsePoint
        };
        foreach (var bakPath in Directory.EnumerateFiles(configDir, "*.bak", options))
        {
            var dir = Path.GetDirectoryName(bakPath);
            var name = Path.GetFileName(bakPath);
            if (dir is null || name.Length <= 4)
                continue;
            var withoutBak = name[..^4];
            var numberedBase = NumberedBackupRegex.Replace(withoutBak, "$1");
            if (File.Exists(Path.Combine(dir, withoutBak)) ||
                (!string.Equals(numberedBase, withoutBak, StringComparison.Ordinal) &&
                 File.Exists(Path.Combine(dir, numberedBase))))
            {
                TryDeleteFile(bakPath);
            }
        }
    }

    private static void TryDeleteFile(string path)
    {
        try { File.Delete(path); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException) { }
    }

    private static void RunBestEffort(Action action)
    {
        try { action(); }
        catch { }
    }

    [DllImport("kernel32.dll", EntryPoint = "CreateHardLinkW", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool CreateHardLinkW(string lpFileName, string lpExistingFileName, IntPtr lpSecurityAttributes);

    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetFileInformationByHandle(SafeFileHandle hFile, out ByHandleFileInformation lpFileInformation);

    [StructLayout(LayoutKind.Sequential, Pack = 4)]
    private struct ByHandleFileInformation
    {
        public uint FileAttributes;
        public long CreationTime;
        public long LastAccessTime;
        public long LastWriteTime;
        public uint VolumeSerialNumber;
        public uint FileSizeHigh;
        public uint FileSizeLow;
        public uint NumberOfLinks;
        public uint FileIndexHigh;
        public uint FileIndexLow;
    }
}

/// <summary>
/// Thread-safe UTF-8 (no BOM) buffered log writer that rotates the active log file once it reaches
/// <see cref="DiskMaintenanceService.MaxLogBytes"/> and flushes periodically or on errors so verbose
/// startup logs avoid a WriteFile syscall per line.
/// </summary>
internal sealed class RotatingLogWriter : IDisposable
{
    private const int WriterBufferBytes = 16 * 1024;
    private const int FlushLineThreshold = 64;
    private static readonly TimeSpan FlushInterval = TimeSpan.FromMilliseconds(250);
    private static readonly TimeSpan TimerPeriod = TimeSpan.FromMilliseconds(500);
    private static readonly UTF8Encoding Utf8NoBom = new(encoderShouldEmitUTF8Identifier: false);
    private static readonly int NewLineBytes = Utf8NoBom.GetByteCount(Environment.NewLine);

    private readonly string _logPath;
    private readonly long _maxBytes;
    private readonly object _lock = new();
    private readonly Timer _flushTimer;
    private StreamWriter? _writer;
    private long _bytesWritten;
    private int _linesSinceFlush;
    private long _lastFlushTicks;
    private bool _disposed;

    public RotatingLogWriter(string logPath, long maxBytes = DiskMaintenanceService.MaxLogBytes)
    {
        _logPath = logPath;
        _maxBytes = maxBytes;
        DiskMaintenanceService.RotateLauncherLog(logPath, force: false);
        _writer = OpenWriter(logPath);
        _lastFlushTicks = Stopwatch.GetTimestamp();
        _flushTimer = new Timer(_ => FlushIfDirty(), null, TimerPeriod, TimerPeriod);
    }

    public void WriteLine(string? line)
    {
        if (line is null)
            return;
        lock (_lock)
        {
            if (_disposed || _writer is null)
                return;
            try
            {
                var lineBytes = Utf8NoBom.GetByteCount(line) + NewLineBytes;
                if (_bytesWritten > 0 && _bytesWritten + lineBytes > _maxBytes)
                {
                    _writer.Dispose();
                    _writer = null;
                    DiskMaintenanceService.RotateLauncherLog(_logPath, force: true);
                    _writer = TryOpenWriter(_logPath);
                    _bytesWritten = 0;
                    _linesSinceFlush = 0;
                    if (_writer is null)
                        return;
                }
                _writer.WriteLine(line);
                _bytesWritten += lineBytes;
                _linesSinceFlush++;
                var nowTicks = Stopwatch.GetTimestamp();
                if (_linesSinceFlush >= FlushLineThreshold ||
                    Stopwatch.GetElapsedTime(_lastFlushTicks, nowTicks) >= FlushInterval ||
                    line.Contains("ERROR", StringComparison.Ordinal) ||
                    line.Contains("FATAL", StringComparison.Ordinal) ||
                    line.Contains("[Launcher]", StringComparison.Ordinal) ||
                    line.Contains("[AOT]", StringComparison.Ordinal))
                {
                    _writer.Flush();
                    _linesSinceFlush = 0;
                    _lastFlushTicks = nowTicks;
                }
            }
            catch (Exception e) when (e is ObjectDisposedException or IOException or UnauthorizedAccessException)
            {
            }
        }
    }

    private void FlushIfDirty()
    {
        lock (_lock)
        {
            if (_disposed || _writer is null || _linesSinceFlush == 0)
                return;
            try
            {
                _writer.Flush();
                _linesSinceFlush = 0;
                _lastFlushTicks = Stopwatch.GetTimestamp();
            }
            catch (Exception e) when (e is ObjectDisposedException or IOException or UnauthorizedAccessException)
            {
            }
        }
    }

    public void Dispose()
    {
        lock (_lock)
        {
            if (_disposed)
                return;
            _disposed = true;
            try { _flushTimer.Dispose(); }
            catch { }
            try
            {
                _writer?.Flush();
                _writer?.Dispose();
            }
            catch { }
            _writer = null;
        }
    }

    private static StreamWriter OpenWriter(string path)
    {
        var dir = Path.GetDirectoryName(path);
        if (!string.IsNullOrEmpty(dir))
            Directory.CreateDirectory(dir);
        return new(new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.ReadWrite, WriterBufferBytes),
            Utf8NoBom, WriterBufferBytes)
        { AutoFlush = false };
    }

    private static StreamWriter? TryOpenWriter(string path)
    {
        try { return OpenWriter(path); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return null; }
    }
}
