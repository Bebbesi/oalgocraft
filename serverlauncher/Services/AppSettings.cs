using System.Text;
using System.Text.Json;

namespace NeoForgeServerManager.Services;

public sealed class AppSettings
{
    public string ServerDirectory { get; set; } = OalgoPackService.DefaultServerDirectory;
    public string JavaPath { get; set; } = "java";
    public string NeoForgeVersion { get; set; } = "";
    public int HeapGigabytes { get; set; } = 12;  // OalgoCraft: 8 GB minimum, 12 GB recommended (JDK 25 ZGC: -Xms8G -Xmx12G; SoftMaxHeapSize=Xmx-2G on >=16G)

    // Embedded Web Control Panel settings (disabled by default; LAN binding 0.0.0.0 requires password)
    public const int DefaultWebPanelPort = 8764;
    public const string DefaultWebPanelBindAddress = "127.0.0.1";
    public const string WebPanelBindLan = "0.0.0.0";
    public const string WebPanelBindTailscale = "tailscale";
    public bool WebPanelEnabled { get; set; } = false;
    public bool WebPanelRequirePassword { get; set; } = true;
    public bool WebPanelReadOnly { get; set; } = false;
    public string WebPanelBindAddress { get; set; } = DefaultWebPanelBindAddress;
    public int WebPanelPort { get; set; } = DefaultWebPanelPort;
    public string WebPanelAccessToken { get; set; } = "";

    public static string NormalizeWebPanelBindAddress(string? value)
    {
        var trimmed = value?.Trim() ?? "";
        if (string.Equals(trimmed, WebPanelBindLan, StringComparison.Ordinal))
            return WebPanelBindLan;
        if (string.Equals(trimmed, WebPanelBindTailscale, StringComparison.OrdinalIgnoreCase))
            return WebPanelBindTailscale;
        return DefaultWebPanelBindAddress;
    }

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

    // Watchdog OalgoCraft 5-timer customizable messages (GPUcraft #11; null = default, empty/whitespace = skip)
    public const string DefaultOalgoMsg300s = DefaultWatchdogRconMessage5Min;
    public const string DefaultOalgoMsg60s = DefaultWatchdogRconMessage1Min;
    public const string DefaultOalgoMsg30s = DefaultWatchdogRconMessage30Sec;
    public const string DefaultOalgoMsg10s = DefaultWatchdogRconMessage10Sec;
    public const string DefaultOalgoMsg0s = DefaultWatchdogRconMessageRestart;

    public string? WatchdogMsg300s { get; set; } = DefaultOalgoMsg300s;
    public string? WatchdogMsg60s { get; set; } = DefaultOalgoMsg60s;
    public string? WatchdogMsg30s { get; set; } = DefaultOalgoMsg30s;
    public string? WatchdogMsg10s { get; set; } = DefaultOalgoMsg10s;
    public string? WatchdogMsg0s { get; set; } = DefaultOalgoMsg0s;

    // Watchdog Drake (Windows system reboot) settings — default DISABLED so host never reboots unexpectedly on first launch
    public bool WatchdogDrakeEnabled { get; set; } = false;
    public int WatchdogDrakeRestartMinutes { get; set; } = 0; // 0 = disabled, 1..43200 minutes
    public bool WatchdogDrakeRconWarnings { get; set; } = true;
    public bool WatchdogDrakeWindowsAutostart { get; set; } = true;

    // Watchdog Drake 5-timer customizable messages (null = default, empty/whitespace = skip)
    public const string DefaultDrakeMsg300s = "[Watchdog Drake] Riavvio programmato del sistema tra 5 minuti!";
    public const string DefaultDrakeMsg60s = "[Watchdog Drake] Riavvio programmato del sistema tra 1 minuto!";
    public const string DefaultDrakeMsg30s = "[Watchdog Drake] Riavvio programmato del sistema tra 30 secondi!";
    public const string DefaultDrakeMsg10s = "[Watchdog Drake] Riavvio programmato del sistema tra 10 secondi!";
    public const string DefaultDrakeMsg0s = "[Watchdog Drake] Riavvio programmato del sistema ora — salvataggio del mondo in corso...";

    public string? WatchdogDrakeMsg300s { get; set; } = DefaultDrakeMsg300s;
    public string? WatchdogDrakeMsg60s { get; set; } = DefaultDrakeMsg60s;
    public string? WatchdogDrakeMsg30s { get; set; } = DefaultDrakeMsg30s;
    public string? WatchdogDrakeMsg10s { get; set; } = DefaultDrakeMsg10s;
    public string? WatchdogDrakeMsg0s { get; set; } = DefaultDrakeMsg0s;

