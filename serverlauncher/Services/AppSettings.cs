using System.Text.Json;

namespace NeoForgeServerManager.Services;

public sealed class AppSettings
{
    public string ServerDirectory { get; set; } = OalgoPackService.DefaultServerDirectory;
    public string JavaPath { get; set; } = "java";
    public string NeoForgeVersion { get; set; } = "";
    public int HeapGigabytes { get; set; } = 8;   // OalgoCraft: 8 GB is the tested minimum (documentation/SERVER.md)

    // Watchdog settings
    public bool WatchdogEnabled { get; set; } = true;
    public bool WatchdogAutoRestartOnCrash { get; set; } = true;
    public int WatchdogFreezeTimeoutSeconds { get; set; } = 120;
    public int WatchdogScheduledRestartMinutes { get; set; } = 0; // 0 = disabled, 1..10080 minutes
}

public static class SettingsStore
{
    private static readonly string SettingsPath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "OalgoCraftServer", "settings.json");   // OalgoCraft: separate from client launcher settings

    public static AppSettings Load()
    {
        try
        {
            if (File.Exists(SettingsPath))
            {
                var data = JsonSerializer.Deserialize<AppSettings>(File.ReadAllText(SettingsPath));
                if (data is not null) return data;
            }
        }
        catch { }
        return new AppSettings();
    }

    public static void Save(AppSettings settings)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(SettingsPath)!);
        var tempPath = SettingsPath + ".tmp";
        File.WriteAllText(tempPath, JsonSerializer.Serialize(settings, new JsonSerializerOptions { WriteIndented = true }));
        File.Move(tempPath, SettingsPath, true);
    }
}
