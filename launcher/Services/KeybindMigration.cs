using System.IO;
using System.Text;
using System.Text.Json;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Moves an existing <c>options.txt</c> to the pack's current keybinds, but only for players who never changed a key.
///
/// <para>
/// Default Options sets a key only once, so players with an older install keep the old layout. This migration reads the
/// layouts that earlier releases shipped (<c>released_keybinds.json</c>) and acts only when every key in
/// <c>options.txt</c> still has the value one of those releases gave it. One changed key is enough to leave the whole
/// file alone. <c>scripts/keybinds.py</c> writes both data files and has the same rule in <c>untouched()</c>.
/// </para>
/// </summary>
public static class KeybindMigration
{
    /// <summary>Raise this when a release ships a new layout.</summary>
    public const int CurrentVersion = 1;

    /// <summary>Raise this when adding a targeted one-time conflict resolver for upgraded players.</summary>
    public const int CurrentClashMigrationVersion = 1;

    public const string DefaultsRelativePath = "config/defaultoptions/keybindings.txt";
    public const string ReleasedRelativePath = "config/defaultoptions/released_keybinds.json";

    private const string KeyPrefix = "key_";
    private const string IrisToggleShadersKey = "iris.keybind.toggleShaders";
    private const string SkyAestheticsOpenEditorKey = "key.sky_aesthetics.open_editor";
    private const string LegacyConflictKey = "key.keyboard.k";
    private const string DefaultIrisToggleShadersValue = "key.keyboard.f8";
    private const string UnboundKeyValue = "key.keyboard.unknown";

    /// <summary>
    /// Returns <paramref name="optionsText"/> with the keys of <paramref name="defaultsText"/>, or the same text when the
    /// player changed any key. All other lines and the line endings stay as they are.
    /// </summary>
    public static (string Content, bool Changed) MigrateContent(string optionsText, string defaultsText, string releasedJson)
    {
        ArgumentNullException.ThrowIfNull(optionsText);
        ArgumentNullException.ThrowIfNull(defaultsText);
        ArgumentNullException.ThrowIfNull(releasedJson);

        using var released = JsonDocument.Parse(releasedJson);
        if (!IsUntouched(ReadKeys(optionsText), released.RootElement))
            return (optionsText, false);

        var defaults = ReadKeys(defaultsText);
        var builder = new StringBuilder(optionsText.Length + 1024);
        var changed = false;
        for (var index = 0; index < optionsText.Length;)
        {
            var newline = optionsText.IndexOf('\n', index);
            var end = newline < 0 ? optionsText.Length : newline + 1;
            var line = optionsText[index..end];
            var body = line.TrimEnd('\r', '\n');
            if (TryReadKey(body, out var name, out var value) &&
                defaults.TryGetValue(name, out var wanted) && !string.Equals(value, wanted, StringComparison.Ordinal))
            {
                builder.Append(KeyPrefix).Append(name).Append(':').Append(wanted).Append(line, body.Length, line.Length - body.Length);
                changed = true;
            }
            else
            {
                builder.Append(line);
            }
            index = end;
        }
        return changed ? (builder.ToString(), true) : (optionsText, false);
    }

