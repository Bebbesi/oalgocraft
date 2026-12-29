using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class AppSettingsTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-settings-" + Guid.NewGuid().ToString("N"));

    public AppSettingsTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try { if (Directory.Exists(_tempDir)) Directory.Delete(_tempDir, recursive: true); } catch { }
    }

    [Fact]
    public void Load_MissingFile_ReturnsDefaults()
    {
        var path = Path.Combine(_tempDir, "missing.json");
        var settings = SettingsStore.Load(path);
        Assert.Equal(12, settings.HeapGigabytes);
        Assert.Equal("java", settings.JavaPath);
        Assert.True(settings.WatchdogEnabled);
        Assert.True(settings.WatchdogAutoRestartOnCrash);
        Assert.Equal(120, settings.WatchdogFreezeTimeoutSeconds);
        Assert.Equal(0, settings.WatchdogScheduledRestartMinutes);
        Assert.Equal(AppSettings.DefaultWatchdogRconMessage5Min, settings.WatchdogRconMessage5Min);
    }

    [Fact]
    public void SaveAndLoad_RoundTripsValues()
    {
        var path = Path.Combine(_tempDir, "nested", "settings.json");
        var input = new AppSettings
        {
            ServerDirectory = @"D:\Minecraft\Oalgo",
            JavaPath = @"C:\Java\jdk-25\bin\java.exe",
            NeoForgeVersion = "26.4.0.32-beta",
            HeapGigabytes = 12,
            WatchdogEnabled = false,
            WatchdogAutoRestartOnCrash = false,
            WatchdogFreezeTimeoutSeconds = 90,
            WatchdogScheduledRestartMinutes = 360,
            WatchdogRconMessage5Min = "",
            WatchdogRconMessageRestart = "Restarting!"
        };

        SettingsStore.Save(input, path);
        var loaded = SettingsStore.Load(path);

        Assert.Equal(input.ServerDirectory, loaded.ServerDirectory);
        Assert.Equal(input.JavaPath, loaded.JavaPath);
        Assert.Equal(input.NeoForgeVersion, loaded.NeoForgeVersion);
        Assert.Equal(12, loaded.HeapGigabytes);
        Assert.False(loaded.WatchdogEnabled);
        Assert.False(loaded.WatchdogAutoRestartOnCrash);
        Assert.Equal(90, loaded.WatchdogFreezeTimeoutSeconds);
        Assert.Equal(360, loaded.WatchdogScheduledRestartMinutes);
        Assert.Equal("", loaded.WatchdogRconMessage5Min); // intentional empty string preserved
        Assert.Equal("Restarting!", loaded.WatchdogRconMessageRestart);
    }

    [Fact]
    public void Load_ClampsOutOfRangeValuesAndGuardsExplicitNulls()
    {
        var path = Path.Combine(_tempDir, "settings.json");
        File.WriteAllText(path, """
            {
              "ServerDirectory": null,
              "JavaPath": "   ",
              "NeoForgeVersion": null,
              "HeapGigabytes": 512,
              "WatchdogFreezeTimeoutSeconds": 5,
              "WatchdogScheduledRestartMinutes": 99999,
              "WatchdogRconMessage5Min": null,
              "WatchdogRconMessage1Min": "",
              "WatchdogRconMessage30Sec": null,
              "WatchdogRconMessage10Sec": null,
              "WatchdogRconMessageRestart": null
            }
            """);

        var loaded = SettingsStore.Load(path);

        Assert.Equal(OalgoPackService.DefaultServerDirectory, loaded.ServerDirectory);
        Assert.Equal("java", loaded.JavaPath);
        Assert.Equal("", loaded.NeoForgeVersion);
        Assert.Equal(128, loaded.HeapGigabytes);
        Assert.Equal(30, loaded.WatchdogFreezeTimeoutSeconds);
        Assert.Equal(10080, loaded.WatchdogScheduledRestartMinutes);
        Assert.Equal(AppSettings.DefaultWatchdogRconMessage5Min, loaded.WatchdogRconMessage5Min);
        Assert.Equal("", loaded.WatchdogRconMessage1Min);
        Assert.Equal(AppSettings.DefaultWatchdogRconMessage30Sec, loaded.WatchdogRconMessage30Sec);
        Assert.Equal(AppSettings.DefaultWatchdogRconMessage10Sec, loaded.WatchdogRconMessage10Sec);
        Assert.Equal(AppSettings.DefaultWatchdogRconMessageRestart, loaded.WatchdogRconMessageRestart);
    }

    [Fact]
    public void Load_CorruptJson_FallsBackToDefaults()
    {
        var path = Path.Combine(_tempDir, "bad.json");
        File.WriteAllText(path, "{not valid json");
        var loaded = SettingsStore.Load(path);
        Assert.Equal(12, loaded.HeapGigabytes);
        Assert.Equal("java", loaded.JavaPath);
    }

    [Fact]
    public void ResolveMessages_StripsCrLfAndClampsDrakeMinutesOnLoad()
    {
        var path = Path.Combine(_tempDir, "drake-clamp.json");
        File.WriteAllText(path, """
            {
              "WatchdogDrakeRestartMinutes": 999999,
              "WatchdogMsg300s": "Restart soon\r\nstop",
              "WatchdogDrakeMsg60s": "  Rebooting\n/op bad  "
            }
            """);

        var loaded = SettingsStore.Load(path);
        Assert.Equal(DrakeWatchdogService.MaxRestartMinutes, loaded.WatchdogDrakeRestartMinutes);
        Assert.Equal("Restart soonstop", loaded.ResolveOalgoMessage(300));
        Assert.Equal("Rebooting/op bad", loaded.ResolveDrakeMessage(60));
    }
}
