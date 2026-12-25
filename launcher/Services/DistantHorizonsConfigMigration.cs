using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Performs an idempotent, targeted migration on existing <c>config/DistantHorizons.toml</c> files.
///
/// <para>
/// <see cref="UserSettingsGuard"/> protects <c>config/DistantHorizons.toml</c> from being overwritten on
/// pack updates so players keep their personal quality, shader, fog, SSAO, and thread preferences.
/// This migration updates only broken multiplayer streaming limits and runaway/debug overrides that
/// degrade Distant Horizons rendering or clamp server transfers via <c>SessionConfig</c>.
/// </para>
/// </summary>
public static class DistantHorizonsConfigMigration
{
    public const int MinMaxGenerationRequestDistance = 384;
    public const int MinMaxSyncOnLoadRequestDistance = 1024;
    public const int MinSyncOnLoadRateLimit = 48;
    public const int MinGenerationRequestRateLimit = 20;
    public const int MinPlayerBandwidthLimit = 8000;
    public const int MinRealTimeUpdateDistanceRadiusInChunks = 64;
    public const int MaxLodChunkRenderDistanceRadius = 512;
    public const int ClampedLodChunkRenderDistanceRadius = 384;

    private const string ServerSection = "server";
    private const string QualitySection = "client.advanced.graphics.quality";
    private const string DebugWireframeSection = "client.advanced.debugging.debugWireframe";

    private static readonly Regex TableHeaderPattern = new(
        @"^\s*\[\s*([^\[\]]+?)\s*\](?:\s*#.*)?$",
        RegexOptions.Compiled);

    private static readonly Regex KeyValuePattern = new(
        @"^(\s*)([A-Za-z0-9_-]+)(\s*=\s*)([^#\r\n]*?)(\s*(?:#.*)?)$",
        RegexOptions.Compiled);

    /// <summary>
    /// Applies the targeted migration to <paramref name="tomlText"/> and returns the updated content
    /// alongside whether any line changed. Line endings and comments are preserved verbatim.
    /// </summary>
    public static (string Content, bool Changed) MigrateContent(string tomlText)
    {
        ArgumentNullException.ThrowIfNull(tomlText);

        var currentSection = "";
        var changed = false;
        var builder = new StringBuilder(tomlText.Length);

        var index = 0;
        while (index < tomlText.Length)
        {
            var lineEnd = tomlText.IndexOf('\n', index);
            string line;
            string newline;
            if (lineEnd < 0)
            {
                line = tomlText[index..];
                newline = "";
                index = tomlText.Length;
            }
            else if (lineEnd > index && tomlText[lineEnd - 1] == '\r')
            {
                line = tomlText[index..(lineEnd - 1)];
                newline = "\r\n";
                index = lineEnd + 1;
            }
            else
            {
                line = tomlText[index..lineEnd];
                newline = "\n";
                index = lineEnd + 1;
            }

            var updated = ProcessLine(line, ref currentSection, out var lineChanged);
            if (lineChanged)
                changed = true;
            builder.Append(updated);
            builder.Append(newline);
        }

        return (builder.ToString(), changed);
    }

    /// <summary>
    /// Migrates an existing <c>config/DistantHorizons.toml</c> on disk in place, atomically rewriting
    /// the file only when at least one targeted key changes. Returns <c>true</c> if the file was updated.
    /// </summary>
    public static bool MigrateFile(string dhPath)
    {
        if (string.IsNullOrWhiteSpace(dhPath) || !File.Exists(dhPath))
            return false;

        try
        {
            if (File.GetAttributes(dhPath).HasFlag(FileAttributes.ReparsePoint))
                return false;

            var original = File.ReadAllText(dhPath);
            var (updated, changed) = MigrateContent(original);
            if (!changed)
                return false;

            var temporary = dhPath + ".tmp";
            try
            {
                File.WriteAllText(temporary, updated, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
                File.Move(temporary, dhPath, overwrite: true);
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
            // Never fail pack sync over an optional config migration.
            return false;
        }
    }

    private static string ProcessLine(string line, ref string currentSection, out bool changed)
    {
        changed = false;
        var trimmed = line.TrimStart();
        if (trimmed.Length == 0 || trimmed[0] == '#')
            return line;

        var headerMatch = TableHeaderPattern.Match(line);
        if (headerMatch.Success)
        {
            currentSection = headerMatch.Groups[1].Value.Trim();
            return line;
        }

        var kvMatch = KeyValuePattern.Match(line);
        if (!kvMatch.Success)
            return line;

        var key = kvMatch.Groups[2].Value;
        var rawValue = kvMatch.Groups[4].Value.Trim();
        var replacement = ComputeReplacement(currentSection, key, rawValue);
        if (replacement is null)
            return line;

        changed = true;
        return string.Concat(
            kvMatch.Groups[1].Value,
            key,
            kvMatch.Groups[3].Value,
            replacement,
            kvMatch.Groups[5].Value);
    }

    private static string? ComputeReplacement(string section, string key, string rawValue)
    {
        if (string.Equals(section, ServerSection, StringComparison.Ordinal))
        {
            if (string.Equals(key, "enableAdaptiveTransferSpeed", StringComparison.Ordinal))
                return string.Equals(rawValue, "true", StringComparison.Ordinal) ? "false" : null;

            // Distant Horizons SessionConfig treats 0 as unlimited for bandwidth/rate/distance caps;
            // preserve explicit 0 and only raise low positive values.
            return key switch
            {
                "maxGenerationRequestDistance" => RaisePositiveInt(rawValue, MinMaxGenerationRequestDistance),
                "maxSyncOnLoadRequestDistance" => RaisePositiveInt(rawValue, MinMaxSyncOnLoadRequestDistance),
                "syncOnLoadRateLimit" => RaisePositiveInt(rawValue, MinSyncOnLoadRateLimit),
                "generationRequestRateLimit" => RaisePositiveInt(rawValue, MinGenerationRequestRateLimit),
                "playerBandwidthLimit" => RaisePositiveInt(rawValue, MinPlayerBandwidthLimit),
                "realTimeUpdateDistanceRadiusInChunks" => RaisePositiveInt(rawValue, MinRealTimeUpdateDistanceRadiusInChunks),
                _ => null,
            };
        }

        if (string.Equals(section, QualitySection, StringComparison.Ordinal) &&
            string.Equals(key, "lodChunkRenderDistanceRadius", StringComparison.Ordinal))
        {
            return ClampIntAbove(rawValue, MaxLodChunkRenderDistanceRadius, ClampedLodChunkRenderDistanceRadius);
        }

        if (string.Equals(section, DebugWireframeSection, StringComparison.Ordinal) &&
            string.Equals(key, "enableRendering", StringComparison.Ordinal))
        {
            return string.Equals(rawValue, "true", StringComparison.Ordinal) ? "false" : null;
        }

        return null;
    }

    private static string? RaisePositiveInt(string rawValue, int minimum)
    {
        if (!int.TryParse(rawValue, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value))
            return null;
        return value > 0 && value < minimum ? minimum.ToString(CultureInfo.InvariantCulture) : null;
    }

    private static string? ClampIntAbove(string rawValue, int maximum, int clampedValue)
    {
        if (!int.TryParse(rawValue, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value))
            return null;
        return value > maximum ? clampedValue.ToString(CultureInfo.InvariantCulture) : null;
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