    /// <summary>
    /// Migrates the <c>options.txt</c> of <paramref name="gameDirectory"/>. Returns <c>true</c> when this version is dealt
    /// with (moved, left alone because the player has their own keys, or a fresh install that Default Options sets up),
    /// and <c>false</c> when it should be tried again on the next sync (pack files missing or a locked file).
    /// </summary>
    public static bool MigrateGame(string gameDirectory)
    {
        var defaultsPath = Path.Combine(gameDirectory, DefaultsRelativePath);
        var releasedPath = Path.Combine(gameDirectory, ReleasedRelativePath);
        if (!File.Exists(defaultsPath) || !File.Exists(releasedPath))
            return false;

        var optionsPath = Path.Combine(gameDirectory, "options.txt");
        try
        {
            if (!File.Exists(optionsPath) || File.GetAttributes(optionsPath).HasFlag(FileAttributes.ReparsePoint))
                return true;

            var (updated, changed) = MigrateContent(
                File.ReadAllText(optionsPath), File.ReadAllText(defaultsPath), File.ReadAllText(releasedPath));
            if (!changed)
                return true;

            var temporary = optionsPath + ".tmp";
            try
            {
                File.WriteAllText(temporary, updated, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
                File.Move(temporary, optionsPath, overwrite: true);
                return true;
            }
            finally
            {
                File.Delete(temporary);
            }
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException or JsonException)
        {
            // Never fail pack sync over keybinds: the player's file is still as it was.
            return false;
        }
    }

    /// <summary>
    /// Targeted, one-time clash resolver for upgraded <c>options.txt</c> files that skipped full-layout
    /// migration (for example because the player customized another key or already carried
    /// <c>KeybindMigrationVersion=1</c> from an earlier install): resolves the legacy <c>K</c> collision where
    /// Iris (<c>iris.keybind.toggleShaders</c>) and/or SkyAesthetics (<c>key.sky_aesthetics.open_editor</c>)
    /// still hold their old <c>key.keyboard.k</c> mod defaults alongside another <c>K</c> bind (such as
    /// Pufferfish's Skills). Never touches intentional solo binds or moves onto an already-occupied key.
    /// </summary>
    public static (string Content, bool Changed) MigrateKnownClashesContent(string optionsText, string? defaultsText = null)
    {
        ArgumentNullException.ThrowIfNull(optionsText);

        var options = ReadKeys(optionsText);
        if (options.Count == 0)
            return (optionsText, false);

        var defaults = string.IsNullOrEmpty(defaultsText) ? null : ReadKeys(defaultsText);
        var desiredIris = defaults is not null && defaults.TryGetValue(IrisToggleShadersKey, out var defIris)
            ? defIris
            : DefaultIrisToggleShadersValue;
        var desiredSky = defaults is not null && defaults.TryGetValue(SkyAestheticsOpenEditorKey, out var defSky)
            ? defSky
            : UnboundKeyValue;

        var keysOnK = 0;
        var targetIrisOccupied = false;
        foreach (var (name, value) in options)
        {
            if (string.Equals(value, LegacyConflictKey, StringComparison.Ordinal))
                keysOnK++;
            if (!string.Equals(name, IrisToggleShadersKey, StringComparison.Ordinal) &&
                string.Equals(value, desiredIris, StringComparison.Ordinal))
                targetIrisOccupied = true;
        }

        // Only resolve when K is genuinely colliding with at least one other binding in options.txt.
        if (keysOnK < 2)
            return (optionsText, false);

        var remaps = new Dictionary<string, string>(2, StringComparer.Ordinal);
        if (options.TryGetValue(IrisToggleShadersKey, out var irisValue) &&
            string.Equals(irisValue, LegacyConflictKey, StringComparison.Ordinal) &&
            !string.Equals(desiredIris, LegacyConflictKey, StringComparison.Ordinal) &&
            !targetIrisOccupied)
        {
            remaps[IrisToggleShadersKey] = desiredIris;
        }

        if (options.TryGetValue(SkyAestheticsOpenEditorKey, out var skyValue) &&
            string.Equals(skyValue, LegacyConflictKey, StringComparison.Ordinal) &&
            string.Equals(desiredSky, UnboundKeyValue, StringComparison.Ordinal))
        {
            remaps[SkyAestheticsOpenEditorKey] = desiredSky;
        }

        if (remaps.Count == 0)
            return (optionsText, false);

        var builder = new StringBuilder(optionsText.Length + 64);
        var changed = false;
        for (var index = 0; index < optionsText.Length;)
        {
            var newline = optionsText.IndexOf('\n', index);
            var end = newline < 0 ? optionsText.Length : newline + 1;
            var line = optionsText[index..end];
            var body = line.TrimEnd('\r', '\n');
            if (TryReadKey(body, out var name, out var value) &&
                remaps.TryGetValue(name, out var wanted) &&
                !string.Equals(value, wanted, StringComparison.Ordinal))
            {
                builder.Append(KeyPrefix).Append(name).Append(':').Append(wanted).Append(line, body.Length, line.Length - body.Length);
                changed = true;
            }
            else
            {
                builder.Append(line);
            }
            index = end;
        }
        return changed ? (builder.ToString(), true) : (optionsText, false);
    }

    /// <summary>
    /// Resolves known legacy keybind clashes in <c>options.txt</c> of <paramref name="gameDirectory"/>.
    /// Returns <c>true</c> when handled (updated, already clash-free, or fresh install without <c>options.txt</c>),
    /// and <c>false</c> when it should be retried on the next sync (for example if the file was transiently locked).
    /// </summary>
    public static bool MigrateKnownClashes(string gameDirectory)
    {
        if (string.IsNullOrWhiteSpace(gameDirectory))
            return false;

        var optionsPath = Path.Combine(gameDirectory, "options.txt");
        try
        {
            if (!File.Exists(optionsPath) || File.GetAttributes(optionsPath).HasFlag(FileAttributes.ReparsePoint))
                return true;

            var defaultsPath = Path.Combine(gameDirectory, DefaultsRelativePath);
            var defaultsText = File.Exists(defaultsPath) ? File.ReadAllText(defaultsPath) : null;
            var (updated, changed) = MigrateKnownClashesContent(File.ReadAllText(optionsPath), defaultsText);
            if (!changed)
                return true;

            var temporary = $"{optionsPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
            try
            {
                File.WriteAllText(temporary, updated, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
                ClearReadOnlyIfPresent(optionsPath);
                File.Move(temporary, optionsPath, overwrite: true);
                return true;
            }
            finally
            {
                try
                {
                    if (File.Exists(temporary))
                        File.Delete(temporary);
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                }
            }
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    private static void ClearReadOnlyIfPresent(string path)
    {
        try
        {
            var attrs = File.GetAttributes(path);
            if (!attrs.HasFlag(FileAttributes.ReparsePoint) && attrs.HasFlag(FileAttributes.ReadOnly))
                File.SetAttributes(path, attrs & ~FileAttributes.ReadOnly);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException or FileNotFoundException)
        {
        }
    }

    private static bool IsUntouched(Dictionary<string, string> options, JsonElement released)
    {
        var keys = released.GetProperty("keys");
        var mine = new List<(string Value, JsonElement Entry)>(options.Count);
        foreach (var (name, value) in options)
        {
            if (keys.TryGetProperty(name, out var entry))
                mine.Add((value, entry));
        }
        if (mine.Count == 0)
            return false;

        var releases = released.GetProperty("releases").GetArrayLength();
        for (var release = 0; release < releases; release++)
        {
            if (mine.TrueForAll(key => Fits(key.Value, key.Entry, release)))
                return true;
        }
        return false;
    }

    /// <summary>
    /// Whether <paramref name="release"/> gave a key this value. Only the key of a mod that joined later ("late") may
    /// have the value of a later release; for any other key that counts as the player's choice.
    /// </summary>
    private static bool Fits(string value, JsonElement entry, int release)
    {
        var pack = entry.GetProperty("pack");
        var last = entry.TryGetProperty("late", out var late) && late.GetBoolean() ? pack.GetArrayLength() - 1 : release;
        for (var i = release; i <= last; i++)
        {
            if (pack[i].ValueKind != JsonValueKind.Null)
            {
                if (pack[i].ValueEquals(value))
                    return true;
                continue;
            }
            foreach (var modDefault in entry.GetProperty("mod").EnumerateArray())
            {
                if (modDefault.ValueEquals(value))
                    return true;
            }
        }
        return false;
    }

    private static Dictionary<string, string> ReadKeys(string text)
    {
        var keys = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var line in text.Split('\n'))
        {
            if (TryReadKey(line.TrimEnd('\r'), out var name, out var value))
                keys[name] = value;
        }
        return keys;
    }

    private static bool TryReadKey(string line, out string name, out string value)
    {
        name = value = "";
        if (!line.StartsWith(KeyPrefix, StringComparison.Ordinal))
            return false;
        var colon = line.IndexOf(':');
        if (colon < 0)
            return false;
        name = line[KeyPrefix.Length..colon];
        value = line[(colon + 1)..];
        return true;
    }
}
