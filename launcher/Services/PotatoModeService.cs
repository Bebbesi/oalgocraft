using System.Globalization;
using System.IO;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Manages Extreme "Potato Mode" (Modalità Patata) for ultra-low-end / 4 GB RAM / Intel UHD PCs.
///
/// <para>
/// When enabled:
/// <list type="bullet">
///   <item>Moves 17 prefixes (18 verified server-optional / client-only cosmetic &amp; heavy mod groups) out of <c>mods/</c> into
///   <c>mods/_disabled_potato/</c> (verified zero required network channels and zero block/item registries).</item>
///   <item>Excludes those mods from R2/zip sync and update diffs so the launcher neither re-downloads them nor
///   nags about missing updates.</item>
///   <item>Snapshots every modified config file into <c>.oalgocraft-potato-backup/</c> (per-file, upgrade-safe) and
///   applies extreme low-end tuning across <c>options.txt</c>, Sodium, Sodium Extra, Iris, Falling Leaves,
///   Particle Core, Subtle Effects, Visuality, Flywheel, Create, Sound Physics Remastered, Voice Spells (no Vosk
///   model download), Not Enough Animations, 3D Skin Layers, MoreCulling, EntityCulling, Dynamic FPS, FBXSkins,
///   Traveler's Titles, and JEI.</item>
/// </list>
/// When disabled, all moved mods and snapshotted config files are cleanly restored.
/// </para>
/// </summary>
public static partial class PotatoModeService
{
    public const string DisabledModsFolderName = "_disabled_potato";
    public const string ConfigBackupFolderName = ".oalgocraft-potato-backup";
    private const string BackupActiveMarker = ".active";
    private const string CreatedFilesManifest = ".created-files";

