using System.Diagnostics;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32;

namespace NeoForgeServerManager.Services;

public sealed record DrakeHardwareSpec(string Cpu, string Gpu, string Ram, string Motherboard);

public sealed record HostSnapshot(
    string CpuName,
    int PhysicalCores,
    int LogicalProcessors,
    double CpuPercent,
    double MemoryUsedGb,
    double MemoryTotalGb,
    string GpuName,
    string GpuUtilization,
    string GpuTemperature,
    string GpuClock,
    string GpuMemory,
    string GpuPower,
    string DriverVersion,
    string ComputeCapability,
    string CpuTemperature,
    string CpuTemperatureDetail);

public sealed class HostMonitorService : IDisposable
{
    private static readonly Lazy<(string Name, int Cores)> CachedCpuInfo = new(ReadCpuInfoUncached);
    private static readonly object NvidiaSmiLock = new();
    private static readonly TimeSpan NvidiaSmiCacheTtl = TimeSpan.FromSeconds(5);
    private static readonly TimeSpan NvidiaSmiFailureTtl = TimeSpan.FromSeconds(30);
    private static string? _cachedNvidiaSmiPath;
    private static DateTime _nvidiaSmiMissingRetryAfterUtc = DateTime.MinValue;
    private static (string Name, string Utilization, string Temperature, string Clock, string Memory, string Power, string Driver)? _cachedGpuMetrics;
    private static DateTime _gpuMetricsExpiresUtc = DateTime.MinValue;

    private readonly CpuTemperatureService _cpuTemp = new();
    private ulong _previousIdle;
    private ulong _previousKernel;
    private ulong _previousUser;
    private bool _hasCpuSample;

    public HostSnapshot GetSnapshot()
    {
        var cpu = GetCpuPercent();
        var memory = new MemoryStatusEx { Length = (uint)Marshal.SizeOf<MemoryStatusEx>() };
        GlobalMemoryStatusEx(ref memory);
        var totalGb = memory.TotalPhysical / 1024d / 1024 / 1024;
        var freeGb = memory.AvailablePhysical / 1024d / 1024 / 1024;
        var (cpuName, coreCount) = CachedCpuInfo.Value;
        var gpu = QueryNvidiaSmi();
        var cuda = CudaDriverProbe.Inspect();
        var cpuTemp = _cpuTemp.Read();
        return new HostSnapshot(cpuName, coreCount, Environment.ProcessorCount, cpu, Math.Max(0, totalGb - freeGb), totalGb,
            gpu.Name, gpu.Utilization, gpu.Temperature, gpu.Clock, gpu.Memory, gpu.Power, gpu.Driver, cuda.ComputeCapability,
            cpuTemp.DisplayText, cpuTemp.Detail);
    }

    public void Dispose() => _cpuTemp.Dispose();

    private static (string Name, int Cores) ReadCpuInfoUncached()
    {
        try
        {
            using var key = Registry.LocalMachine.OpenSubKey(@"HARDWARE\DESCRIPTION\System\CentralProcessor\0");
            var name = key?.GetValue("ProcessorNameString")?.ToString()?.Trim() ?? "CPU model unavailable";
            var registryCores = key?.GetValue("NumberOfCores") is { } raw && int.TryParse(raw.ToString(), out var parsed) ? parsed : 0;
            var cores = GetPhysicalCoreCount();
            if (cores <= 0) cores = registryCores;
            return (name, cores);
        }
        catch { return ("CPU model unavailable", 0); }
    }

    private static int GetPhysicalCoreCount()
    {
        uint length = 0;
        GetLogicalProcessorInformationEx(0, 0, ref length);
        if (length == 0 || Marshal.GetLastWin32Error() != 122) return 0;
        var buffer = Marshal.AllocHGlobal(checked((int)length));
        try
        {
            if (!GetLogicalProcessorInformationEx(0, buffer, ref length)) return 0;
            var count = 0;
            var offset = 0;
            while (offset + 8 <= length)
            {
                var relationship = Marshal.ReadInt32(buffer, offset);
                var size = Marshal.ReadInt32(buffer, offset + 4);
                if (size < 8 || offset + size > length) break;
                if (relationship == 0) count++;
                offset += size;
            }
            return count;
        }
        finally { Marshal.FreeHGlobal(buffer); }
    }

