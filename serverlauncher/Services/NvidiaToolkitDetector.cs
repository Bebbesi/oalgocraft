using System.Text.RegularExpressions;
using System.Runtime.InteropServices;

namespace NeoForgeServerManager.Services;

public sealed record NvrtcInfo(bool Available, string? DllPath, string? Version)
{
    public string? BinDirectory => DllPath is null ? null : Path.GetDirectoryName(DllPath);
    public bool SupportedForGpuCraft => Version?.StartsWith("12.", StringComparison.Ordinal) == true;
}

public static class NvidiaToolkitDetector
{
    private static readonly object CacheLock = new();
    private static NvrtcInfo? _cached;
    private static DateTime _cacheExpires;

    public static NvrtcInfo Detect(bool refresh = false)
    {
        lock (CacheLock)
        {
            if (!refresh && _cached is not null && DateTime.UtcNow < _cacheExpires) return _cached;
            _cached = FindNvrtc();
            _cacheExpires = DateTime.UtcNow.AddSeconds(15);
            return _cached;
        }
    }

    public static (bool Passed, string Message) ValidateRuntime(NvrtcInfo runtime, string computeCapability)
    {
        if (!runtime.SupportedForGpuCraft || string.IsNullOrWhiteSpace(runtime.DllPath))
            return (false, "CUDA Toolkit 12.x was not found (CUDA 13.x is not supported for sm_61).");
        nint library = 0;
        try
        {
            library = LoadLibraryEx(runtime.DllPath, 0, 0x00000008);
            if (library == 0) throw new DllNotFoundException($"Windows could not load {runtime.DllPath} (error {Marshal.GetLastWin32Error()}).");
            var versionFunction = Marshal.GetDelegateForFunctionPointer<NvrtcVersion>(NativeLibrary.GetExport(library, "nvrtcVersion"));
            var result = versionFunction(out var major, out var minor);
            if (result != 0) return (false, $"NVRTC could not report its version (error {result}).");
            if (major != 12) return (false, $"CUDA Toolkit {major}.{minor} is not supported; GPUCraft requires CUDA 12.x for sm_61.");
            if (computeCapability.StartsWith("12.", StringComparison.Ordinal) && minor < 8)
                return (false, $"Blackwell CUDA requires CUDA 12.8 or later; detected {major}.{minor}.");
            return (true, $"CUDA {major}.{minor} runtime loaded successfully.");
        }
        catch (Exception ex) { return (false, $"CUDA runtime could not load: {ex.Message}"); }
        finally { if (library != 0) NativeLibrary.Free(library); }
    }

    private static NvrtcInfo FindNvrtc()
    {
        var candidates = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var roots = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var programFiles = Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        if (!string.IsNullOrWhiteSpace(programFiles))
            roots.Add(Path.Combine(programFiles, "NVIDIA GPU Computing Toolkit", "CUDA"));

        foreach (System.Collections.DictionaryEntry entry in Environment.GetEnvironmentVariables())
        {
            if (entry.Key is not string key || !key.StartsWith("CUDA_PATH", StringComparison.OrdinalIgnoreCase) || entry.Value is not string value || string.IsNullOrWhiteSpace(value)) continue;
            roots.Add(value);
        }

        foreach (var root in roots)
        {
            try
            {
                var bin = Path.Combine(root, "bin");
                if (Directory.Exists(bin)) candidates.Add(bin);
                if (Directory.Exists(root))
                    foreach (var versionDirectory in Directory.GetDirectories(root))
                    {
                        var versionBin = Path.Combine(versionDirectory, "bin");
                        if (Directory.Exists(versionBin)) candidates.Add(versionBin);
                    }
            }
            catch { }
        }

        foreach (var directory in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
            candidates.Add(directory.Trim('"'));

        var dlls = new List<string>();
        foreach (var directory in candidates)
        {
            try { if (Directory.Exists(directory)) dlls.AddRange(Directory.GetFiles(directory, "nvrtc64_*.dll", SearchOption.TopDirectoryOnly)); }
            catch { }
        }
        var selected = dlls.Distinct(StringComparer.OrdinalIgnoreCase)
            .OrderByDescending(path => IsCuda12(Path.GetFileName(path)))
            .ThenByDescending(path => ParseVersion(Path.GetFileName(path)))
            .FirstOrDefault();
        if (selected is null) return new(false, null, null);
        var match = Regex.Match(Path.GetFileName(selected), @"nvrtc64_(?<major>\d+)_", RegexOptions.IgnoreCase);
        var major = match.Success && int.TryParse(match.Groups["major"].Value, out var parsed) ? parsed : 0;
        var version = major >= 100 ? $"{major / 10}.x" : major > 0 ? $"{major}.x" : "Unknown";
        return new(true, selected, version);
    }

    internal static bool IsCuda12(string fileName)
    {
        var major = ParseVersion(fileName);
        return major == 12 || major is >= 120 and < 130;
    }

    internal static int ParseVersion(string fileName)
    {
        var match = Regex.Match(fileName, @"nvrtc64_(?<major>\d+)_", RegexOptions.IgnoreCase);
        return match.Success && int.TryParse(match.Groups["major"].Value, out var version) ? version : 0;
    }

    [UnmanagedFunctionPointer(CallingConvention.Winapi)] private delegate int NvrtcVersion(out int major, out int minor);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern nint LoadLibraryEx(string fileName, nint fileHandle, uint flags);
}
