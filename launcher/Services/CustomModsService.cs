using System.IO;
using System.IO.Compression;

namespace OalgoCraft.Launcher.Services;

/// <summary>A mod jar the player added; the pack does not know it.</summary>
public sealed record CustomMod(string Name, long Size)
{
    public string SizeText => Size >= 1 << 20 ? $"{Size / 1048576.0:0.0} MB" : $"{Math.Max(1, Size >> 10)} KB";
}

/// <summary>What adding files did: the names now in mods/, and one line for each file that was refused.</summary>
public sealed record CustomModAddResult(IReadOnlyList<string> Added, IReadOnlyList<string> Problems);

/// <summary>
/// The player's own mods: every jar in the game folder's mods/ that the launcher did not install itself. Updates and
/// Repair only write and remove jars the pack owns (<see cref="PackSyncService"/>), so these stay. This class keeps
/// the two apart: it never lists, overwrites or removes a pack jar.
/// </summary>
public sealed class CustomModsService
{
    private readonly string _gameDirectory;
    private readonly Func<IEnumerable<string>> _remoteNames;

    /// <param name="remoteNames">Names in the server's latest mod list, when known: jars the next update will install.</param>
    public CustomModsService(string gameDirectory, Func<IEnumerable<string>>? remoteNames = null)
    {
        _gameDirectory = gameDirectory;
        _remoteNames = remoteNames ?? (() => []);
    }

    private string ModsDirectory => Path.Combine(_gameDirectory, "mods");

    /// <summary>
    /// False until the launcher has a record of the mods it installed. Without one (nothing installed yet, or a
    /// damaged record) every pack jar would look like the player's own.
    /// </summary>
    public bool IsReady => PackSyncService.LoadPackJarNames(_gameDirectory).Count > 0;

    public IReadOnlyList<CustomMod> List()
    {
        if (!IsReady || !Directory.Exists(ModsDirectory))
            return [];
        var packNames = PackNames();
        return new DirectoryInfo(ModsDirectory).EnumerateFiles("*.jar", SearchOption.TopDirectoryOnly)
            .Where(file => !packNames.Contains(file.Name))
            .Select(file => new CustomMod(file.Name, file.Length))
            .OrderBy(mod => mod.Name, StringComparer.OrdinalIgnoreCase)
            .ToList();
    }

    /// <summary>Copies jars into mods/. A custom mod with the same file name is replaced; a pack mod never is.</summary>
    public CustomModAddResult Add(IEnumerable<string> sourcePaths)
    {
        RequireReady();
        Directory.CreateDirectory(ModsDirectory);
        var packNames = PackNames();
        var radianteInstalled = ShaderConflictGuard.HasRadianteInstalled(ModsDirectory);
        var seenBatch = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var added = new List<string>();
        var problems = new List<string>();
        foreach (var source in sourcePaths)
        {
            if (string.IsNullOrWhiteSpace(source))
            {
                problems.Add("An empty file path cannot be added.");
                continue;
            }
            var name = Path.GetFileName(source);
            if (!PackSyncService.IsPlainJarName(name))
                problems.Add($"{name} is not a mod file (.jar).");
            else if (Directory.Exists(source))
                problems.Add($"{name} is a folder, not a mod file.");
            else if (!File.Exists(source))
                problems.Add($"{name} could not be found.");
            else if (packNames.Contains(name))
                problems.Add($"{name} is already part of the pack.");
            else if (DeprecatedModCleanup.IsDeprecatedModJar(name))
                problems.Add($"{name} has been removed from the pack and cannot be added.");
            else if (radianteInstalled && ShaderConflictGuard.IsIrisJar(name))
                problems.Add($"{name} conflicts with Radiante (RTX) which is already installed.");
            else if (!seenBatch.Add(name))
                problems.Add($"{name} was selected more than once.");
            else if (CopyJar(source, Path.Combine(ModsDirectory, name)) is { } problem)
                problems.Add(problem);
            else
            {
                added.Add(name);
                if (ShaderConflictGuard.IsRadianteJar(name))
                {
                    radianteInstalled = true;
                    foreach (var movedIris in ShaderConflictGuard.MoveConflictingIrisToBackup(ModsDirectory))
                    {
                        if (added.RemoveAll(a => string.Equals(a, movedIris, StringComparison.OrdinalIgnoreCase)) > 0)
                            problems.Add($"{movedIris} conflicts with Radiante (RTX) which was added in the same batch.");
                    }
                }
            }
        }
        return new CustomModAddResult(added, problems);
    }

    /// <summary>Deletes a custom mod's jar. Throws with a message for the player when it cannot.</summary>
    public void Remove(string name)
    {
        RequireReady();
        if (!PackSyncService.IsPlainJarName(name) || PackNames().Contains(name))
            throw new InvalidOperationException($"{name} is part of the pack and cannot be removed here.");
        var path = Path.Combine(ModsDirectory, name);
        try
        {
            ClearReadOnlyIfPresent(path);
            File.Delete(path);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            throw new InvalidOperationException($"{name} could not be removed. Close the game and try again.", exception);
        }
    }

    private HashSet<string> PackNames()
    {
        var names = PackSyncService.LoadPackJarNames(_gameDirectory);
        names.UnionWith(_remoteNames());
        return names;
    }

    private void RequireReady()
    {
        if (!IsReady)
            throw new InvalidOperationException("The pack is not installed yet. Press Play or Repair files first.");
    }

    /// <summary>Copies through a temporary name, so a failed copy never leaves a broken jar. Null when it worked.</summary>
    private static string? CopyJar(string source, string destination)
    {
        var name = Path.GetFileName(destination);
        var part = destination + ".part";
        try
        {
            using (var zip = ZipFile.OpenRead(source))
            {
                if (zip.Entries.Count == 0)
                    return $"{name} is empty.";
            }
            if (string.Equals(Path.GetFullPath(source), Path.GetFullPath(destination), StringComparison.OrdinalIgnoreCase))
                return null; // picked from the mods folder itself
            File.Copy(source, part, overwrite: true);
            File.SetAttributes(part, FileAttributes.Normal); // a read-only download would refuse to be removed later
            ClearReadOnlyIfPresent(destination);
            File.Move(part, destination, overwrite: true);
            return null;
        }
        catch (InvalidDataException)
        {
            return $"{name} is damaged or not a mod file.";
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            return $"{name} could not be added: {exception.Message}";
        }
        finally
        {
            try
            {
                File.Delete(part);
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
            }
        }
    }

    private static void ClearReadOnlyIfPresent(string path)
    {
        try
        {
            if (!File.Exists(path))
                return;
            var attrs = File.GetAttributes(path);
            if (!attrs.HasFlag(FileAttributes.ReparsePoint) && attrs.HasFlag(FileAttributes.ReadOnly))
                File.SetAttributes(path, attrs & ~FileAttributes.ReadOnly);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }
}
