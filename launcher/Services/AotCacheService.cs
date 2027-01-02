using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;

namespace OalgoCraft.Launcher.Services;

internal enum AotAction
{
    Disabled,
    UseCache,
    TrainCache
}

internal sealed record AotPlan(
    AotAction Action,
    string? CachePath,
    string? TempOutputPath,
    string? StampPath,
    string? Fingerprint,
    IReadOnlyList<string> JvmArgs)
{
    public static readonly AotPlan Disabled = new(AotAction.Disabled, null, null, null, null, Array.Empty<string>());
}

/// <summary>
/// Manages an opt-in JDK 25/26 Project Leyden AOT cache (JEP 483/514) for the client JVM.
/// Kept opt-in (<c>OALGO_ENABLE_AOT=1</c>) for maximum stability across player JDK builds, while
/// enforcing the manifest safety guard (<see cref="MaxClasspathManifestBytes"/>) and disabling JEP 515
/// AOT method-profile training/replay (<c>-XX:-AOTRecordTraining -XX:-AOTReplayTraining</c>) to avoid
/// JDK-8397398 C2 SIGSEGVs on unloaded dynamic classes.
/// </summary>
internal static class AotCacheService
{
    private const string SchemaVersion = "leyden-client-aot-v2";
    private const long MinFreeBytesForTraining = 2L * 1024 * 1024 * 1024; // 2 GiB
    private const long MinValidCacheBytes = 1024L * 1024; // 1 MiB
    internal const long MaxClasspathManifestBytes = 64L * 1024; // 64 KiB
    private const string EnableEnvVar = "OALGO_ENABLE_AOT";
    private const string DisableEnvVar = "OALGO_DISABLE_AOT";
    private static readonly IReadOnlyList<string> ExplicitOffJvmArgs = ["-XX:AOTMode=off"];

    internal static string GetCacheDirectory(string clientRoot) =>
        Path.Combine(clientRoot, "cache", "aot");

    internal static AotPlan Prepare(
        string clientRoot,
        string gameDirectory,
        string javaPath,
        int javaMajor,
        string versionName,
        IReadOnlyList<string> jvmArgsSnapshot)
    {
        var hasConflictingFlags = false;
        try
        {
            if (javaMajor < 25)
                return AotPlan.Disabled;

            hasConflictingFlags = HasConflictingJvmFlags(jvmArgsSnapshot);
            if (!IsEnabledByEnvironment() || IsDisabledByEnvironment())
            {
                return !hasConflictingFlags
                    ? new AotPlan(AotAction.Disabled, null, null, null, null, ExplicitOffJvmArgs)
                    : AotPlan.Disabled;
            }

            // Never combine JFR (-XX:StartFlightRecording) with -XX:AOTCacheOutput= (JDK 26 G1PauseRemark crash),
            // and never override explicit user AOT/CDS flags.
            if (hasConflictingFlags)
                return AotPlan.Disabled;

            var cacheDir = GetCacheDirectory(clientRoot);
            Directory.CreateDirectory(cacheDir);

            var cachePath = Path.Combine(cacheDir, "client.aot");
            var stampPath = Path.Combine(cacheDir, "client.aot.stamp");
            var fingerprint = ComputeFingerprint(javaPath, versionName, gameDirectory, jvmArgsSnapshot);

            if (IsCacheValid(cachePath, stampPath, fingerprint))
            {
                return new AotPlan(
                    AotAction.UseCache,
                    cachePath,
                    null,
                    stampPath,
                    fingerprint,
                    [
                        "-XX:+UnlockDiagnosticVMOptions",
                        "-XX:-AOTReplayTraining",
                        "-XX:AOTMode=auto",
                        $"-XX:AOTCache={cachePath}"
                    ]);
            }

            // Stale or missing cache: remove stale artifacts and check manifest/disk safety before training.
            TryDeleteFile(cachePath);
            TryDeleteFile(stampPath);

            // Never run AOT training when a classpath jar has an oversized META-INF/MANIFEST.MF
            // (HotSpot JDK 25/26 AOTMode=record bootstrap hang); emit explicit -XX:AOTMode=off fallback.
            if (HasOversizedClasspathManifest(jvmArgsSnapshot) ||
                !HasEnoughFreeSpace(cacheDir, MinFreeBytesForTraining))
            {
                return new AotPlan(AotAction.Disabled, null, null, null, null, ExplicitOffJvmArgs);
            }

            var tempOutputPath = Path.Combine(cacheDir, $"client.aot.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp");
            return new AotPlan(
                AotAction.TrainCache,
                cachePath,
                tempOutputPath,
                stampPath,
                fingerprint,
                [
                    "-XX:+UnlockDiagnosticVMOptions",
                    "-XX:-AOTRecordTraining",
                    "-XX:-AOTReplayTraining",
                    $"-XX:AOTCacheOutput={tempOutputPath}"
                ]);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return javaMajor >= 25 && !hasConflictingFlags
                ? new AotPlan(AotAction.Disabled, null, null, null, null, ExplicitOffJvmArgs)
                : AotPlan.Disabled;
        }
    }

