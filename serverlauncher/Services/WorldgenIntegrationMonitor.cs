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

    private static readonly Regex ParityRegex = new(
        @"(?im)^[^\r\n]*GPUCraft[^\r\n]*(?:GPU dispatch CERTIFIED|CUDA GPU:\s*PASS|(?:parity|certified)[^\r\n]*(?:PASSED|verified)|(?:PASSED|verified)[^\r\n]*(?:parity|certified))",
        RegexOptions.Compiled);
    private static readonly Regex V2DispatchRegex = new(
        @"vram=([0-9.]+/\d+MB).*?gpuActive=(\d+),\s*gpuPassive=(\d+).*?cpuUnisonOverflow=(\d+).*?gpuCells=(\d+)",
        RegexOptions.Compiled);
    private static readonly Regex V1DispatchRegex = new(
        @"gpuDispatches=(\d+).*?gpuCells=(\d+)",
        RegexOptions.Compiled);
    private static readonly Regex PassiveDiscoveryRegex = new(
        @"GPUCraft passive discovery: (\d+) dimension\(s\) scanned \((\d+) UNEXPLORED, (\d+) PARTIAL",
        RegexOptions.Compiled);
    private static readonly Regex OverallTpsRegex = new(
        @"Overall:\s*Mean tick time:\s*([0-9.]+)\s*ms\.\s*Mean TPS:\s*([0-9.]+)",
        RegexOptions.Compiled);
    private static readonly Regex LastTickRegex = new(
        @"lastTick=([0-9.]+)ms",
        RegexOptions.Compiled);

    private static readonly object CacheLock = new();
    private static readonly Dictionary<(string Path, long Len, long MtimeTicks), bool> DllEntryCache = new();
    private static (string? ModJar, long ModLen, long ModMtimeTicks, string LogPath, long LogLen, long LogMtimeTicks, WorldgenIntegrationStatus Status)? _cachedStatus;

    public static WorldgenIntegrationStatus Read(string serverDirectory)
    {
        try
        {
            var modsDirectory = Path.Combine(serverDirectory, "mods");
            var modJar = FindInstalledModJar(modsDirectory);
            var logPath = Path.Combine(serverDirectory, "logs", "latest.log");
            var (modLen, modMtime) = GetFileStamp(modJar);
            var (logLen, logMtime) = GetFileStamp(logPath);

            lock (CacheLock)
            {
                if (_cachedStatus is { } c &&
                    string.Equals(c.ModJar, modJar, StringComparison.OrdinalIgnoreCase) &&
                    c.ModLen == modLen &&
                    c.ModMtimeTicks == modMtime &&
                    string.Equals(c.LogPath, logPath, StringComparison.OrdinalIgnoreCase) &&
                    c.LogLen == logLen &&
                    c.LogMtimeTicks == logMtime)
                {
                    return c.Status;
                }
            }

            var text = logLen > 0 ? ReadTail(logPath) : "";
            var (tps, mspt) = ParseTickTelemetry(text);
            WorldgenIntegrationStatus status;

            if (modJar is null)
            {
                var built = TryFindBuiltGpuCraftJar();
                var hint = built is not null
                    ? "Built gpucraft mod jar is ready — click 'Install / update GPUCraft mod' to deploy it."
                    : "Build port/mods-src/gpucraft first, then install it into the server's mods folder.";
                status = new(false, false, false, false, $"Custom GPUCraft mod not installed in mods\\. {hint}", tps, mspt);
            }
            else
            {
                var dllBundled = JarContainsEntryCached(modJar, modLen, modMtime, NativeDllEntryPath);
                var parityPassed = text.Contains("GPUCraft", StringComparison.OrdinalIgnoreCase) && ParityRegex.IsMatch(text);
                var workObserved = text.Contains("terrain acceleration ACTIVE", StringComparison.OrdinalIgnoreCase) ||
                                   text.Contains("gpuActive=", StringComparison.OrdinalIgnoreCase) ||
                                   text.Contains("gpuDispatches=", StringComparison.OrdinalIgnoreCase);

                var dispatchStats = ParseDispatchStats(text);

                if (!dllBundled)
                    status = new(true, false, parityPassed, workObserved,
                        $"{Path.GetFileName(modJar)} installed (CPU fallback mode — native gpucraft_cuda.dll not bundled yet; build native/cuda/build-windows.ps1 with CUDA 12.x).",
                        tps, mspt);
                else if (parityPassed)
                    status = new(true, true, true, workObserved,
                        $"{Path.GetFileName(modJar)} + gpucraft_cuda.dll active; CUDA parity CERTIFIED{dispatchStats}.",
                        tps, mspt);
                else
                    status = new(true, true, false, workObserved,
                        $"{Path.GetFileName(modJar)} + gpucraft_cuda.dll bundled and ready for server launch.",
                        tps, mspt);
            }

            lock (CacheLock)
            {
                _cachedStatus = (modJar, modLen, modMtime, logPath, logLen, logMtime, status);
            }
            return status;
        }
        catch (Exception ex)
        {
            return new(false, false, false, false, $"Could not inspect GPUCraft integration: {ex.Message}");
        }
    }

    internal static string ParseDispatchStats(string text)
    {
        if (string.IsNullOrEmpty(text)) return "";
        if (text.Contains("gpuActive=", StringComparison.Ordinal))
        {
            var v2Matches = V2DispatchRegex.Matches(text);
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
        }

        if (text.Contains("gpuDispatches=", StringComparison.Ordinal))
        {
            var v1Matches = V1DispatchRegex.Matches(text);
            if (v1Matches.Count > 0)
            {
                var last = v1Matches[^1];
                if (long.TryParse(last.Groups[1].Value, out var dispatches) && long.TryParse(last.Groups[2].Value, out var cells))
                {
                    return $" ({dispatches:N0} GPU dispatches / {cells:N0} cells)";
                }
            }
        }

        if (text.Contains("GPUCraft passive discovery:", StringComparison.Ordinal))
        {
            var passiveDisc = PassiveDiscoveryRegex.Matches(text);
            if (passiveDisc.Count > 0)
            {
                var last = passiveDisc[^1];
                return $" (Mode 2 passive: {last.Groups[2].Value} unexplored, {last.Groups[3].Value} partial dims)";
            }
        }
        return "";
    }

    internal static (string? Tps, string? Mspt) ParseTickTelemetry(string text)
    {
        string? tps = null;
        string? mspt = null;
        if (string.IsNullOrEmpty(text)) return (tps, mspt);

        if (text.Contains("Mean tick time:", StringComparison.Ordinal))
        {
            var tpsMatches = OverallTpsRegex.Matches(text);
            if (tpsMatches.Count > 0)
            {
                var last = tpsMatches[^1];
                mspt = $"{last.Groups[1].Value} ms";
                tps = last.Groups[2].Value;
                return (tps, mspt);
            }
        }

        if (text.Contains("lastTick=", StringComparison.Ordinal))
        {
            var lastTickMatches = LastTickRegex.Matches(text);
            if (lastTickMatches.Count > 0 && double.TryParse(lastTickMatches[^1].Groups[1].Value, System.Globalization.CultureInfo.InvariantCulture, out var ms))
            {
                mspt = $"{ms.ToString("F1", System.Globalization.CultureInfo.InvariantCulture)} ms";
                var estTps = ms <= 50.0 ? 20.0 : Math.Max(0.1, 1000.0 / ms);
                tps = estTps.ToString("F1", System.Globalization.CultureInfo.InvariantCulture);
            }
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

    private static (long Length, long MtimeTicks) GetFileStamp(string? path)
    {
        if (string.IsNullOrEmpty(path)) return (0L, 0L);
        try
        {
            var info = new FileInfo(path);
            return info.Exists ? (info.Length, info.LastWriteTimeUtc.Ticks) : (0L, 0L);
        }
        catch { return (0L, 0L); }
    }

    private static bool JarContainsEntryCached(string jarPath, long length, long mtimeTicks, string entryPath)
    {
        var key = (jarPath, length, mtimeTicks);
        lock (CacheLock)
        {
            if (DllEntryCache.TryGetValue(key, out var cached))
                return cached;
        }
        var found = JarContainsEntry(jarPath, entryPath);
        lock (CacheLock)
        {
            if (DllEntryCache.Count >= 16) DllEntryCache.Clear();
            DllEntryCache[key] = found;
        }
        return found;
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
