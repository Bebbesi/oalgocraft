using System.Text.Json;

namespace NeoForgeServerManager.Services;

public sealed class AppSettings
{
    public string ServerDirectory { get; set; } = OalgoPackService.DefaultServerDirectory;
    public string JavaPath { get; set; } = "java";
    public string NeoForgeVersion { get; set; } = "";
    public int HeapGigabytes { get; set; } = 12;  // OalgoCraft: 8 GB minimum, 12 GB recommended (JDK 25 ZGC: -Xms8G -Xmx12G -XX:SoftMaxHeapSize=10G)

    // Watchdog settings
    public const string DefaultWatchdogRconMessage5Min = "[OalgoCraft Watchdog] Scheduled server restart in 5 minute(s)!";
    public const string DefaultWatchdogRconMessage1Min = "[OalgoCraft Watchdog] Scheduled server restart in 1 minute(s)!";
    public const string DefaultWatchdogRconMessage30Sec = "[OalgoCraft Watchdog] Scheduled server restart in 30 seconds!";
    public const string DefaultWatchdogRconMessage10Sec = "[OalgoCraft Watchdog] Scheduled server restart in 10 seconds!";
    public const string DefaultWatchdogRconMessageRestart = "[OalgoCraft Watchdog] Scheduled server restart starting now — saving world...";

    public bool WatchdogEnabled { get; set; } = true;
    public bool WatchdogAutoRestartOnCrash { get; set; } = true;
    public int WatchdogFreezeTimeoutSeconds { get; set; } = 120;
    public int WatchdogScheduledRestartMinutes { get; set; } = 0; // 0 = disabled, 1..10080 minutes
    public string WatchdogRconMessage5Min { get; set; } = DefaultWatchdogRconMessage5Min;
    public string WatchdogRconMessage1Min { get; set; } = DefaultWatchdogRconMessage1Min;
    public string WatchdogRconMessage30Sec { get; set; } = DefaultWatchdogRconMessage30Sec;
    public string WatchdogRconMessage10Sec { get; set; } = DefaultWatchdogRconMessage10Sec;
    public string WatchdogRconMessageRestart { get; set; } = DefaultWatchdogRconMessageRestart;
}

public static class SettingsStore
{
    private static readonly string SettingsPath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "OalgoCraftServer", "settings.json");   // OalgoCraft: separate from client launcher settings

    public static AppSettings Load() => Load(SettingsPath);

    internal static AppSettings Load(string settingsPath)
    {
        try
        {
            if (File.Exists(settingsPath))
            {
                var data = JsonSerializer.Deserialize<AppSettings>(File.ReadAllText(settingsPath));
                if (data is not null)
                {
                    if (string.IsNullOrWhiteSpace(data.ServerDirectory))
                        data.ServerDirectory = OalgoPackService.DefaultServerDirectory;
                    if (string.IsNullOrWhiteSpace(data.JavaPath))
                        data.JavaPath = "java";
                    data.NeoForgeVersion ??= "";
                    data.HeapGigabytes = Math.Clamp(data.HeapGigabytes, 2, 128);
                    data.WatchdogFreezeTimeoutSeconds = Math.Max(30, data.WatchdogFreezeTimeoutSeconds);
                    data.WatchdogScheduledRestartMinutes = Math.Clamp(data.WatchdogScheduledRestartMinutes, 0, 10080);
                    // Guard against explicit null values in edited JSON while preserving intentional empty strings.
                    data.WatchdogRconMessage5Min ??= AppSettings.DefaultWatchdogRconMessage5Min;
                    data.WatchdogRconMessage1Min ??= AppSettings.DefaultWatchdogRconMessage1Min;
                    data.WatchdogRconMessage30Sec ??= AppSettings.DefaultWatchdogRconMessage30Sec;
                    data.WatchdogRconMessage10Sec ??= AppSettings.DefaultWatchdogRconMessage10Sec;
                    data.WatchdogRconMessageRestart ??= AppSettings.DefaultWatchdogRconMessageRestart;
                    return data;
                }
            }
        }
        catch { }
        return new AppSettings();
    }

    public static void Save(AppSettings settings) => Save(settings, SettingsPath);

    internal static void Save(AppSettings settings, string settingsPath)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(settingsPath)!);
        var tempPath = settingsPath + ".tmp";
        File.WriteAllText(tempPath, JsonSerializer.Serialize(settings, new JsonSerializerOptions { WriteIndented = true }));
        File.Move(tempPath, settingsPath, true);
    }
}
