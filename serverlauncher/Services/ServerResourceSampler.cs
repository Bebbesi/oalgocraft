using System.Diagnostics;
using System.Runtime.InteropServices;

namespace NeoForgeServerManager.Services;

public sealed record ServerResources(double CpuPercent, double MemoryGb, bool Available);

public sealed class ServerResourceSampler
{
    private Dictionary<int, TimeSpan> _previousCpu = new();
    private long _previousTimestamp;

    public ServerResources Sample(int? rootProcessId)
    {
        if (rootProcessId is null) { _previousCpu.Clear(); _previousTimestamp = 0; return new(0, 0, false); }
        var ids = GetDescendants(rootProcessId.Value);
        var next = new Dictionary<int, TimeSpan>();
        long workingSet = 0;
        foreach (var id in ids)
        {
            try
            {
                using var process = Process.GetProcessById(id);
                next[id] = process.TotalProcessorTime;
                workingSet += process.WorkingSet64;
            }
            catch { }
        }
        var now = Stopwatch.GetTimestamp();
        var seconds = _previousTimestamp > 0 ? Stopwatch.GetElapsedTime(_previousTimestamp, now).TotalSeconds : 0d;
        var cpuPercent = 0d;
        if (seconds > 0 && _previousCpu.Count > 0)
        {
            var deltaSeconds = next.Sum(item => Math.Max(0, (item.Value - (_previousCpu.TryGetValue(item.Key, out var old) ? old : item.Value)).TotalSeconds));
            cpuPercent = Math.Clamp(deltaSeconds / (seconds * Environment.ProcessorCount) * 100, 0, 100);
        }
        _previousCpu = next;
        _previousTimestamp = now;
        return new ServerResources(cpuPercent, workingSet / 1024d / 1024 / 1024, next.Count > 0);
    }

    private static HashSet<int> GetDescendants(int root)
    {
        var processMap = new Dictionary<int, int>();
        var snapshot = CreateToolhelp32Snapshot(2, 0);
        if (snapshot == new nint(-1)) return new HashSet<int> { root };
        try
        {
            var entry = new ProcessEntry32 { Size = (uint)Marshal.SizeOf<ProcessEntry32>() };
            if (Process32First(snapshot, ref entry))
            {
                do { processMap[(int)entry.ProcessId] = (int)entry.ParentProcessId; }
                while (Process32Next(snapshot, ref entry));
            }
        }
        finally { CloseHandle(snapshot); }
        var result = new HashSet<int> { root };
        var changed = true;
        while (changed)
        {
            changed = false;
            foreach (var (pid, parent) in processMap)
                if (!result.Contains(pid) && result.Contains(parent)) { result.Add(pid); changed = true; }
        }
        return result;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct ProcessEntry32
    {
        public ProcessEntry32() { ExecutableFile = string.Empty; }
        public uint Size;
        public uint Usage;
        public uint ProcessId;
        public nint DefaultHeapId;
        public uint ModuleId;
        public uint Threads;
        public uint ParentProcessId;
        public int PriorityBase;
        public uint Flags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] public string ExecutableFile = "";
    }

    [DllImport("kernel32.dll", SetLastError = true)] private static extern nint CreateToolhelp32Snapshot(uint flags, uint processId);
    [DllImport("kernel32.dll", EntryPoint = "Process32FirstW", CharSet = CharSet.Unicode, SetLastError = true)] private static extern bool Process32First(nint snapshot, ref ProcessEntry32 entry);
    [DllImport("kernel32.dll", EntryPoint = "Process32NextW", CharSet = CharSet.Unicode, SetLastError = true)] private static extern bool Process32Next(nint snapshot, ref ProcessEntry32 entry);
    [DllImport("kernel32.dll", SetLastError = true)] private static extern bool CloseHandle(nint handle);
}
