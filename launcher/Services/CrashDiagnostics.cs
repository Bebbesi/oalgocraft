using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace OalgoCraft.Launcher.Services;

public enum CrashCategory
{
    Unknown,
    JvmStartupFailure,
    OutOfMemory,
    VulkanOrGpuFailure,
    NativeCrash,
    ModOrMixinFailure
}

/// <summary>Structured summary produced after Minecraft exits with a non-zero exit code.</summary>
public sealed record CrashDiagnosis(
    CrashCategory Category,
    int ExitCode,
    string FormattedExitCode,
    string Headline,
    string Detail,
    string Hint,
    string? ReportPath = null)
{
    public string FormatTooltip()
    {
        var sb = new StringBuilder();
        sb.AppendLine(Headline);
        if (!string.IsNullOrWhiteSpace(Detail))
            sb.AppendLine(Detail);
        if (!string.IsNullOrWhiteSpace(Hint))
            sb.AppendLine("Suggestion: " + Hint);
        if (!string.IsNullOrWhiteSpace(ReportPath))
            sb.Append("Report: ").Append(ReportPath);
        return sb.ToString().TrimEnd();
    }
}

/// <summary>
/// Inspects bounded tails of <c>logs/oalgocraft-launcher.log</c>, recent <c>crash-reports/crash-*.txt</c>, and
/// <c>hs_err_pid*.log</c> files after an abnormal Minecraft exit to give the player an actionable cause instead of
/// only a raw exit code. Always opens files with <see cref="FileShare.ReadWrite"/> | <see cref="FileShare.Delete"/>
/// so it never contends with active log writers.
/// </summary>
public static class CrashDiagnostics
{
    internal const int MaxTailBytes = 64 * 1024;
    private static readonly TimeSpan SessionTimestampSlack = TimeSpan.FromSeconds(5);

    private static readonly Regex ProblematicFrameRegex = new(
        @"^#\s*Problematic frame:\s*\r?\n#\s*(.+)$",
        RegexOptions.Multiline | RegexOptions.Compiled);

    private static readonly Regex CrashDescriptionRegex = new(
        @"^\s*Description:\s*(.+)$",
        RegexOptions.Multiline | RegexOptions.Compiled);

    private static readonly Regex ExceptionLineRegex = new(
        @"(?:java\.lang\.(?:OutOfMemoryError|VerifyError|IllegalAccessError|NoSuchMethodError|NoSuchFieldError|ClassNotFoundException|NoClassDefFoundError)|org\.spongepowered\.asm\.mixin\.[^\s:]+|net\.neoforged\.fml\.ModLoadingException|Invalid maximum heap size|Unrecognized VM option|Improperly specified VM option|Could not create the Java Virtual Machine|Error occurred during initialization of VM|VK_ERROR_[A-Z0-9_]+|GLFW error[^\r\n]*|Failed to create Vulkan[^\r\n]*|EXCEPTION_ACCESS_VIOLATION|SIGSEGV)[^\r\n]*",
        RegexOptions.Compiled);

    public static string FormatExitCode(int exitCode)
    {
        if (exitCode >= 0)
            return exitCode.ToString(CultureInfo.InvariantCulture);

        var hex = unchecked((uint)exitCode);
        var label = hex switch
        {
            0xC0000005 => "ACCESS_VIOLATION",
            0xC0000409 => "STACK_BUFFER_OVERRUN",
            0xC00000FD => "STACK_OVERFLOW",
            0xC000013A => "CONTROL_C_EXIT",
            0xC000001D => "ILLEGAL_INSTRUCTION",
            0xC0000094 => "INTEGER_DIVIDE_BY_ZERO",
            0x80000003 => "BREAKPOINT",
            _ => null
        };
        return label is null ? $"0x{hex:X8}" : $"0x{hex:X8} ({label})";
    }

