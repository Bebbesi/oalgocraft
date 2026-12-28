using System.IO;
using System.Text;
using System.Text.Json;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Performs an idempotent, non-destructive migration on existing <c>options.txt</c> files.
///
/// <para>
/// <see cref="UserSettingsGuard"/> protects <c>options.txt</c> from being overwritten on pack updates so
/// players keep their video settings, language, audio volumes, and keybinds. On Minecraft 26.4,
/// <c>graphicsMode</c> was removed in favor of <c>cutoutLeaves</c> and older/minimal installs can end up
/// with <c>resourcePacks:[]</c> (missing bundled <c>Better-Leaves</c> and <c>OalgoCraft-UI</c>).
/// This migration enables only missing bundled packs while keeping user packs and all other lines intact.
/// </para>
/// </summary>
public static class OptionsTxtMigration
{
    public const int CurrentVersion = 1;

    public const string BetterLeavesFolderName = "Better-Leaves";
    public const string OalgoCraftUiFolderName = "OalgoCraft-UI";
    public const string BetterLeavesPackId = "file/" + BetterLeavesFolderName;
    public const string OalgoCraftUiPackId = "file/" + OalgoCraftUiFolderName;
    public const string DefaultVanillaPackId = "vanilla";
    public const string DefaultModResourcesPackId = "mod_resources";

    private const string ResourcePacksKey = "resourcePacks:";
    private const string CutoutLeavesKey = "cutoutLeaves:";

    public static readonly IReadOnlyList<string> DefaultPackIds =
    [
        BetterLeavesPackId,
        OalgoCraftUiPackId
    ];

    /// <summary>
    /// Returns the Minecraft <c>file/...</c> resource pack IDs for bundled packs that actually exist
    /// inside <c>&lt;gameDirectory&gt;/resourcepacks</c> (as either a folder or a <c>.zip</c> archive).
    /// </summary>
    public static IReadOnlyList<string> GetAvailablePackIds(string gameDirectory)
    {
        if (string.IsNullOrWhiteSpace(gameDirectory))
            return [];

        var rpDir = Path.Combine(gameDirectory, "resourcepacks");
        if (!Directory.Exists(rpDir))
            return [];

        var available = new List<string>(2);
        foreach (var folderName in new[] { BetterLeavesFolderName, OalgoCraftUiFolderName })
        {
            if (Directory.Exists(Path.Combine(rpDir, folderName)))
                available.Add("file/" + folderName);
            else if (File.Exists(Path.Combine(rpDir, folderName + ".zip")))
                available.Add("file/" + folderName + ".zip");
        }
        return available;
    }

    /// <summary>
    /// Migrates <paramref name="optionsText"/> using <see cref="DefaultPackIds"/>.
    /// </summary>
    public static (string Content, bool Changed) MigrateContent(string optionsText) =>
        MigrateContent(optionsText, DefaultPackIds);

    /// <summary>
    /// Applies the targeted migration to <paramref name="optionsText"/> and returns the updated content
    /// alongside whether any line changed. Unrelated lines (including keybinds) and line endings are preserved.
    /// </summary>
    public static (string Content, bool Changed) MigrateContent(string optionsText, IReadOnlyList<string> requiredPackIds)
    {
        ArgumentNullException.ThrowIfNull(optionsText);
        ArgumentNullException.ThrowIfNull(requiredPackIds);

        var lines = new List<(string Text, string Newline)>();
        var dominantNewline = optionsText.Contains("\r\n", StringComparison.Ordinal) ? "\r\n" : "\n";

        var index = 0;
        while (index < optionsText.Length)
        {
            var lineEnd = optionsText.IndexOf('\n', index);
            if (lineEnd < 0)
            {
                lines.Add((optionsText[index..], ""));
                index = optionsText.Length;
            }
            else if (lineEnd > index && optionsText[lineEnd - 1] == '\r')
            {
                lines.Add((optionsText[index..(lineEnd - 1)], "\r\n"));
                index = lineEnd + 1;
            }
            else
            {
                lines.Add((optionsText[index..lineEnd], "\n"));
                index = lineEnd + 1;
            }
        }

        var changed = false;
        var sawResourcePacks = false;
        var sawCutoutLeaves = false;

        for (var i = 0; i < lines.Count; i++)
        {
            var (text, newline) = lines[i];
            if (text.StartsWith(ResourcePacksKey, StringComparison.Ordinal))
            {
                sawResourcePacks = true;
                if (requiredPackIds.Count > 0 && TryMigrateResourcePacksLine(text[ResourcePacksKey.Length..], requiredPackIds, out var updatedJson))
                {
                    lines[i] = (ResourcePacksKey + updatedJson, newline);
                    changed = true;
                }
            }
            else if (text.StartsWith(CutoutLeavesKey, StringComparison.Ordinal))
            {
                sawCutoutLeaves = true;
                var value = text[CutoutLeavesKey.Length..].Trim();
                if (!string.Equals(value, "true", StringComparison.Ordinal))
                {
                    lines[i] = (CutoutLeavesKey + "true", newline);
                    changed = true;
                }
            }
        }

        var toAppend = new List<string>(2);
        if (!sawResourcePacks && requiredPackIds.Count > 0)
        {
            var defaults = BuildDefaultPackList(requiredPackIds);
            toAppend.Add(ResourcePacksKey + JsonSerializer.Serialize(defaults));
        }
        if (!sawCutoutLeaves)
            toAppend.Add(CutoutLeavesKey + "true");

        if (toAppend.Count > 0)
        {
            if (lines.Count > 0 && lines[^1].Newline.Length == 0)
                lines[^1] = (lines[^1].Text, dominantNewline);

            foreach (var entry in toAppend)
                lines.Add((entry, dominantNewline));

            changed = true;
        }

        if (!changed)
            return (optionsText, false);

        var builder = new StringBuilder(optionsText.Length + 96);
        foreach (var (text, newline) in lines)
        {
            builder.Append(text);
            builder.Append(newline);
        }
        return (builder.ToString(), true);
    }

