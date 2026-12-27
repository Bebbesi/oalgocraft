using System.Diagnostics;
using System.Text.RegularExpressions;

namespace NeoForgeServerManager.Services;

public sealed record JavaInfo(string Executable, string VersionText, int MajorVersion, bool IsCompatible);

public static class JavaDiscovery
{
    public static async Task<JavaInfo> InspectAsync(string executable, CancellationToken cancellationToken = default)
    {
        if (string.IsNullOrWhiteSpace(executable)) throw new InvalidOperationException("Select a Java executable first.");
        var start = new ProcessStartInfo
        {
            FileName = executable,
            UseShellExecute = false,
            RedirectStandardError = true,
            RedirectStandardOutput = true,
            CreateNoWindow = true
        };
        start.ArgumentList.Add("-version");
        using var process = Process.Start(start) ?? throw new InvalidOperationException("Java could not be started.");
        var stdoutTask = process.StandardOutput.ReadToEndAsync(cancellationToken);
        var stderrTask = process.StandardError.ReadToEndAsync(cancellationToken);
        await process.WaitForExitAsync(cancellationToken);
        var version = (await stderrTask) + " " + (await stdoutTask);
        return ParseVersionOutput(executable, version, process.ExitCode);
    }

    internal static JavaInfo ParseVersionOutput(string executable, string combinedOutput, int exitCode = 0)
    {
        if (exitCode != 0)
            return new JavaInfo(executable, combinedOutput.Trim(), -1, false);
        var match = Regex.Match(combinedOutput, "version \\\"(?<version>[^\\\"]+)\\\"|openjdk (?<version>\\d+(?:\\.\\d+){0,2})", RegexOptions.IgnoreCase);
        var versionText = match.Success ? match.Groups["version"].Value : combinedOutput.Trim();
        var majorMatch = Regex.Match(versionText, @"^(?:1\.)?(?<major>\d+)");
        var major = majorMatch.Success && int.TryParse(majorMatch.Groups["major"].Value, out var parsed) ? parsed : -1;
        return new JavaInfo(executable, versionText, major, major >= PackPlatform.JavaMajor);
    }

    public static string? FindOnPath()
    {
        var path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (var directory in path.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            var candidate = Path.Combine(directory.Trim('"'), OperatingSystem.IsWindows() ? "java.exe" : "java");
            if (File.Exists(candidate)) return candidate;
        }
        return null;
    }

    public static string ResolveExecutable(string executable)
    {
        if (File.Exists(executable)) return Path.GetFullPath(executable);
        var isBareJava = string.Equals(executable, "java", StringComparison.OrdinalIgnoreCase) ||
            (OperatingSystem.IsWindows() && string.Equals(executable, "java.exe", StringComparison.OrdinalIgnoreCase));
        if (isBareJava && FindOnPath() is { } found) return found;
        throw new FileNotFoundException("Java executable was not found. Select java.exe in Settings.", executable);
    }
}