    public static CrashDiagnosis Analyze(string gameDirectory, int exitCode, DateTimeOffset? sessionStartUtc = null)
    {
        var formattedCode = FormatExitCode(exitCode);
        var logTail = ReadTailSafe(Path.Combine(gameDirectory, "logs", "oalgocraft-launcher.log"), MaxTailBytes);
        var minUtc = sessionStartUtc?.UtcDateTime - SessionTimestampSlack;

        var newestHsErr = FindNewestFile(gameDirectory, "hs_err_pid*.log", minUtc);
        var newestCrashReport = FindNewestFile(Path.Combine(gameDirectory, "crash-reports"), "crash-*.txt", minUtc);

        var hsErrHead = newestHsErr is not null ? ReadHeadSafe(newestHsErr, 8 * 1024) : "";
        var crashReportHead = newestCrashReport is not null ? ReadHeadSafe(newestCrashReport, 16 * 1024) : "";

        // 1. Out of Memory (check before generic JVM init failure because "insufficient memory" happens during VM init)
        if (ContainsAny(logTail,
                "java.lang.OutOfMemoryError",
                "There is insufficient memory for the Java Runtime Environment",
                "Could not reserve enough space for") ||
            ContainsAny(crashReportHead, "java.lang.OutOfMemoryError") ||
            ContainsAny(hsErrHead, "Out of Memory Error", "There is insufficient memory"))
        {
            var detail = FirstMatchingLine(logTail, "OutOfMemoryError", "insufficient memory", "Could not reserve enough space")
                         ?? FirstMatchingLine(crashReportHead, "OutOfMemoryError")
                         ?? FirstMatchingLine(hsErrHead, "Out of Memory Error", "insufficient memory")
                         ?? $"Java ran out of memory (exit {formattedCode}).";
            var reportPath = newestCrashReport ?? newestHsErr;
            return new CrashDiagnosis(
                CrashCategory.OutOfMemory,
                exitCode,
                formattedCode,
                $"Game ran out of memory (code {formattedCode}).",
                detail,
                "Close other apps, adjust the Memory slider, or enable Potato Mode on low-RAM PCs.",
                reportPath);
        }

        // 2. JVM startup / flag refusal
        if (ContainsAny(logTail,
                "Could not create the Java Virtual Machine",
                "Unrecognized VM option",
                "Improperly specified VM option",
                "Invalid maximum heap size",
                "Error occurred during initialization of VM"))
        {
            var detail = FirstMatchingLine(logTail,
                             "Unrecognized VM option",
                             "Improperly specified VM option",
                             "Invalid maximum heap size",
                             "Error occurred during initialization of VM",
                             "Could not create the Java Virtual Machine")
                         ?? $"Java failed to initialize (exit {formattedCode}).";
            return new CrashDiagnosis(
                CrashCategory.JvmStartupFailure,
                exitCode,
                formattedCode,
                $"Java failed to start (code {formattedCode}).",
                detail,
                "Try switching the Garbage Collector to G1, checking the Memory slider, or pressing Repair files.",
                Path.Combine(gameDirectory, "logs", "oalgocraft-launcher.log"));
        }

        // 3. Vulkan / GPU / GLFW failure
        if (ContainsAny(logTail,
                "VK_ERROR_DEVICE_LOST",
                "VK_ERROR_OUT_OF_DEVICE_MEMORY",
                "VK_ERROR_INCOMPATIBLE_DRIVER",
                "Failed to create Vulkan",
                "GLFW error") ||
            ContainsAny(crashReportHead,
                "VK_ERROR_DEVICE_LOST",
                "VK_ERROR_OUT_OF_DEVICE_MEMORY",
                "Failed to create Vulkan",
                "GLFW error"))
        {
            var detail = FirstMatchingLine(logTail,
                             "VK_ERROR_DEVICE_LOST",
                             "VK_ERROR_OUT_OF_DEVICE_MEMORY",
                             "VK_ERROR_INCOMPATIBLE_DRIVER",
                             "Failed to create Vulkan",
                             "GLFW error")
                         ?? FirstMatchingLine(crashReportHead, "VK_ERROR_", "Failed to create Vulkan", "GLFW error")
                         ?? $"Graphics/Vulkan initialization or device error (exit {formattedCode}).";
            var isVram = detail.Contains("OUT_OF_DEVICE_MEMORY", StringComparison.OrdinalIgnoreCase);
            var hint = isVram
                ? "Your GPU ran out of video memory. Turn off shaders (F8), lower render distance, or enable Potato Mode."
                : "Update your GPU drivers and disable conflicting Vulkan overlays (OBS, RivaTuner, or GPU OSD tools).";
            return new CrashDiagnosis(
                CrashCategory.VulkanOrGpuFailure,
                exitCode,
                formattedCode,
                $"Graphics / Vulkan error (code {formattedCode}).",
                detail,
                hint,
                newestCrashReport ?? Path.Combine(gameDirectory, "logs", "oalgocraft-launcher.log"));
        }

        // 4. Native JVM crash (hs_err_pid or Windows native exception exit code)
        var nativeExitCode = unchecked((uint)exitCode) is 0xC0000005 or 0xC0000409 or 0xC00000FD or 0xC000001D;
        if (newestHsErr is not null ||
            nativeExitCode ||
            ContainsAny(logTail, "EXCEPTION_ACCESS_VIOLATION", "SIGSEGV", "A fatal error has been detected by the Java Runtime Environment"))
        {
            var frameMatch = ProblematicFrameRegex.Match(hsErrHead);
            var detail = frameMatch.Success
                ? "Problematic frame: " + frameMatch.Groups[1].Value.Trim()
                : FirstMatchingLine(logTail, "EXCEPTION_ACCESS_VIOLATION", "SIGSEGV", "hs_err_pid")
                  ?? $"Native JVM crash ({formattedCode}).";
            var reportName = newestHsErr is not null ? Path.GetFileName(newestHsErr) : null;
            var headline = reportName is not null
                ? $"Native crash ({formattedCode}) — see {reportName}."
                : $"Native crash ({formattedCode}).";
            return new CrashDiagnosis(
                CrashCategory.NativeCrash,
                exitCode,
                formattedCode,
                headline,
                detail,
                "Update GPU drivers, disable Vulkan overlays, or switch Garbage Collector to G1.",
                newestHsErr ?? Path.Combine(gameDirectory, "logs", "oalgocraft-launcher.log"));
        }

        // 5. Mod / Mixin / Bytecode crash or NeoForge crash report
        if (newestCrashReport is not null ||
            ContainsAny(logTail,
                "VerifyError",
                "IllegalAccessError",
                "NoSuchMethodError",
                "NoSuchFieldError",
                "MixinApplyError",
                "MixinTransformerError",
                "ModLoadingException"))
        {
            var descMatch = CrashDescriptionRegex.Match(crashReportHead);
            var detail = descMatch.Success
                ? "Crash: " + descMatch.Groups[1].Value.Trim()
                : FirstExceptionMatch(crashReportHead)
                  ?? FirstExceptionMatch(logTail)
                  ?? $"Mod or Mixin error (exit {formattedCode}).";
            var reportName = newestCrashReport is not null ? Path.GetFileName(newestCrashReport) : null;
            var headline = reportName is not null
                ? $"Game crashed ({formattedCode}) — {reportName}."
                : $"Game crashed with a mod error ({formattedCode}).";
            return new CrashDiagnosis(
                CrashCategory.ModOrMixinFailure,
                exitCode,
                formattedCode,
                headline,
                detail,
                "Press Repair files if a mod jar is damaged, or share the crash report with the server admin.",
                newestCrashReport ?? Path.Combine(gameDirectory, "logs", "oalgocraft-launcher.log"));
        }

        // 6. Fallback
        var fallbackDetail = FirstExceptionMatch(logTail) ?? LastNonEmptyNonLauncherLine(logTail) ?? "";
        return new CrashDiagnosis(
            CrashCategory.Unknown,
            exitCode,
            formattedCode,
            $"The game closed with error {formattedCode}. See logs\\oalgocraft-launcher.log.",
            fallbackDetail,
            "Open the game folder and check logs\\oalgocraft-launcher.log or logs\\latest.log.",
            Path.Combine(gameDirectory, "logs", "oalgocraft-launcher.log"));
    }