    private double GetCpuPercent()
    {
        if (!GetSystemTimes(out var idle, out var kernel, out var user)) return 0;
        var idleNow = idle.Value;
        var kernelNow = kernel.Value;
        var userNow = user.Value;
        if (!_hasCpuSample)
        {
            _previousIdle = idleNow; _previousKernel = kernelNow; _previousUser = userNow; _hasCpuSample = true;
            return 0;
        }
        var idleDelta = idleNow - _previousIdle;
        var totalDelta = (kernelNow - _previousKernel) + (userNow - _previousUser);
        _previousIdle = idleNow; _previousKernel = kernelNow; _previousUser = userNow;
        return totalDelta == 0 ? 0 : Math.Clamp(100d * (totalDelta - idleDelta) / totalDelta, 0, 100);
    }

    private static (string Name, string Utilization, string Temperature, string Clock, string Memory, string Power, string Driver) QueryNvidiaSmi()
    {
        lock (NvidiaSmiLock)
        {
            if (_cachedGpuMetrics is { } cached && DateTime.UtcNow < _gpuMetricsExpiresUtc)
                return cached;
        }
        var fresh = QueryNvidiaSmiUncached();
        var ttl = ReferenceEquals(fresh.Name, MissingGpu.Item1) ? NvidiaSmiFailureTtl : NvidiaSmiCacheTtl;
        lock (NvidiaSmiLock)
        {
            _cachedGpuMetrics = fresh;
            _gpuMetricsExpiresUtc = DateTime.UtcNow.Add(ttl);
        }
        return fresh;
    }

    private static (string Name, string Utilization, string Temperature, string Clock, string Memory, string Power, string Driver) QueryNvidiaSmiUncached()
    {
        try
        {
            var executable = FindNvidiaSmi();
            if (executable is null) return MissingGpu;
            var start = new ProcessStartInfo
            {
                FileName = executable,
                Arguments = "--query-gpu=name,utilization.gpu,temperature.gpu,clocks.gr,memory.used,memory.total,power.draw,driver_version --format=csv,noheader,nounits",
                UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true,
                StandardOutputEncoding = Encoding.UTF8
            };
            using var process = Process.Start(start);
            if (process is null) return MissingGpu;
            var outputTask = process.StandardOutput.ReadToEndAsync();
            var errorTask = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit(2500))
            {
                try { if (!process.HasExited) process.Kill(true); }
                catch (Exception ex) when (ex is InvalidOperationException or System.ComponentModel.Win32Exception) { }
                ObserveFaults(outputTask, errorTask);
                return MissingGpu;
            }
            ObserveFaults(errorTask);
            if (process.ExitCode != 0)
            {
                ObserveFaults(outputTask);
                return MissingGpu;
            }
            var line = outputTask.GetAwaiter().GetResult().Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries).FirstOrDefault();
            if (line is null) return MissingGpu;
            var values = line.Split(',');
            if (values.Length < 8) return MissingGpu;
            return (values[0].Trim(), AddSuffix(values[1].Trim(), "%"), AddSuffix(values[2].Trim(), "°C"), AddSuffix(values[3].Trim(), "MHz"), $"{values[4].Trim()} / {values[5].Trim()} MiB", AddSuffix(values[6].Trim(), "W"), values[7].Trim());
        }
        catch { return MissingGpu; }
    }

    internal static void ObserveFaults(params Task[] tasks)
    {
        foreach (var task in tasks)
            _ = task.ContinueWith(static t => _ = t.Exception, TaskContinuationOptions.OnlyOnFaulted);
    }

    private static string? FindNvidiaSmi()
    {
        lock (NvidiaSmiLock)
        {
            if (_cachedNvidiaSmiPath is not null && File.Exists(_cachedNvidiaSmiPath))
                return _cachedNvidiaSmiPath;
            if (_cachedNvidiaSmiPath is null && DateTime.UtcNow < _nvidiaSmiMissingRetryAfterUtc)
                return null;

            _cachedNvidiaSmiPath = null;
            var known = new[]
            {
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "System32", "nvidia-smi.exe")
            };
            foreach (var path in known)
            {
                if (File.Exists(path)) { _cachedNvidiaSmiPath = path; return path; }
            }
            foreach (var directory in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
            {
                try
                {
                    var path = Path.Combine(directory.Trim('"'), "nvidia-smi.exe");
                    if (File.Exists(path)) { _cachedNvidiaSmiPath = path; return path; }
                }
                catch { }
            }
            _nvidiaSmiMissingRetryAfterUtc = DateTime.UtcNow.AddSeconds(60);
            return null;
        }
    }

    private static string AddSuffix(string value, string suffix) => value.Equals("[N/A]", StringComparison.OrdinalIgnoreCase) || value.Equals("N/A", StringComparison.OrdinalIgnoreCase) ? "Unavailable" : value + suffix;
    private static readonly (string, string, string, string, string, string, string) MissingGpu = ("No NVIDIA GPU detected", "Unavailable", "Unavailable", "Unavailable", "Unavailable", "Unavailable", "Unavailable");

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Auto)]
    private struct MemoryStatusEx
    {
        public uint Length; public uint MemoryLoad; public ulong TotalPhysical; public ulong AvailablePhysical;
        public ulong TotalPageFile; public ulong AvailablePageFile; public ulong TotalVirtual; public ulong AvailableVirtual; public ulong AvailableExtendedVirtual;
    }

    [StructLayout(LayoutKind.Sequential)] private struct FileTime { public uint Low; public uint High; public readonly ulong Value => ((ulong)High << 32) | Low; }
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool GetLogicalProcessorInformationEx(int relationship, nint buffer, ref uint returnedLength);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool GlobalMemoryStatusEx(ref MemoryStatusEx buffer);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool GetSystemTimes(out FileTime idle, out FileTime kernel, out FileTime user);
}