    /// <summary>
    /// Migrates an existing <c>options.txt</c> on disk in place, atomically rewriting the file only when
    /// at least one targeted key changes. Returns <c>true</c> if the file was modified.
    /// </summary>
    public static bool MigrateFile(string optionsPath, IReadOnlyList<string>? requiredPackIds = null) =>
        MigrateFile(optionsPath, requiredPackIds, out _);

    /// <summary>
    /// Migrates an existing <c>options.txt</c> on disk in place, atomically rewriting the file only when
    /// at least one targeted key changes. Sets <paramref name="succeeded"/> to <c>true</c> when the file
    /// was read and either already compliant or rewritten cleanly (allowing callers to persist a one-time
    /// migration marker without skipping locked files).
    /// </summary>
    public static bool MigrateFile(string optionsPath, IReadOnlyList<string>? requiredPackIds, out bool succeeded)
    {
        succeeded = false;
        if (string.IsNullOrWhiteSpace(optionsPath) || !File.Exists(optionsPath))
            return false;

        try
        {
            if (File.GetAttributes(optionsPath).HasFlag(FileAttributes.ReparsePoint))
                return false;

            var original = File.ReadAllText(optionsPath);
            var (updated, changed) = MigrateContent(original, requiredPackIds ?? DefaultPackIds);
            if (!changed)
            {
                succeeded = true;
                return false;
            }

            var temporary = optionsPath + ".tmp";
            try
            {
                File.WriteAllText(temporary, updated, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
                File.Move(temporary, optionsPath, overwrite: true);
                succeeded = true;
                return true;
            }
            catch
            {
                TryDeleteTemp(temporary);
                throw;
            }
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            // Never fail pack sync over an optional options migration; retry on next sync.
            return false;
        }
    }

    private static List<string> BuildDefaultPackList(IReadOnlyList<string> requiredPackIds)
    {
        var packs = new List<string>(2 + requiredPackIds.Count)
        {
            DefaultVanillaPackId,
            DefaultModResourcesPackId
        };
        foreach (var id in requiredPackIds)
        {
            if (!packs.Contains(id, StringComparer.Ordinal))
                packs.Add(id);
        }
        return packs;
    }

    private static bool TryMigrateResourcePacksLine(string rawJson, IReadOnlyList<string> requiredPackIds, out string updatedJson)
    {
        updatedJson = rawJson;
        List<string>? packs;
        try
        {
            packs = JsonSerializer.Deserialize<List<string>>(rawJson.Trim());
        }
        catch (JsonException)
        {
            return false;
        }

        if (packs is null)
            return false;

        var changed = false;
        if (packs.Count == 0)
        {
            packs = BuildDefaultPackList(requiredPackIds);
            changed = true;
        }
        else
        {
            foreach (var packId in requiredPackIds)
            {
                if (packs.Contains(packId, StringComparer.Ordinal))
                    continue;

                var insertAt = FindInsertIndex(packs, packId);
                packs.Insert(insertAt, packId);
                changed = true;
            }
        }

        if (!changed)
            return false;

        updatedJson = JsonSerializer.Serialize(packs);
        return true;
    }

    private static int FindInsertIndex(List<string> packs, string packId)
    {
        if (IsPackVariant(packId, BetterLeavesFolderName))
        {
            var uiIndex = FindPackVariantIndex(packs, OalgoCraftUiFolderName);
            if (uiIndex >= 0)
                return uiIndex;
        }
        else if (IsPackVariant(packId, OalgoCraftUiFolderName))
        {
            var leavesIndex = FindPackVariantIndex(packs, BetterLeavesFolderName);
            if (leavesIndex >= 0)
                return leavesIndex + 1;
        }

        var modResourcesIndex = packs.IndexOf(DefaultModResourcesPackId);
        if (modResourcesIndex >= 0)
            return modResourcesIndex + 1;

        var vanillaIndex = packs.IndexOf(DefaultVanillaPackId);
        if (vanillaIndex >= 0)
            return vanillaIndex + 1;

        return packs.Count;
    }

    private static bool IsPackVariant(string packId, string folderName) =>
        string.Equals(packId, "file/" + folderName, StringComparison.Ordinal) ||
        string.Equals(packId, "file/" + folderName + ".zip", StringComparison.Ordinal);

    private static int FindPackVariantIndex(List<string> packs, string folderName)
    {
        for (var i = 0; i < packs.Count; i++)
        {
            if (IsPackVariant(packs[i], folderName))
                return i;
        }
        return -1;
    }

    private static void TryDeleteTemp(string path)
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
}
