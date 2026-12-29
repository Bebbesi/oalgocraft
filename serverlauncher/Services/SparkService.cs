using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace NeoForgeServerManager.Services;

public enum SparkProfilerPreset
{
    Manual,
    Seconds30,
    Minutes1,
    Minutes5,
    TicksOver50Ms,
    TicksOver100Ms
}

public sealed record SparkTpsSnapshot(
    string? TpsSummary,
    string? TickDurationSummary,
    string? CpuSummary);

public sealed record SparkHealthSnapshot(
    string? TpsSummary,
    string? TickDurationSummary,
    string? MemorySummary,
    string? CpuSummary);

public sealed record SparkReportEntry(
    DateTimeOffset CreatedAt,
    string Kind,
    string Url);

/// <summary>
/// Helpers for Spark profiler commands, formatting cleanup, URL extraction from RCON/console/logs,
/// TPS/Health output parsing, and report history persistence.
/// </summary>
public static class SparkService
{
    private static readonly Regex MinecraftFormatRegex = new(@"§.", RegexOptions.Compiled);
    private static readonly Regex AnsiEscapeRegex = new(@"\x1b\[[0-9;]*[A-Za-z]", RegexOptions.Compiled);
    private static readonly Regex LogHeaderRegex = new(@"^(?:\[[^\]]+\]\s+){1,3}(?:\[[^\]]+\]:\s*)?", RegexOptions.Compiled);
    private static readonly Regex SparkUrlRegex = new(@"https://spark\.lucko\.me/[A-Za-z0-9_-]+", RegexOptions.Compiled | RegexOptions.IgnoreCase);
    private static readonly Regex MemoryLineRegex = new(@"(\d+(?:\.\d+)?\s*[KMGT]?B\s*/\s*\d+(?:\.\d+)?\s*[KMGT]?B(?:\s*\(\d+(?:\.\d+)?%\))?)", RegexOptions.Compiled | RegexOptions.IgnoreCase);

    public static string StripFormatting(string? input)
    {
        if (string.IsNullOrEmpty(input)) return "";
        var noAnsi = AnsiEscapeRegex.Replace(input, "");
        return MinecraftFormatRegex.Replace(noAnsi, "");
    }

    /// <summary>Strips leading NeoForge/MC log headers ([date] [thread/INFO] [logger/]: ) and formatting codes.</summary>
    public static string StripLogPrefix(string? line)
    {
        if (string.IsNullOrEmpty(line)) return "";
        var clean = StripFormatting(line).TrimStart();
        var stripped = LogHeaderRegex.Replace(clean, "");
        if (stripped.StartsWith(":", StringComparison.Ordinal))
            stripped = stripped[1..].TrimStart();
        return stripped.TrimEnd('\r', '\n');
    }