/// <summary>
/// Cached hardware component name discovery and sidebar formatting helpers for INFO PC and SERVER METRICS.
/// </summary>
public static class DrakeHardwareInfo
{
    private static readonly object CacheLock = new();
    private static readonly TimeSpan NegativeProbeBackoff = TimeSpan.FromSeconds(60);
    private static string? _cachedBoard;
    private static int? _cachedRamSpeedMhz;
    private static bool _ramSpeedProbed;
    private static DateTime _ramSpeedRetryAfterUtc = DateTime.MinValue;
    private static string[]? _cachedVideoControllers;
    private static bool _videoControllersProbed;
    private static DateTime _videoControllersRetryAfterUtc = DateTime.MinValue;

    public static DrakeHardwareSpec Read(HostSnapshot host)
    {
        var cpu = FormatCpuName(host.CpuName);
        var gpu = SelectGpuName(host.GpuName, NeedsFallbackVideoProbe(host.GpuName) ? ReadVideoControllersCached() : null);
        var ram = FormatRamSpec(host.MemoryTotalGb, ReadRamSpeedMhzCached());
        var board = ReadMotherboardCached();
        return new DrakeHardwareSpec(cpu, gpu, ram, board);
    }

    public static string FormatInfoDrakeText(DrakeHardwareSpec spec)
        => $"CPU: {spec.Cpu}\nGPU: {spec.Gpu}\nRAM: {spec.Ram}\nMB: {spec.Motherboard}";

    public static string FormatCpuName(string? raw)
    {
        if (string.IsNullOrWhiteSpace(raw) || raw.Contains("unavailable", StringComparison.OrdinalIgnoreCase))
            return "N/D";
        var cleaned = raw
            .Replace("(R)", "", StringComparison.OrdinalIgnoreCase)
            .Replace("(TM)", "", StringComparison.OrdinalIgnoreCase)
            .Replace("®", "")
            .Replace("™", "");
        cleaned = Regex.Replace(cleaned, @"\b\d+-Core\s+Processor\b", "", RegexOptions.IgnoreCase);
        cleaned = Regex.Replace(cleaned, @"\bProcessor\b", "", RegexOptions.IgnoreCase);
        cleaned = Regex.Replace(cleaned, @"\bCPU\b", "", RegexOptions.IgnoreCase);
        cleaned = Regex.Replace(cleaned, @"\s*@\s*[\d.]+\s*GHz\b", "", RegexOptions.IgnoreCase);
        cleaned = Regex.Replace(cleaned, @"\s{2,}", " ").Trim();
        return string.IsNullOrEmpty(cleaned) ? raw.Trim() : cleaned;
    }

