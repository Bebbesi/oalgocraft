using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class LauncherSettingsTests
{
    private const long GiB = 1024L * 1024 * 1024;

    [Theory]
    [InlineData(true, PackChannel.Development, PackChannel.Development)]
    [InlineData(true, PackChannel.Main, PackChannel.Main)]
    [InlineData(false, PackChannel.Development, PackChannel.Main)] // the role was removed, or another account logged in
    public void EffectiveChannel_IsMainForEveryoneButDevelopers(bool developer, PackChannel picked, PackChannel expected) =>
        Assert.Equal(expected, LauncherSettings.EffectiveChannel(developer, picked));

    [Theory]
    [InlineData(6, 4)]
    [InlineData(8, 4)]
    [InlineData(12, 6)]
    [InlineData(16, 8)]
    [InlineData(20, 8)]
    [InlineData(24, 10)]
    [InlineData(32, 12)]
    [InlineData(64, 12)]
    [InlineData(128, 12)]
    public void ComputeDefaultMemoryGb_ScalesWithHostRamAndLeavesHeadroom(int hostRamGb, int expectedGb)
    {
        var actual = LauncherSettings.ComputeDefaultMemoryGb(hostRamGb * GiB);
        Assert.Equal(expectedGb, actual);
        Assert.InRange(actual, LauncherSettings.MinMemoryGb, LauncherSettings.ComputeMaxMemoryGb(hostRamGb * GiB));
        Assert.True(actual <= LauncherSettings.MaxRecommendedMemoryGb);
    }

    [Theory]
    [InlineData(4, 4)]
    [InlineData(8, 4)]
    [InlineData(12, 8)]
    [InlineData(16, 10)]
    [InlineData(20, 14)]
    [InlineData(24, 18)]
    [InlineData(32, 24)]
    [InlineData(36, 28)]
    [InlineData(64, 30)]
    [InlineData(128, 30)]
    public void ComputeMaxMemoryGb_RightSizesCeilingAndLeavesOsVulkanHeadroom(int hostRamGb, int expectedMaxGb)
    {
        Assert.Equal(expectedMaxGb, LauncherSettings.ComputeMaxMemoryGb(hostRamGb * GiB));
        Assert.True(expectedMaxGb <= LauncherSettings.MaxCompressedOopsMemoryGb);
    }
}
