using System.IO;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

[Collection("EnvVars")]
public sealed class JvmFlagsTests
{
    private static int ParseIntFlag(IReadOnlyList<string> flags, string prefix)
    {
        var match = flags.Single(flag => flag.StartsWith(prefix, StringComparison.Ordinal));
        return int.Parse(match[prefix.Length..]);
    }

    [Fact]
    public void G1Flags_AvoidRemarkShrinkVsIhopThrashing()
    {
        var flags = MinecraftLaunchService.GcFlags(GarbageCollector.G1, 32 * GiB, processorCount: 16, configuredMemoryGb: 12);

        var maxFreeRatio = ParseIntFlag(flags, "-XX:MaxHeapFreeRatio=");
        var minFreeRatio = ParseIntFlag(flags, "-XX:MinHeapFreeRatio=");
        var ihop = ParseIntFlag(flags, "-XX:InitiatingHeapOccupancyPercent=");
        var newSize = ParseIntFlag(flags, "-XX:G1NewSizePercent=");
        var maxNewSize = ParseIntFlag(flags, "-XX:G1MaxNewSizePercent=");
        var reserve = ParseIntFlag(flags, "-XX:G1ReservePercent=");
        var maxPauseMs = ParseIntFlag(flags, "-XX:MaxGCPauseMillis=");
        var shrunkOccupancy = 100 - maxFreeRatio;

        Assert.Equal(25, minFreeRatio);
        Assert.Equal(70, maxFreeRatio);
        Assert.Equal(15, newSize);
        Assert.Equal(25, maxNewSize);
        Assert.Equal(15, reserve);
        Assert.Equal(35, ihop);
        Assert.Equal(15, maxPauseMs);
        Assert.True(minFreeRatio < maxFreeRatio, "MinHeapFreeRatio must be strictly less than MaxHeapFreeRatio.");
        Assert.True(shrunkOccupancy < ihop,
            $"Remark-shrunk occupancy ({shrunkOccupancy}%) must stay strictly below IHOP ({ihop}%) to prevent continuous Concurrent Mark thrashing.");
        Assert.Contains("-XX:+G1UseAdaptiveIHOP", flags);
        Assert.Contains("-XX:G1HeapRegionSize=16M", flags);
        Assert.Contains("-XX:G1PeriodicGCInterval=60000", flags);
        Assert.DoesNotContain("-XX:+AlwaysPreTouch", flags);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", flags);
    }

    [Theory]
    [InlineData(4, "-XX:G1HeapRegionSize=8M")]
    [InlineData(6, "-XX:G1HeapRegionSize=8M")]
    [InlineData(7, "-XX:G1HeapRegionSize=8M")]
    [InlineData(8, "-XX:G1HeapRegionSize=16M")]
    [InlineData(12, "-XX:G1HeapRegionSize=16M")]
    [InlineData(16, "-XX:G1HeapRegionSize=16M")]
    [InlineData(30, "-XX:G1HeapRegionSize=16M")]
    public void G1Flags_ScalesRegionSizeAndProtectsHighRamHeapsOnJava25(int configuredMemoryGb, string expectedRegionSize)
    {
        var flags = MinecraftLaunchService.BuildCollectorFlags(
            GarbageCollector.G1, javaMajor: 25, totalAvailableMemoryBytes: 64 * GiB, processorCount: 16,
            potatoMode: false, configuredMemoryGb: configuredMemoryGb);

        Assert.Contains(expectedRegionSize, flags);
        Assert.Single(flags, f => f.StartsWith("-XX:G1HeapRegionSize=", StringComparison.Ordinal));
        Assert.Equal(15, ParseIntFlag(flags, "-XX:MaxGCPauseMillis="));
        Assert.Equal(15, ParseIntFlag(flags, "-XX:G1NewSizePercent="));
        Assert.Equal(25, ParseIntFlag(flags, "-XX:G1MaxNewSizePercent="));
        Assert.Equal(15, ParseIntFlag(flags, "-XX:G1ReservePercent="));
        Assert.Equal(35, ParseIntFlag(flags, "-XX:InitiatingHeapOccupancyPercent="));
        Assert.True(ParseIntFlag(flags, "-XX:CICompilerCount=") >= 2);
        Assert.Contains("-XX:-UseCompactObjectHeaders", flags);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", flags);
    }

