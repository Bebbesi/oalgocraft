using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Manages "Potato Mode" (Modalità Patata) for low-end / 4 GB RAM / Intel UHD PCs.
///
/// <para>
/// When enabled:
/// <list type="bullet">
///   <item>Moves purely cosmetic, shader, LOD, and non-essential client/optional mods out of <c>mods/</c> into
///   <c>mods/_disabled_potato/</c> (every stripped mod is verified optional for joining the OalgoCraft server —
///   no required network channels or block/item registries are touched).</item>
///   <item>Excludes those mods from R2/zip sync and update diffs so the launcher neither re-downloads them nor
///   nags about missing updates.</item>
///   <item>Snapshots user config files once into <c>.oalgocraft-potato-backup/</c> and applies aggressive low-end
///   settings: disables Realistic Leaves (<c>Better-Leaves</c> pack + <c>cutoutLeaves:false</c>), disables shaders
///   (<c>iris.properties</c>), disables Falling Leaves particles, lowers render/simulation distance to 4, disables
///   clouds/smooth lighting/animations/entity shadows, and caps Sodium chunk builder threads to 1.</item>
/// </list>
/// When disabled, all moved mods and snapshotted config files are cleanly restored.
/// </para>
/// </summary>
public static class PotatoModeService
{
    public const string DisabledModsFolderName = "_disabled_potato";
    public const string ConfigBackupFolderName = ".oalgocraft-potato-backup";
    private const string BackupActiveMarker = ".active";

    /// <summary>
    /// Case-insensitive filename prefixes of jars that are strictly non-essential for joining and playing on the
    /// OalgoCraft server:
    /// <list type="bullet">
    ///   <item>Client-only cosmetic/heavy suites: AmbientSounds (~84 MB), FancyMenu + watermedia (~38 MB),
    ///   Iris Shaders (~3.2 MB), Radiante RTX, ETF/EMF (~1.5 MB), Better Camera, CrashAssistant (~3.5 MB).</item>
    ///   <item>Verified server-optional jars (optional/zero PayloadRegistrar, zero block/item registries):
    ///   Distant Horizons + DistantHorizonsSeedGen (~14.5 MB), Spark (~4.8 MB), ServerCore (~1.5 MB).</item>
    /// </list>
    /// Performance mods (<c>Sodium-Suite</c>, <c>moreculling</c>, <c>ClientQoL-Suite</c> for ImmediatelyFast/BadOptimizations/DynamicFPS,
    /// <c>TR7ZW-Suite</c> for EntityCulling, <c>ferritecore</c>, <c>lithium</c>) and <c>oalgocraft-client</c> are kept.
    /// </summary>
    internal static readonly string[] ExcludedModPrefixes =
    [
        "AmbientSounds-Suite",
        "FancyMenu-Suite",
        "iris",
        "radiante",
        "ETF-EMF-Suite",
        "better-camera",
        "CrashAssistant",
        "DistantHorizons",
        "spark",
        "servercore",
    ];

    private static readonly string[] BackedUpRelativeConfigs =
    [
        "options.txt",
        "config/sodium-options.json",
        "config/sodium-extra-options.json",
        "config/iris.properties",
        "config/fallingleaves-client.toml",
    ];

    private static readonly (string Key, string Value)[] PotatoOptionsOverrides =
    [
        ("renderDistance", "4"),
        ("simulationDistance", "4"),
        ("entityDistanceScaling", "0.5"),
        ("cutoutLeaves", "false"),
        ("renderClouds", "\"false\""),
        ("particles", "2"),
        ("ao", "false"),
        ("biomeBlendRadius", "0"),
        ("mipmapLevels", "0"),
        ("entityShadows", "false"),
        ("enableVsync", "true"),
        ("maxFps", "60"),
    ];

