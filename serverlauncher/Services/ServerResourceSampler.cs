using System.Diagnostics;
using System.Runtime.InteropServices;

namespace NeoForgeServerManager.Services;

public sealed record ServerResources(double CpuPercent, double MemoryGb, bool Available);

public sealed class ServerResourceSampler
{
    private static readonly uint ProcessEntry32Size = (uint)Marshal.SizeOf<ProcessEntry32>();

    private Dictionary<(int Pid, long StartTicks), TimeSpan> _previousCpu = new();
    private Dictionary<(int Pid, long StartTicks), TimeSpan> _nextCpu = new();
    private readonly Dictionary<int, List<int>> _children = new();
    private readonly Stack<List<int>> _listPool = new();
    private readonly HashSet<int> _descendants = new();
    private readonly Queue<int> _bfs = new();
    private long _previousTimestamp;

    public ServerResources Sample(int? rootProcessId)
    {
        if (rootProcessId is null) { _previousCpu.Clear(); _nextCpu.Clear(); _previousTimestamp = 0; return new(0, 0, false); }
        var ids = CollectDescendants(rootProcessId.Value);
        _nextCpu.Clear();
        long workingSet = 0;
        foreach (var id in ids)
        {
            try
            {
                using var process = Process.GetProcessById(id);
                var startTicks = 0L;
                try { startTicks = process.StartTime.ToUniversalTime().Ticks; } catch { }
                _nextCpu[(id, startTicks)] = process.TotalProcessorTime;
                workingSet += process.WorkingSet64;
            }
            catch { }
        }
        var now = Stopwatch.GetTimestamp();
        var seconds = _previousTimestamp > 0 ? Stopwatch.GetElapsedTime(_previousTimestamp, now).TotalSeconds : 0d;
        var cpuPercent = 0d;
        if (seconds > 0 && _previousCpu.Count > 0)
        {
            var deltaSeconds = 0d;
            foreach (var (key, current) in _nextCpu)
            {
                if (_previousCpu.TryGetValue(key, out var old))
                    deltaSeconds += Math.Max(0d, (current - old).TotalSeconds);
            }
            cpuPercent = Math.Clamp(deltaSeconds / (seconds * Environment.ProcessorCount) * 100d, 0d, 100d);
        }
        (_previousCpu, _nextCpu) = (_nextCpu, _previousCpu);
        _previousTimestamp = now;
        return new ServerResources(cpuPercent, workingSet / 1024d / 1024d / 1024d, _previousCpu.Count > 0);
    }

    private HashSet<int> CollectDescendants(int root)
    {
        foreach (var used in _children.Values)
        {
            used.Clear();
            _listPool.Push(used);
        }
        _children.Clear();
        _descendants.Clear();
        _bfs.Clear();

        var snapshot = CreateToolhelp32Snapshot(2, 0);
        if (snapshot == new nint(-1))
        {
            _descendants.Add(root);
            return _descendants;
        }
        try
        {
            var entry = new ProcessEntry32 { Size = ProcessEntry32Size };
            if (Process32First(snapshot, ref entry))
            {
                do
                {
                    var parent = (int)entry.ParentProcessId;
                    var pid = (int)entry.ProcessId;
                    if (!_children.TryGetValue(parent, out var list))
                    {
                        list = _listPool.Count > 0 ? _listPool.Pop() : new List<int>(2);
                        _children[parent] = list;
                    }
                    list.Add(pid);
                }
                while (Process32Next(snapshot, ref entry));
            }
        }
        finally { CloseHandle(snapshot); }

        _descendants.Add(root);
        _bfs.Enqueue(root);
        while (_bfs.Count > 0)
        {
            var current = _bfs.Dequeue();
            if (!_children.TryGetValue(current, out var kids)) continue;
            foreach (var kid in kids)
            {
                if (_descendants.Add(kid))
                    _bfs.Enqueue(kid);
            }
        }
        return _descendants;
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
