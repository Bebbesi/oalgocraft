using System.IO;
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
/// Manages an automatic JDK 25/26 Project Leyden AOT cache (JEP 483/514/515) for the client JVM.
/// Trains transparently during the first clean play session via single-step <c>-XX:AOTCacheOutput=</c>,
/// promotes the cache atomically on exit code 0, and reuses it on subsequent launches via
/// <c>-XX:AOTMode=auto -XX:AOTCache=</c>. Automatically invalidates whenever Java, NeoForge,
/// heap/GC/module JVM flags, or <c>mods/*.jar</c> change.
/// </summary>
internal static class AotCacheService
{
    private const string SchemaVersion = "leyden-client-aot-v1";
    private const long MinFreeBytesForTraining = 2L * 1024 * 1024 * 1024; // 2 GiB
    private const long MinValidCacheBytes = 1024L * 1024; // 1 MiB
    private const string DisableEnvVar = "OALGO_DISABLE_AOT";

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
        try
        {
            if (javaMajor < 25)
                return AotPlan.Disabled;

            if (IsDisabledByEnvironment())
                return AotPlan.Disabled;

            // Never combine JFR (-XX:StartFlightRecording) with -XX:AOTCacheOutput= (JDK 26 G1PauseRemark crash),
            // and never override explicit user AOT/CDS flags.
            if (HasConflictingJvmFlags(jvmArgsSnapshot))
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
                    new[] { "-XX:AOTMode=auto", $"-XX:AOTCache={cachePath}" });
            }

            // Stale or missing cache: remove stale artifacts and train cleanly if disk space permits.
            TryDeleteFile(cachePath);
            TryDeleteFile(stampPath);

            if (!HasEnoughFreeSpace(cacheDir, MinFreeBytesForTraining))
                return AotPlan.Disabled;

            var tempOutputPath = Path.Combine(cacheDir, $"client.aot.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp");
            return new AotPlan(
                AotAction.TrainCache,
                cachePath,
                tempOutputPath,
                stampPath,
                fingerprint,
                new[] { $"-XX:AOTCacheOutput={tempOutputPath}" });
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return AotPlan.Disabled;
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

        try
        {
            if (exitCode == 0 && File.Exists(plan.TempOutputPath) &&
                new FileInfo(plan.TempOutputPath).Length >= MinValidCacheBytes)
            {
                File.Move(plan.TempOutputPath, plan.CachePath, overwrite: true);
                var stampTmp = plan.StampPath + ".tmp";
                File.WriteAllText(stampTmp, plan.Fingerprint, new UTF8Encoding(false));
                File.Move(stampTmp, plan.StampPath, overwrite: true);
                return true;
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
        }

        TryDeleteFile(plan.TempOutputPath);
        return false;
    }

    internal static void CleanOrphanedTempFiles(string clientRoot)
    {
        var cacheDir = GetCacheDirectory(clientRoot);
        if (!Directory.Exists(cacheDir))
            return;
        foreach (var tmp in Directory.EnumerateFiles(cacheDir, "client.aot.*.tmp"))
            TryDeleteFile(tmp);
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
                arg.StartsWith("-XX:SharedArchiveFile", StringComparison.OrdinalIgnoreCase) ||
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

        var modsDir = Path.Combine(gameDirectory, "mods");
        if (Directory.Exists(modsDir))
        {
            foreach (var jar in Directory.EnumerateFiles(modsDir, "*.jar")
                         .OrderBy(Path.GetFileName, StringComparer.OrdinalIgnoreCase))
            {
                var info = new FileInfo(jar);
                sb.Append("mod=").Append(info.Name)
                  .Append('|').Append(info.Length)
                  .Append('|').Append(info.LastWriteTimeUtc.Ticks)
                  .Append('\n');
            }
        }

        var hash = SHA256.HashData(Encoding.UTF8.GetBytes(sb.ToString()));
        return Convert.ToHexString(hash).ToLowerInvariant();
    }

    private static bool IsDisabledByEnvironment()
    {
        var val = Environment.GetEnvironmentVariable(DisableEnvVar);
        return string.Equals(val, "1", StringComparison.OrdinalIgnoreCase) ||
               string.Equals(val, "true", StringComparison.OrdinalIgnoreCase);
    }

    private static bool IsCacheValid(string cachePath, string stampPath, string expectedFingerprint)
    {
        if (!File.Exists(cachePath) || !File.Exists(stampPath))
            return false;
        if (new FileInfo(cachePath).Length < MinValidCacheBytes)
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