    /// <summary>
    /// Case-insensitive filename prefixes of jars verified non-essential for joining and playing on the
    /// OalgoCraft server:
    /// <list type="bullet">
    ///   <item>Client-only cosmetic/heavy: <c>AmbientSounds-Suite</c> (84 MB), <c>FancyMenu-Suite</c> (38 MB),
    ///   <c>iris</c> (3.2 MB), <c>radiante</c>, <c>ETF-EMF-Suite</c> (1.5 MB), <c>better-camera</c>,
    ///   <c>CrashAssistant</c> (3.5 MB), <c>InventoryProfilesNext</c> (1.5 MB), <c>libIPN</c> (0.6 MB).</item>
    ///   <item>Verified server-optional (zero/optional PayloadRegistrar, zero block/item registries, no hard reverse
    ///   deps): <c>DistantHorizons</c> + <c>DistantHorizonsSeedGen</c> (14.5 MB), <c>spark</c> (4.8 MB),
    ///   <c>servercore</c> (1.5 MB), <c>journeymap</c> (4.2 MB JAR + 855 MB tile cache/threads),
    ///   <c>CustomPlayerModels</c> (2.7 MB), <c>fbxskins</c> (4.2 MB JAR + 53 MB 3D models/physics),
    ///   <c>Iceberg-Suite</c> (0.5 MB), <c>Almanac-Suite</c> (1.4 MB).</item>
    /// </list>
    /// Core performance mods (<c>Sodium-Suite</c>, <c>moreculling</c>, <c>ClientQoL-Suite</c> for ImmediatelyFast /
    /// BadOptimizations / DynamicFPS / ParticleCore, <c>TR7ZW-Suite</c> for EntityCulling, <c>ferritecore</c>,
    /// <c>lithium</c>) and <c>oalgocraft-client</c> stay enabled.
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
        "journeymap",
        "CustomPlayerModels",
        "fbxskins",
        "InventoryProfilesNext",
        "libIPN",
        "Iceberg-Suite",
        "Almanac-Suite",
    ];

    private static readonly string[] BackedUpRelativeConfigs =
    [
        "options.txt",
        "config/sodium-options.json",
        "config/sodium-extra-options.json",
        "config/iris.properties",
        "config/fallingleaves-client.toml",
        "config/particle_core_config.toml",
        "config/subtle_effects/blocks.toml",
        "config/subtle_effects/entities.toml",
        "config/subtle_effects/environment.toml",
        "config/subtle_effects/general.toml",
        "config/subtle_effects/items.toml",
        "config/visuality/config.toml",
        "config/flywheel-client.toml",
        "config/create-client.toml",
        "config/sound_physics_remastered/soundphysics.properties",
        "config/voicespells-client.toml",
        "config/notenoughanimations.json",
        "config/skinlayers.json",
        "config/moreculling.toml",
        "config/entityculling.json",
        "config/dynamic_fps.json",
        "config/fbxskins-client.toml",
        "config/travelerstitles-neoforge-26_4.toml",
        "config/travelerstitles-neoforge-26_1.toml",
        "config/travelerstitles-neoforge-1_21.toml",
        "config/jei/client/default/jei-client.ini",
        "config/malum-client.toml",
        "config/lodestone-client.toml",
        "config/immediatelyfast.json",
        "config/sable-client.toml",
        "config/supplementaries-client.toml",
        "config/amendments-client.toml",
        "config/ae2-client.toml",
        "config/advanced_ae-client.toml",
        "config/ae2lt-client.toml",
        "config/immersiveengineering-client.toml",
        "config/immersiveconvergence-client.toml",
        "config/immersivetechnology-client.toml",
        "config/oritech-client.toml",
        "config/railways-client.toml",
        "config/alexscaves-client.toml",
        "config/aether-client.toml",
        "config/eternal_starlight.json",
        "config/the_bumblezone/client.toml",
        "config/sky_aesthetics.json",
        "config/ars_nouveau-client.toml",
        "config/enderio/base-client.toml",
        "config/extremereactors/client.toml",
        "config/pneumaticcraft-client.toml",
        "config/tacz-client.toml",
        "config/framedblocks-client.toml",
        "config/electroenergetics-client.toml",
        "config/easy_villagers-client.toml",
        "config/storagedrawers-client.toml",
        "config/summoningrituals-client.toml",
        "config/immersive_aircraft.json",
        "config/mowziesmobs-client.toml",
        "config/armoroftheages.json",
        "config/immersive_armors.json",
        "config/ironjetpacks-client.toml",
        "config/garnished-client.toml",
        "config/create_hypertube-client.toml",
        "config/createbigcannons-client.toml",
        "config/twilightforest-client.toml",
    ];

    private static readonly (string Key, string Value)[] PotatoOptionsOverrides =
    [
        ("renderDistance", "2"),
        ("simulationDistance", "5"),
        ("entityDistanceScaling", "0.5"),
        ("graphicsPreset", "\"fast\""),
        ("cutoutLeaves", "false"),
        ("renderClouds", "\"false\""),
        ("cloudRange", "2"),
        ("weatherRadius", "3"),
        ("particles", "2"),
        ("ao", "false"),
        ("biomeBlendRadius", "0"),
        ("mipmapLevels", "0"),
        ("maxAnisotropyBit", "1"),
        ("textureFiltering", "0"),
        ("improvedFog", "false"),
        ("improvedTransparency", "false"),
        ("vignette", "false"),
        ("menuBackgroundBlurriness", "0"),
        ("chunkSectionFadeInTime", "0.0"),
        ("entityShadows", "false"),
        ("fovEffectScale", "0.0"),
        ("screenEffectScale", "0.0"),
        ("glintSpeed", "0.0"),
        ("glintStrength", "0.0"),
        ("directionalAudio", "false"),
        ("bobView", "false"),
        ("hideLightningFlashes", "true"),
        ("prioritizeChunkUpdates", "0"),
        ("enableVsync", "false"),
        ("maxFps", "120"),
        ("inactivityFpsLimit", "\"minimized\""),
        ("overrideWidth", "854"),
        ("overrideHeight", "480"),
        ("soundCategory_music", "0.0"),
        ("soundCategory_ambient", "0.0"),
        ("soundCategory_weather", "0.0"),
    ];

    private static readonly JsonSerializerOptions IndentedJsonOptions = new() { WriteIndented = true };

    [GeneratedRegex(@"^(\s*enableShaders\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex IrisEnableShadersPattern();

    [GeneratedRegex(@"^(\s*enabled\s*=\s*)true\b", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex TomlEnabledTruePattern();

    [GeneratedRegex(@"^(\s*(?!version\s*=)[^#\[\r\n=]+?=\s*)true\b", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex TomlAnyTruePattern();

    [GeneratedRegex(@"^(\s*[^#\[\r\n=]+?=\s*)""ON""", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex TomlDisplayOnPattern();

    [GeneratedRegex(@"^(\s*[^#\[\r\n=]*[Dd]ensity\s*=\s*)[0-9]+\.[0-9]+", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex TomlDensityFloatPattern();

    [GeneratedRegex(@"^(\s*[^#\[\r\n=]*[Dd]ensity\s*=\s*)[0-9]+(?=\s*(?:#.*)?$)", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex TomlDensityIntPattern();

    [GeneratedRegex(@"^(\s*turnOffPotionParticlesV2\s*=\s*)\[[^\]]*\]", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex PotionParticlesListPattern();

    [GeneratedRegex(@"^enabled\s*=[^\r\n]*", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex SoundPhysicsEnabledPattern();

    [GeneratedRegex(@"^(\s*""Enable Biome Titles""\s*=\s*)true\b", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex TravelersBiomeTitlesPattern();

    [GeneratedRegex(@"^(\s*""Enable Dimension Titles""\s*=\s*)true\b", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex TravelersDimensionTitlesPattern();

    [GeneratedRegex(@"^(\s*""Enable Waystone Titles""\s*=\s*)true\b", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex TravelersWaystoneTitlesPattern();

    [GeneratedRegex(@"^(\s*""Disables Aether custom skybox""\s*=\s*)false\b", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex AetherSkyboxPattern();

    [GeneratedRegex(@"^(\s*""Disables Aether's clouds""\s*=\s*)false\b", RegexOptions.Multiline | RegexOptions.CultureInvariant)]
    private static partial Regex AetherCloudsPattern();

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
    /// Applies both mod stripping/restoration and extreme config tuning/restoration for
    /// <paramref name="gameDirectory"/>. Safe to call repeatedly (idempotent).
    /// </summary>
    public static void ApplyAll(string gameDirectory, bool potatoMode, Action<string>? log = null)
    {
        if (string.IsNullOrWhiteSpace(gameDirectory) || !Directory.Exists(gameDirectory))
            return;

        var modsDirectory = Path.Combine(gameDirectory, "mods");
        if (Directory.Exists(modsDirectory))
        {
            ApplyModsState(modsDirectory, potatoMode, log);
            if (!potatoMode)
                ShaderConflictGuard.MoveConflictingIrisToBackup(modsDirectory, log);
        }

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
            foreach (var sourcePath in Directory.EnumerateFiles(modsDirectory, "*.jar", SearchOption.TopDirectoryOnly))
            {
                var fileName = Path.GetFileName(sourcePath);
                if (!IsPotatoExcludedMod(fileName))
                    continue;
                try
                {
                    Directory.CreateDirectory(backupDir);
                    var destPath = Path.Combine(backupDir, fileName);
                    ClearReadOnlyIfPresent(sourcePath);
                    ClearReadOnlyIfPresent(destPath);
                    File.Move(sourcePath, destPath, overwrite: true);
                    moved.Add(fileName);
                }
                catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
                {
                    writeLog($"PotatoMode: could not disable '{fileName}': {exception.Message}");
                }
            }
            if (moved.Count > 0)
                writeLog($"PotatoMode: disabled {moved.Count} non-essential mod(s) -> {DisabledModsFolderName}/");
        }
        else if (Directory.Exists(backupDir))
        {
            foreach (var backupPath in Directory.EnumerateFiles(backupDir, "*.jar", SearchOption.TopDirectoryOnly))
            {
                var fileName = Path.GetFileName(backupPath);
                if (!PackSyncService.IsPlainJarName(fileName))
                    continue;
                try
                {
                    ClearReadOnlyIfPresent(backupPath);
                    if (DeprecatedModCleanup.IsDeprecatedModJar(fileName))
                    {
                        File.Delete(backupPath);
                        continue;
                    }
                    var destPath = Path.Combine(modsDirectory, fileName);
                    if (!File.Exists(destPath))
                        File.Move(backupPath, destPath);
                    else
                        File.Delete(backupPath);
                    moved.Add(fileName);
                }
                catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
                {
                    writeLog($"PotatoMode: could not restore '{fileName}': {exception.Message}");
                }
            }
            try
            {
                if (!Directory.EnumerateFileSystemEntries(backupDir).Any())
                    Directory.Delete(backupDir, recursive: false);
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                writeLog($"PotatoMode: could not remove empty backup dir: {exception.Message}");
            }
            if (moved.Count > 0)
                writeLog($"PotatoMode: restored {moved.Count} mod(s) from {DisabledModsFolderName}/");
        }

        return moved;
    }

    /// <summary>
    /// Applies extreme low-end configs (snapshotting any not-yet-backed-up original file first, so upgrades from
    /// older Potato Mode versions remain 100% reversible) when <paramref name="potatoMode"/> is true, or restores
    /// the snapshot when false.
    /// </summary>
    public static void ApplyConfigState(string gameDirectory, bool potatoMode, Action<string>? log = null)
    {
        if (string.IsNullOrWhiteSpace(gameDirectory) || !Directory.Exists(gameDirectory))
            return;

        var writeLog = log ?? LauncherUpdater.Log;
        var backupRoot = Path.Combine(gameDirectory, ConfigBackupFolderName);
        var markerPath = Path.Combine(backupRoot, BackupActiveMarker);

        var createdManifestPath = Path.Combine(backupRoot, CreatedFilesManifest);

        if (potatoMode)
        {
            try
            {
                Directory.CreateDirectory(backupRoot);
                var trackedCreated = LoadCreatedFiles(createdManifestPath);
                var missingBefore = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                // Per-file backup ensures upgrading from an older Potato Mode snapshot still preserves newly
                // managed config files before modifying them. Files that do not exist yet are checked AFTER
                // applying overrides so only configs actually created from scratch by Potato Mode get added to
                // .created-files (preventing later modpack/mod-generated configs from being deleted on restore).
                foreach (var rel in BackedUpRelativeConfigs)
                {
                    var src = Path.Combine(gameDirectory, rel.Replace('/', Path.DirectorySeparatorChar));
                    var dst = Path.Combine(backupRoot, rel.Replace('/', Path.DirectorySeparatorChar));
                    if (File.Exists(dst) || trackedCreated.Contains(rel))
                        continue;
                    if (File.Exists(src))
                    {
                        if (File.GetAttributes(src).HasFlag(FileAttributes.ReparsePoint))
                            continue;
                        Directory.CreateDirectory(Path.GetDirectoryName(dst)!);
                        File.Copy(src, dst, overwrite: false);
                        ClearReadOnlyIfPresent(dst);
                    }
                    else
                    {
                        missingBefore.Add(rel);
                    }
                }
                if (!File.Exists(markerPath))
                    File.WriteAllText(markerPath, "3\n", new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));

                RunOverride(writeLog, "options.txt", () => ApplyPotatoOptionsTxt(gameDirectory));
                RunOverride(writeLog, "sodium-options.json", () => ApplyPotatoSodiumOptions(Path.Combine(gameDirectory, "config", "sodium-options.json")));
                RunOverride(writeLog, "sodium-extra-options.json", () => ApplyPotatoSodiumExtraOptions(Path.Combine(gameDirectory, "config", "sodium-extra-options.json")));
                RunOverride(writeLog, "iris.properties", () => ApplyPotatoIrisProperties(Path.Combine(gameDirectory, "config", "iris.properties")));
                RunOverride(writeLog, "fallingleaves-client.toml", () => ApplyPotatoFallingLeavesConfig(Path.Combine(gameDirectory, "config", "fallingleaves-client.toml")));
                RunOverride(writeLog, "particle_core_config.toml", () => ApplyPotatoParticleCoreConfig(Path.Combine(gameDirectory, "config", "particle_core_config.toml")));
                RunOverride(writeLog, "subtle_effects", () => ApplyPotatoSubtleEffectsConfigs(Path.Combine(gameDirectory, "config", "subtle_effects")));
                RunOverride(writeLog, "visuality", () => ApplyPotatoVisualityConfig(Path.Combine(gameDirectory, "config", "visuality", "config.toml")));
                RunOverride(writeLog, "flywheel-client.toml", () => ApplyPotatoFlywheelConfig(Path.Combine(gameDirectory, "config", "flywheel-client.toml")));
                RunOverride(writeLog, "create-client.toml", () => ApplyPotatoCreateClientConfig(Path.Combine(gameDirectory, "config", "create-client.toml")));
                RunOverride(writeLog, "soundphysics.properties", () => ApplyPotatoSoundPhysicsConfig(
                    Path.Combine(gameDirectory, "config", "sound_physics_remastered", "soundphysics.properties")));
                RunOverride(writeLog, "voicespells-client.toml", () => ApplyPotatoVoiceSpellsConfig(Path.Combine(gameDirectory, "config", "voicespells-client.toml")));
                RunOverride(writeLog, "notenoughanimations.json", () => ApplyPotatoNotEnoughAnimationsConfig(Path.Combine(gameDirectory, "config", "notenoughanimations.json")));
                RunOverride(writeLog, "skinlayers.json", () => ApplyPotatoSkinLayersConfig(Path.Combine(gameDirectory, "config", "skinlayers.json")));
                RunOverride(writeLog, "moreculling.toml", () => ApplyPotatoMoreCullingConfig(Path.Combine(gameDirectory, "config", "moreculling.toml")));
                RunOverride(writeLog, "entityculling.json", () => ApplyPotatoEntityCullingConfig(Path.Combine(gameDirectory, "config", "entityculling.json")));
                RunOverride(writeLog, "dynamic_fps.json", () => ApplyPotatoDynamicFpsConfig(Path.Combine(gameDirectory, "config", "dynamic_fps.json")));
                RunOverride(writeLog, "fbxskins-client.toml", () => ApplyPotatoFbxSkinsConfig(Path.Combine(gameDirectory, "config", "fbxskins-client.toml")));
                RunOverride(writeLog, "travelerstitles", () =>
                {
                    ApplyPotatoTravelersTitlesConfig(Path.Combine(gameDirectory, "config", "travelerstitles-neoforge-26_4.toml"));
                    ApplyPotatoTravelersTitlesConfig(Path.Combine(gameDirectory, "config", "travelerstitles-neoforge-26_1.toml"));
                    ApplyPotatoTravelersTitlesConfig(Path.Combine(gameDirectory, "config", "travelerstitles-neoforge-1_21.toml"));
                });
                RunOverride(writeLog, "jei-client.ini", () => ApplyPotatoJeiClientConfig(Path.Combine(gameDirectory, "config", "jei", "client", "default", "jei-client.ini")));
                RunOverride(writeLog, "malum-client.toml", () => ApplyPotatoMalumConfig(Path.Combine(gameDirectory, "config", "malum-client.toml")));
                RunOverride(writeLog, "lodestone-client.toml", () => ApplyPotatoLodestoneConfig(Path.Combine(gameDirectory, "config", "lodestone-client.toml")));
                RunOverride(writeLog, "immediatelyfast.json", () => ApplyPotatoImmediatelyFastConfig(Path.Combine(gameDirectory, "config", "immediatelyfast.json")));
                RunOverride(writeLog, "sable-client.toml", () => ApplyPotatoSableClientConfig(Path.Combine(gameDirectory, "config", "sable-client.toml")));
                RunOverride(writeLog, "supplementaries-client.toml", () => ApplyPotatoSupplementariesConfig(Path.Combine(gameDirectory, "config", "supplementaries-client.toml")));
                RunOverride(writeLog, "amendments-client.toml", () => ApplyPotatoAmendmentsConfig(Path.Combine(gameDirectory, "config", "amendments-client.toml")));
                RunOverride(writeLog, "ae2-client", () => ApplyPotatoAe2Configs(Path.Combine(gameDirectory, "config")));
                RunOverride(writeLog, "immersive-client", () => ApplyPotatoImmersiveConfigs(Path.Combine(gameDirectory, "config")));
                RunOverride(writeLog, "oritech-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "oritech-client.toml"), ("visualEffects", "\"NONE\"")));
                RunOverride(writeLog, "railways-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "railways-client.toml"), ("useConductorSpyShader", "false"), ("animatedFlywheels", "false"), ("smokeQuality", "\"LOW\""), ("thickerSmoke", "false"), ("spawnFasterPuffs", "false")));
                RunOverride(writeLog, "alexscaves-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "alexscaves-client.toml"), ("screen_shaking", "false"), ("nuclear_bomb_flash", "false"), ("biome_ambient_light", "false"), ("biome_sky_overrides", "false"), ("biome_sky_fog_overrides", "false"), ("ambersol_shines", "false"), ("radiation_glow_effect", "false"), ("sugar_rush_saturation_effect", "false")));
                RunOverride(writeLog, "aether-client.toml", () => ApplyPotatoAetherConfig(Path.Combine(gameDirectory, "config", "aether-client.toml")));
                RunOverride(writeLog, "eternal_starlight.json", () => ApplyPotatoJsonValues(Path.Combine(gameDirectory, "config", "eternal_starlight.json"), ("enablePortalShader", false), ("enableScreenShake", false)));
                RunOverride(writeLog, "the_bumblezone/client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "the_bumblezone", "client.toml"), ("enableDimensionFog", "false"), ("essenceItemHUDVisualEffectLayers", "0"), ("essenceItemHUDVisualEffectSpeed", "0.0"), ("disableEssenceBlockShaders", "true")));
                RunOverride(writeLog, "sky_aesthetics.json", () => ApplyPotatoJsonValues(Path.Combine(gameDirectory, "config", "sky_aesthetics.json"), ("disableCustomCloud", true), ("disableCustomWeather", true)));
                RunOverride(writeLog, "ars_nouveau-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "ars_nouveau-client.toml"), ("disable_skyweave", "true"), ("no_end_portal_render", "true")));
                RunOverride(writeLog, "enderio/base-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "enderio", "base-client.toml"), ("machineParticles", "false")));
                RunOverride(writeLog, "extremereactors/client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "extremereactors", "client.toml"), ("disableReactorParticles", "true"), ("disableTurbineParticles", "true")));
                RunOverride(writeLog, "pneumaticcraft-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "pneumaticcraft-client.toml"), ("tube_module_redstone_particles", "false"), ("pressure_chamber_particles", "false")));
                RunOverride(writeLog, "tacz-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "tacz-client.toml"), ("EnableLaserFadeOut", "false"), ("RenderMuzzleSmoke", "false"), ("DisableThirdPersonOffhandAndHotbarGunRender", "true"), ("HitParticleEnable", "false"), ("HitExtraParticleEnable", "false"), ("BulletHoleParticleLife", "1")));
                RunOverride(writeLog, "framedblocks-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "framedblocks-client.toml"), ("fancyHitboxes", "false"), ("conTexMode", "\"NONE\"")));
                RunOverride(writeLog, "electroenergetics-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "electroenergetics-client.toml"), ("wireRenderDistance", "48")));
                RunOverride(writeLog, "easy_villagers-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "easy_villagers-client.toml"), ("block_render_distance", "8")));
                RunOverride(writeLog, "storagedrawers-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "storagedrawers-client.toml"), ("labelRenderDistance", "8.0"), ("quantityRenderDistance", "6.0"), ("quantityFadeDistance", "8.0")));
                RunOverride(writeLog, "summoningrituals-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "summoningrituals-client.toml"), ("inventory_render_distance", "8"), ("candle_particles", "false")));
                RunOverride(writeLog, "immersive_aircraft.json", () => ApplyPotatoJsonValues(Path.Combine(gameDirectory, "config", "immersive_aircraft.json"), ("renderDistance", 64.0), ("enableTrails", false)));
                RunOverride(writeLog, "mowziesmobs-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "mowziesmobs-client.toml"), ("glow_effect", "false"), ("umvuthana_footprints", "false"), ("do_camera_shake", "false")));
                RunOverride(writeLog, "armoroftheages.json", () => ApplyPotatoJsonValues(Path.Combine(gameDirectory, "config", "armoroftheages.json"), ("enableArmorEffects", false)));
                RunOverride(writeLog, "immersive_armors.json", () => ApplyPotatoJsonValues(Path.Combine(gameDirectory, "config", "immersive_armors.json"), ("enableEffects", false), ("enableEnchantmentGlint", false)));
                RunOverride(writeLog, "ironjetpacks-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "ironjetpacks-client.toml"), ("jetpackParticles", "false")));
                RunOverride(writeLog, "garnished-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "garnished-client.toml"), ("voltaicSeaGrassParticles", "false"), ("abyssalStoneParticles", "false"), ("wyvernStoneParticles", "false")));
                RunOverride(writeLog, "create_hypertube-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "create_hypertube-client.toml"), ("tubeVisualEffects", "false")));
                RunOverride(writeLog, "createbigcannons-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "createbigcannons-client.toml"), ("fluidBlobParticleCount", "0"), ("showMortarStoneClouds", "false"), ("showAutocannonPlumes", "false"), ("showDropMortarPlumes", "false"), ("showFlakClouds", "false"), ("showShrapnelClouds", "false"), ("showFluidShellClouds", "false"), ("showShellExplosionClouds", "false")));
                RunOverride(writeLog, "twilightforest-client.toml", () => ApplyPotatoTomlValues(Path.Combine(gameDirectory, "config", "twilightforest-client.toml"), ("screenShakingEffect", "false"), ("cloudBlockPrecipitationDistance", "0")));

                foreach (var rel in missingBefore)
                {
                    var src = Path.Combine(gameDirectory, rel.Replace('/', Path.DirectorySeparatorChar));
                    if (File.Exists(src) && !IsReparsePoint(src))
                        trackedCreated.Add(rel);
                }
                SaveCreatedFiles(createdManifestPath, trackedCreated);
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException or JsonException)
            {
                writeLog($"PotatoMode: could not apply all config overrides: {exception.Message}");
            }
        }
        else if (File.Exists(markerPath))
        {
            var allRestored = true;
            try
            {
                var trackedCreated = LoadCreatedFiles(createdManifestPath);
                foreach (var rel in BackedUpRelativeConfigs)
                {
                    var backupFile = Path.Combine(backupRoot, rel.Replace('/', Path.DirectorySeparatorChar));
                    var targetFile = Path.Combine(gameDirectory, rel.Replace('/', Path.DirectorySeparatorChar));
                    try
                    {
                        if (File.Exists(backupFile))
                        {
                            if (File.Exists(targetFile) && File.GetAttributes(targetFile).HasFlag(FileAttributes.ReparsePoint))
                                continue;
                            CopyFileAtomic(backupFile, targetFile);
                        }
                        else if (trackedCreated.Contains(rel) && File.Exists(targetFile) && !IsReparsePoint(targetFile))
                        {
                            ClearReadOnlyIfPresent(targetFile);
                            File.Delete(targetFile);
                        }
                    }
                    catch (Exception fileEx) when (fileEx is IOException or UnauthorizedAccessException)
                    {
                        allRestored = false;
                        writeLog($"PotatoMode: could not restore '{rel}': {fileEx.Message}");
                    }
                }
                if (allRestored)
                {
                    foreach (var file in Directory.EnumerateFiles(backupRoot, "*", SearchOption.AllDirectories))
                        ClearReadOnlyIfPresent(file);
                    Directory.Delete(backupRoot, recursive: true);
                    writeLog("PotatoMode: restored original video/config files.");
                }
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
                writeLog($"PotatoMode: could not fully restore config backup: {exception.Message}");
            }
        }
    }

    private static readonly Dictionary<string, string> PotatoOptionsOverrideMap = BuildPotatoOptionsOverrideMap();

    private static Dictionary<string, string> BuildPotatoOptionsOverrideMap()
    {
        var map = new Dictionary<string, string>(PotatoOptionsOverrides.Length, StringComparer.Ordinal);
        foreach (var (key, value) in PotatoOptionsOverrides)
            map[key] = value;
        return map;
    }

    internal static void ApplyPotatoOptionsTxt(string gameDirectory)
    {
        var optionsPath = Path.Combine(gameDirectory, "options.txt");
        if (IsReparsePoint(optionsPath))
            return;

        string? originalText = null;
        List<string> lines;
        if (File.Exists(optionsPath))
        {
            originalText = File.ReadAllText(optionsPath);
            lines = SplitLines(originalText);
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

            if (PotatoOptionsOverrideMap.TryGetValue(key, out var overrideValue))
            {
                lines[i] = $"{key}:{overrideValue}";
                seen.Add(key);
            }
        }

        foreach (var (overrideKey, overrideValue) in PotatoOptionsOverrides)
        {
            if (!seen.Contains(overrideKey))
                lines.Add($"{overrideKey}:{overrideValue}");
        }

        WriteAtomicUtf8(optionsPath, string.Join("\n", lines) + "\n", originalText: originalText);
    }

    private static List<string> SplitLines(string text)
    {
        var lines = new List<string>();
        using var reader = new StringReader(text);
        string? line;
        while ((line = reader.ReadLine()) is not null)
            lines.Add(line);
        return lines;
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
        if (IsReparsePoint(path))
            return;

        var root = LoadJsonObjectOrEmpty(path);
        var perf = GetOrCreateObject(root, "performance");
        perf["chunk_builder_threads"] = 1;
        perf["chunk_build_defer_mode"] = "ALWAYS";
        perf["animate_only_visible_textures"] = true;
        perf["use_entity_culling"] = true;
        perf["use_fog_occlusion"] = true;
        perf["use_block_face_culling"] = true;
        perf["quad_splitting_mode"] = "OFF";

        var quality = GetOrCreateObject(root, "quality");
        quality["hidden_fluid_culling"] = true;
        quality["improved_fluid_shaping"] = false;
        quality["use_closest_point_entity_sort"] = false;

        WriteJson(path, root);
    }

    private static void ApplyPotatoSodiumExtraOptions(string path)
    {
        if (IsReparsePoint(path))
            return;

        var root = LoadJsonObjectOrEmpty(path);
        var anim = GetOrCreateObject(root, "animation_settings");
        anim["animation"] = false;
        anim["water"] = false;
        anim["lava"] = false;
        anim["fire"] = false;
        anim["portal"] = false;
        anim["block_animations"] = false;
        anim["sculk_sensor"] = false;

        var particles = GetOrCreateObject(root, "particle_settings");
        particles["particles"] = false;
        particles["rain_splash"] = false;
        particles["block_break"] = false;
        particles["block_breaking"] = false;

        var details = GetOrCreateObject(root, "detail_settings");
        details["sky"] = false;
        details["sun"] = false;
        details["moon"] = false;
        details["stars"] = false;
        details["rain_snow"] = false;
        details["biome_colors"] = false;
        details["sky_colors"] = false;

        var render = GetOrCreateObject(root, "render_settings");
        render["beacon_beam"] = false;
        render["enchanting_table_book"] = false;
        render["limit_beacon_beam_height"] = true;

        var extra = GetOrCreateObject(root, "extra_settings");
        extra["prevent_shaders"] = true;
        extra["toasts"] = false;
        extra["advancement_toast"] = false;
        extra["recipe_toast"] = false;
        extra["tutorial_toast"] = false;
        extra["instant_sneak"] = true;

        WriteJson(path, root);
    }

    private static void ApplyPotatoIrisProperties(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var text = File.ReadAllText(path);
        var updated = IrisEnableShadersPattern().IsMatch(text)
            ? IrisEnableShadersPattern().Replace(text, "${1}false")
            : text.TrimEnd() + "\nenableShaders=false\n";
        WriteAtomicUtf8(path, updated, originalText: text);
    }

    private static void ApplyPotatoFallingLeavesConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var text = File.ReadAllText(path);
        var updated = TomlEnabledTruePattern().Replace(text, "${1}false");
        WriteAtomicUtf8(path, updated, originalText: text);
    }

    private static void ApplyPotatoParticleCoreConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var text = File.ReadAllText(path);
        var updated = SetKeyValueLines(
            text,
            ("disableParticles", "true"),
            ("maxParticlesPerSheet", "0"),
            ("particleRenderDistanceMultiplier", "0.1"),
            ("asynchronousTicking", "false"),
            ("reduceAllChance", "1.0"),
            ("reduceDecreasedChance", "1.0"));
        updated = PotionParticlesListPattern().Replace(updated, "${1}[\"ALL\"]");
        WriteAtomicUtf8(path, updated, originalText: text);
    }

    private static void ApplyPotatoSubtleEffectsConfigs(string dir)
    {
        if (!Directory.Exists(dir))
            return;

        foreach (var name in new[] { "blocks.toml", "entities.toml", "environment.toml", "items.toml" })
        {
            var path = Path.Combine(dir, name);
            if (!File.Exists(path) || IsReparsePoint(path))
                continue;

            var original = File.ReadAllText(path);
            var text = TomlAnyTruePattern().Replace(original, "${1}false");
            text = TomlDisplayOnPattern().Replace(text, "${1}\"OFF\"");
            text = TomlDensityFloatPattern().Replace(text, "${1}0.1");
            text = TomlDensityIntPattern().Replace(text, "${1}1");
            // Clamp mod-specific fzzy_config enum/range constraints so Potato Mode produces zero deserialization WARNs.
            if (name == "blocks.toml")
            {
                text = SetKeyValueLines(
                    text,
                    ("redstoneBlockDustDensity", "\"MINIMAL\""),
                    ("glowstoneBlockDustDensity", "\"MINIMAL\""));
            }
            else if (name == "items.toml")
            {
                text = SetKeyValueLines(
                    text,
                    ("xpBottleParticlesDensity", "5"),
                    ("xpBottleParticlesDisplayType", "\"VANILLA\""),
                    ("axeScrapeParticlesDisplayType", "\"VANILLA\""),
                    ("axeWaxOffParticlesDisplayType", "\"VANILLA\""));
            }
            WriteAtomicUtf8(path, text, originalText: original);
        }

        var generalPath = Path.Combine(dir, "general.toml");
        if (File.Exists(generalPath) && !IsReparsePoint(generalPath))
        {
            var original = File.ReadAllText(generalPath);
            // Keep enableParticleCulling / cullParticlesInUnloadedChunks ON for maximum FPS.
            var text = SetKeyValueLines(
                original,
                ("enableParticleCulling", "true"),
                ("cullParticlesInUnloadedChunks", "true"),
                ("particleRenderDistance", "1"),
                ("leavesLandOnGround", "false"),
                ("leavesLandOnWater", "false"),
                ("mobSkullShaders", "false"),
                ("nightVisionFading", "false"),
                ("glowingLavaDrops", "false"),
                ("fluidDropsEvaporate", "false"),
                ("dropLandInFluidRipples", "false"),
                ("lavaSparkSmoke", "false"),
                ("growingHearts", "false"),
                ("poppingHearts", "false"),
                ("poppingBubbles", "false"),
                ("glowingEnchantmentGlyphParticles", "false"),
                ("translucentEnchantmentGlyphParticles", "false"));
            WriteAtomicUtf8(generalPath, text, originalText: original);
        }
    }

    private static void ApplyPotatoVisualityConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var text = File.ReadAllText(path);
        var updated = TomlEnabledTruePattern().Replace(text, "${1}false");
        WriteAtomicUtf8(path, updated, originalText: text);
    }

    private static void ApplyPotatoFlywheelConfig(string path)
    {
        if (IsReparsePoint(path))
            return;

        if (!File.Exists(path))
        {
            WriteAtomicUtf8(path, "backend = \"flywheel:off\"\nlimitUpdates = true\nworkerThreads = 0\n");
            return;
        }

        var original = File.ReadAllText(path);
        var updated = SetKeyValueLines(
            original,
            ("backend", "\"flywheel:off\""),
            ("limitUpdates", "true"),
            ("workerThreads", "0"));
        WriteAtomicUtf8(path, updated, originalText: original);
    }

    private static void ApplyPotatoCreateClientConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var original = File.ReadAllText(path);
        var updated = SetKeyValueLines(
            original,
            ("fanParticleDensity", "0.0"),
            ("filterItemRenderDistance", "4.0"),
            ("enableAmbientSounds", "false"));
        WriteAtomicUtf8(path, updated, originalText: original);
    }

    private static void ApplyPotatoSoundPhysicsConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var text = File.ReadAllText(path);
        var updated = SoundPhysicsEnabledPattern().Replace(text, "enabled=false");
        WriteAtomicUtf8(path, updated, originalText: text);
    }

    private static void ApplyPotatoVoiceSpellsConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var original = File.ReadAllText(path);
        var updated = SetKeyValueLines(
            original,
            ("autoDownloadModel", "false"),
            ("castVignette", "false"),
            ("enableEchoSfx", "false"));
        WriteAtomicUtf8(path, updated, originalText: original);
    }

    private static void ApplyPotatoNotEnoughAnimationsConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var root = LoadJsonObjectOrEmpty(path);
        foreach (var key in root.Select(kv => kv.Key).ToList())
        {
            if (root[key] is JsonValue val && val.TryGetValue(out bool b) && b &&
                (key.StartsWith("enable", StringComparison.OrdinalIgnoreCase) ||
                 key.Contains("Animation", StringComparison.OrdinalIgnoreCase) ||
                 key.StartsWith("animate", StringComparison.OrdinalIgnoreCase)))
            {
                root[key] = false;
            }
        }
        WriteJson(path, root);
    }

    private static void ApplyPotatoSkinLayersConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var root = LoadJsonObjectOrEmpty(path);
        foreach (var key in root.Select(kv => kv.Key).ToList())
        {
            if (key.StartsWith("enable", StringComparison.OrdinalIgnoreCase) && root[key] is JsonValue)
                root[key] = false;
        }
        root["renderDistanceLOD"] = 0;
        WriteJson(path, root);
    }

    private static void ApplyPotatoMoreCullingConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var original = File.ReadAllText(path);
        var updated = SetKeyValueLines(
            original,
            ("leavesCullingMode", "\"DEPTH\""),
            ("leavesCullingAmount", "1"),
            ("paintingCulling", "true"),
            ("useItemFrame3FaceCulling", "true"),
            ("itemFrameLODRange", "8"));
        WriteAtomicUtf8(path, updated, originalText: original);
    }

    private static void ApplyPotatoEntityCullingConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var root = LoadJsonObjectOrEmpty(path);
        root["tracingDistance"] = 24;
        root["sleepDelay"] = 2;
        root["captureRate"] = 2;
        root["tickCulling"] = true;
        root["renderNametagsThroughWalls"] = false;
        WriteJson(path, root);
    }

    private static void ApplyPotatoDynamicFpsConfig(string path)
    {
        if (IsReparsePoint(path))
            return;

        var root = LoadJsonObjectOrEmpty(path);
        var states = GetOrCreateObject(root, "states");
        // Keep graphics_state="default" so Alt-Tab/focus transitions never trigger LevelRenderer.allChanged() ->
        // Sodium ChunkBuilder teardown & re-mesh storms (Potato Mode already applies minimal graphics statically
        // via options.txt while keeping unfocused FPS throttling active).
        var unfocused = GetOrCreateObject(states, "unfocused");
        unfocused["graphics_state"] = "default";
        var invisible = GetOrCreateObject(states, "invisible");
        invisible["graphics_state"] = "default";
        WriteJson(path, root);
    }

    private static void ApplyPotatoFbxSkinsConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var original = File.ReadAllText(path);
        var updated = SetKeyValueLines(
            original,
            ("selected", "\"\""),
            ("showOthers", "false"));
        WriteAtomicUtf8(path, updated, originalText: original);
    }

    private static void ApplyPotatoTravelersTitlesConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var original = File.ReadAllText(path);
        var text = TravelersBiomeTitlesPattern().Replace(original, "${1}false");
        text = TravelersDimensionTitlesPattern().Replace(text, "${1}false");
        text = TravelersWaystoneTitlesPattern().Replace(text, "${1}false");
        WriteAtomicUtf8(path, text, originalText: original);
    }

    private static void ApplyPotatoJeiClientConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var original = File.ReadAllText(path);
        // Clamp maxRows to [1, 6] (JEI 26.4 [lookups].maxRows is bounded to [1, 7], while [ingredientList]/
        // [bookmarkList] are [1, 100]; preserving values already <= 6 also avoids inflating [lookups].maxRows = 2).
        var text = ClampIniIntLines(original, "maxRows", 1, 6);
        text = ClampIniIntLines(text, "maxColumns", 2, 6);
        text = SetKeyValueLines(
            text,
            ("hideIngredientsWhenNotSearching", "true"),
            ("smoothScrollingEnabled", "false"),
            ("bookmarkTooltipPreview", "false"),
            ("recipeSortingCraftable", "false"),
            ("searchModAliases", "false"),
            ("searchIngredientAliases", "false"));
        WriteAtomicUtf8(path, text, originalText: original);
    }

    private static void ApplyPotatoMalumConfig(string path) =>
        ApplyPotatoTomlValues(path, ("renderParallelWorld", "false"));

    private static void ApplyPotatoLodestoneConfig(string path) =>
        ApplyPotatoTomlValues(
            path,
            ("buffer_particles", "false"),
            ("screen_particles", "false"),
            ("screenshake_intensity", "0.0"),
            ("lod_distance_multiplier", "0.1"));

    private static void ApplyPotatoImmediatelyFastConfig(string path) =>
        ApplyPotatoJsonValues(path, ("font_atlas_size", 512), ("map_atlas_size", 512));

    private static void ApplyPotatoSableClientConfig(string path) =>
        ApplyPotatoTomlValues(
            path,
            ("sub_level_dynamic_shading", "false"),
            ("sub_level_water_occlusion", "false"));

    private static void ApplyPotatoSupplementariesConfig(string path) =>
        ApplyPotatoTomlValues(
            path,
            ("fast_buntings", "true"),
            ("spin", "false"),
            ("fancy_renderers", "false"),
            ("wobble", "0.0"),
            ("mob_head_shaders", "false"),
            ("slime_effect_overlay", "false"),
            ("turn_particles", "false"),
            ("note_particles", "false"));

    private static void ApplyPotatoAmendmentsConfig(string path) =>
        ApplyPotatoTomlValues(
            path,
            ("extra_particles", "false"),
            ("slimeball_3d", "false"),
            ("fireball_3d", "false"),
            ("ghast_fireball_trail", "false"),
            ("dragon_fireball_trail", "false"),
            ("charges_tumble", "false"));

    private static void ApplyPotatoAe2Configs(string configDir)
    {
        ApplyPotatoTomlValues(Path.Combine(configDir, "ae2-client.toml"), ("enableEffects", "false"));
        ApplyPotatoTomlValues(Path.Combine(configDir, "advanced_ae-client.toml"), ("enableEffects", "false"));
        ApplyPotatoTomlValues(
            Path.Combine(configDir, "ae2lt-client.toml"),
            ("disableCoreShaderRendering", "true"),
            ("multiblockCoreEffects", "false"));
    }

    private static void ApplyPotatoImmersiveConfigs(string configDir)
    {
        ApplyPotatoTomlValues(
            Path.Combine(configDir, "immersiveengineering-client.toml"),
            ("disableFancyTESR", "true"),
            ("increasedTileRenderdistance", "0.5"),
            ("fancyItemHolding", "false"),
            ("stencilBufferEnabled", "false"));
        ApplyPotatoTomlValues(
            Path.Combine(configDir, "immersiveconvergence-client.toml"),
            ("disable_fancy_tesr", "true"));
        ApplyPotatoTomlValues(
            Path.Combine(configDir, "immersivetechnology-client.toml"),
            ("multiblock_special_render_distance_modifier", "0.5"),
            ("disable_dance", "true"));
    }

    private static void ApplyPotatoAetherConfig(string path)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var original = File.ReadAllText(path);
        var text = AetherSkyboxPattern().Replace(original, "${1}true");
        text = AetherCloudsPattern().Replace(text, "${1}true");
        WriteAtomicUtf8(path, text, originalText: original);
    }

    private static void ApplyPotatoTomlValues(string path, params (string Key, string Value)[] pairs)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var original = File.ReadAllText(path);
        var updated = SetKeyValueLines(original, pairs);
        WriteAtomicUtf8(path, updated, originalText: original);
    }

    private static void ApplyPotatoJsonValues(string path, params (string Key, object Value)[] pairs)
    {
        if (!File.Exists(path) || IsReparsePoint(path))
            return;

        var root = LoadJsonObjectOrEmpty(path);
        var changed = false;
        foreach (var (key, value) in pairs)
        {
            JsonNode? next = value switch
            {
                bool b => JsonValue.Create(b),
                int i => JsonValue.Create(i),
                double d => JsonValue.Create(d),
                string s => JsonValue.Create(s),
                _ => null,
            };
            if (next is null || JsonNode.DeepEquals(root[key], next))
                continue;
            root[key] = next;
            changed = true;
        }
        if (changed)
            WriteJson(path, root);
    }

    /// <summary>
    /// Single-pass line updater that avoids dynamic regex compilation/cache thrashing across 80+ config keys.
    /// Matches <c>^\s*{key}\s*=\s*value</c> verbatim (replacing the value to end-of-line) and returns the original
    /// string instance with zero <see cref="StringBuilder"/> allocation when no key matches or changes.
    /// </summary>
    private static string SetKeyValueLines(string text, params (string Key, string Value)[] pairs)
    {
        if (pairs.Length == 0 || text.Length == 0)
            return text;

        ReadOnlySpan<char> span = text.AsSpan();
        StringBuilder? builder = null;
        var index = 0;

        while (index < span.Length)
        {
            var lineStart = index;
            var relEnd = span[index..].IndexOf('\n');
            ReadOnlySpan<char> line;
            ReadOnlySpan<char> newline;
            if (relEnd < 0)
            {
                line = span[index..];
                newline = ReadOnlySpan<char>.Empty;
                index = span.Length;
            }
            else
            {
                var lineEnd = index + relEnd;
                if (lineEnd > index && span[lineEnd - 1] == '\r')
                {
                    line = span[index..(lineEnd - 1)];
                    newline = "\r\n";
                }
                else
                {
                    line = span[index..lineEnd];
                    newline = "\n";
                }
                index = lineEnd + 1;
            }

            if (TryMatchKeyValueLine(line, out var keySpan, out var valueStart) &&
                TryFindReplacement(keySpan, pairs, out var newValue) &&
                !line[valueStart..].Equals(newValue, StringComparison.Ordinal))
            {
                builder ??= new StringBuilder(text.Length + 32).Append(span[..lineStart]);
                builder.Append(line[..valueStart]);
                builder.Append(newValue);
                builder.Append(newline);
            }
            else if (builder is not null)
            {
                builder.Append(line);
                builder.Append(newline);
            }
        }

        return builder is null ? text : builder.ToString();
    }

    private static string ClampIniIntLines(string text, string key, int minValue, int maxValue)
    {
        if (text.Length == 0)
            return text;

        ReadOnlySpan<char> span = text.AsSpan();
        StringBuilder? builder = null;
        var index = 0;

        while (index < span.Length)
        {
            var lineStart = index;
            var relEnd = span[index..].IndexOf('\n');
            ReadOnlySpan<char> line;
            ReadOnlySpan<char> newline;
            if (relEnd < 0)
            {
                line = span[index..];
                newline = ReadOnlySpan<char>.Empty;
                index = span.Length;
            }
            else
            {
                var lineEnd = index + relEnd;
                if (lineEnd > index && span[lineEnd - 1] == '\r')
                {
                    line = span[index..(lineEnd - 1)];
                    newline = "\r\n";
                }
                else
                {
                    line = span[index..lineEnd];
                    newline = "\n";
                }
                index = lineEnd + 1;
            }

            if (TryMatchKeyValueLine(line, out var keySpan, out var valueStart) &&
                keySpan.Equals(key, StringComparison.Ordinal))
            {
                var raw = line[valueStart..].Trim();
                var clamped = int.TryParse(raw, NumberStyles.Integer, CultureInfo.InvariantCulture, out var current)
                    ? Math.Clamp(current, minValue, maxValue)
                    : maxValue;
                var replacement = clamped.ToString(CultureInfo.InvariantCulture);
                if (!line[valueStart..].Equals(replacement, StringComparison.Ordinal))
                {
                    builder ??= new StringBuilder(text.Length + 16).Append(span[..lineStart]);
                    builder.Append(line[..valueStart]);
                    builder.Append(replacement);
                    builder.Append(newline);
                    continue;
                }
            }

            if (builder is not null)
            {
                builder.Append(line);
                builder.Append(newline);
            }
        }

        return builder is null ? text : builder.ToString();
    }

    private static bool TryMatchKeyValueLine(ReadOnlySpan<char> line, out ReadOnlySpan<char> key, out int valueStart)
    {
        key = ReadOnlySpan<char>.Empty;
        valueStart = 0;

        var trimmedStart = line.TrimStart();
        if (trimmedStart.Length == 0 || trimmedStart[0] == '#' || trimmedStart[0] == '[')
            return false;

        var leadingWs = line.Length - trimmedStart.Length;
        var eqRel = trimmedStart.IndexOf('=');
        if (eqRel <= 0)
            return false;

        key = trimmedStart[..eqRel].TrimEnd();
        if (key.Length == 0)
            return false;

        var afterEq = trimmedStart[(eqRel + 1)..];
        var wsAfterEq = afterEq.Length - afterEq.TrimStart().Length;
        valueStart = leadingWs + eqRel + 1 + wsAfterEq;
        return true;
    }

    private static bool TryFindReplacement(
        ReadOnlySpan<char> key,
        (string Key, string Value)[] pairs,
        out string value)
    {
        for (var i = 0; i < pairs.Length; i++)
        {
            if (key.Equals(pairs[i].Key, StringComparison.Ordinal))
            {
                value = pairs[i].Value;
                return true;
            }
        }
        value = "";
        return false;
    }

    private static bool IsReparsePoint(string path) =>
        File.Exists(path) && File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint);

    private static JsonObject LoadJsonObjectOrEmpty(string path)
    {
        try
        {
            return File.Exists(path) && JsonNode.Parse(File.ReadAllText(path)) is JsonObject existing
                ? existing
                : new JsonObject();
        }
        catch (JsonException)
        {
            return new JsonObject();
        }
    }

    private static JsonObject GetOrCreateObject(JsonObject parent, string key)
    {
        if (parent[key] is JsonObject existing)
            return existing;
        var created = new JsonObject();
        parent[key] = created;
        return created;
    }

    private static void WriteJson(string path, JsonObject root) =>
        WriteAtomicUtf8(path, root.ToJsonString(IndentedJsonOptions) + "\n");

    private static void RunOverride(Action<string> writeLog, string label, Action action)
    {
        try
        {
            action();
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException or JsonException)
        {
            writeLog($"PotatoMode: skipped override for {label}: {exception.Message}");
        }
    }

    private static HashSet<string> LoadCreatedFiles(string manifestPath)
    {
        var set = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        if (!File.Exists(manifestPath) || IsReparsePoint(manifestPath))
            return set;
        foreach (var line in File.ReadAllLines(manifestPath))
        {
            var trimmed = line.Trim();
            if (trimmed.Length > 0)
                set.Add(trimmed);
        }
        return set;
    }

    private static void SaveCreatedFiles(string manifestPath, HashSet<string> created)
    {
        if (created.Count == 0)
        {
            if (File.Exists(manifestPath))
                File.Delete(manifestPath);
            return;
        }
        var lines = created.OrderBy(x => x, StringComparer.OrdinalIgnoreCase);
        WriteAtomicUtf8(manifestPath, string.Join("\n", lines) + "\n");
    }

    private static void WriteAtomicUtf8(string path, string content, string? originalText = null)
    {
        if (originalText is not null && string.Equals(originalText, content, StringComparison.Ordinal))
            return;

        if (originalText is null && File.Exists(path))
        {
            try
            {
                if (string.Equals(File.ReadAllText(path, Encoding.UTF8), content, StringComparison.Ordinal))
                    return;
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
            }
        }

        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var temp = $"{path}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            File.WriteAllText(temp, content, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
            ClearReadOnlyIfPresent(path);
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

    private static void CopyFileAtomic(string sourcePath, string targetPath)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(targetPath)!);
        var temp = $"{targetPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            File.Copy(sourcePath, temp, overwrite: true);
            ClearReadOnlyIfPresent(temp);
            ClearReadOnlyIfPresent(targetPath);
            File.Move(temp, targetPath, overwrite: true);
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
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }
}