    private static bool ContainsAny(string haystack, params string[] needles)
    {
        if (string.IsNullOrEmpty(haystack))
            return false;
        foreach (var needle in needles)
        {
            if (haystack.Contains(needle, StringComparison.OrdinalIgnoreCase))
                return true;
        }
        return false;
    }

    private static string? FirstMatchingLine(string text, params string[] needles)
    {
        if (string.IsNullOrEmpty(text))
            return null;
        foreach (var raw in text.Split('\n'))
        {
            var line = raw.Trim();
            if (line.Length == 0)
                continue;
            foreach (var needle in needles)
            {
                if (line.Contains(needle, StringComparison.OrdinalIgnoreCase))
                    return Truncate(line, 220);
            }
        }
        return null;
    }

    private static string? FirstExceptionMatch(string text)
    {
        if (string.IsNullOrEmpty(text))
            return null;
        var match = ExceptionLineRegex.Match(text);
        return match.Success ? Truncate(match.Value.Trim(), 220) : null;
    }

    private static string? LastNonEmptyNonLauncherLine(string text)
    {
        if (string.IsNullOrEmpty(text))
            return null;
        var lines = text.Split('\n');
        for (var i = lines.Length - 1; i >= 0; i--)
        {
            var line = lines[i].Trim();
            if (line.Length == 0 || line.StartsWith("[Launcher]", StringComparison.Ordinal))
                continue;
            return Truncate(line, 220);
        }
        return null;
    }

