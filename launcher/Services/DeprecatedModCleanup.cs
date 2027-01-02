using System.IO;

namespace OalgoCraft.Launcher.Services;

/// <summary>What one deprecated-mod cleanup pass deleted from disk.</summary>
public sealed record DeprecatedCleanupResult(
    IReadOnlyList<string> RemovedModJars,
    IReadOnlyList<string> RemovedSupportFiles)
{
    public bool AnyRemoved => RemovedModJars.Count > 0 || RemovedSupportFiles.Count > 0;
}

/// <summary>
/// Removes retired pack mods and their runtime config/cache/native artifacts from player installations on sync
/// and pre-launch, and blocks those mods from being re-downloaded or re-added.
/// </summary>
public static class DeprecatedModCleanup
{
    private static readonly string[] DeprecatedModTokens =
    [
        "kaira-fractal-vulkan",
        "kaira_fractal_vulkan",
        "kairavk",
        "kaira-vk",
        "kaira_vk",
        "fractal-vulkan",
        "fractal_vulkan",
    ];

    private static readonly string[] DeprecatedConfigPrefixes =
    [
        "kaira_vk",
        "kairavk",
        "kaira-vk",
        "kaira-fractal-vulkan",
        "kaira_fractal_vulkan",
        "fractal-vulkan",
        "fractal_vulkan",
        "kvault.kfnx4",
    ];

    private static readonly string[] DeprecatedConfigDirNames =
    [
        "kairavk",
        "kaira_vk",
        "kaira-vk",
        "kaira-fractal-vulkan",
        "kaira_fractal_vulkan",
    ];

    private static readonly string[] DeprecatedTempDirNames =
    [
        "kairavk-native",
    ];

    private static readonly string[] ModArtifactSuffixes =
    [
        ".jar",
        ".jar.disabled",
        ".jar.part",
        ".jar.bak",
    ];

    internal static bool MatchesDeprecatedModToken(string? fileName)
    {
        if (string.IsNullOrWhiteSpace(fileName))
            return false;
        foreach (var token in DeprecatedModTokens)
        {
            if (fileName.Contains(token, StringComparison.OrdinalIgnoreCase))
                return true;
        }
        return false;
    }

    /// <summary>True when <paramref name="fileName"/> is a plain <c>.jar</c> belonging to a removed mod.</summary>
    public static bool IsDeprecatedModJar(string? fileName) =>
        PackSyncService.IsPlainJarName(fileName) && MatchesDeprecatedModToken(fileName);

