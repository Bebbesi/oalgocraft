using System.IO.Compression;
using System.Text;
using System.Text.RegularExpressions;

namespace NeoForgeServerManager.Services;

public sealed record WorldgenIntegrationStatus(
    bool ModInstalled,
    bool NativeDllBundled,
    bool ParityPassed,
    bool WorkloadObserved,
    string Summary,
    string? ObservedTps = null,
    string? ObservedMspt = null);

/// <summary>Inspects and installs the custom GPUCraft NeoForge mod and its bundled CUDA C++ native DLL.</summary>
public static class WorldgenIntegrationMonitor
{
    private const int MaximumLogBytes = 4 * 1024 * 1024;
    private const string NativeDllEntryPath = "META-INF/native/windows-x86_64/gpucraft_cuda.dll";

    public static WorldgenIntegrationStatus Read(string serverDirectory)
    {
        try
        {
            var modsDirectory = Path.Combine(serverDirectory, "mods");
            var modJar = FindInstalledModJar(modsDirectory);
            var text = ReadTail(Path.Combine(serverDirectory, "logs", "latest.log"));
            var (tps, mspt) = ParseTickTelemetry(text);

            if (modJar is null)
            {
                var built = TryFindBuiltGpuCraftJar();
                var hint = built is not null
                    ? "Built gpucraft mod jar is ready — click 'Install / update GPUCraft mod' to deploy it."
                    : "Build port/mods-src/gpucraft first, then install it into the server's mods folder.";
                return new(false, false, false, false, $"Custom GPUCraft mod not installed in mods\\. {hint}", tps, mspt);
            }

            var dllBundled = JarContainsEntry(modJar, NativeDllEntryPath);
            var parityPassed = Regex.IsMatch(text,
                @"(?im)^[^\r\n]*GPUCraft[^\r\n]*(?:GPU dispatch CERTIFIED|CUDA GPU:\s*PASS|(?:parity|certified)[^\r\n]*(?:PASSED|verified)|(?:PASSED|verified)[^\r\n]*(?:parity|certified))");
            var workObserved = text.Contains("terrain acceleration ACTIVE", StringComparison.OrdinalIgnoreCase) ||
                               text.Contains("gpuActive=", StringComparison.OrdinalIgnoreCase) ||
                               text.Contains("gpuDispatches=", StringComparison.OrdinalIgnoreCase);

            var dispatchStats = ParseDispatchStats(text);

            if (!dllBundled)
                return new(true, false, parityPassed, workObserved,
                    $"{Path.GetFileName(modJar)} installed (CPU fallback mode — native gpucraft_cuda.dll not bundled yet; build native/cuda/build-windows.ps1 with CUDA 12.x).",
                    tps, mspt);

            if (parityPassed)
                return new(true, true, true, workObserved,
                    $"{Path.GetFileName(modJar)} + gpucraft_cuda.dll active; CUDA parity CERTIFIED{dispatchStats}.",
                    tps, mspt);

            return new(true, true, false, workObserved,
                $"{Path.GetFileName(modJar)} + gpucraft_cuda.dll bundled and ready for server launch.",
                tps, mspt);
        }
        catch (Exception ex)
        {
            return new(false, false, false, false, $"Could not inspect GPUCraft integration: {ex.Message}");
        }
    }

    internal static string ParseDispatchStats(string text)
    {
        var v2Matches = Regex.Matches(text,
            @"vram=([0-9.]+/\d+MB).*?gpuActive=(\d+),\s*gpuPassive=(\d+).*?cpuUnisonOverflow=(\d+).*?gpuCells=(\d+)");
        if (v2Matches.Count > 0)
        {
            var last = v2Matches[^1];
            var vram = last.Groups[1].Value;
            if (long.TryParse(last.Groups[2].Value, out var active) &&
                long.TryParse(last.Groups[3].Value, out var passive) &&
                long.TryParse(last.Groups[4].Value, out var overflow) &&
                long.TryParse(last.Groups[5].Value, out var cells))
            {
                return $" ({active:N0} active + {passive:N0} passive GPU / {overflow:N0} CPU unison / {cells:N0} cells / VRAM {vram})";
            }
        }

        var v1Matches = Regex.Matches(text, @"gpuDispatches=(\d+).*?gpuCells=(\d+)");
        if (v1Matches.Count > 0)
        {
            var last = v1Matches[^1];
            if (long.TryParse(last.Groups[1].Value, out var dispatches) && long.TryParse(last.Groups[2].Value, out var cells))
            {
                return $" ({dispatches:N0} GPU dispatches / {cells:N0} cells)";
            }
        }

        var passiveDisc = Regex.Matches(text, @"GPUCraft passive discovery: (\d+) dimension\(s\) scanned \((\d+) UNEXPLORED, (\d+) PARTIAL");
        if (passiveDisc.Count > 0)
        {
            var last = passiveDisc[^1];
            return $" (Mode 2 passive: {last.Groups[2].Value} unexplored, {last.Groups[3].Value} partial dims)";
        }
        return "";
    }