    [Fact]
    public void PotatoGcFlags_AvoidRemarkShrinkVsIhopThrashing()
    {
        var flags = MinecraftLaunchService.BuildCollectorFlags(
            GarbageCollector.G1, javaMajor: 25, totalAvailableMemoryBytes: 16 * GiB, processorCount: 8, potatoMode: true);

        var maxFreeRatio = ParseIntFlag(flags, "-XX:MaxHeapFreeRatio=");
        var minFreeRatio = ParseIntFlag(flags, "-XX:MinHeapFreeRatio=");
        var ihop = ParseIntFlag(flags, "-XX:InitiatingHeapOccupancyPercent=");
        var shrunkOccupancy = 100 - maxFreeRatio;

        Assert.True(minFreeRatio < maxFreeRatio, "Potato MinHeapFreeRatio must be strictly less than MaxHeapFreeRatio.");
        Assert.True(shrunkOccupancy < ihop,
            $"Potato Remark-shrunk occupancy ({shrunkOccupancy}%) must stay strictly below IHOP ({ihop}%) to prevent Concurrent Mark thrashing.");
        Assert.Contains("-XX:+G1UseAdaptiveIHOP", flags);
        Assert.Contains("-XX:G1HeapRegionSize=8M", flags);
        Assert.Contains("-XX:+ExplicitGCInvokesConcurrent", flags);
        Assert.DoesNotContain("-XX:+DisableExplicitGC", flags);
        Assert.Contains("-Dio.netty.allocator.type=pooled", flags);
        Assert.Contains("-Dio.netty.allocator.smallCacheSize=32", flags);
        Assert.Contains("-Dio.netty.allocator.normalCacheSize=16", flags);
        Assert.Contains("-Dio.netty.allocator.maxCachedBufferCapacity=8192", flags);
        Assert.Contains("-Dio.netty.allocator.cacheTrimIntervalMillis=5000", flags);
        Assert.DoesNotContain("-XX:+AlwaysPreTouch", flags);
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", flags);
    }

    private const long GiB = 1024L * 1024 * 1024;

    [Fact]
    public void CommonGcFlags_BoundMetaspaceDirectMemoryAndNettyArenas_HighSpecHost()
    {
        foreach (var collector in new[] { GarbageCollector.G1, GarbageCollector.Zgc, GarbageCollector.Shenandoah })
        {
            var flags = MinecraftLaunchService.GcFlags(collector, 32 * GiB, processorCount: 16);
            Assert.Contains("-XX:+ExplicitGCInvokesConcurrent", flags);
            Assert.DoesNotContain("-XX:+DisableExplicitGC", flags);
            Assert.Contains("-XX:ReservedCodeCacheSize=768m", flags);
            Assert.Contains("-XX:NonNMethodCodeHeapSize=16m", flags);
            Assert.Contains("-XX:MetaspaceSize=1024m", flags);
            Assert.Contains("-XX:SoftRefLRUPolicyMSPerMB=10", flags);
            Assert.Contains("-XX:MaxDirectMemorySize=4G", flags);
            Assert.DoesNotContain("-XX:MaxDirectMemorySize=2G", flags);
            Assert.DoesNotContain("-XX:+AlwaysPreTouch", flags);
            Assert.DoesNotContain("-XX:ParallelGCThreads=4", flags);
            Assert.DoesNotContain("-XX:ConcGCThreads=1", flags);
            Assert.DoesNotContain("-XX:CICompilerCount=2", flags);
            Assert.DoesNotContain("-Dmax.bg.threads=1", flags);
            Assert.DoesNotContain("-Dmax.bg.threads=2", flags);
            Assert.Contains("-Dio.netty.transport.noNative=true", flags);
            Assert.Contains("-Dio.netty.allocator.type=pooled", flags);
            Assert.Contains("-Dio.netty.allocator.maxOrder=8", flags);
            Assert.Contains("-Dio.netty.allocator.numHeapArenas=2", flags);
            Assert.Contains("-Dio.netty.allocator.numDirectArenas=2", flags);
            Assert.Contains("-Dio.netty.allocator.smallCacheSize=64", flags);
            Assert.Contains("-Dio.netty.allocator.normalCacheSize=32", flags);
            Assert.Contains("-Dio.netty.allocator.maxCachedBufferCapacity=16384", flags);
            Assert.Contains("-Dio.netty.allocator.cacheTrimIntervalMillis=5000", flags);
            Assert.Contains("-Dio.netty.recycler.maxCapacityPerThread=512", flags);
            Assert.Contains("-Dio.netty.allocator.useCacheForAllThreads=false", flags);
        }
    }