    private static readonly Regex IrisEnableShadersPattern = new(
        @"^(\s*enableShaders\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);

    private static readonly Regex FallingLeavesEnabledPattern = new(
        @"^(\s*enabled\s*=\s*)true\b", RegexOptions.Multiline | RegexOptions.Compiled);

    public static bool IsPotatoExcludedMod(string? fileName)
    {
        if (string.IsNullOrWhiteSpace(fileName) || !PackSyncService.IsPlainJarName(fileName))
            return false;
        foreach (var prefix in ExcludedModPrefixes)
        {
            if (fileName.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                return true;
        }
        return false;
    }

    public static bool ShouldExcludeRemoteMod(string? modName, bool potatoMode) =>
        potatoMode && IsPotatoExcludedMod(modName);

    /// <summary>
    /// Applies both mod stripping/restoration and config tuning/restoration for <paramref name="gameDirectory"/>.
    /// Safe to call repeatedly (idempotent).
    /// </summary>
    public static void ApplyAll(string gameDirectory, bool potatoMode, Action<string>? log = null)
    {
        if (string.IsNullOrWhiteSpace(gameDirectory) || !Directory.Exists(gameDirectory))
            return;

        var modsDirectory = Path.Combine(gameDirectory, "mods");
        if (Directory.Exists(modsDirectory))
            ApplyModsState(modsDirectory, potatoMode, log);

        ApplyConfigState(gameDirectory, potatoMode, log);
    }

    /// <summary>
    /// Moves Potato-excluded jars into <c>mods/_disabled_potato/</c> when <paramref name="potatoMode"/> is true,
    /// or restores them back to <c>mods/</c> when false. Returns the list of moved file names.
    /// </summary>
    public static IReadOnlyList<string> ApplyModsState(string modsDirectory, bool potatoMode, Action<string>? log = null)
    {
        if (string.IsNullOrWhiteSpace(modsDirectory) || !Directory.Exists(modsDirectory))
            return [];

        var writeLog = log ?? LauncherUpdater.Log;
        var backupDir = Path.Combine(modsDirectory, DisabledModsFolderName);
        var moved = new List<string>();

        if (potatoMode)
        {
            try
            {
                foreach (var sourcePath in Directory.EnumerateFiles(modsDirectory, "*.jar", SearchOption.TopDirectoryOnly))
                {
                    var fileName = Path.GetFileName(sourcePath);
                    if (!IsPotatoExcludedMod(fileName))
                        continue;
                    Directory.CreateDirectory(backupDir);
                    var destPath = Path.Combine(backupDir, fileName);
                    File.Move(sourcePath, destPath, overwrite: true);
                    moved.Add(fileName);
                }
                if (moved.Count > 0)
                    writeLog($"PotatoMode: disabled {moved.Count} non-essential mod(s) -> {DisabledModsFolderName}/");
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                writeLog($"PotatoMode: could not disable one or more mods: {exception.Message}");
            }
        }
        else if (Directory.Exists(backupDir))
        {
            try
            {
                foreach (var backupPath in Directory.EnumerateFiles(backupDir, "*.jar", SearchOption.TopDirectoryOnly))
                {
                    var fileName = Path.GetFileName(backupPath);
                    if (!PackSyncService.IsPlainJarName(fileName))
                        continue;
                    var destPath = Path.Combine(modsDirectory, fileName);
                    if (!File.Exists(destPath))
                        File.Move(backupPath, destPath);
                    else
                        File.Delete(backupPath);
                    moved.Add(fileName);
                }
                if (!Directory.EnumerateFileSystemEntries(backupDir).Any())
                    Directory.Delete(backupDir, recursive: false);
                if (moved.Count > 0)
                    writeLog($"PotatoMode: restored {moved.Count} mod(s) from {DisabledModsFolderName}/");
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                writeLog($"PotatoMode: could not restore one or more mods: {exception.Message}");
            }
        }

        return moved;
    }

    /// <summary>
    /// Applies low-end video/Sodium/Iris/FallingLeaves settings (after snapshotting originals) when
    /// <paramref name="potatoMode"/> is true, or restores the snapshot when false.
    /// </summary>
    public static void ApplyConfigState(string gameDirectory, bool potatoMode, Action<string>? log = null)
    {
        if (string.IsNullOrWhiteSpace(gameDirectory) || !Directory.Exists(gameDirectory))
            return;

        var writeLog = log ?? LauncherUpdater.Log;
        var backupRoot = Path.Combine(gameDirectory, ConfigBackupFolderName);
        var markerPath = Path.Combine(backupRoot, BackupActiveMarker);

        if (potatoMode)
        {
            try
            {
                if (!File.Exists(markerPath))
                {
                    Directory.CreateDirectory(backupRoot);
                    foreach (var rel in BackedUpRelativeConfigs)
                    {
                        var src = Path.Combine(gameDirectory, rel.Replace('/', Path.DirectorySeparatorChar));
                        if (!File.Exists(src) || File.GetAttributes(src).HasFlag(FileAttributes.ReparsePoint))
                            continue;
                        var dst = Path.Combine(backupRoot, rel.Replace('/', Path.DirectorySeparatorChar));
                        Directory.CreateDirectory(Path.GetDirectoryName(dst)!);
                        File.Copy(src, dst, overwrite: true);
                    }
                    File.WriteAllText(markerPath, "1\n", new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
                }

                ApplyPotatoOptionsTxt(gameDirectory);
                ApplyPotatoSodiumOptions(Path.Combine(gameDirectory, "config", "sodium-options.json"));
                ApplyPotatoSodiumExtraOptions(Path.Combine(gameDirectory, "config", "sodium-extra-options.json"));
                ApplyPotatoIrisProperties(Path.Combine(gameDirectory, "config", "iris.properties"));
                ApplyPotatoFallingLeavesConfig(Path.Combine(gameDirectory, "config", "fallingleaves-client.toml"));
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException or JsonException)
            {
                writeLog($"PotatoMode: could not apply all config overrides: {exception.Message}");
            }
        }
        else if (File.Exists(markerPath))
        {
            try
            {
                foreach (var rel in BackedUpRelativeConfigs)
                {
                    var backupFile = Path.Combine(backupRoot, rel.Replace('/', Path.DirectorySeparatorChar));
                    if (!File.Exists(backupFile))
                        continue;
                    var targetFile = Path.Combine(gameDirectory, rel.Replace('/', Path.DirectorySeparatorChar));
                    if (File.Exists(targetFile) && File.GetAttributes(targetFile).HasFlag(FileAttributes.ReparsePoint))
                        continue;
                    Directory.CreateDirectory(Path.GetDirectoryName(targetFile)!);
                    File.Copy(backupFile, targetFile, overwrite: true);
                }
                Directory.Delete(backupRoot, recursive: true);
                writeLog("PotatoMode: restored original video/config files.");
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                writeLog($"PotatoMode: could not fully restore config backup: {exception.Message}");
            }
        }
    }

    internal static void ApplyPotatoOptionsTxt(string gameDirectory)
    {
        var optionsPath = Path.Combine(gameDirectory, "options.txt");
        if (File.Exists(optionsPath) && File.GetAttributes(optionsPath).HasFlag(FileAttributes.ReparsePoint))
            return;

        List<string> lines;
        if (File.Exists(optionsPath))
        {
            lines = File.ReadAllLines(optionsPath).ToList();
        }
        else
        {
            var defaultOptions = Path.Combine(gameDirectory, "config", "defaultoptions", "options.txt");
            lines = File.Exists(defaultOptions) ? File.ReadAllLines(defaultOptions).ToList() : [];
        }

        var seen = new HashSet<string>(StringComparer.Ordinal);
        for (var i = 0; i < lines.Count; i++)
        {
            var colon = lines[i].IndexOf(':');
            if (colon <= 0)
                continue;
            var key = lines[i][..colon];

            if (string.Equals(key, "resourcePacks", StringComparison.Ordinal))
            {
                seen.Add("resourcePacks");
                lines[i] = "resourcePacks:" + StripBetterLeavesFromResourcePacks(lines[i][(colon + 1)..]);
                continue;
            }

            if (string.Equals(key, "graphicsMode", StringComparison.Ordinal))
            {
                lines[i] = "graphicsMode:0";
                continue;
            }

            foreach (var (overrideKey, overrideValue) in PotatoOptionsOverrides)
            {
                if (string.Equals(key, overrideKey, StringComparison.Ordinal))
                {
                    lines[i] = $"{overrideKey}:{overrideValue}";
                    seen.Add(overrideKey);
                    break;
                }
            }
        }

        foreach (var (overrideKey, overrideValue) in PotatoOptionsOverrides)
        {
            if (!seen.Contains(overrideKey))
                lines.Add($"{overrideKey}:{overrideValue}");
        }

        WriteAtomicUtf8(optionsPath, string.Join("\n", lines) + "\n");
    }

    internal static string StripBetterLeavesFromResourcePacks(string rawJson)
    {
        try
        {
            var packs = JsonSerializer.Deserialize<List<string>>(rawJson.Trim());
            if (packs is null)
                return rawJson;
            packs.RemoveAll(id =>
                string.Equals(id, OptionsTxtMigration.BetterLeavesPackId, StringComparison.OrdinalIgnoreCase) ||
                string.Equals(id, OptionsTxtMigration.BetterLeavesPackId + ".zip", StringComparison.OrdinalIgnoreCase));
            return JsonSerializer.Serialize(packs);
        }
        catch (JsonException)
        {
            return rawJson;
        }
    }

    private static void ApplyPotatoSodiumOptions(string path)
    {
        if (File.Exists(path) && File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint))
            return;

        JsonObject root;
        try
        {
            root = File.Exists(path) && JsonNode.Parse(File.ReadAllText(path)) is JsonObject existing
                ? existing
                : new JsonObject();
        }
        catch (JsonException)
        {
            root = new JsonObject();
        }

        var perf = root["performance"] as JsonObject ?? new JsonObject();
        root["performance"] = perf;
        perf["chunk_builder_threads"] = 1;
        perf["chunk_build_defer_mode"] = "ONE_FRAME";
        perf["animate_only_visible_textures"] = true;
        perf["use_entity_culling"] = true;
        perf["use_fog_occlusion"] = true;
        perf["use_block_face_culling"] = true;

        var quality = root["quality"] as JsonObject ?? new JsonObject();
        root["quality"] = quality;
        quality["hidden_fluid_culling"] = true;
        quality["improved_fluid_shaping"] = false;
        quality["use_closest_point_entity_sort"] = false;

        WriteAtomicUtf8(path, root.ToJsonString(new JsonSerializerOptions { WriteIndented = true }) + "\n");
    }

    private static void ApplyPotatoSodiumExtraOptions(string path)
    {
        if (File.Exists(path) && File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint))
            return;

        JsonObject root;
        try
        {
            root = File.Exists(path) && JsonNode.Parse(File.ReadAllText(path)) is JsonObject existing
                ? existing
                : new JsonObject();
        }
        catch (JsonException)
        {
            root = new JsonObject();
        }

        var anim = root["animation_settings"] as JsonObject ?? new JsonObject();
        root["animation_settings"] = anim;
        anim["animation"] = false;

        var particles = root["particle_settings"] as JsonObject ?? new JsonObject();
        root["particle_settings"] = particles;
        particles["rain_splash"] = false;
        particles["block_break"] = false;
        particles["block_breaking"] = false;

        var details = root["detail_settings"] as JsonObject ?? new JsonObject();
        root["detail_settings"] = details;
        details["rain_snow"] = false;
        details["stars"] = false;
        details["biome_colors"] = false;

        var render = root["render_settings"] as JsonObject ?? new JsonObject();
        root["render_settings"] = render;
        render["beacon_beam"] = false;
        render["enchanting_table_book"] = false;

        var extra = root["extra_settings"] as JsonObject ?? new JsonObject();
        root["extra_settings"] = extra;
        extra["prevent_shaders"] = true;

        WriteAtomicUtf8(path, root.ToJsonString(new JsonSerializerOptions { WriteIndented = true }) + "\n");
    }

    private static void ApplyPotatoIrisProperties(string path)
    {
        if (!File.Exists(path) || File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint))
            return;

        var text = File.ReadAllText(path);
        var updated = IrisEnableShadersPattern.IsMatch(text)
            ? IrisEnableShadersPattern.Replace(text, "${1}false")
            : text.TrimEnd() + "\nenableShaders=false\n";
        WriteAtomicUtf8(path, updated);
    }

    private static void ApplyPotatoFallingLeavesConfig(string path)
    {
        if (!File.Exists(path) || File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint))
            return;

        var text = File.ReadAllText(path);
        var updated = FallingLeavesEnabledPattern.Replace(text, "${1}false");
        if (!string.Equals(text, updated, StringComparison.Ordinal))
            WriteAtomicUtf8(path, updated);
    }

    private static void WriteAtomicUtf8(string path, string content)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var temp = path + ".tmp";
        try
        {
            File.WriteAllText(temp, content, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
            File.Move(temp, path, overwrite: true);
        }
        catch
        {
            try
            {
                if (File.Exists(temp))
                    File.Delete(temp);
            }
            catch (IOException)
            {
            }
            throw;
        }
    }
}
