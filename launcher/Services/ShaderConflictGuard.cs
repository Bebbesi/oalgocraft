using System.IO;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Enforces mutual exclusion between optional RTX path-tracer Radiante (<c>radiante*.jar</c>) and
/// Iris Shaders (<c>iris*.jar</c>) inside a client's <c>mods/</c> directory.
///
/// <para>
/// While any <c>radiante*.jar</c> is present in <c>mods/</c>:
/// <list type="bullet">
///   <item>Any <c>iris*.jar</c> already in <c>mods/</c> is safely moved into <c>mods/_disabled_shaders/</c>.</item>
///   <item>Remote <c>iris*.jar</c> entries are excluded from update diffs and R2/zip downloads so the launcher
///   neither re-downloads Iris nor nags about missing Iris updates.</item>
/// </list>
/// Removing <c>radiante*.jar</c> automatically re-enables normal Iris syncing.
/// </para>
/// </summary>
public static class ShaderConflictGuard
{
    public const string DisabledShadersFolderName = "_disabled_shaders";

    public static bool IsRadianteJar(string? fileName) =>
        !string.IsNullOrWhiteSpace(fileName) &&
        PackSyncService.IsPlainJarName(fileName) &&
        fileName.StartsWith("radiante", StringComparison.OrdinalIgnoreCase);

    public static bool IsIrisJar(string? fileName) =>
        !string.IsNullOrWhiteSpace(fileName) &&
        PackSyncService.IsPlainJarName(fileName) &&
        fileName.StartsWith("iris", StringComparison.OrdinalIgnoreCase);

    public static bool HasRadianteInstalled(string modsDirectory)
    {
        if (string.IsNullOrWhiteSpace(modsDirectory) || !Directory.Exists(modsDirectory))
            return false;
        try
        {
            foreach (var path in Directory.EnumerateFiles(modsDirectory, "*.jar", SearchOption.TopDirectoryOnly))
            {
                if (IsRadianteJar(Path.GetFileName(path)))
                    return true;
            }
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            return false;
        }
        return false;
    }

    public static bool ShouldExcludeRemoteMod(string? modName, bool radianteInstalled) =>
        radianteInstalled && IsIrisJar(modName);

    /// <summary>
    /// When any <c>radiante*.jar</c> is present in <paramref name="modsDirectory"/>, moves every top-level
    /// <c>iris*.jar</c> into <c>mods/_disabled_shaders/</c> (overwriting an older backup if present) and returns
    /// the moved file names. Does nothing when Radiante is absent.
    /// </summary>
    public static IReadOnlyList<string> MoveConflictingIrisToBackup(string modsDirectory, Action<string>? log = null)
    {
        if (!HasRadianteInstalled(modsDirectory))
            return [];

        var writeLog = log ?? LauncherUpdater.Log;
        var moved = new List<string>();
        var backupDir = Path.Combine(modsDirectory, DisabledShadersFolderName);
        try
        {
            foreach (var sourcePath in Directory.EnumerateFiles(modsDirectory, "*.jar", SearchOption.TopDirectoryOnly))
            {
                var fileName = Path.GetFileName(sourcePath);
                if (!IsIrisJar(fileName))
                    continue;
                Directory.CreateDirectory(backupDir);
                var destinationPath = Path.Combine(backupDir, fileName);
                File.Move(sourcePath, destinationPath, overwrite: true);
                moved.Add(fileName);
                writeLog(
                    $"ShaderConflictGuard: Radiante detected in mods/; moved '{fileName}' -> '{DisabledShadersFolderName}/{fileName}'.");
            }
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            writeLog($"ShaderConflictGuard: could not move Iris jar(s): {exception.Message}");
        }
        return moved;
    }
}
