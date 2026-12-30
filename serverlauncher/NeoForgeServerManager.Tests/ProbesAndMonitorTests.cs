using System.IO.Compression;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class ProbesAndMonitorTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-probe-" + Guid.NewGuid().ToString("N"));

    public ProbesAndMonitorTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try { if (Directory.Exists(_tempDir)) Directory.Delete(_tempDir, recursive: true); } catch { }
    }

    [Theory]
    [InlineData("nvrtc64_120_0.dll", 120, true)]
    [InlineData("nvrtc64_121_0.dll", 121, true)]
    [InlineData("nvrtc64_12_0.dll", 12, true)]
    [InlineData("nvrtc64_130_0.dll", 130, false)]
    [InlineData("nvrtc64_118_0.dll", 118, false)]
    [InlineData("unrelated.dll", 0, false)]
    public void NvidiaToolkitDetector_ParsesAndChecksCuda12(string fileName, int expectedVersion, bool expectedCuda12)
    {
        Assert.Equal(expectedVersion, NvidiaToolkitDetector.ParseVersion(fileName));
        Assert.Equal(expectedCuda12, NvidiaToolkitDetector.IsCuda12(fileName));
    }

    [Fact]
    public void WorldgenIntegrationMonitor_ParsesDispatchStatsAndTickTelemetry()
    {
        var v2 = WorldgenIntegrationMonitor.ParseDispatchStats(
            "vram=512.0/4096MB gpuActive=12, gpuPassive=30 cpuUnisonOverflow=4 gpuCells=12345");
        Assert.Contains("12", v2);
        Assert.Contains("30", v2);
        Assert.Contains("512.0/4096MB", v2);

        var v1 = WorldgenIntegrationMonitor.ParseDispatchStats("gpuDispatches=7 gpuCells=999");
        Assert.Contains("999", v1);

        var passive = WorldgenIntegrationMonitor.ParseDispatchStats(
            "GPUCraft passive discovery: 36 dimension(s) scanned (30 UNEXPLORED, 6 PARTIAL)");
        Assert.Contains("30 unexplored", passive);

        var (tps, mspt) = WorldgenIntegrationMonitor.ParseTickTelemetry(
            "Overall: Mean tick time: 7.619 ms. Mean TPS: 20.000");
        Assert.Equal("20.000", tps);
        Assert.Equal("7.619 ms", mspt);

        var (estTps, estMspt) = WorldgenIntegrationMonitor.ParseTickTelemetry("lastTick=100.0ms");
        Assert.Equal("10.0", estTps);
        Assert.Equal("100.0 ms", estMspt);
    }

    [Fact]
    public void WorldgenIntegrationMonitor_Read_DetectsBundledDllAndCertification()
    {
        var mods = Path.Combine(_tempDir, "mods");
        var logs = Path.Combine(_tempDir, "logs");
        Directory.CreateDirectory(mods);
        Directory.CreateDirectory(logs);

        var jar = Path.Combine(mods, "gpucraft-2.0.6.jar");
        using (var zip = ZipFile.Open(jar, ZipArchiveMode.Create))
        {
            zip.CreateEntry("META-INF/mods.toml");
        }
        var cpuOnly = WorldgenIntegrationMonitor.Read(_tempDir);
        Assert.True(cpuOnly.ModInstalled);
        Assert.False(cpuOnly.NativeDllBundled);

        using (var zip = ZipFile.Open(jar, ZipArchiveMode.Update))
        {
            zip.CreateEntry("META-INF/native/windows-x86_64/gpucraft_cuda.dll");
        }
        File.WriteAllText(Path.Combine(logs, "latest.log"),
            "[12:00:00] [Server thread/INFO] [GPUCraft]: GPU dispatch CERTIFIED\n" +
            "[12:00:01] [Server thread/INFO] [GPUCraft]: terrain acceleration ACTIVE vram=256.0/4096MB gpuActive=5, gpuPassive=10 cpuUnisonOverflow=0 gpuCells=500\n");

        var certified = WorldgenIntegrationMonitor.Read(_tempDir);
        Assert.True(certified.ModInstalled);
        Assert.True(certified.NativeDllBundled);
        Assert.True(certified.ParityPassed);
        Assert.True(certified.WorkloadObserved);
        Assert.Contains("CERTIFIED", certified.Summary);

        // Unchanged inputs hit the cached snapshot cleanly
        var cachedRepeat = WorldgenIntegrationMonitor.Read(_tempDir);
        Assert.Same(certified, cachedRepeat);

        // ServerResourceSampler reuses pooled lists across consecutive samples and resets cleanly on null
        var sampler = new ServerResourceSampler();
        var s1 = sampler.Sample(Environment.ProcessId);
        var s2 = sampler.Sample(Environment.ProcessId);
        Assert.True(s1.Available);
        Assert.True(s2.Available);
        Assert.True(s2.MemoryGb > 0);
        Assert.False(sampler.Sample(null).Available);
    }
}