    /// <summary>
    /// True when <paramref name="fileName"/> is a top-level file in <c>mods/</c> (active, disabled, partial, or
    /// backup) belonging to a removed mod.
    /// </summary>
    public static bool IsDeprecatedModArtifact(string? fileName)
    {
        if (string.IsNullOrWhiteSpace(fileName) ||
            fileName != fileName.Trim() ||
            fileName != Path.GetFileName(fileName) ||
            fileName.Contains("..", StringComparison.Ordinal) ||
            fileName.StartsWith('.') ||
            fileName.Any(char.IsControl) ||
            fileName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
        {
            return false;
        }

        var hasModSuffix = false;
        foreach (var suffix in ModArtifactSuffixes)
        {
            if (fileName.EndsWith(suffix, StringComparison.OrdinalIgnoreCase))
            {
                hasModSuffix = true;
                break;
            }
        }
        return hasModSuffix && MatchesDeprecatedModToken(fileName);
    }

    /// <summary>True when a relative path inside <c>modpack.zip</c> belongs to a removed mod or its config.</summary>
    public static bool IsDeprecatedReleasePath(string? relativePath)
    {
        if (string.IsNullOrWhiteSpace(relativePath))
            return false;
        var normalized = relativePath.Replace('\\', '/').TrimStart('/');
        if (normalized.StartsWith("mods/", StringComparison.OrdinalIgnoreCase))
        {
            var leaf = normalized["mods/".Length..];
            return !leaf.Contains('/') && IsDeprecatedModArtifact(leaf);
        }
        if (normalized.StartsWith("config/", StringComparison.OrdinalIgnoreCase))
        {
            var rest = normalized["config/".Length..];
            var slash = rest.IndexOf('/');
            if (slash < 0)
                return IsDeprecatedConfigFileName(rest);
            return IsDeprecatedConfigDirectoryName(rest[..slash]);
        }
        return false;
    }

    internal static bool IsDeprecatedConfigFileName(string? fileName)
    {
        if (string.IsNullOrWhiteSpace(fileName))
            return false;
        foreach (var prefix in DeprecatedConfigPrefixes)
        {
            if (fileName.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                return true;
        }
        return false;
    }

    internal static bool IsDeprecatedConfigDirectoryName(string? dirName)
    {
        if (string.IsNullOrWhiteSpace(dirName))
            return false;
        foreach (var candidate in DeprecatedConfigDirNames)
        {
            if (string.Equals(dirName, candidate, StringComparison.OrdinalIgnoreCase))
                return true;
        }
        return false;
    }

    /// <summary>
    /// Best-effort deletion of all retired mod jars (including disabled/parked copies), runtime config/pipeline
    /// caches, CrashAssistant metadata caches, and extracted temp native DLLs. Never touches unrelated mods or
    /// configs (such as <c>config/oalgomind/</c>), skips symlinks/reparse points, and swallows I/O errors so locked
    /// files never block sync or play.
    /// </summary>
    public static DeprecatedCleanupResult PurgeFromGameDirectory(
        string gameDirectory,
        Action<string>? log = null,
        string? tempRootOverride = null)
    {
        var removedJars = new List<string>();
        var removedSupport = new List<string>();

        if (!string.IsNullOrWhiteSpace(gameDirectory) && Directory.Exists(gameDirectory))
        {
            var modsDir = Path.Combine(gameDirectory, "mods");
            PurgeModsFolder(modsDir, removedJars, removedSupport);
            PurgeModsFolder(Path.Combine(modsDir, PotatoModeService.DisabledModsFolderName), removedJars, removedSupport);
            PurgeModsFolder(Path.Combine(modsDir, ShaderConflictGuard.DisabledShadersFolderName), removedJars, removedSupport);

            PurgeConfigArtifacts(Path.Combine(gameDirectory, "config"), removedSupport);
            PurgeCrashAssistantCache(Path.Combine(gameDirectory, "local", "crash_assistant"), removedSupport);
        }

        var tempRoot = string.IsNullOrWhiteSpace(tempRootOverride) ? Path.GetTempPath() : tempRootOverride;
        PurgeTempNativeDirs(tempRoot, removedSupport);

        if (removedJars.Count > 0 || removedSupport.Count > 0)
        {
            var writeLog = log ?? LauncherUpdater.Log;
            writeLog(
                $"DeprecatedModCleanup: removed {removedJars.Count} deprecated mod jar(s) and " +
                $"{removedSupport.Count} support/cache file(s).");
        }

        return new DeprecatedCleanupResult(removedJars, removedSupport);
    }

    private static void PurgeModsFolder(string folder, List<string> removedJars, List<string> removedSupport)
    {
        if (!Directory.Exists(folder) || IsReparsePoint(folder))
            return;

        try
        {
            foreach (var filePath in Directory.EnumerateFiles(folder, "*", SearchOption.TopDirectoryOnly))
            {
                var name = Path.GetFileName(filePath);
                if (!IsDeprecatedModArtifact(name) || IsReparsePoint(filePath))
                    continue;
                if (!TryDeleteFile(filePath))
                    continue;

                if (IsDeprecatedModJar(name))
                    removedJars.Add(name);
                else
                    removedSupport.Add(filePath);
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
        }
    }

    private static void PurgeConfigArtifacts(string configDir, List<string> removedSupport)
    {
        if (!Directory.Exists(configDir) || IsReparsePoint(configDir))
            return;

        try
        {
            foreach (var filePath in Directory.EnumerateFiles(configDir, "*", SearchOption.TopDirectoryOnly))
            {
                var name = Path.GetFileName(filePath);
                if (!IsDeprecatedConfigFileName(name) || IsReparsePoint(filePath))
                    continue;
                if (TryDeleteFile(filePath))
                    removedSupport.Add(filePath);
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
        }

        try
        {
            foreach (var subDir in Directory.EnumerateDirectories(configDir, "*", SearchOption.TopDirectoryOnly))
            {
                var name = Path.GetFileName(subDir);
                if (!IsDeprecatedConfigDirectoryName(name) || IsReparsePoint(subDir))
                    continue;
                DeleteDirectoryFilesBestEffort(subDir, removedSupport);
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
        }
    }

    private static void PurgeCrashAssistantCache(string crashAssistantDir, List<string> removedSupport)
    {
        if (!Directory.Exists(crashAssistantDir) || IsReparsePoint(crashAssistantDir))
            return;

        try
        {
            foreach (var cacheDir in Directory.EnumerateDirectories(crashAssistantDir, "mod_data_cache*", SearchOption.TopDirectoryOnly))
            {
                if (IsReparsePoint(cacheDir))
                    continue;
                foreach (var filePath in Directory.EnumerateFiles(cacheDir, "*", SearchOption.TopDirectoryOnly))
                {
                    var name = Path.GetFileName(filePath);
                    if (!MatchesDeprecatedModToken(name) || IsReparsePoint(filePath))
                        continue;
                    if (TryDeleteFile(filePath))
                        removedSupport.Add(filePath);
                }
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
        }
    }

    private static void PurgeTempNativeDirs(string tempRoot, List<string> removedSupport)
    {
        if (string.IsNullOrWhiteSpace(tempRoot) || !Directory.Exists(tempRoot))
            return;

        foreach (var dirName in DeprecatedTempDirNames)
        {
            var nativeDir = Path.Combine(tempRoot, dirName);
            if (!Directory.Exists(nativeDir) || IsReparsePoint(nativeDir))
                continue;
            DeleteDirectoryFilesBestEffort(nativeDir, removedSupport);
        }
    }

    private static void DeleteDirectoryFilesBestEffort(string directory, List<string> removedSupport)
    {
        try
        {
            foreach (var filePath in Directory.EnumerateFiles(directory, "*", SearchOption.TopDirectoryOnly))
            {
                if (IsReparsePoint(filePath))
                    continue;
                if (TryDeleteFile(filePath))
                    removedSupport.Add(filePath);
            }
            foreach (var subDir in Directory.EnumerateDirectories(directory, "*", SearchOption.TopDirectoryOnly))
            {
                if (IsReparsePoint(subDir))
                    continue;
                DeleteDirectoryFilesBestEffort(subDir, removedSupport);
            }
            if (!Directory.EnumerateFileSystemEntries(directory).Any())
                Directory.Delete(directory, recursive: false);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
        }
    }

    private static bool IsReparsePoint(string path)
    {
        try
        {
            return File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or FileNotFoundException or DirectoryNotFoundException)
        {
            return false;
        }
    }

    private static bool TryDeleteFile(string path)
    {
        try
        {
            if (!File.Exists(path))
                return false;
            var attrs = File.GetAttributes(path);
            if (attrs.HasFlag(FileAttributes.ReparsePoint))
                return false;
            if (attrs.HasFlag(FileAttributes.ReadOnly))
                File.SetAttributes(path, attrs & ~FileAttributes.ReadOnly);
            File.Delete(path);
            return true;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return false;
        }
    }
}