    internal static bool FinalizeAfterExit(AotPlan plan, int exitCode)
    {
        if (plan.Action != AotAction.TrainCache ||
            string.IsNullOrWhiteSpace(plan.TempOutputPath) ||
            string.IsNullOrWhiteSpace(plan.CachePath) ||
            string.IsNullOrWhiteSpace(plan.StampPath) ||
            string.IsNullOrWhiteSpace(plan.Fingerprint))
        {
            return false;
        }

        string? stampTmp = null;
        try
        {
            var tempInfo = new FileInfo(plan.TempOutputPath);
            if (exitCode == 0 && tempInfo.Exists && tempInfo.Length >= MinValidCacheBytes)
            {
                File.Move(plan.TempOutputPath, plan.CachePath, overwrite: true);
                stampTmp = $"{plan.StampPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
                File.WriteAllText(stampTmp, plan.Fingerprint, new UTF8Encoding(false));
                File.Move(stampTmp, plan.StampPath, overwrite: true);
                stampTmp = null;
                return true;
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
        }
        finally
        {
            if (stampTmp is not null)
                TryDeleteFile(stampTmp);
        }

        TryDeleteFile(plan.TempOutputPath);
        TryDeleteFile(plan.TempOutputPath + ".config");
        return false;
    }

    internal static void CleanOrphanedTempFiles(string clientRoot)
    {
        var cacheDir = GetCacheDirectory(clientRoot);
        if (!Directory.Exists(cacheDir))
            return;
        foreach (var tmp in Directory.EnumerateFiles(cacheDir, "client.aot.*.tmp*"))
            TryDeleteFile(tmp);
        foreach (var tmp in Directory.EnumerateFiles(cacheDir, "client.aot.stamp*.tmp"))
            TryDeleteFile(tmp);
    }

    internal static bool HasOversizedClasspathManifest(IReadOnlyList<string> jvmArgs)
    {
        foreach (var entryPath in EnumerateClasspathJars(jvmArgs))
        {
            if (JarHasOversizedManifest(entryPath, MaxClasspathManifestBytes))
                return true;
        }
        return false;
    }

    private static IEnumerable<string> EnumerateClasspathJars(IReadOnlyList<string> jvmArgs)
    {
        for (var i = 0; i < jvmArgs.Count; i++)
        {
            var arg = jvmArgs[i]?.Trim();
            if (string.IsNullOrEmpty(arg))
                continue;

            string? classpathValue = null;
            if ((arg.Equals("-cp", StringComparison.Ordinal) ||
                 arg.Equals("-classpath", StringComparison.Ordinal) ||
                 arg.Equals("--class-path", StringComparison.Ordinal)) &&
                i + 1 < jvmArgs.Count)
            {
                classpathValue = jvmArgs[++i];
            }
            else if (arg.StartsWith("--class-path=", StringComparison.Ordinal))
            {
                classpathValue = arg["--class-path=".Length..];
            }

            if (string.IsNullOrWhiteSpace(classpathValue))
                continue;

            foreach (var rawEntry in classpathValue.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
            {
                var entryPath = rawEntry.Trim().Trim('"');
                if (entryPath.EndsWith(".jar", StringComparison.OrdinalIgnoreCase) && File.Exists(entryPath))
                    yield return entryPath;
            }
        }
    }

    private static bool JarHasOversizedManifest(string jarPath, long maxBytes)
    {
        try
        {
            using var stream = new FileStream(jarPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            using var archive = new ZipArchive(stream, ZipArchiveMode.Read, leaveOpen: false);
            var manifest = archive.GetEntry("META-INF/MANIFEST.MF");
            return manifest is not null && manifest.Length > maxBytes;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidDataException)
        {
            return false;
        }
    }

    internal static bool HasConflictingJvmFlags(IEnumerable<string> jvmArgs)
    {
        foreach (var raw in jvmArgs)
        {
            if (string.IsNullOrWhiteSpace(raw))
                continue;
            var arg = raw.Trim();
            if (arg.StartsWith("-XX:StartFlightRecording", StringComparison.OrdinalIgnoreCase) ||
                arg.StartsWith("-XX:+FlightRecorder", StringComparison.OrdinalIgnoreCase) ||
                arg.StartsWith("-XX:AOT", StringComparison.OrdinalIgnoreCase) ||
                arg.StartsWith("-XX:+AOT", StringComparison.OrdinalIgnoreCase) ||
                arg.StartsWith("-XX:-AOT", StringComparison.OrdinalIgnoreCase) ||
                arg.StartsWith("-XX:SharedArchiveFile", StringComparison.OrdinalIgnoreCase) ||
                arg.StartsWith("-XX:+AutoCreateSharedArchive", StringComparison.OrdinalIgnoreCase) ||
                arg.StartsWith("-XX:ArchiveClassesAtExit", StringComparison.OrdinalIgnoreCase))
            {
                return true;
            }
        }
        return false;
    }

    internal static string ComputeFingerprint(
        string javaPath,
        string versionName,
        string gameDirectory,
        IReadOnlyList<string> jvmArgsSnapshot)
    {
        var sb = new StringBuilder(4096);
        sb.Append(SchemaVersion).Append('\n');
        sb.Append("java=").Append(Path.GetFullPath(javaPath)).Append('\n');
        var releaseFile = TryReadJavaRelease(javaPath);
        sb.Append("release=").Append(releaseFile).Append('\n');
        sb.Append("version=").Append(versionName).Append('\n');

        foreach (var arg in jvmArgsSnapshot)
            sb.Append("jvm=").Append(arg).Append('\n');

        foreach (var cpJar in EnumerateClasspathJars(jvmArgsSnapshot)
                     .OrderBy(x => x, StringComparer.OrdinalIgnoreCase))
        {
            var info = new FileInfo(cpJar);
            if (!info.Exists)
                continue;
            sb.Append("cp=").Append(info.Name)
              .Append('|').Append(info.Length)
              .Append('|').Append(ComputeJarContentToken(info))
              .Append('\n');
        }

        var modsDir = Path.Combine(gameDirectory, "mods");
        if (Directory.Exists(modsDir))
        {
            foreach (var info in new DirectoryInfo(modsDir).EnumerateFiles("*.jar")
                         .OrderBy(f => f.Name, StringComparer.OrdinalIgnoreCase))
            {
                sb.Append("mod=").Append(info.Name)
                  .Append('|').Append(info.Length)
                  .Append('|').Append(ComputeJarContentToken(info))
                  .Append('\n');
            }
        }

        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(sb.ToString()));
        return Convert.ToHexString(hash).ToLowerInvariant();
    }

    /// <summary>
    /// Computes a fast content token over the trailing 4 KiB of a JAR (covering ZIP EOCD and trailing
    /// central directory records) so identical files with refreshed <c>mtime</c> do not falsely
    /// invalidate the AOT cache while any real JAR update changes the token immediately.
    /// </summary>
    private static string ComputeJarContentToken(FileInfo info)
    {
        const int TailBytes = 4096;
        try
        {
            using var stream = new FileStream(info.FullName, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            var len = stream.Length;
            var toRead = (int)Math.Min(len, TailBytes);
            if (len > toRead)
                stream.Seek(len - toRead, SeekOrigin.Begin);
            var buf = new byte[toRead];
            var offset = 0;
            while (offset < toRead)
            {
                var n = stream.Read(buf, offset, toRead - offset);
                if (n <= 0)
                    break;
                offset += n;
            }
            var hash = SHA256.HashData(buf.AsSpan(0, offset));
            return Convert.ToHexString(hash.AsSpan(0, 8)).ToLowerInvariant();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return info.LastWriteTimeUtc.Ticks.ToString();
        }
    }

    private static bool IsEnabledByEnvironment()
    {
        var val = Environment.GetEnvironmentVariable(EnableEnvVar);
        return string.Equals(val, "1", StringComparison.OrdinalIgnoreCase) ||
               string.Equals(val, "true", StringComparison.OrdinalIgnoreCase);
    }

    private static bool IsDisabledByEnvironment()
    {
        var val = Environment.GetEnvironmentVariable(DisableEnvVar);
        return string.Equals(val, "1", StringComparison.OrdinalIgnoreCase) ||
               string.Equals(val, "true", StringComparison.OrdinalIgnoreCase);
    }

    private static bool IsCacheValid(string cachePath, string stampPath, string expectedFingerprint)
    {
        var cacheInfo = new FileInfo(cachePath);
        if (!cacheInfo.Exists || cacheInfo.Length < MinValidCacheBytes || !File.Exists(stampPath))
            return false;
        var actual = File.ReadAllText(stampPath, Encoding.UTF8).Trim();
        return string.Equals(actual, expectedFingerprint, StringComparison.OrdinalIgnoreCase);
    }

    private static string TryReadJavaRelease(string javaPath)
    {
        try
        {
            var home = Directory.GetParent(Path.GetDirectoryName(Path.GetFullPath(javaPath))!)?.FullName;
            var release = home is null ? null : Path.Combine(home, "release");
            if (release is not null && File.Exists(release))
                return File.ReadAllText(release, Encoding.UTF8);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
        }
        return "";
    }

    private static bool HasEnoughFreeSpace(string directory, long minimumBytes)
    {
        try
        {
            var root = Path.GetPathRoot(Path.GetFullPath(directory));
            if (string.IsNullOrWhiteSpace(root))
                return false;
            return new DriveInfo(root).AvailableFreeSpace >= minimumBytes;
        }
        catch (Exception e) when (e is IOException or ArgumentException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    private static void TryDeleteFile(string path)
    {
        try { if (File.Exists(path)) File.Delete(path); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException) { }
    }
}