    private static string Truncate(string value, int maxLen) =>
        value.Length <= maxLen ? value : value[..(maxLen - 1)] + "…";

    private static string? FindNewestFile(string directory, string searchPattern, DateTime? minLastWriteUtc)
    {
        try
        {
            if (!Directory.Exists(directory))
                return null;
            FileInfo? newest = null;
            foreach (var file in new DirectoryInfo(directory).EnumerateFiles(searchPattern))
            {
                if (minLastWriteUtc is { } min && file.LastWriteTimeUtc < min)
                    continue;
                if (newest is null || file.LastWriteTimeUtc > newest.LastWriteTimeUtc)
                    newest = file;
            }
            return newest?.FullName;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return null;
        }
    }

    private static string ReadTailSafe(string path, int maxBytes)
    {
        try
        {
            if (!File.Exists(path))
                return "";
            using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            if (stream.Length == 0)
                return "";
            var toRead = (int)Math.Min(maxBytes, stream.Length);
            if (stream.Length > toRead)
                stream.Seek(-toRead, SeekOrigin.End);
            var buffer = new byte[toRead];
            var offset = 0;
            while (offset < toRead)
            {
                var n = stream.Read(buffer, offset, toRead - offset);
                if (n <= 0)
                    break;
                offset += n;
            }
            return Encoding.UTF8.GetString(buffer, 0, offset);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return "";
        }
    }

    private static string ReadHeadSafe(string path, int maxBytes)
    {
        try
        {
            if (!File.Exists(path))
                return "";
            using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            if (stream.Length == 0)
                return "";
            var toRead = (int)Math.Min(maxBytes, stream.Length);
            var buffer = new byte[toRead];
            var offset = 0;
            while (offset < toRead)
            {
                var n = stream.Read(buffer, offset, toRead - offset);
                if (n <= 0)
                    break;
                offset += n;
            }
            return Encoding.UTF8.GetString(buffer, 0, offset);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return "";
        }
    }
}