    public static bool IsSparkConsoleLine(string? line)
    {
        if (string.IsNullOrWhiteSpace(line)) return false;
        var raw = StripFormatting(line);
        if (raw.Contains("spark-worker-pool", StringComparison.OrdinalIgnoreCase) ||
            raw.Contains("[spark]", StringComparison.OrdinalIgnoreCase) ||
            raw.Contains("[⚡]", StringComparison.Ordinal) ||
            raw.Contains("spark.lucko.me", StringComparison.OrdinalIgnoreCase))
        {
            return true;
        }

        var body = StripLogPrefix(raw).Trim();
        if (body.Length == 0) return false;
        return body.StartsWith(">", StringComparison.Ordinal) ||
               body.StartsWith("TPS from last", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("Tick durations", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("CPU usage", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("Memory usage", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("Heap", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("Disk usage", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("Network", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("GC ", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("G1 ", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("Profiler ", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("Tick monitor", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("Uploading ", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("The profiler", StringComparison.OrdinalIgnoreCase) ||
               body.StartsWith("A profiler", StringComparison.OrdinalIgnoreCase);
    }

    public static long GetLatestLogLength(string serverDirectory)
    {
        try
        {
            var logPath = Path.Combine(serverDirectory, "logs", "latest.log");
            return File.Exists(logPath) ? new FileInfo(logPath).Length : 0L;
        }
        catch { return 0L; }
    }

    private const long MaxDeltaReadBytes = 4L * 1024 * 1024;
    private const long MaxTailScanBytes = 4L * 1024 * 1024;

    public static string[] ReadLogDelta(string serverDirectory, long startOffset)
    {
        try
        {
            var logPath = Path.Combine(serverDirectory, "logs", "latest.log");
            if (!File.Exists(logPath)) return Array.Empty<string>();
            using var fs = new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            var safeOffset = startOffset >= 0 && startOffset <= fs.Length ? startOffset : 0L;
            var clipped = false;
            if (fs.Length - safeOffset > MaxDeltaReadBytes)
            {
                safeOffset = fs.Length - MaxDeltaReadBytes;
                clipped = true;
            }
            fs.Seek(safeOffset, SeekOrigin.Begin);
            using var reader = new StreamReader(fs, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
            var text = reader.ReadToEnd();
            if (clipped)
            {
                var firstBreak = text.IndexOf('\n');
                if (firstBreak >= 0) text = text[(firstBreak + 1)..];
            }
            if (string.IsNullOrEmpty(text)) return Array.Empty<string>();
            return text.Split(new[] { "\r\n", "\n" }, StringSplitOptions.RemoveEmptyEntries);
        }
        catch { return Array.Empty<string>(); }
    }

    public static bool TryExtractSparkUrl(string? line, out string url)
    {
        url = "";
        if (string.IsNullOrWhiteSpace(line)) return false;
        var clean = StripFormatting(line);
        var match = SparkUrlRegex.Match(clean);
        if (!match.Success) return false;
        url = match.Value;
        return true;
    }

    public static string BuildProfilerStartCommand(SparkProfilerPreset preset) => preset switch
    {
        SparkProfilerPreset.Manual => "spark profiler start",
        SparkProfilerPreset.Seconds30 => "spark profiler start --timeout 30",
        SparkProfilerPreset.Minutes1 => "spark profiler start --timeout 60",
        SparkProfilerPreset.Minutes5 => "spark profiler start --timeout 300",
        SparkProfilerPreset.TicksOver50Ms => "spark profiler start --only-ticks-over 50",
        SparkProfilerPreset.TicksOver100Ms => "spark profiler start --only-ticks-over 100",
        _ => "spark profiler start"
    };

    public static SparkTpsSnapshot ParseTpsOutput(string? raw)
    {
        var clean = StripFormatting(raw);
        if (string.IsNullOrWhiteSpace(clean))
            return new SparkTpsSnapshot(null, null, null);

        var lines = clean.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)
            .Select(l => l.Trim())
            .Where(l => l.Length > 0)
            .ToArray();

        string? tps = null;
        string? tickDur = null;
        string? cpu = null;

        for (var i = 0; i < lines.Length; i++)
        {
            var l = lines[i];
            if (tps is null && l.Contains("TPS from last", StringComparison.OrdinalIgnoreCase))
            {
                if (i + 1 < lines.Length) tps = CleanValueLine(lines[i + 1]);
            }
            else if (tickDur is null && l.Contains("Tick durations", StringComparison.OrdinalIgnoreCase))
            {
                if (i + 1 < lines.Length) tickDur = CleanValueLine(lines[i + 1]);
            }
            else if (cpu is null && l.Contains("CPU usage", StringComparison.OrdinalIgnoreCase))
            {
                var parts = new List<string>();
                if (i + 1 < lines.Length && lines[i + 1].Contains('%')) parts.Add(CleanValueLine(lines[i + 1]));
                if (i + 2 < lines.Length && lines[i + 2].Contains('%')) parts.Add(CleanValueLine(lines[i + 2]));
                if (parts.Count > 0) cpu = string.Join(" · ", parts);
            }
        }

        return new SparkTpsSnapshot(tps, tickDur, cpu);
    }

    public static SparkHealthSnapshot ParseHealthOutput(string? raw)
    {
        var tpsSnap = ParseTpsOutput(raw);
        var clean = StripFormatting(raw);
        if (string.IsNullOrWhiteSpace(clean))
            return new SparkHealthSnapshot(null, null, null, null);

        var lines = clean.Split(new[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries)
            .Select(l => l.Trim())
            .Where(l => l.Length > 0)
            .ToArray();

        string? memory = null;
        for (var i = 0; i < lines.Length; i++)
        {
            var l = lines[i];
            if (memory is null && l.Contains("Memory usage", StringComparison.OrdinalIgnoreCase))
            {
                var inline = MemoryLineRegex.Match(l);
                if (inline.Success) memory = inline.Groups[1].Value.Trim();
                else if (i + 1 < lines.Length)
                {
                    var next = MemoryLineRegex.Match(lines[i + 1]);
                    memory = next.Success ? next.Groups[1].Value.Trim() : CleanValueLine(lines[i + 1]);
                }
            }
        }
        if (memory is null)
        {
            var anyMem = MemoryLineRegex.Match(clean);
            if (anyMem.Success) memory = anyMem.Groups[1].Value.Trim();
        }

        return new SparkHealthSnapshot(tpsSnap.TpsSummary, tpsSnap.TickDurationSummary, memory, tpsSnap.CpuSummary);
    }

    public static string? TryFindLatestSparkUrlInLog(string serverDirectory, int maxLines = 150)
    {
        try
        {
            if (maxLines <= 0) return null;
            var logPath = Path.Combine(serverDirectory, "logs", "latest.log");
            if (!File.Exists(logPath)) return null;
            using var fs = new FileStream(logPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
            var tailBytes = Math.Min(MaxTailScanBytes, Math.Max(256L * 1024, (long)maxLines * 512L));
            var start = Math.Max(0L, fs.Length - tailBytes);
            fs.Seek(start, SeekOrigin.Begin);
            using var reader = new StreamReader(fs, Encoding.UTF8, detectEncodingFromByteOrderMarks: true);
            if (start > 0)
            {
                // Discard the partial leading line where the tail seek landed mid-line.
                _ = reader.ReadLine();
            }
            var recent = new Queue<string>(maxLines + 1);
            while (reader.ReadLine() is { } line)
            {
                if (recent.Count >= maxLines) recent.Dequeue();
                recent.Enqueue(line);
            }
            string? found = null;
            foreach (var l in recent)
            {
                if (TryExtractSparkUrl(l, out var url))
                    found = url;
            }
            return found;
        }
        catch
        {
            return null;
        }
    }

    private static string CleanValueLine(string line)
    {
        var s = line.Trim();
        if (s.StartsWith(">", StringComparison.Ordinal)) s = s[1..].Trim();
        if (s.StartsWith("[⚡]", StringComparison.Ordinal)) s = s[3..].Trim();
        return s;
    }
}

public sealed class SparkReportHistory
{
    public const int MaxEntries = 30;

    private static readonly JsonSerializerOptions JsonOpts = new() { WriteIndented = true };
    private readonly string _path;
    private readonly object _lock = new();
    private List<SparkReportEntry> _entries;

    public SparkReportHistory(string? historyPath = null)
    {
        _path = historyPath ?? Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            "OalgoCraftServer",
            "spark-history.json");
        _entries = LoadFromDisk(_path);
    }

    public IReadOnlyList<SparkReportEntry> Entries
    {
        get
        {
            lock (_lock)
            {
                return _entries.ToArray();
            }
        }
    }

    public bool AddOrPromote(string kind, string url, DateTimeOffset? createdAt = null)
    {
        if (string.IsNullOrWhiteSpace(url)) return false;
        var trimmedUrl = url.Trim();
        var trimmedKind = string.IsNullOrWhiteSpace(kind) ? "Profiler" : kind.Trim();
        var stamp = createdAt ?? DateTimeOffset.UtcNow;

        lock (_lock)
        {
            _entries.RemoveAll(e => e.Url.Equals(trimmedUrl, StringComparison.OrdinalIgnoreCase));
            _entries.Insert(0, new SparkReportEntry(stamp, trimmedKind, trimmedUrl));
            if (_entries.Count > MaxEntries)
                _entries.RemoveRange(MaxEntries, _entries.Count - MaxEntries);
            SaveToDisk(_path, _entries);
            return true;
        }
    }

    private static List<SparkReportEntry> LoadFromDisk(string path)
    {
        try
        {
            if (File.Exists(path))
            {
                var list = JsonSerializer.Deserialize<List<SparkReportEntry>>(File.ReadAllText(path));
                if (list is not null) return list;
            }
        }
        catch { }
        return new List<SparkReportEntry>();
    }

    private static void SaveToDisk(string path, List<SparkReportEntry> entries)
    {
        string? tmp = null;
        try
        {
            var dir = Path.GetDirectoryName(path);
            if (!string.IsNullOrWhiteSpace(dir)) Directory.CreateDirectory(dir);
            tmp = $"{path}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
            File.WriteAllText(tmp, JsonSerializer.Serialize(entries, JsonOpts), new UTF8Encoding(false));
            File.Move(tmp, path, overwrite: true);
        }
        catch { }
        finally
        {
            if (tmp is not null)
            {
                try { if (File.Exists(tmp)) File.Delete(tmp); } catch { }
            }
        }
    }
}