    public string? ResolveOalgoMessage(int seconds) => ResolveTimerMessage(seconds switch
    {
        300 => (WatchdogMsg300s, DefaultOalgoMsg300s),
        60 => (WatchdogMsg60s, DefaultOalgoMsg60s),
        30 => (WatchdogMsg30s, DefaultOalgoMsg30s),
        10 => (WatchdogMsg10s, DefaultOalgoMsg10s),
        0 => (WatchdogMsg0s, DefaultOalgoMsg0s),
        _ => (null, "")
    });

    public string? ResolveDrakeMessage(int seconds) => ResolveTimerMessage(seconds switch
    {
        300 => (WatchdogDrakeMsg300s, DefaultDrakeMsg300s),
        60 => (WatchdogDrakeMsg60s, DefaultDrakeMsg60s),
        30 => (WatchdogDrakeMsg30s, DefaultDrakeMsg30s),
        10 => (WatchdogDrakeMsg10s, DefaultDrakeMsg10s),
        0 => (WatchdogDrakeMsg0s, DefaultDrakeMsg0s),
        _ => (null, "")
    });

    public void ResetOalgoMessagesToDefaults()
    {
        WatchdogMsg300s = DefaultOalgoMsg300s;
        WatchdogMsg60s = DefaultOalgoMsg60s;
        WatchdogMsg30s = DefaultOalgoMsg30s;
        WatchdogMsg10s = DefaultOalgoMsg10s;
        WatchdogMsg0s = DefaultOalgoMsg0s;
        WatchdogRconMessage5Min = DefaultWatchdogRconMessage5Min;
        WatchdogRconMessage1Min = DefaultWatchdogRconMessage1Min;
        WatchdogRconMessage30Sec = DefaultWatchdogRconMessage30Sec;
        WatchdogRconMessage10Sec = DefaultWatchdogRconMessage10Sec;
        WatchdogRconMessageRestart = DefaultWatchdogRconMessageRestart;
    }

    public void ResetDrakeMessagesToDefaults()
    {
        WatchdogDrakeMsg300s = DefaultDrakeMsg300s;
        WatchdogDrakeMsg60s = DefaultDrakeMsg60s;
        WatchdogDrakeMsg30s = DefaultDrakeMsg30s;
        WatchdogDrakeMsg10s = DefaultDrakeMsg10s;
        WatchdogDrakeMsg0s = DefaultDrakeMsg0s;
    }

    private static string? ResolveTimerMessage((string? Configured, string Fallback) pair)
    {
        var raw = pair.Configured is null ? pair.Fallback : pair.Configured;
        if (string.IsNullOrWhiteSpace(raw)) return null;
        var cleaned = raw.Replace("\r", "").Replace("\n", "").Trim();
        return cleaned.Length == 0 ? null : cleaned;
    }
}

public static class SettingsStore
{
    private static readonly UTF8Encoding Utf8NoBom = new(encoderShouldEmitUTF8Identifier: false);
    private static readonly JsonSerializerOptions WriteOptions = new() { WriteIndented = true };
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
                    data.WebPanelPort = data.WebPanelPort is >= 1024 and <= 65535
                        ? data.WebPanelPort
                        : AppSettings.DefaultWebPanelPort;
                    data.WebPanelBindAddress = AppSettings.NormalizeWebPanelBindAddress(data.WebPanelBindAddress);
                    data.WebPanelAccessToken ??= "";
                    data.WatchdogFreezeTimeoutSeconds = Math.Max(30, data.WatchdogFreezeTimeoutSeconds);
                    data.WatchdogScheduledRestartMinutes = Math.Clamp(data.WatchdogScheduledRestartMinutes, 0, 10080);
                    data.WatchdogDrakeRestartMinutes = Math.Clamp(data.WatchdogDrakeRestartMinutes, 0, DrakeWatchdogService.MaxRestartMinutes);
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
        var dir = Path.GetDirectoryName(settingsPath);
        if (!string.IsNullOrWhiteSpace(dir)) Directory.CreateDirectory(dir);
        var tempPath = $"{settingsPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            File.WriteAllText(tempPath, JsonSerializer.Serialize(settings, WriteOptions), Utf8NoBom);
            File.Move(tempPath, settingsPath, overwrite: true);
        }
        finally
        {
            try { if (File.Exists(tempPath)) File.Delete(tempPath); } catch { }
        }
    }
}
