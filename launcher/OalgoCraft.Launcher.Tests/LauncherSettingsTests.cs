using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class LauncherSettingsTests
{
    private const long GiB = 1024L * 1024 * 1024;

    [Theory]
    [InlineData(6, 4)]
    [InlineData(8, 4)]
    [InlineData(12, 8)]
    [InlineData(16, 10)]
    [InlineData(20, 10)]
    [InlineData(24, 12)]
    [InlineData(32, 12)]
    [InlineData(64, 12)]
    public void ComputeDefaultMemoryGb_ScalesWithHostRamAndLeavesHeadroom(int hostRamGb, int expectedGb)
    {
        var actual = LauncherSettings.ComputeDefaultMemoryGb(hostRamGb * GiB);
        Assert.Equal(expectedGb, actual);
        Assert.InRange(actual, LauncherSettings.MinMemoryGb, Math.Max(LauncherSettings.MinMemoryGb, hostRamGb - 4));
    }
}
