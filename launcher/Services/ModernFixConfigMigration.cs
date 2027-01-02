using System.IO;
using System.Text;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Performs an idempotent, targeted migration on existing <c>config/modernfix-mixins.properties</c> files.
///
/// <para>
/// Stale client installs from older pack releases can retain <c>mixin.perf.dynamic_resources=true</c>
/// (which triggers ~44,500+ <c>ModelBakery</c> / <c>ModelDiscovery</c> warnings per boot on MC 26.4),
/// obsolete MC 1.21 keys (<c>mixin.perf.deduplicate_climate_parameters</c>), or MC 26.4 NPE-prone flags
/// (<c>mixin.bugfix.chunk_deadlock=true</c>, <c>mixin.perf.release_protochunks=true</c>).
/// Even though <see cref="UserSettingsGuard"/> does not protect <c>modernfix-mixins.properties</c>,
/// running this migration during sync and pre-launch guarantees existing installs are reconciled even
/// when the pack release tag is unchanged or the launcher starts offline.
/// </para>
/// </summary>
public static class ModernFixConfigMigration
{
    public const string RelativePath = "config/modernfix-mixins.properties";

    private const string DynamicResourcesKey = "mixin.perf.dynamic_resources";
    private const string ChunkDeadlockKey = "mixin.bugfix.chunk_deadlock";
    private const string ReleaseProtochunksKey = "mixin.perf.release_protochunks";
    private const string ObsoleteDeduplicateClimateKey = "mixin.perf.deduplicate_climate_parameters";

    /// <summary>
    /// Applies the targeted ModernFix properties migration to <paramref name="propertiesText"/>, preserving
    /// comments, unrelated options, and line endings verbatim. Returns the original string instance when no
    /// changes are needed.
    /// </summary>
    public static (string Content, bool Changed) MigrateContent(string propertiesText)
    {
        ArgumentNullException.ThrowIfNull(propertiesText);

        var dominantNewline = propertiesText.Contains("\r\n", StringComparison.Ordinal) ? "\r\n" : "\n";
        ReadOnlySpan<char> text = propertiesText.AsSpan();
        StringBuilder? builder = null;
        var sawDynamicResources = false;
        var endsWithNewline = propertiesText.Length == 0 || propertiesText[^1] == '\n';

        var index = 0;
        while (index < text.Length)
        {
            var lineStart = index;
            var relativeEnd = text[index..].IndexOf('\n');
            ReadOnlySpan<char> line;
            ReadOnlySpan<char> newline;
            if (relativeEnd < 0)
            {
                line = text[index..];
                newline = ReadOnlySpan<char>.Empty;
                index = text.Length;
            }
            else
            {
                var lineEnd = index + relativeEnd;
                if (lineEnd > index && text[lineEnd - 1] == '\r')
                {
                    line = text[index..(lineEnd - 1)];
                    newline = "\r\n";
                }
                else
                {
                    line = text[index..lineEnd];
                    newline = "\n";
                }
                index = lineEnd + 1;
            }

            if (TryParsePropertyLine(line, out var keySpan, out var valueStart, out var valueSpan))
            {
                if (keySpan.Equals(ObsoleteDeduplicateClimateKey, StringComparison.Ordinal))
                {
                    builder ??= new StringBuilder(propertiesText.Length + 48).Append(text[..lineStart]);
                    continue;
                }

                if (keySpan.Equals(DynamicResourcesKey, StringComparison.Ordinal))
                {
                    sawDynamicResources = true;
                    if (!valueSpan.Equals("false", StringComparison.OrdinalIgnoreCase))
                    {
                        builder ??= new StringBuilder(propertiesText.Length + 48).Append(text[..lineStart]);
                        builder.Append(line[..valueStart]);
                        builder.Append("false");
                        builder.Append(newline);
                        continue;
                    }
                }
                else if (keySpan.Equals(ChunkDeadlockKey, StringComparison.Ordinal) ||
                         keySpan.Equals(ReleaseProtochunksKey, StringComparison.Ordinal))
                {
                    if (valueSpan.Equals("true", StringComparison.OrdinalIgnoreCase))
                    {
                        builder ??= new StringBuilder(propertiesText.Length + 48).Append(text[..lineStart]);
                        builder.Append(line[..valueStart]);
                        builder.Append("false");
                        builder.Append(newline);
                        continue;
                    }
                }
            }

            if (builder is not null)
            {
                builder.Append(line);
                builder.Append(newline);
            }
        }

        if (!sawDynamicResources)
        {
            builder ??= new StringBuilder(propertiesText.Length + 48).Append(propertiesText);
            if (builder.Length > 0 && !endsWithNewline && builder[^1] != '\n')
                builder.Append(dominantNewline);
            builder.Append(DynamicResourcesKey).Append("=false").Append(dominantNewline);
        }

        return builder is null ? (propertiesText, false) : (builder.ToString(), true);
    }

    /// <summary>
    /// Migrates an existing <c>config/modernfix-mixins.properties</c> on disk in place, atomically rewriting
    /// the file only when at least one targeted key changes. Returns <c>true</c> if the file was updated.
    /// </summary>
    public static bool MigrateFile(string propertiesPath)
    {
        if (string.IsNullOrWhiteSpace(propertiesPath))
            return false;

        try
        {
            if (!File.Exists(propertiesPath) || File.GetAttributes(propertiesPath).HasFlag(FileAttributes.ReparsePoint))
                return false;

            var original = File.ReadAllText(propertiesPath);
            var (updated, changed) = MigrateContent(original);
            if (!changed)
                return false;

            var temporary = $"{propertiesPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
            try
            {
                File.WriteAllText(temporary, updated, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
                ClearReadOnlyIfPresent(propertiesPath);
                File.Move(temporary, propertiesPath, overwrite: true);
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
            // Never fail pack sync or game launch over an optional config migration.
            return false;
        }
    }

    private static bool TryParsePropertyLine(
        ReadOnlySpan<char> line,
        out ReadOnlySpan<char> key,
        out int valueStart,
        out ReadOnlySpan<char> value)
    {
        key = ReadOnlySpan<char>.Empty;
        value = ReadOnlySpan<char>.Empty;
        valueStart = 0;

        var trimmedStart = line.TrimStart();
        if (trimmedStart.Length == 0 || trimmedStart[0] == '#' || trimmedStart[0] == '!')
            return false;

        var leadingWs = line.Length - trimmedStart.Length;
        var sepIdx = trimmedStart.IndexOfAny('=', ':');
        if (sepIdx <= 0)
            return false;

        key = trimmedStart[..sepIdx].TrimEnd();
        if (key.Length == 0)
            return false;

        var afterSep = trimmedStart[(sepIdx + 1)..];
        var wsAfterSep = afterSep.Length - afterSep.TrimStart().Length;
        valueStart = leadingWs + sepIdx + 1 + wsAfterSep;
        value = afterSep.Trim();
        return true;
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