    public static string SelectGpuName(string? nvidiaGpuName, IEnumerable<string>? fallbackVideoControllers = null)
    {
        if (!NeedsFallbackVideoProbe(nvidiaGpuName))
            return nvidiaGpuName!.Trim();

        if (fallbackVideoControllers is not null)
        {
            var list = fallbackVideoControllers
                .Where(s => !string.IsNullOrWhiteSpace(s))
                .Select(s => s.Trim())
                .ToArray();
            var discrete = list.FirstOrDefault(s =>
                s.Contains("NVIDIA", StringComparison.OrdinalIgnoreCase) ||
                s.Contains("GeForce", StringComparison.OrdinalIgnoreCase) ||
                s.Contains("RTX", StringComparison.OrdinalIgnoreCase) ||
                s.Contains("GTX", StringComparison.OrdinalIgnoreCase) ||
                s.Contains("Radeon RX", StringComparison.OrdinalIgnoreCase));
            if (discrete is not null) return discrete;
            if (list.Length > 0) return list[0];
        }
        return "N/D";
    }

    public static string FormatRamSpec(double totalGb, int? speedMhz)
    {
        var roundedGb = (int)Math.Round(Math.Max(0, totalGb));
        if (roundedGb <= 0) return "N/D";
        return speedMhz is > 0 ? $"{roundedGb} GB @ {speedMhz.Value} MHz" : $"{roundedGb} GB";
    }

    public static string FormatMotherboardName(string? manufacturer, string? product)
    {
        var m = (manufacturer ?? "").Trim();
        var p = (product ?? "").Trim();
        if (string.IsNullOrEmpty(m) && string.IsNullOrEmpty(p)) return "N/D";
        if (string.IsNullOrEmpty(m)) return p;
        if (string.IsNullOrEmpty(p)) return m;
        var firstWord = m.Split(' ', StringSplitOptions.RemoveEmptyEntries).FirstOrDefault() ?? m;
        if (p.Contains(m, StringComparison.OrdinalIgnoreCase) ||
            (firstWord.Length >= 3 && p.StartsWith(firstWord, StringComparison.OrdinalIgnoreCase)))
        {
            return p;
        }
        return $"{m} {p}";
    }

    public static string FormatGpuUtilizationLine(string? gpuUtilization, string? gpuTemperature)
    {
        var hasUtil = !string.IsNullOrWhiteSpace(gpuUtilization) &&
                      !gpuUtilization.Equals("Unavailable", StringComparison.OrdinalIgnoreCase) &&
                      !gpuUtilization.Equals("—", StringComparison.OrdinalIgnoreCase);
        var hasTemp = !string.IsNullOrWhiteSpace(gpuTemperature) &&
                      !gpuTemperature.Equals("Unavailable", StringComparison.OrdinalIgnoreCase) &&
                      !gpuTemperature.Equals("—", StringComparison.OrdinalIgnoreCase);
        if (hasUtil && hasTemp) return $"GPU: {gpuUtilization!.Trim()} · {gpuTemperature!.Trim()}";
        if (hasUtil) return $"GPU: {gpuUtilization!.Trim()}";
        return "GPU: —";
    }

