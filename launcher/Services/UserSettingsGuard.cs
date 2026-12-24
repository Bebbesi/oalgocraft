namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Protects player-customized client settings files from being overwritten or pruned when
/// <see cref="PackSyncService"/> unpacks an updated <c>modpack.zip</c>.
///
/// <para>
/// Fresh installs (where the destination file does not yet exist) still receive the pack's curated
/// defaults from <c>modpack.zip</c>. Once a file exists on disk, subsequent pack updates preserve
/// the user's customizations (video settings, Distant Horizons radius/quality, keybinds, shaders,
/// JourneyMap, JEI bookmarks, IPN preferences, audio/voicechat, etc.).
/// </para>
/// </summary>
public static class UserSettingsGuard
{
    private static readonly string[] PreservedExactPaths =
    [
        "options.txt",
        "optionsof.txt",
        "optionsshaders.txt",
        "servers.dat",
        "config/DistantHorizons.toml",
        "config/immediatelyfast.json",
        "config/inventoryprofilesnext/inventoryprofiles.json",
    ];

    private static readonly string[] PreservedPrefixes =
    [
        "config/sodium",
        "config/iris",
        "config/radiante",
        "config/entity_texture_features",
        "config/entity_model_features",
        "config/journeymap",
        "journeymap/",
        "config/jei/",
        "config/xaero",
        "config/sound_physics",
        "config/ambientsounds",
        "config/voicechat/",
    ];

    /// <summary>
    /// Returns <c>true</c> if <paramref name="relativePath"/> (relative to the Minecraft game directory)
    /// is a user-configurable settings file that must only be seeded when absent and never overwritten
    /// or deleted on pack updates.
    /// </summary>
    public static bool IsPreservedUserConfig(string? relativePath)
    {
        if (string.IsNullOrWhiteSpace(relativePath))
            return false;

        var normalized = relativePath.Replace('\\', '/').TrimStart('/');
        if (normalized.Length == 0)
            return false;

        foreach (var exact in PreservedExactPaths)
        {
            if (string.Equals(normalized, exact, StringComparison.OrdinalIgnoreCase))
                return true;
        }

        foreach (var prefix in PreservedPrefixes)
        {
            if (normalized.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                return true;
        }

        return false;
    }
}
