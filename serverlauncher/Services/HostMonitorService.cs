using System.Diagnostics;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32;

namespace NeoForgeServerManager.Services;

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
        var (cpuName, coreCount) = ReadCpuInfo();
        var gpu = QueryNvidiaSmi();
        var cuda = CudaDriverProbe.Inspect();
        var cpuTemp = _cpuTemp.Read();
        return new HostSnapshot(cpuName, coreCount, Environment.ProcessorCount, cpu, Math.Max(0, totalGb - freeGb), totalGb,
            gpu.Name, gpu.Utilization, gpu.Temperature, gpu.Clock, gpu.Memory, gpu.Power, gpu.Driver, cuda.ComputeCapability,
            cpuTemp.DisplayText, cpuTemp.Detail);
    }

    public void Dispose() => _cpuTemp.Dispose();

    private static (string Name, int Cores) ReadCpuInfo()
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
                return MissingGpu;
            }
            _ = errorTask;
            if (process.ExitCode != 0) return MissingGpu;
            var line = outputTask.GetAwaiter().GetResult().Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries).FirstOrDefault();
            if (line is null) return MissingGpu;
            var values = line.Split(',').Select(item => item.Trim()).ToArray();
            if (values.Length < 8) return MissingGpu;
            return (values[0], AddSuffix(values[1], "%"), AddSuffix(values[2], "°C"), AddSuffix(values[3], "MHz"), $"{values[4]} / {values[5]} MiB", AddSuffix(values[6], "W"), values[7]);
        }
        catch { return MissingGpu; }
    }

    private static string? FindNvidiaSmi()
    {
        var known = new[]
        {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "NVIDIA Corporation", "NVSMI", "nvidia-smi.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "System32", "nvidia-smi.exe")
        };
        foreach (var path in known) if (File.Exists(path)) return path;
        foreach (var directory in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            try
            {
                var path = Path.Combine(directory.Trim('"'), "nvidia-smi.exe");
                if (File.Exists(path)) return path;
            }
            catch { }
        }
        return null;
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
