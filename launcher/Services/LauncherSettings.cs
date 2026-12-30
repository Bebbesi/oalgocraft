using System.IO;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace OalgoCraft.Launcher.Services;

/// <summary>The Java garbage collectors the player can pick; the launcher's flags for each are in MinecraftLaunchService.</summary>
public enum GarbageCollector
{
    Zgc,
    G1,
    Shenandoah
}

/// <summary>
/// Where the pack comes from. Main: the R2 bucket "mod" and the latest GitHub release. Development (developers only):
/// the R2 bucket "development" and the newest GitHub release, pre-releases included.
/// </summary>
public enum PackChannel
{
    Main,
    Development
}

/// <summary>Launcher preferences, kept next to the account file in %APPDATA%\OalgoCraftLauncher.</summary>
public static class LauncherSettings
{
    public const int MinMemoryGb = 4;
    // Cap at 30 GB so HotSpot keeps UseCompressedOops enabled (above ~31.9 GB CompressedOops silently
    // turns off, inflating every object reference from 4 bytes to 8 bytes and increasing live heap ~35%).
    public const int MaxCompressedOopsMemoryGb = 30;
    public const GarbageCollector DefaultGarbageCollector = GarbageCollector.G1;

    /// <summary>
    /// Host-RAM-aware default heap allocation (clamped to MinMemoryGb..MaxMemoryGb):
    /// 12 GB on >=24 GB hosts, 8 GB on >=16 GB hosts, 6 GB on smaller hosts.
    /// </summary>
    public static int DefaultMemoryGb =>
        ComputeDefaultMemoryGb(GC.GetGCMemoryInfo().TotalAvailableMemoryBytes);

    public static int ComputeDefaultMemoryGb(long totalAvailableMemoryBytes)
    {
        var totalGb = (int)Math.Round(totalAvailableMemoryBytes / (1024.0 * 1024 * 1024));
        var maxGb = ComputeMaxMemoryGb(totalAvailableMemoryBytes);
        var desired = totalGb >= 24 ? 12 : totalGb >= 16 ? 8 : 6;
        return Math.Clamp(desired, MinMemoryGb, maxGb);
    }

    /// <summary>
    /// Maximum client heap for the given host RAM: leaves 4 GB for Windows and native Vulkan/DH memory
    /// (minimum 4 GB) and caps at 30 GB so HotSpot keeps UseCompressedOops enabled.
    /// </summary>
    public static int ComputeMaxMemoryGb(long totalAvailableMemoryBytes)
    {
        var totalGb = (int)Math.Round(totalAvailableMemoryBytes / (1024.0 * 1024 * 1024));
        return Math.Clamp(totalGb - 4, MinMemoryGb, MaxCompressedOopsMemoryGb);
    }

    private static readonly object SettingsLock = new();

