using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace NeoForgeServerManager.Services;

public enum ServerAotAction
{
    Disabled,
    UseCache,
    TrainCache
}

public sealed record ServerAotPlan(
    ServerAotAction Action,
    string? CachePath,
    string? TempOutputPath,
    string? StampPath,
    string? Fingerprint,
    IReadOnlyList<string> JvmArgs)
{
    public static readonly ServerAotPlan Disabled = new(
        ServerAotAction.Disabled, null, null, null, null, Array.Empty<string>());
}

/// <summary>
/// Manages an automatic JDK 25/26 Project Leyden AOT cache (JEP 483/514) for the dedicated server JVM.
/// Trains transparently during the first clean run via <c>-XX:AOTCacheOutput=</c> and reuses via
/// <c>-XX:AOTMode=auto -XX:AOTCache=</c> on every subsequent start, invalidating automatically whenever
/// Java, <c>user_jvm_args.txt</c>, NeoForge <c>win_args.txt</c>/<c>unix_args.txt</c>, or <c>mods/*.jar</c> change.
/// Disables JEP 515 training profile recording/replay (<c>-XX:-AOTRecordTraining -XX:-AOTReplayTraining</c>)
/// to avoid OpenJDK JDK-8397398 C2 SIGSEGV after dynamic class unloading while preserving full AOTClassLinking speedup.
/// </summary>
public static class AotCacheService
{
    private const string SchemaVersion = "leyden-server-aot-v2";
    private const long MinFreeBytesForTraining = 2L * 1024 * 1024 * 1024; // 2 GiB
    private const long MinValidCacheBytes = 1024L * 1024; // 1 MiB
    private const string EnableEnvVar = "OALGO_ENABLE_AOT";
    private const string DisableEnvVar = "OALGO_DISABLE_AOT";
    private static readonly IReadOnlyList<string> ExplicitOffJvmArgs = new[] { "-XX:AOTMode=off" };

    public static string GetCacheDirectory(string serverDirectory) =>
        Path.Combine(serverDirectory, ".oalgo-aot");

    public static ServerAotPlan Prepare(string serverDirectory, string resolvedJava, string argsFile, int knownJavaMajor = 0)
    {
        var javaMajor = knownJavaMajor;
        var hasAnyAotOrCdsFlags = false;
        try
        {
            if (javaMajor <= 0)
                javaMajor = ReadJavaMajorFromRelease(resolvedJava);
            var userJvmArgsPath = Path.Combine(serverDirectory, "user_jvm_args.txt");
            var userJvmLines = ReadActiveJvmArgs(userJvmArgsPath);
            var aotOptIn = IsEnabledByEnvironment() && !IsDisabledByEnvironment();
            hasAnyAotOrCdsFlags = HasConflictingJvmFlags(userJvmLines, ignoreExplicitOff: false);
            var hasConflictingFlags = HasConflictingJvmFlags(userJvmLines, ignoreExplicitOff: aotOptIn);

            var cacheDir = GetCacheDirectory(serverDirectory);
            if (Directory.Exists(cacheDir))
                CleanOrphanedTempFiles(cacheDir);

            // Server AOT is opt-in (OALGO_ENABLE_AOT=1) because Project Leyden AOT + NeoForge 26.4
            // dynamic class unloading can destabilize dedicated server JVMs. When off on JDK 25+,
            // explicitly pass -XX:AOTMode=off unless the user supplied their own AOT/CDS flags.
            if (!aotOptIn)
            {
                return javaMajor >= 25 && !hasConflictingFlags
                    ? new ServerAotPlan(ServerAotAction.Disabled, null, null, null, null, ExplicitOffJvmArgs)
                    : ServerAotPlan.Disabled;
            }

            if (javaMajor < 25)
                return ServerAotPlan.Disabled;

            // Never combine JFR (-XX:StartFlightRecording) with -XX:AOTCacheOutput= (JDK 26 G1PauseRemark crash),
            // and never override explicit user AOT/CDS flags.
            if (hasConflictingFlags)
                return ServerAotPlan.Disabled;

            Directory.CreateDirectory(cacheDir);
            CleanOrphanedTempFiles(cacheDir);

            var cachePath = Path.Combine(cacheDir, "server.aot");
            var stampPath = Path.Combine(cacheDir, "server.aot.stamp");
            var fingerprint = ComputeFingerprint(serverDirectory, resolvedJava, argsFile, userJvmLines);

            if (IsCacheValid(cachePath, stampPath, fingerprint))
            {
                return new ServerAotPlan(
                    ServerAotAction.UseCache,
                    cachePath,
                    null,
                    stampPath,
                    fingerprint,
                    new[]
                    {
                        "-XX:+UnlockDiagnosticVMOptions",
                        "-XX:-AOTReplayTraining",
                        "-XX:AOTMode=auto",
                        $"-XX:AOTCache={cachePath}"
                    });
            }

            TryDeleteFile(cachePath);
            TryDeleteFile(stampPath);

            if (!HasEnoughFreeSpace(cacheDir, MinFreeBytesForTraining))
            {
                return !hasAnyAotOrCdsFlags
                    ? new ServerAotPlan(ServerAotAction.Disabled, null, null, null, null, ExplicitOffJvmArgs)
                    : ServerAotPlan.Disabled;
            }

            var tempOutputPath = Path.Combine(cacheDir, $"server.aot.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp");
            return new ServerAotPlan(
                ServerAotAction.TrainCache,
                cachePath,
                tempOutputPath,
                stampPath,
                fingerprint,
                new[]
                {
                    "-XX:+UnlockDiagnosticVMOptions",
                    "-XX:-AOTRecordTraining",
                    "-XX:-AOTReplayTraining",
                    $"-XX:AOTCacheOutput={tempOutputPath}"
                });
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return javaMajor >= 25 && !hasAnyAotOrCdsFlags
                ? new ServerAotPlan(ServerAotAction.Disabled, null, null, null, null, ExplicitOffJvmArgs)
                : ServerAotPlan.Disabled;
        }
    }