    public static string FormatSidebarMetricsText(
        bool busy,
        LiveServerMetrics liveMetrics,
        ServerResources server,
        HostSnapshot? host,
        WorldgenIntegrationStatus? integration)
    {
        var gpuLine = FormatGpuUtilizationLine(host?.GpuUtilization, host?.GpuTemperature);
        if (!busy)
        {
            return $"Server offline\nGiocatori: 0 / 20\n{gpuLine}";
        }

        string line1;
        if (liveMetrics.Tps is { } tps && liveMetrics.Mspt is { } mspt)
            line1 = string.Create(CultureInfo.InvariantCulture, $"TPS {tps:F1} · {mspt:F1} ms");
        else if (integration?.ObservedTps is { } obsTps)
            line1 = $"TPS {obsTps}";
        else
            line1 = "Avvio server…";

        var line2 = liveMetrics.Available && liveMetrics.MaxPlayers > 0
            ? $"Giocatori: {liveMetrics.OnlinePlayers} / {liveMetrics.MaxPlayers}"
            : "Giocatori: …";
        var line3 = server.Available
            ? string.Create(CultureInfo.InvariantCulture, $"CPU {server.CpuPercent:F0}% · RAM {server.MemoryGb:F1} GB")
            : "CPU — · RAM —";

        return $"{line1}\n{line2}\n{line3}\n{gpuLine}";
    }

    private static bool NeedsFallbackVideoProbe(string? nvidiaGpuName)
        => string.IsNullOrWhiteSpace(nvidiaGpuName) ||
           nvidiaGpuName.Contains("No NVIDIA", StringComparison.OrdinalIgnoreCase) ||
           nvidiaGpuName.Equals("Unavailable", StringComparison.OrdinalIgnoreCase);

    private static string ReadMotherboardCached()
    {
        lock (CacheLock)
        {
            if (_cachedBoard is not null) return _cachedBoard;
            try
            {
                using var key = Registry.LocalMachine.OpenSubKey(@"HARDWARE\DESCRIPTION\System\BIOS");
                var mfr = key?.GetValue("BaseBoardManufacturer")?.ToString();
                var prod = key?.GetValue("BaseBoardProduct")?.ToString();
                _cachedBoard = FormatMotherboardName(mfr, prod);
            }
            catch { _cachedBoard = "N/D"; }
            return _cachedBoard;
        }
    }

    private static int? ReadRamSpeedMhzCached()
    {
        lock (CacheLock)
        {
            if (_ramSpeedProbed || DateTime.UtcNow < _ramSpeedRetryAfterUtc) return _cachedRamSpeedMhz;
            try
            {
                using var searcher = new System.Management.ManagementObjectSearcher(
                    "SELECT ConfiguredClockSpeed, Speed FROM Win32_PhysicalMemory");
                using var results = searcher.Get();
                foreach (System.Management.ManagementObject obj in results)
                using (obj)
                {
                    var raw = obj["ConfiguredClockSpeed"] ?? obj["Speed"];
                    if (raw is not null && int.TryParse(raw.ToString(), NumberStyles.Integer, CultureInfo.InvariantCulture, out var mhz) && mhz > 0)
                    {
                        _cachedRamSpeedMhz = mhz;
                        break;
                    }
                }
                _ramSpeedProbed = true;
            }
            catch
            {
                _ramSpeedRetryAfterUtc = DateTime.UtcNow.Add(NegativeProbeBackoff);
            }
            return _cachedRamSpeedMhz;
        }
    }

    private static string[] ReadVideoControllersCached()
    {
        lock (CacheLock)
        {
            if (_videoControllersProbed && _cachedVideoControllers is not null) return _cachedVideoControllers;
            if (DateTime.UtcNow < _videoControllersRetryAfterUtc) return _cachedVideoControllers ?? Array.Empty<string>();
            try
            {
                var names = new List<string>();
                using var searcher = new System.Management.ManagementObjectSearcher("SELECT Name FROM Win32_VideoController");
                using var results = searcher.Get();
                foreach (System.Management.ManagementObject obj in results)
                using (obj)
                {
                    var name = obj["Name"]?.ToString()?.Trim();
                    if (!string.IsNullOrEmpty(name)) names.Add(name);
                }
                _videoControllersProbed = true;
                _cachedVideoControllers = names.Count == 0 ? Array.Empty<string>() : names.ToArray();
            }
            catch
            {
                _videoControllersRetryAfterUtc = DateTime.UtcNow.Add(NegativeProbeBackoff);
            }
            return _cachedVideoControllers ?? Array.Empty<string>();
        }
    }
}