    [Theory]
    [InlineData(8, 4, "-XX:MaxDirectMemorySize=1280m")]
    [InlineData(16, 8, "-XX:MaxDirectMemorySize=1536m")]
    public void GcFlags_FourCore16GbHost_CapsDirectMemoryAndWorkerThreads(int hostRamGb, int logicalCpus, string expectedDirect)
    {
        foreach (var collector in new[] { GarbageCollector.G1, GarbageCollector.Zgc, GarbageCollector.Shenandoah })
        {
            var flags = MinecraftLaunchService.GcFlags(collector, hostRamGb * GiB, logicalCpus);
            Assert.Contains(expectedDirect, flags);
            Assert.Contains("-XX:NonNMethodCodeHeapSize=16m", flags);
            Assert.Contains(hostRamGb >= 16 ? "-XX:MetaspaceSize=1024m" : "-XX:MetaspaceSize=768m", flags);
            Assert.DoesNotContain("-XX:MaxDirectMemorySize=4G", flags);
            Assert.DoesNotContain("-XX:ParallelGCThreads=4", flags);
            if (collector == GarbageCollector.G1)
                Assert.Contains("-XX:ConcGCThreads=1", flags);
            else
                Assert.DoesNotContain("-XX:ConcGCThreads=1", flags);
            Assert.Contains("-XX:CICompilerCount=2", flags);
            Assert.Contains(logicalCpus <= 4 ? "-Dmax.bg.threads=1" : "-Dmax.bg.threads=2", flags);
        }
    }

    [Fact]
    public void GcFlags_24GbHost_Gets2GDirectMemory_AndZgcUsesFastUncommitAndSoftMax()
    {
        var g1Flags = MinecraftLaunchService.GcFlags(GarbageCollector.G1, 24 * GiB, processorCount: 12, configuredMemoryGb: 10);
        Assert.Contains("-XX:MaxDirectMemorySize=2G", g1Flags);
        Assert.Contains("-XX:G1HeapRegionSize=16M", g1Flags);
        Assert.DoesNotContain("-XX:ParallelGCThreads=4", g1Flags);

        var zgc10Fallback = MinecraftLaunchService.GcFlags(GarbageCollector.Zgc, 64 * GiB, processorCount: 32, configuredMemoryGb: 10);
        Assert.Contains("-XX:+UseG1GC", zgc10Fallback);
        Assert.DoesNotContain("-XX:+UseZGC", zgc10Fallback);
        Assert.Contains("-XX:G1HeapRegionSize=16M", zgc10Fallback);

        var zgc12 = MinecraftLaunchService.GcFlags(GarbageCollector.Zgc, 64 * GiB, processorCount: 32, configuredMemoryGb: 12);
        Assert.Contains("-XX:+UseZGC", zgc12);
        Assert.Contains("-XX:ZUncommitDelay=30", zgc12);
        Assert.Contains("-XX:ZAllocationSpikeTolerance=6", zgc12);
        Assert.DoesNotContain(zgc12, f => f.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.Ordinal));
        Assert.DoesNotContain(zgc12, f => f.StartsWith("-XX:ConcGCThreads=", StringComparison.Ordinal));
        Assert.DoesNotContain("-XX:+AlwaysPreTouch", zgc12);

        var zgc14 = MinecraftLaunchService.GcFlags(GarbageCollector.Zgc, 64 * GiB, processorCount: 32, configuredMemoryGb: 14);
        Assert.Contains("-XX:ZUncommitDelay=30", zgc14);
        Assert.Contains("-XX:SoftMaxHeapSize=12G", zgc14);

        var zgc15 = MinecraftLaunchService.GcFlags(GarbageCollector.Zgc, 64 * GiB, processorCount: 32, configuredMemoryGb: 15);
        Assert.Contains("-XX:SoftMaxHeapSize=13G", zgc15);

        var zgc16 = MinecraftLaunchService.GcFlags(GarbageCollector.Zgc, 64 * GiB, processorCount: 32, configuredMemoryGb: 16);
        Assert.Contains("-XX:ZUncommitDelay=30", zgc16);
        Assert.Contains("-XX:SoftMaxHeapSize=14G", zgc16);
        Assert.DoesNotContain("-XX:ConcGCThreads=4", zgc16);