    public static long FinalizeAfterExit(ServerAotPlan plan, int exitCode)
    {
        if (plan.Action != ServerAotAction.TrainCache ||
            string.IsNullOrWhiteSpace(plan.TempOutputPath) ||
            string.IsNullOrWhiteSpace(plan.CachePath) ||
            string.IsNullOrWhiteSpace(plan.StampPath) ||
            string.IsNullOrWhiteSpace(plan.Fingerprint))
        {
            return 0;
        }

        string? stampTmp = null;
        try
        {
            if (exitCode == 0 && File.Exists(plan.TempOutputPath))
            {
                var length = new FileInfo(plan.TempOutputPath).Length;
                if (length >= MinValidCacheBytes)
                {
                    File.Move(plan.TempOutputPath, plan.CachePath, overwrite: true);
                    stampTmp = $"{plan.StampPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
                    File.WriteAllText(stampTmp, plan.Fingerprint, new UTF8Encoding(false));
                    File.Move(stampTmp, plan.StampPath, overwrite: true);
                    stampTmp = null;
                    return length;
                }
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
        return 0;
    }

    public static bool HasFlagPrefix(string userJvmArgsPath, string prefix)
    {
        try
        {
            foreach (var token in ReadActiveJvmArgs(userJvmArgsPath))
            {
                if (token.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                    return true;
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
        }
        return false;
    }

    public static bool HasConflictingJvmFlags(IEnumerable<string> jvmTokens, bool ignoreExplicitOff = false)
    {
        foreach (var raw in jvmTokens)
        {
            if (string.IsNullOrWhiteSpace(raw))
                continue;
            var arg = raw.Trim();
            if (ignoreExplicitOff && arg.Equals("-XX:AOTMode=off", StringComparison.OrdinalIgnoreCase))
                continue;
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

    internal static int ReadJavaMajorFromRelease(string javaExecutable)
    {
        try
        {
            var binDir = Path.GetDirectoryName(Path.GetFullPath(javaExecutable));
            var home = binDir is null ? null : Directory.GetParent(binDir)?.FullName;
            var release = home is null ? null : Path.Combine(home, "release");
            if (release is null || !File.Exists(release))
                return 0;
            foreach (var line in File.ReadLines(release))
            {
                if (!line.StartsWith("JAVA_VERSION=", StringComparison.Ordinal))
                    continue;
                var value = line["JAVA_VERSION=".Length..].Trim().Trim('"');
                var match = Regex.Match(value, @"^(?:1\.)?(?<major>\d+)");
                return match.Success && int.TryParse(match.Groups["major"].Value, out var major) ? major : 0;
            }
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException)
        {
        }
        return 0;
    }

    internal static List<string> ReadActiveJvmArgs(string userJvmArgsPath)
    {
        var tokens = new List<string>();
        if (!File.Exists(userJvmArgsPath))
            return tokens;
        var isFirstLine = true;
        foreach (var line in File.ReadLines(userJvmArgsPath))
        {
            var trimmed = isFirstLine ? line.TrimStart('\uFEFF').Trim() : line.Trim();
            isFirstLine = false;
            if (trimmed.Length == 0 || trimmed.StartsWith('#'))
                continue;
            foreach (var token in trimmed.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries))
                tokens.Add(token);
        }
        return tokens;
    }

    private static string ComputeFingerprint(
        string serverDirectory,
        string resolvedJava,
        string argsFile,
        IReadOnlyList<string> userJvmTokens)
    {
        var sb = new StringBuilder(4096);
        sb.Append(SchemaVersion).Append('\n');
        sb.Append("java=").Append(Path.GetFullPath(resolvedJava)).Append('\n');
        sb.Append("release=").Append(TryReadJavaRelease(resolvedJava)).Append('\n');

        var argsInfo = new FileInfo(argsFile);
        sb.Append("argsFile=").Append(Path.GetFullPath(argsFile))
          .Append('|').Append(argsInfo.Exists ? argsInfo.Length : 0)
          .Append('|').Append(argsInfo.Exists ? argsInfo.LastWriteTimeUtc.Ticks : 0)
          .Append('\n');

        foreach (var token in userJvmTokens)
            sb.Append("jvm=").Append(token).Append('\n');

        var modsDir = Path.Combine(serverDirectory, "mods");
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

    internal static void CleanOrphanedTempFiles(string cacheDir)
    {
        if (!Directory.Exists(cacheDir))
            return;
        foreach (var tmp in Directory.EnumerateFiles(cacheDir, "server.aot.*.tmp*"))
            TryDeleteFile(tmp);
        foreach (var cfg in Directory.EnumerateFiles(cacheDir, "*.config"))
            TryDeleteFile(cfg);
    }

    private static void TryDeleteFile(string path)
    {
        try { if (File.Exists(path)) File.Delete(path); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException) { }
    }
}
