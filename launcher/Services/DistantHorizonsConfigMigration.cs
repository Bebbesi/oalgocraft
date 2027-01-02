using System.Globalization;
using System.IO;
using System.Text;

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
    public const int MinGlobalBandwidthLimit = 8000;
    public const int MinRealTimeUpdateDistanceRadiusInChunks = 64;
    public const int MaxLodChunkRenderDistanceRadius = 512;
    public const int ClampedLodChunkRenderDistanceRadius = 384;
    public const int LowHeapMemoryThresholdGb = 6;
    public const int LowHeapMaxLodChunkRenderDistanceRadius = 128;
    public const int LowHeapMaxNumberOfThreads = 2;
    public const double LowHeapMaxThreadRunTimeRatio = 0.35;

    private const string ServerSection = "server";
    private const string QualitySection = "client.advanced.graphics.quality";
    private const string AutoUpdaterSection = "client.advanced.autoUpdater";
    private const string DebugWireframeSection = "client.advanced.debugging.debugWireframe";
    private const string MultiThreadingSection = "common.multiThreading";
    private const string LoggingWarningSection = "common.logging.warning";

    /// <summary>
    /// Applies the targeted migration to <paramref name="tomlText"/> in a single allocation-free scan
    /// when nothing changes, allocating a <see cref="StringBuilder"/> only on the first modified line.
    /// Line endings and comments are preserved verbatim.
    /// </summary>
    public static (string Content, bool Changed) MigrateContent(string tomlText) =>
        MigrateContent(tomlText, configuredMemoryGb: 0);

    /// <summary>
    /// Applies the targeted migration to <paramref name="tomlText"/>. When <paramref name="configuredMemoryGb"/>
    /// is in <c>1..LowHeapMemoryThresholdGb</c> (up to 6 GB), also caps Distant Horizons LOD radius, quality,
    /// and thread pressure to prevent <c>PhantomArrayListPool: Insufficient memory detected</c> hitches under
    /// Iris / Bliss-Vulkan shaders.
    /// </summary>
    public static (string Content, bool Changed) MigrateContent(string tomlText, int configuredMemoryGb)
    {
        ArgumentNullException.ThrowIfNull(tomlText);

        var applyLowHeapGuard = configuredMemoryGb is > 0 and <= LowHeapMemoryThresholdGb;
        ReadOnlySpan<char> text = tomlText.AsSpan();
        ReadOnlySpan<char> currentSection = ReadOnlySpan<char>.Empty;
        StringBuilder? builder = null;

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

            if (TryProcessLine(line, ref currentSection, applyLowHeapGuard, out var valueStart, out var valueEnd, out var replacement))
            {
                builder ??= new StringBuilder(tomlText.Length + 16).Append(text[..lineStart]);
                builder.Append(line[..valueStart]);
                builder.Append(replacement);
                builder.Append(line[valueEnd..]);
                builder.Append(newline);
            }
            else if (builder is not null)
            {
                builder.Append(line);
                builder.Append(newline);
            }
        }

        return builder is null ? (tomlText, false) : (builder.ToString(), true);
    }

    /// <summary>
    /// Migrates an existing <c>config/DistantHorizons.toml</c> on disk in place, atomically rewriting
    /// the file only when at least one targeted key changes. Returns <c>true</c> if the file was updated.
    /// </summary>
    public static bool MigrateFile(string dhPath, int configuredMemoryGb = 0)
    {
        if (string.IsNullOrWhiteSpace(dhPath))
            return false;

        try
        {
            if (!File.Exists(dhPath) || File.GetAttributes(dhPath).HasFlag(FileAttributes.ReparsePoint))
                return false;

            var original = File.ReadAllText(dhPath);
            var (updated, changed) = MigrateContent(original, configuredMemoryGb);
            if (!changed)
                return false;

            var temporary = $"{dhPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
            try
            {
                File.WriteAllText(temporary, updated, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
                ClearReadOnlyIfPresent(dhPath);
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

    private static bool TryProcessLine(
        ReadOnlySpan<char> line,
        ref ReadOnlySpan<char> currentSection,
        bool applyLowHeapGuard,
        out int valueStart,
        out int valueEnd,
        out string replacement)
    {
        valueStart = 0;
        valueEnd = 0;
        replacement = "";

        var trimmedStart = line.TrimStart();
        if (trimmedStart.Length == 0 || trimmedStart[0] == '#')
            return false;

        if (trimmedStart[0] == '[')
        {
            var closeIdx = trimmedStart.IndexOf(']');
            if (closeIdx > 1)
            {
                var afterBracket = trimmedStart[(closeIdx + 1)..].TrimStart();
                if (afterBracket.Length == 0 || afterBracket[0] == '#')
                {
                    var sectionBody = trimmedStart[1..closeIdx].Trim();
                    if (sectionBody.Length > 0 && sectionBody.IndexOf('[') < 0)
                    {
                        currentSection = sectionBody;
                        return false;
                    }
                }
            }
        }

        var eqIdx = line.IndexOf('=');
        if (eqIdx <= 0)
            return false;

        var keySpan = line[..eqIdx].Trim();
        if (!IsValidTomlKey(keySpan))
            return false;

        var afterEq = line[(eqIdx + 1)..];
        var hashIdx = afterEq.IndexOf('#');
        var rawValueSlice = hashIdx >= 0 ? afterEq[..hashIdx] : afterEq;
        var leadingWs = rawValueSlice.Length - rawValueSlice.TrimStart().Length;
        var trimmedValue = rawValueSlice.Trim();

        var maybeReplacement = ComputeReplacement(currentSection, keySpan, trimmedValue, applyLowHeapGuard);
        if (maybeReplacement is null)
            return false;

        valueStart = eqIdx + 1 + leadingWs;
        valueEnd = valueStart + trimmedValue.Length;
        replacement = maybeReplacement;
        return true;
    }

    private static bool IsValidTomlKey(ReadOnlySpan<char> key)
    {
        if (key.Length == 0)
            return false;
        foreach (var c in key)
        {
            if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-'))
                return false;
        }
        return true;
    }

    private static string? ComputeReplacement(
        ReadOnlySpan<char> section,
        ReadOnlySpan<char> key,
        ReadOnlySpan<char> rawValue,
        bool applyLowHeapGuard)
    {
        if (section.Equals(ServerSection, StringComparison.Ordinal))
        {
            if (key.Equals("enableAdaptiveTransferSpeed", StringComparison.Ordinal))
                return rawValue.Equals("true", StringComparison.Ordinal) ? "false" : null;

            // Distant Horizons SessionConfig treats 0 as unlimited for bandwidth/rate/distance caps;
            // preserve explicit 0 and only raise low positive values.
            return key switch
            {
                "maxGenerationRequestDistance" => RaisePositiveInt(rawValue, MinMaxGenerationRequestDistance),
                "maxSyncOnLoadRequestDistance" => RaisePositiveInt(rawValue, MinMaxSyncOnLoadRequestDistance),
                "syncOnLoadRateLimit" => RaisePositiveInt(rawValue, MinSyncOnLoadRateLimit),
                "generationRequestRateLimit" => RaisePositiveInt(rawValue, MinGenerationRequestRateLimit),
                "playerBandwidthLimit" => RaisePositiveInt(rawValue, MinPlayerBandwidthLimit),
                "globalBandwidthLimit" => RaisePositiveInt(rawValue, MinGlobalBandwidthLimit),
                "realTimeUpdateDistanceRadiusInChunks" => RaisePositiveInt(rawValue, MinRealTimeUpdateDistanceRadiusInChunks),
                _ => null,
            };
        }

        if (section.Equals(QualitySection, StringComparison.Ordinal))
        {
            if (key.Equals("lodChunkRenderDistanceRadius", StringComparison.Ordinal))
            {
                return applyLowHeapGuard
                    ? ClampIntAbove(rawValue, LowHeapMaxLodChunkRenderDistanceRadius, LowHeapMaxLodChunkRenderDistanceRadius)
                    : ClampIntAbove(rawValue, MaxLodChunkRenderDistanceRadius, ClampedLodChunkRenderDistanceRadius);
            }

            if (applyLowHeapGuard)
            {
                if (key.Equals("horizontalQuality", StringComparison.Ordinal) ||
                    key.Equals("verticalQuality", StringComparison.Ordinal))
                {
                    if (rawValue.Equals("\"HIGH\"", StringComparison.OrdinalIgnoreCase) ||
                        rawValue.Equals("\"EXTREME\"", StringComparison.OrdinalIgnoreCase))
                        return "\"MEDIUM\"";
                }
                else if (key.Equals("maxHorizontalResolution", StringComparison.Ordinal) &&
                         rawValue.Equals("\"BLOCK\"", StringComparison.OrdinalIgnoreCase))
                {
                    return "\"TWO_BLOCKS\"";
                }
            }
        }

        if (applyLowHeapGuard && section.Equals(MultiThreadingSection, StringComparison.Ordinal))
        {
            if (key.Equals("numberOfThreads", StringComparison.Ordinal))
                return ClampIntAbove(rawValue, LowHeapMaxNumberOfThreads, LowHeapMaxNumberOfThreads);
            if (key.Equals("threadRunTimeRatio", StringComparison.Ordinal))
                return ClampDoubleAbove(rawValue, LowHeapMaxThreadRunTimeRatio, "0.35");
        }

        if (section.Equals(LoggingWarningSection, StringComparison.Ordinal) &&
            key.Equals("logGarbageCollectorWarning", StringComparison.Ordinal))
        {
            // OalgoCraft clients intentionally use G1GC; suppress DH's 6-line G1GC advisory every boot.
            return rawValue.Equals("true", StringComparison.Ordinal) ? "false" : null;
        }

        if (section.Equals(AutoUpdaterSection, StringComparison.Ordinal) &&
            (key.Equals("enableAutoUpdater", StringComparison.Ordinal) ||
             key.Equals("enableSilentUpdates", StringComparison.Ordinal)))
        {
            return rawValue.Equals("true", StringComparison.Ordinal) ? "false" : null;
        }

        if (section.Equals(DebugWireframeSection, StringComparison.Ordinal) &&
            key.Equals("enableRendering", StringComparison.Ordinal))
        {
            return rawValue.Equals("true", StringComparison.Ordinal) ? "false" : null;
        }

        return null;
    }

    private static string? ClampDoubleAbove(ReadOnlySpan<char> rawValue, double maximum, string clampedFormatted)
    {
        var quoted = rawValue.Length >= 2 && rawValue[0] == '"' && rawValue[^1] == '"';
        var inner = quoted ? rawValue[1..^1] : rawValue;
        if (!double.TryParse(inner, NumberStyles.Float, CultureInfo.InvariantCulture, out var value))
            return null;
        if (value <= maximum)
            return null;
        return quoted ? $"\"{clampedFormatted}\"" : clampedFormatted;
    }

    private static string? RaisePositiveInt(ReadOnlySpan<char> rawValue, int minimum)
    {
        if (!int.TryParse(rawValue, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value))
            return null;
        return value > 0 && value < minimum ? minimum.ToString(CultureInfo.InvariantCulture) : null;
    }

    private static string? ClampIntAbove(ReadOnlySpan<char> rawValue, int maximum, int clampedValue)
    {
        if (!int.TryParse(rawValue, NumberStyles.Integer, CultureInfo.InvariantCulture, out var value))
            return null;
        return value > maximum ? clampedValue.ToString(CultureInfo.InvariantCulture) : null;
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