    private static readonly string SettingsFilePath = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
        "OalgoCraftLauncher",
        "settings.json");

    /// <summary>
    /// The most the game may take: leaves 4 GB for Windows and native Vulkan/DH memory (minimum 4 GB),
    /// capped at 30 GB to stay below the 32 GB HotSpot CompressedOops cliff.
    /// </summary>
    public static int MaxMemoryGb =>
        ComputeMaxMemoryGb(GC.GetGCMemoryInfo().TotalAvailableMemoryBytes);

    public static int MemoryGb
    {
        get => Read()["memoryGb"] is JsonValue value && value.TryGetValue(out int gb)
            ? Math.Clamp(gb, MinMemoryGb, MaxMemoryGb)
            : Math.Clamp(DefaultMemoryGb, MinMemoryGb, MaxMemoryGb);
        set => Write("memoryGb", JsonValue.Create(Math.Clamp(value, MinMemoryGb, MaxMemoryGb)));
    }

    /// <summary>The collector the game runs with: G1 unless the player picked another; an unknown value means G1.</summary>
    public static GarbageCollector GarbageCollector
    {
        get => Read()["garbageCollector"] is JsonValue value && value.TryGetValue(out string? name) &&
               Enum.TryParse(name, ignoreCase: true, out GarbageCollector collector) &&
               Enum.IsDefined(collector)
            ? collector
            : DefaultGarbageCollector;
        set => Write("garbageCollector", JsonValue.Create(value.ToString()));
    }

    /// <summary>
    /// Ultra-low-end mode ("Potato Mode"): strips non-essential visual/LOD/shader mods, disables Realistic Leaves
    /// and animations, lowers render distance, and uses a 4 GB-safe JVM memory & GC profile.
    /// </summary>
    public static bool PotatoMode
    {
        get => Read()["potatoMode"] is JsonValue value && value.TryGetValue(out bool enabled) && enabled;
        set => Write("potatoMode", JsonValue.Create(value));
    }

    /// <summary>The channel picked in the menu. Only <see cref="EffectiveChannel"/> says which one is used.</summary>
    public static PackChannel PackChannel
    {
        get => Read()["packChannel"] is JsonValue value && value.TryGetValue(out string? name) &&
               Enum.TryParse(name, ignoreCase: true, out PackChannel channel) && Enum.IsDefined(channel)
            ? channel
            : PackChannel.Main;
        set => Write("packChannel", JsonValue.Create(value.ToString()));
    }

    /// <summary>The picked channel for a developer; always Main for everyone else, whatever the settings file says.</summary>
    public static PackChannel EffectiveChannel(bool isDeveloper, PackChannel picked) =>
        isDeveloper ? picked : PackChannel.Main;

    /// <summary>
    /// The folder the player chose for the game (Minecraft, NeoForge, the pack, worlds), or null for the default
    /// %LOCALAPPDATA%\OalgoCraft. Only a full local path counts; anything else falls back to the default.
    /// </summary>
    public static string? GameFolder
    {
        get => Read()["gameFolder"] is JsonValue value && value.TryGetValue(out string? path) &&
               !string.IsNullOrWhiteSpace(path) && Path.IsPathFullyQualified(path)
            ? Path.GetFullPath(path)
            : null;
        set => Write("gameFolder", value is null ? null : JsonValue.Create(Path.GetFullPath(value)));
    }

    private static JsonObject Read()
    {
        lock (SettingsLock)
            return ReadCore();
    }

    private static JsonObject ReadCore()
    {
        try
        {
            if (File.Exists(SettingsFilePath) && JsonNode.Parse(File.ReadAllText(SettingsFilePath)) is JsonObject settings)
                return settings;
        }
        catch (Exception exception) when (exception is IOException or JsonException or UnauthorizedAccessException)
        {
            // A damaged settings file falls back to the defaults.
        }
        return new JsonObject();
    }

    /// <summary>Sets one setting and keeps the others; null removes it.</summary>
    private static void Write(string key, JsonNode? value)
    {
        lock (SettingsLock)
        {
            var settings = ReadCore();
            if (value is null)
                settings.Remove(key);
            else
                settings[key] = value;
            Directory.CreateDirectory(Path.GetDirectoryName(SettingsFilePath)!);
            var temporary = $"{SettingsFilePath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
            try
            {
                File.WriteAllText(temporary, settings.ToJsonString());
                ClearReadOnlyIfPresent(SettingsFilePath);
                File.Move(temporary, SettingsFilePath, overwrite: true);
            }
            finally
            {
                try
                {
                    if (File.Exists(temporary))
                        File.Delete(temporary);
                }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                }
            }
        }
    }

    private static void ClearReadOnlyIfPresent(string path)
    {
        try
        {
            if (!File.Exists(path))
                return;
            var attrs = File.GetAttributes(path);
            if (!attrs.HasFlag(FileAttributes.ReparsePoint) && attrs.HasFlag(FileAttributes.ReadOnly))
                File.SetAttributes(path, attrs & ~FileAttributes.ReadOnly);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
        }
    }
}