        var zgc20 = MinecraftLaunchService.GcFlags(GarbageCollector.Zgc, 64 * GiB, processorCount: 64, configuredMemoryGb: 20);
        Assert.Contains("-XX:SoftMaxHeapSize=18G", zgc20);
        Assert.Contains("-XX:MaxDirectMemorySize=4G", zgc20);
        Assert.Contains("-XX:ConcGCThreads=8", zgc20);

        var zgc24 = MinecraftLaunchService.GcFlags(GarbageCollector.Zgc, 64 * GiB, processorCount: 32, configuredMemoryGb: 24);
        Assert.Contains("-XX:SoftMaxHeapSize=22G", zgc24);

        var zgc30 = MinecraftLaunchService.GcFlags(GarbageCollector.Zgc, 64 * GiB, processorCount: 32, configuredMemoryGb: 30);
        Assert.Contains("-XX:SoftMaxHeapSize=28G", zgc30);

        var shen32 = MinecraftLaunchService.GcFlags(GarbageCollector.Shenandoah, 64 * GiB, processorCount: 32, configuredMemoryGb: 16);
        Assert.Contains("-XX:ConcGCThreads=4", shen32);

        var g132 = MinecraftLaunchService.GcFlags(GarbageCollector.G1, 64 * GiB, processorCount: 32, configuredMemoryGb: 16);
        Assert.Contains("-XX:ConcGCThreads=3", g132);
        Assert.Contains("-XX:ParallelGCThreads=12", g132);
        Assert.Contains("-XX:G1HeapRegionSize=16M", g132);

        var g124 = MinecraftLaunchService.GcFlags(GarbageCollector.G1, 64 * GiB, processorCount: 32, configuredMemoryGb: 24);
        Assert.Contains("-XX:G1HeapRegionSize=16M", g124);

        Assert.Null(MinecraftLaunchService.ComputeZgcSoftMaxHeapGb(13));
        Assert.Equal(12, MinecraftLaunchService.ComputeZgcSoftMaxHeapGb(14));
        Assert.Equal(13, MinecraftLaunchService.ComputeZgcSoftMaxHeapGb(15));
        Assert.Equal(14, MinecraftLaunchService.ComputeZgcSoftMaxHeapGb(16));
        Assert.Equal(18, MinecraftLaunchService.ComputeZgcSoftMaxHeapGb(20));
        Assert.Equal(22, MinecraftLaunchService.ComputeZgcSoftMaxHeapGb(24));
        Assert.Equal(28, MinecraftLaunchService.ComputeZgcSoftMaxHeapGb(30));

        var (xms, xmx) = MinecraftLaunchService.ComputeMemoryArgs(10, potatoMode: false, 64 * GiB);
        Assert.Equal("-Xms2G", xms);
        Assert.Equal("-Xmx10G", xmx);
    }

    [Fact]
    public void AotCacheService_DefaultsToExplicitOffOnJava25Plus()
    {
        var prevEnable = Environment.GetEnvironmentVariable("OALGO_ENABLE_AOT");
        var prevDisable = Environment.GetEnvironmentVariable("OALGO_DISABLE_AOT");
        var tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-aot-test-" + Guid.NewGuid().ToString("N"));
        try
        {
            Environment.SetEnvironmentVariable("OALGO_ENABLE_AOT", null);
            Environment.SetEnvironmentVariable("OALGO_DISABLE_AOT", null);
            var plan = AotCacheService.Prepare(
                tempRoot,
                Path.Combine(tempRoot, "game"),
                "java.exe",
                25,
                "neoforge-26.4",
                MinecraftLaunchService.GcFlags(GarbageCollector.G1));

            Assert.Equal(AotAction.Disabled, plan.Action);
            Assert.Contains("-XX:AOTMode=off", plan.JvmArgs);
            Assert.False(Directory.Exists(AotCacheService.GetCacheDirectory(tempRoot)));
        }
        finally
        {
            Environment.SetEnvironmentVariable("OALGO_ENABLE_AOT", prevEnable);
            Environment.SetEnvironmentVariable("OALGO_DISABLE_AOT", prevDisable);
            TestCleanup.DeleteDirectorySafe(tempRoot);
        }
    }
}
