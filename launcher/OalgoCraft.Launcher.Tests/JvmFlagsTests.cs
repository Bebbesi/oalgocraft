using System.IO;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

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
        var flags = MinecraftLaunchService.GcFlags(GarbageCollector.G1);

        var maxFreeRatio = ParseIntFlag(flags, "-XX:MaxHeapFreeRatio=");
        var minFreeRatio = ParseIntFlag(flags, "-XX:MinHeapFreeRatio=");
        var ihop = ParseIntFlag(flags, "-XX:InitiatingHeapOccupancyPercent=");
        var newSize = ParseIntFlag(flags, "-XX:G1NewSizePercent=");
        var shrunkOccupancy = 100 - maxFreeRatio;

        Assert.Equal(30, minFreeRatio);
        Assert.Equal(80, maxFreeRatio);
        Assert.Equal(15, newSize);
        Assert.True(minFreeRatio < maxFreeRatio, "MinHeapFreeRatio must be strictly less than MaxHeapFreeRatio.");
        Assert.True(shrunkOccupancy < ihop,
            $"Remark-shrunk occupancy ({shrunkOccupancy}%) must stay strictly below IHOP ({ihop}%) to prevent continuous Concurrent Mark thrashing.");
        Assert.Contains("-XX:+G1UseAdaptiveIHOP", flags);
        Assert.Contains("-XX:G1HeapRegionSize=16M", flags);
        Assert.Contains("-XX:G1PeriodicGCInterval=60000", flags);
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
        Assert.DoesNotContain("-XX:+UseCompactObjectHeaders", flags);
    }

    private const long GiB = 1024L * 1024 * 1024;

    [Fact]
    public void CommonGcFlags_BoundMetaspaceDirectMemoryAndNettyArenas_HighSpecHost()
    {
        foreach (var collector in new[] { GarbageCollector.G1, GarbageCollector.Zgc, GarbageCollector.Shenandoah })
        {
            var flags = MinecraftLaunchService.GcFlags(collector, 32 * GiB, processorCount: 16);
            Assert.Contains("-XX:ReservedCodeCacheSize=768m", flags);
            Assert.Contains("-XX:NonNMethodCodeHeapSize=16m", flags);
            Assert.Contains("-XX:MetaspaceSize=1024m", flags);
            Assert.Contains("-XX:SoftRefLRUPolicyMSPerMB=10", flags);
            Assert.Contains("-XX:MaxDirectMemorySize=4G", flags);
            Assert.DoesNotContain("-XX:MaxDirectMemorySize=2G", flags);
            Assert.DoesNotContain("-XX:ParallelGCThreads=4", flags);
            Assert.DoesNotContain("-XX:ConcGCThreads=1", flags);
            Assert.DoesNotContain("-XX:CICompilerCount=2", flags);
            Assert.DoesNotContain("-Dmax.bg.threads=1", flags);
            Assert.DoesNotContain("-Dmax.bg.threads=2", flags);
            Assert.Contains("-Dio.netty.transport.noNative=true", flags);
            Assert.Contains("-Dio.netty.allocator.maxOrder=9", flags);
            Assert.Contains("-Dio.netty.allocator.numHeapArenas=2", flags);
            Assert.Contains("-Dio.netty.allocator.numDirectArenas=2", flags);
            Assert.Contains("-Dio.netty.recycler.maxCapacityPerThread=1024", flags);
            Assert.Contains("-Dio.netty.allocator.useCacheForAllThreads=false", flags);
        }
    }

    [Theory]
    [InlineData(8, 4)]
    [InlineData(16, 8)]
    public void GcFlags_FourCore16GbHost_CapsDirectMemoryAndWorkerThreads(int hostRamGb, int logicalCpus)
    {
        foreach (var collector in new[] { GarbageCollector.G1, GarbageCollector.Zgc, GarbageCollector.Shenandoah })
        {
            var flags = MinecraftLaunchService.GcFlags(collector, hostRamGb * GiB, logicalCpus);
            Assert.Contains("-XX:MaxDirectMemorySize=2G", flags);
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
    public void GcFlags_24GbHost_Gets4GDirectMemory()
    {
        var flags = MinecraftLaunchService.GcFlags(GarbageCollector.G1, 24 * GiB, processorCount: 12);
        Assert.Contains("-XX:MaxDirectMemorySize=4G", flags);
        Assert.DoesNotContain("-XX:ParallelGCThreads=4", flags);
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
            if (Directory.Exists(tempRoot))
                Directory.Delete(tempRoot, recursive: true);
        }
    }
}