    internal static (string? Tps, string? Mspt) ParseTickTelemetry(string text)
    {
        string? tps = null;
        string? mspt = null;

        var tpsMatches = Regex.Matches(text, @"Overall:\s*Mean tick time:\s*([0-9.]+)\s*ms\.\s*Mean TPS:\s*([0-9.]+)");
        if (tpsMatches.Count > 0)
        {
            var last = tpsMatches[^1];
            mspt = $"{last.Groups[1].Value} ms";
            tps = last.Groups[2].Value;
            return (tps, mspt);
        }

        var lastTickMatches = Regex.Matches(text, @"lastTick=([0-9.]+)ms");
        if (lastTickMatches.Count > 0 && double.TryParse(lastTickMatches[^1].Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture, out var ms))
        {
            mspt = $"{ms.ToString("F1", System.Globalization.CultureInfo.InvariantCulture)} ms";
            var estTps = ms <= 50.0 ? 20.0 : Math.Max(0.1, 1000.0 / ms);
            tps = estTps.ToString("F1", System.Globalization.CultureInfo.InvariantCulture);
        }
        return (tps, mspt);
    }

    public static string? TryFindBuiltGpuCraftJar()
    {
        var roots = new[] { AppContext.BaseDirectory, Directory.GetCurrentDirectory() };
        foreach (var start in roots)
        {
            var dir = new DirectoryInfo(start);
            for (var depth = 0; depth < 8 && dir is not null; depth++, dir = dir.Parent)
            {
                var libsDir = Path.Combine(dir.FullName, "port", "mods-src", "gpucraft", "build", "libs");
                if (!Directory.Exists(libsDir)) continue;
                var jar = Directory.GetFiles(libsDir, "gpucraft-*.jar", SearchOption.TopDirectoryOnly)
                    .Where(p => !p.EndsWith("-sources.jar", StringComparison.OrdinalIgnoreCase) &&
                                !p.EndsWith("-javadoc.jar", StringComparison.OrdinalIgnoreCase))
                    .OrderByDescending(File.GetLastWriteTimeUtc)
                    .FirstOrDefault();
                if (jar is not null) return jar;
            }
        }
        return null;
    }

    public static string InstallGpuCraftMod(string serverDirectory)
    {
        var sourceJar = TryFindBuiltGpuCraftJar()
            ?? throw new FileNotFoundException("Built gpucraft-*.jar was not found under port/mods-src/gpucraft/build/libs. Run the Gradle build first.");
        var modsDirectory = Path.Combine(serverDirectory, "mods");
        Directory.CreateDirectory(modsDirectory);

        var destination = Path.Combine(modsDirectory, Path.GetFileName(sourceJar));
        var tempPath = destination + ".tmp";
        try
        {
            File.Copy(sourceJar, tempPath, overwrite: true);
            File.Move(tempPath, destination, overwrite: true);
        }
        finally
        {
            if (File.Exists(tempPath))
            {
                try { File.Delete(tempPath); }
                catch (IOException) { }
            }
        }

        foreach (var oldJar in Directory.GetFiles(modsDirectory, "gpucraft-*.jar", SearchOption.TopDirectoryOnly))
        {
            if (!string.Equals(oldJar, destination, StringComparison.OrdinalIgnoreCase))
                File.Delete(oldJar);
        }
        return destination;
    }

    private static string? FindInstalledModJar(string modsDirectory)
    {
        if (!Directory.Exists(modsDirectory)) return null;
        return Directory.GetFiles(modsDirectory, "gpucraft-*.jar", SearchOption.TopDirectoryOnly)
            .Where(p => !p.EndsWith("-sources.jar", StringComparison.OrdinalIgnoreCase) &&
                        !p.EndsWith("-javadoc.jar", StringComparison.OrdinalIgnoreCase))
            .OrderByDescending(File.GetLastWriteTimeUtc)
            .FirstOrDefault();
    }

    private static bool JarContainsEntry(string jarPath, string entryPath)
    {
        try
        {
            using var archive = ZipFile.OpenRead(jarPath);
            return archive.GetEntry(entryPath) is not null;
        }
        catch { return false; }
    }

    private static string ReadTail(string path)
    {
        if (!File.Exists(path)) return "";
        using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
        var start = Math.Max(0, stream.Length - MaximumLogBytes);
        stream.Position = start;
        using var reader = new StreamReader(stream, Encoding.UTF8, detectEncodingFromByteOrderMarks: true, leaveOpen: true);
        var text = reader.ReadToEnd();
        if (start > 0)
        {
            var firstBreak = text.IndexOf('\n');
            if (firstBreak >= 0) text = text[(firstBreak + 1)..];
        }
        return text;
    }
}
