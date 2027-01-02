using System.Buffers;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Json;

namespace OalgoCraft.Launcher.Services;

/// <summary>What one pack update did, in words for the status line.</summary>
public sealed record PackSyncResult(string Summary, string? Warning, IReadOnlyList<RemoteMod>? SyncedMods = null);

/// <summary>
/// Keeps the game folder in step with two sources:
/// <list type="number">
/// <item>modpack.zip from the latest GitHub release of Bebbesi/oalgocraft, unpacked into the game folder
/// (_client/game): config/, defaultconfigs/, kubejs/, resourcepacks/ and so on. A zip that holds one folder with all
/// of that inside is unpacked from inside that folder.</item>
/// <item>the .jar files in the Cloudflare R2 bucket, put in the game folder's mods/. The access server lists them
/// and signs a 15-minute download link for each, for whitelisted players only; the launcher holds no R2 key.</item>
/// </list>
/// What it installed is written to _client/game/.oalgocraft-install.json, so later updates download only what
/// changed and remove only files they installed themselves. A player's own mods are never touched.
/// On the Development channel (developers only) both sources change: the newest release or pre-release, and the
/// development bucket. The same record then turns one channel's files into the other's.
/// </summary>
public sealed class PackSyncService : IDisposable
{
    internal const string AssetName = "modpack.zip";
    private const string ManifestName = ".oalgocraft-install.json";

    private static readonly HashSet<string> GameFolders = new(StringComparer.OrdinalIgnoreCase)
    {
        "config", "defaultconfigs", "kubejs", "resourcepacks", "shaderpacks", "mods", "global_packs", "datapacks"
    };

    /// <summary>How many mod jars download at the same time.</summary>
    public const int ParallelModDownloads = 8;

    /// <summary>Minimum interval between intermediate manifest flushes during bulk mod downloads.</summary>
    private static readonly TimeSpan ManifestFlushInterval = TimeSpan.FromMilliseconds(500);

    /// <summary>Logical processor count used for fresh-install hardware profiling; overridable in tests.</summary>
    internal int ProcessorCount { get; init; } = Environment.ProcessorCount;

    /// <summary>Optional sink for shader conflict guard logs; defaults to <see cref="LauncherUpdater.Log"/>.</summary>
    internal Action<string>? ShaderGuardLog { get; init; }

    /// <summary>Overrides <see cref="LauncherSettings.PotatoMode"/> in tests; null uses the saved launcher setting.</summary>
    internal bool? PotatoModeOverride { get; init; }

    /// <summary>Overrides OS temp directory used by <see cref="DeprecatedModCleanup"/> in tests.</summary>
    internal string? TempRootOverride { get; init; }

    /// <summary>Overrides <see cref="LauncherSettings.MemoryGb"/> in tests; null uses the saved launcher setting.</summary>
    internal int? ConfiguredMemoryGbOverride { get; init; }

    private bool IsPotatoMode => PotatoModeOverride ?? LauncherSettings.PotatoMode;
    private int EffectiveMemoryGb => ConfiguredMemoryGbOverride ?? LauncherSettings.MemoryGb;

    private readonly LauncherPaths _paths;
    private readonly HttpClient _http;
    private readonly GitHubReleaseClient _releaseClient;
    private readonly GitHubReleaseClient _developmentReleaseClient;
    private readonly bool _ownsReleaseClient;

    public PackSyncService(LauncherPaths paths)
        : this(paths, new GitHubReleaseClient(), ownsReleaseClient: true, CreateDefaultHandler())
    {
    }

    /// <summary>Shares an ETag-cached GitHub release client with LauncherUpdater.</summary>
    public PackSyncService(LauncherPaths paths, GitHubReleaseClient releaseClient)
        : this(paths, releaseClient, ownsReleaseClient: false, CreateDefaultHandler())
    {
    }

    /// <summary>With a given handler, for tests.</summary>
    public PackSyncService(LauncherPaths paths, HttpMessageHandler handler, string? releaseCachePath = null)
    {
        _paths = paths;
        _http = CreateHttpClient(handler);
        _releaseClient = new GitHubReleaseClient(_http, ownsHttp: false, cachePath: releaseCachePath);
        _developmentReleaseClient = new GitHubReleaseClient(_http, ownsHttp: false, includePrereleases: true);
        _ownsReleaseClient = true;
    }

    private PackSyncService(LauncherPaths paths, GitHubReleaseClient releaseClient, bool ownsReleaseClient,
        HttpMessageHandler handler)
    {
        _paths = paths;
        _http = CreateHttpClient(handler);
        _releaseClient = releaseClient;
        _developmentReleaseClient = new GitHubReleaseClient(includePrereleases: true);
        _ownsReleaseClient = ownsReleaseClient;
    }

    private static SocketsHttpHandler CreateDefaultHandler() => new()
    {
        ConnectTimeout = TimeSpan.FromSeconds(10),
        PooledConnectionLifetime = TimeSpan.FromMinutes(2),
        EnableMultipleHttp2Connections = true,
        MaxConnectionsPerServer = ParallelModDownloads,
        AllowAutoRedirect = true, // GitHub release downloads redirect to its file host
        AutomaticDecompression = DecompressionMethods.None
    };

    private static HttpClient CreateHttpClient(HttpMessageHandler handler)
    {
        var client = new HttpClient(handler) { Timeout = TimeSpan.FromMinutes(30) };
        client.DefaultRequestHeaders.UserAgent.ParseAdd("OalgoCraftLauncher/1.0"); // GitHub refuses requests without one
        return client;
    }

    private string GameDirectory => _paths.GameDirectory;
    private string ModsDirectory => Path.Combine(GameDirectory, "mods");
    private string ManifestPath => Path.Combine(GameDirectory, ManifestName);
    private string DownloadDirectory => Path.Combine(_paths.ClientRoot, ".downloads");

    /// <summary>
    /// Brings the pack up to date. With <paramref name="reinstall"/> (Repair) both the release and every mod are
    /// downloaded again and written over what is there. When <paramref name="syncMods"/> is false (the player chose
    /// to postpone a mod update), R2 mod downloads/removals are skipped while pack files are still checked.
    /// The first sync after a channel change does both sources in full or fails: the game never starts with one
    /// channel's config and the other's mods.
    /// Throws AccessDeniedException when the server says no.
    /// </summary>
    public Task<PackSyncResult> SyncAsync(AccessService access, bool reinstall, IProgress<string> progress,
        CancellationToken ct, bool syncMods = true) =>
        SyncAsync((IModListingClient)access, reinstall, progress, ct, syncMods, access.Channel);

    internal async Task<PackSyncResult> SyncAsync(IModListingClient access, bool reinstall, IProgress<string> progress,
        CancellationToken ct, bool syncMods = true, PackChannel channel = PackChannel.Main)
    {
        Directory.CreateDirectory(GameDirectory);
        var manifest = LoadManifest();
        var switching = IsOtherChannel(manifest, channel);
        IReadOnlyList<RemoteMod>? prefetchedMods = null;
        if (switching)
        {
            progress.Report($"Switching to {channel}…");
            prefetchedMods = await GetModFilesAsync(access, ct); // fails here, before anything changes, when there is nothing to switch to
        }
        var warnings = new List<string>();
        var done = new List<string>();

        // 1. modpack.zip from the latest GitHub release (Development: the newest one, pre-releases included)
        progress.Report("Checking for a new pack version…");
        var release = await GetLatestReleaseAsync(manifest, reinstall, switching, channel, warnings, ct);
        if (switching)
        {
            if (release is null && manifest.ReleaseFiles.Count > 0)
                throw new InvalidOperationException(
                    $"The launcher could not switch to {channel}. {warnings.LastOrDefault() ?? "No release was found."}");
            manifest.Channel = ""; // neither, until this sync has finished: a cut-off switch starts over next time
            SaveManifest(manifest);
        }
        var digestChanged = release is not null &&
            !string.IsNullOrWhiteSpace(release.Digest) &&
            !string.IsNullOrWhiteSpace(manifest.ReleaseDigest) &&
            !string.Equals(release.Digest.Trim(), manifest.ReleaseDigest.Trim(), StringComparison.OrdinalIgnoreCase);
        if (release is not null && (reinstall || release.Tag != manifest.ReleaseTag ||
                                    release.AssetId != manifest.ReleaseAssetId || digestChanged))
        {
            var files = await InstallReleaseAsync(release, manifest, progress, ct);
            done.Add($"pack {release.Tag} installed ({files} files)");
        }
        else if (manifest.PendingDeleteFiles.Count > 0)
        {
            RetryPendingReleaseDeletes(manifest);
        }

        var potatoMode = IsPotatoMode;

        // Targeted, idempotent migration for existing modernfix-mixins.properties so stale installed clients
        // never retain mixin.perf.dynamic_resources=true (~44.5k ModelBakery WARNs/boot) even when the release
        // tag is unchanged or the launcher runs offline.
        if (!InLinkedFolder(GameDirectory, ModernFixConfigMigration.RelativePath))
            ModernFixConfigMigration.MigrateFile(SafePath(GameDirectory, ModernFixConfigMigration.RelativePath) ?? "");

        // Targeted, idempotent migration for existing DistantHorizons.toml files preserved by UserSettingsGuard.
        const string dhRelativePath = "config/DistantHorizons.toml";
        if (!potatoMode && !InLinkedFolder(GameDirectory, dhRelativePath))
            DistantHorizonsConfigMigration.MigrateFile(SafePath(GameDirectory, dhRelativePath) ?? "", EffectiveMemoryGb);

        // One-time, non-destructive migration for existing options.txt files preserved by UserSettingsGuard:
        // enables bundled Better-Leaves / OalgoCraft-UI resource packs and MC 26.4's cutoutLeaves:true.
        // Skipped in Potato Mode (which intentionally removes Better-Leaves and sets cutoutLeaves:false).
        const string optionsRelativePath = "options.txt";
        if (!potatoMode &&
            manifest.OptionsMigrationVersion < OptionsTxtMigration.CurrentVersion &&
            !InLinkedFolder(GameDirectory, optionsRelativePath))
        {
            var optionsPath = SafePath(GameDirectory, optionsRelativePath);
            var availablePacks = OptionsTxtMigration.GetAvailablePackIds(GameDirectory);
            if (optionsPath is not null && File.Exists(optionsPath) && availablePacks.Count > 0)
            {
                OptionsTxtMigration.MigrateFile(optionsPath, availablePacks, out var succeeded);
                if (succeeded)
                {
                    manifest.OptionsMigrationVersion = OptionsTxtMigration.CurrentVersion;
                    SaveManifest(manifest);
                }
            }
        }

        // One-time move to a new keybind layout, only for players who never changed a key.
        if (manifest.KeybindMigrationVersion < KeybindMigration.CurrentVersion &&
            !InLinkedFolder(GameDirectory, KeybindMigration.DefaultsRelativePath) &&
            KeybindMigration.MigrateGame(GameDirectory))
        {
            // Turning Potato Mode off brings back the options.txt from before it, which then still needs the move.
            if (!potatoMode)
            {
                manifest.KeybindMigrationVersion = KeybindMigration.CurrentVersion;
                SaveManifest(manifest);
            }
        }

        // One-time targeted clash fix for upgraded clients that skipped full-layout migration (or already had
        // KeybindMigrationVersion=1): moves colliding Iris/SkyAesthetics K defaults to F8/unbound without
        // touching the player's own keybinds.
        if (!potatoMode &&
            manifest.KeybindClashMigrationVersion < KeybindMigration.CurrentClashMigrationVersion &&
            !InLinkedFolder(GameDirectory, optionsRelativePath) &&
            KeybindMigration.MigrateKnownClashes(GameDirectory))
        {
            manifest.KeybindClashMigrationVersion = KeybindMigration.CurrentClashMigrationVersion;
            SaveManifest(manifest);
        }

        // 2. mods from Cloudflare R2, through the access server
        IReadOnlyList<RemoteMod>? syncedMods = null;
        var totalRemovedMods = 0;
        if (syncMods || reinstall || switching)
        {
            IReadOnlyList<RemoteMod>? mods = prefetchedMods;
            if (mods is null)
            {
                progress.Report("Checking the mod list…");
                try
                {
                    mods = await GetModFilesAsync(access, ct);
                }
                catch (AccessUnavailableException exception) when (!reinstall && !switching)
                {
                    warnings.Add("Could not check for new mods: " + exception.Message);
                }
            }

            if (mods is not null)
            {
                var sessionDownloaded = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                int removed = 0;
                try
                {
                    (_, removed) = await SyncModsAsync(mods, manifest, reinstall, sessionDownloaded, progress, ct);
                }
                catch (Exception ex) when ((ex is InvalidDataException or StaleModDownloadException) && !ct.IsCancellationRequested)
                {
                    // R2 can be updated mid-sync (for example a rolling mod upload changes a jar's byte length
                    // or removes a renamed jar) or a 15-minute presigned URL can expire on a slow connection.
                    // Refresh the listing and retry once, skipping jars that already match the fresh listing.
                    progress.Report("Mod list changed during download; refreshing…");
                    try
                    {
                        mods = await GetModFilesAsync(access, ct);
                        (_, removed) = await SyncModsAsync(mods, manifest, reinstall, sessionDownloaded, progress, ct);
                    }
                    catch (StaleModDownloadException staleRetry)
                    {
                        throw new InvalidOperationException(staleRetry.Message, staleRetry);
                    }
                    catch (AccessUnavailableException exception) when (!reinstall && !switching)
                    {
                        mods = null;
                        warnings.Add("Could not refresh mod list: " + exception.Message);
                    }
                }

                var downloaded = sessionDownloaded.Count;
                syncedMods = mods;
                if (downloaded > 0)
                    done.Add($"{downloaded} mod{(downloaded == 1 ? "" : "s")} downloaded");
                totalRemovedMods += removed;
            }
        }

        // Always purge retired/deprecated mods and their runtime caches (even if mod sync was postponed or offline).
        var deprecatedCleanup = DeprecatedModCleanup.PurgeFromGameDirectory(GameDirectory, ShaderGuardLog, TempRootOverride);
        if (PruneDeprecatedManifestEntries(manifest))
            SaveManifest(manifest);
        totalRemovedMods += deprecatedCleanup.RemovedModJars.Count;
        if (totalRemovedMods > 0)
            done.Add($"{totalRemovedMods} old mod{(totalRemovedMods == 1 ? "" : "s")} removed");

        if (switching)
        {
            manifest.Channel = channel.ToString();
            SaveManifest(manifest);
        }

        PotatoModeService.ApplyAll(GameDirectory, potatoMode, ShaderGuardLog);

        TryDeleteDirectory(DownloadDirectory);
        var summary = done.Count == 0
            ? (reinstall ? "Pack reinstalled." : "The pack is up to date.")
            : char.ToUpperInvariant(done[0][0]) + string.Join(", ", done)[1..] + ".";
        return new PackSyncResult(summary, warnings.Count == 0 ? null : string.Join(" ", warnings), syncedMods);
    }

    private static async Task<IReadOnlyList<RemoteMod>> GetModFilesAsync(IModListingClient access, CancellationToken ct)
    {
        var result = await access.GetModListingAsync(ifNoneMatch: null, ct);
        return result.Mods ?? [];
    }

    // ------------------------------------------------------------------ GitHub release

    private sealed record Release(string Tag, long AssetId, long Size, string Digest, Uri Url);

    /// <summary>True when the installed pack belongs to the other channel, or a switch was cut off.</summary>
    public bool NeedsChannelSwitch(PackChannel channel) => IsOtherChannel(LoadManifest(), channel);

    private static bool IsOtherChannel(InstallManifest manifest, PackChannel channel) =>
        manifest.Channel != channel.ToString();

    private async Task<Release?> GetLatestReleaseAsync(InstallManifest manifest, bool reinstall, bool switching,
        PackChannel channel, List<string> warnings, CancellationToken ct)
    {
        var client = channel == PackChannel.Development ? _developmentReleaseClient : _releaseClient;
        var result = await client.GetLatestReleaseAsync(forceRefresh: reinstall, ct);
        if (result.StatusCode == HttpStatusCode.NotFound)
        {
            warnings.Add("No modpack release has been published on GitHub yet.");
            return null;
        }
        if (result.Release is { } release)
        {
            foreach (var asset in release.Assets)
            {
                if (!string.Equals(asset.Name, AssetName, StringComparison.OrdinalIgnoreCase))
                    continue;
                if (!Uri.TryCreate(asset.BrowserDownloadUrl, UriKind.Absolute, out var url))
                    break;
                if (!GitHubReleaseClient.IsTrustedGitHubDownloadUri(url))
                    break;
                return new Release(release.TagName, asset.Id, asset.Size, asset.Digest ?? "", url);
            }
            warnings.Add($"The latest release ({release.TagName}) has no {AssetName}.");
            return null;
        }

        string problem;
        if (result.StatusCode is HttpStatusCode.Forbidden or HttpStatusCode.TooManyRequests)
            problem = "GitHub is limiting requests from this connection for a while";
        else if (result.StatusCode is { } code)
            problem = $"GitHub answered {(int)code}";
        else
            problem = "GitHub could not be reached";

        if (reinstall || switching || manifest.ReleaseTag is null)
            throw new InvalidOperationException($"The pack could not be downloaded: {problem}. Try again in a few minutes.");
        warnings.Add($"Could not check for a new pack version ({problem}); using {manifest.ReleaseTag}.");
        return null;
    }

    private async Task<int> InstallReleaseAsync(Release release, InstallManifest manifest, IProgress<string> progress,
        CancellationToken ct)
    {
        Directory.CreateDirectory(DownloadDirectory);
        var zipPath = Path.Combine(DownloadDirectory, AssetName);
        await DownloadAsync(release.Url, zipPath, release.Size, $"Downloading pack {release.Tag}", progress, ct,
            expectedDigest: release.Digest);

        progress.Report($"Unpacking pack {release.Tag}…");
        if (manifest.Channel.Length == 0)
        {
            // A channel switch cut off from here on leaves a mix. Forget the old release, so the next sync unpacks
            // again whichever channel it is for, and note the files this one adds, so that sync can remove them.
            manifest.ReleaseTag = null;
            manifest.ReleaseFiles = [.. manifest.ReleaseFiles.Union(NewFiles(zipPath), StringComparer.OrdinalIgnoreCase)];
            SaveManifest(manifest);
        }
        var installed = await Task.Run(() => Unpack(zipPath, ct), ct);

        // Files the previous release put there (plus any prior pending deletes) that this release no longer has.
        var managedMods = manifest.Mods.Keys.Select(name => "mods/" + name).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var toDelete = manifest.ReleaseFiles
            .Concat(manifest.PendingDeleteFiles)
            .Except(installed, StringComparer.OrdinalIgnoreCase)
            .Distinct(StringComparer.OrdinalIgnoreCase);
        var retainedOld = new List<string>();
        foreach (var old in toDelete)
        {
            if (!managedMods.Contains(old) && !InLinkedFolder(GameDirectory, old) &&
                !UserSettingsGuard.IsPreservedUserConfig(old))
            {
                var oldPath = SafePath(GameDirectory, old);
                if (oldPath is not null)
                {
                    if (!TryDeleteFile(oldPath) && File.Exists(oldPath))
                        retainedOld.Add(old);
                    else
                        PruneEmptyParentDirectories(oldPath);
                }
            }
        }

        manifest.ReleaseTag = release.Tag;
        manifest.ReleaseAssetId = release.AssetId;
        manifest.ReleaseDigest = string.IsNullOrWhiteSpace(release.Digest) ? null : release.Digest.Trim();
        manifest.ReleaseFiles = installed;
        manifest.PendingDeleteFiles = retainedOld;
        SaveManifest(manifest);
        TryDeleteFile(zipPath);
        return installed.Count;
    }

    private void RetryPendingReleaseDeletes(InstallManifest manifest)
    {
        var managedMods = manifest.Mods.Keys.Select(name => "mods/" + name).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var installedSet = manifest.ReleaseFiles.ToHashSet(StringComparer.OrdinalIgnoreCase);
        var stillPending = new List<string>();
        var changed = false;
        foreach (var old in manifest.PendingDeleteFiles.Distinct(StringComparer.OrdinalIgnoreCase))
        {
            if (installedSet.Contains(old) || managedMods.Contains(old) ||
                InLinkedFolder(GameDirectory, old) || UserSettingsGuard.IsPreservedUserConfig(old))
            {
                changed = true;
                continue;
            }
            var oldPath = SafePath(GameDirectory, old);
            if (oldPath is null || !File.Exists(oldPath))
            {
                changed = true;
                continue;
            }
            if (TryDeleteFile(oldPath))
            {
                PruneEmptyParentDirectories(oldPath);
                changed = true;
            }
            else if (File.Exists(oldPath))
            {
                stillPending.Add(old);
            }
            else
            {
                changed = true;
            }
        }
        if (changed || stillPending.Count != manifest.PendingDeleteFiles.Count)
        {
            manifest.PendingDeleteFiles = stillPending;
            SaveManifest(manifest);
        }
    }

    /// <summary>The files in the zip that are not in the game folder yet.</summary>
    private List<string> NewFiles(string zipPath)
    {
        using var zip = ZipFile.OpenRead(zipPath);
        var prefix = ZipPrefix(zip);
        return [.. zip.Entries.Select(e => e.FullName.Replace('\\', '/').TrimStart('/'))
            .Where(n => n.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) && !n.EndsWith('/'))
            .Select(n => n[prefix.Length..])
            .Where(n => n.Length > 0 && SafePath(GameDirectory, n) is { } path && !File.Exists(path))];
    }

    /// <summary>modpack.zip may hold the game folder's contents directly, or one folder with them inside.</summary>
    private static string ZipPrefix(ZipArchive zip)
    {
        var names = zip.Entries.Select(e => e.FullName.Replace('\\', '/').TrimStart('/'))
            .Where(n => n.Length > 0).ToList();

        var tops = names.Select(n => n.Split('/')[0]).Distinct(StringComparer.OrdinalIgnoreCase).ToList();
        return tops.Count == 1 && !GameFolders.Contains(tops[0]) && names.Any(n => n.Contains('/')) ? tops[0] + "/" : "";
    }

    private List<string> Unpack(string zipPath, CancellationToken ct)
    {
        using var zip = ZipFile.OpenRead(zipPath);
        var prefix = ZipPrefix(zip);
        var installed = new List<string>();
        var installedSet = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var gameRoot = Path.GetFullPath(GameDirectory);
        var radianteInstalled = ShaderConflictGuard.HasRadianteInstalled(ModsDirectory);
        var potatoMode = IsPotatoMode;
        foreach (var entry in zip.Entries)
        {
            ct.ThrowIfCancellationRequested();
            var name = entry.FullName.Replace('\\', '/').TrimStart('/');
            if (prefix.Length > 0)
            {
                if (!name.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                    continue;
                name = name[prefix.Length..];
            }
            if (name.Length == 0 || name.EndsWith('/'))
                continue;

            var destination = SafePath(gameRoot, name)
                ?? throw new InvalidDataException($"{AssetName} contains an unsafe path: {entry.FullName}");
            var relative = Path.GetRelativePath(gameRoot, destination).Replace('\\', '/');
            if (string.Equals(relative, ManifestName, StringComparison.OrdinalIgnoreCase) ||
                DeprecatedModCleanup.IsDeprecatedReleasePath(relative))
                continue;
            if (relative.StartsWith("mods/", StringComparison.OrdinalIgnoreCase))
            {
                var jarName = Path.GetFileName(relative);
                if (DeprecatedModCleanup.IsDeprecatedModJar(jarName) ||
                    (radianteInstalled && ShaderConflictGuard.IsIrisJar(jarName)) ||
                    PotatoModeService.ShouldExcludeRemoteMod(jarName, potatoMode))
                    continue;
            }
            if (InLinkedFolder(gameRoot, relative) ||
                (File.Exists(destination) && File.GetAttributes(destination).HasFlag(FileAttributes.ReparsePoint)))
                continue; // a developer's copy links kubejs/ etc. to the repository: never write through that link
            var existed = File.Exists(destination);
            if (UserSettingsGuard.IsPreservedUserConfig(relative) && existed)
            {
                if (installedSet.Add(relative))
                    installed.Add(relative);
                continue; // preserve existing user video/DH/shader/keybind preferences across pack updates
            }
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            if (existed)
            {
                ExtractOrPreserveIfIdentical(entry, destination, ct);
            }
            else
            {
                entry.ExtractToFile(destination, overwrite: true);
            }
            if (!existed)
            {
                var lowCoreHost = ProcessorCount <= ClientSetupService.FourCoreMaxLogicalProcessors;
                var lowHeapClient = EffectiveMemoryGb is > 0 and <= DistantHorizonsConfigMigration.LowHeapMemoryThresholdGb;
                if (lowCoreHost && string.Equals(relative, "config/sodium-options.json", StringComparison.OrdinalIgnoreCase))
                    ClientSetupService.PatchFreshSodiumOptions(destination);
                else if ((lowCoreHost || lowHeapClient) && string.Equals(relative, "config/DistantHorizons.toml", StringComparison.OrdinalIgnoreCase))
                    ClientSetupService.PatchFreshDistantHorizonsToml(destination);
                else if (lowCoreHost && string.Equals(relative, "options.txt", StringComparison.OrdinalIgnoreCase))
                    ClientSetupService.PatchFreshOptionsTxt(destination);
            }
            if (installedSet.Add(relative))
                installed.Add(relative);
        }
        if (ProcessorCount <= ClientSetupService.FourCoreMaxLogicalProcessors)
            ClientSetupService.ApplyFourCoreFreshInstallProfile(gameRoot, ProcessorCount);
        return installed;
    }

    // ------------------------------------------------------------------ R2 mods

    private async Task<(int Downloaded, int Removed)> SyncModsAsync(IReadOnlyList<RemoteMod> mods,
        InstallManifest manifest, bool reinstall, Dictionary<string, string> sessionDownloaded,
        IProgress<string> progress, CancellationToken ct)
    {
        Directory.CreateDirectory(ModsDirectory);
        CleanOrphanedPartFiles(ModsDirectory);
        var potatoMode = IsPotatoMode;
        var manifestChanged = false;
        var movedPotato = PotatoModeService.ApplyModsState(ModsDirectory, potatoMode, ShaderGuardLog);
        if (potatoMode)
        {
            foreach (var movedName in movedPotato)
            {
                if (manifest.Mods.Remove(movedName, out var parkedEtag))
                {
                    manifest.ParkedMods[movedName] = parkedEtag;
                    manifestChanged = true;
                }
                sessionDownloaded.Remove(movedName);
            }
        }
        else
        {
            // Promote any parked Potato/shader mod ETags whose jars are back in mods/ so toggling Potato Mode off
            // reuses the restored local jars instead of re-downloading ~160 MB.
            foreach (var parkedName in manifest.ParkedMods.Keys.ToList())
            {
                if (DeprecatedModCleanup.IsDeprecatedModJar(parkedName))
                {
                    manifest.ParkedMods.Remove(parkedName);
                    manifestChanged = true;
                }
                else if (File.Exists(Path.Combine(ModsDirectory, parkedName)))
                {
                    if (!manifest.Mods.ContainsKey(parkedName))
                        manifest.Mods[parkedName] = manifest.ParkedMods[parkedName];
                    manifest.ParkedMods.Remove(parkedName);
                    manifestChanged = true;
                }
                else if (!IsParkedJarPresent(ModsDirectory, parkedName))
                {
                    manifest.ParkedMods.Remove(parkedName);
                    manifestChanged = true;
                }
            }
        }
        var movedIris = ShaderConflictGuard.MoveConflictingIrisToBackup(ModsDirectory, ShaderGuardLog);
        foreach (var movedName in movedIris)
        {
            if (manifest.Mods.Remove(movedName, out var parkedEtag))
            {
                manifest.ParkedMods[movedName] = parkedEtag;
                manifestChanged = true;
            }
            sessionDownloaded.Remove(movedName);
        }
        // Single directory enumeration gathers local jar sizes and Radiante presence, replacing ~3 stats per jar.
        var localJarSizes = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
        var radianteInstalled = false;
        try
        {
            foreach (var info in new DirectoryInfo(ModsDirectory).EnumerateFiles("*.jar", SearchOption.TopDirectoryOnly))
            {
                localJarSizes[info.Name] = info.Length;
                if (!radianteInstalled && ShaderConflictGuard.IsRadianteJar(info.Name))
                    radianteInstalled = true;
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
        }
        var wanted = mods.Where(m =>
            IsPlainJarName(m.Name) &&
            !DeprecatedModCleanup.IsDeprecatedModJar(m.Name) &&
            !ShaderConflictGuard.ShouldExcludeRemoteMod(m.Name, radianteInstalled) &&
            !PotatoModeService.ShouldExcludeRemoteMod(m.Name, potatoMode))
            .DistinctBy(m => m.Name, StringComparer.OrdinalIgnoreCase)
            .ToList();
        var toFetch = wanted.Where(m =>
        {
            if (!localJarSizes.TryGetValue(m.Name, out var localSize) || localSize != m.Size)
                return true;
            var alreadyCurrent = reinstall
                ? sessionDownloaded.TryGetValue(m.Name, out var sessionEtag) && ETagsMatch(sessionEtag, m.ETag)
                : manifest.Mods.TryGetValue(m.Name, out var etag) && ETagsMatch(etag, m.ETag);
            return !alreadyCurrent;
        }).ToList();

        // On normal sync (not Repair), verify any untracked/mismatched local jars of exact expected size in parallel
        // against their single-part MD5 ETag so recovered/restored jars are adopted without re-downloading.
        if (!reinstall && toFetch.Count > 0)
        {
            var localHashCandidates = toFetch
                .Where(m =>
                    TryExtractSinglePartMd5(m.ETag, out _) &&
                    localJarSizes.TryGetValue(m.Name, out var localSize) &&
                    localSize == m.Size)
                .ToList();

            if (localHashCandidates.Count > 0)
            {
                var adopted = new ConcurrentDictionary<string, RemoteMod>(StringComparer.OrdinalIgnoreCase);
                await Parallel.ForEachAsync(
                    localHashCandidates,
                    new ParallelOptions { MaxDegreeOfParallelism = Math.Clamp(Environment.ProcessorCount, 1, 8), CancellationToken = ct },
                    async (mod, token) =>
                    {
                        if (!TryExtractSinglePartMd5(mod.ETag, out var wantMd5))
                            return;
                        var path = Path.Combine(ModsDirectory, mod.Name);
                        if (await LocalFileMatchesMd5Async(path, wantMd5, token))
                            adopted[mod.Name] = mod;
                    });

                if (adopted.Count > 0)
                {
                    foreach (var mod in adopted.Values)
                    {
                        manifest.Mods[mod.Name] = mod.ETag;
                        manifest.ParkedMods.Remove(mod.Name);
                    }
                    manifestChanged = true;
                    toFetch.RemoveAll(m => adopted.ContainsKey(m.Name));
                }
            }
        }

        // Schedule largest jars first (LPT) so huge suites start immediately instead of trailing at the end.
        SortLargestFirst(toFetch);

        // Several jars at once: most are small, so one at a time spends most of its time waiting for each request.
        var downloaded = 0;
        long bytes = 0, lastReport = 0;
        var totalBytes = Math.Max(1, toFetch.Sum(m => Math.Max(0, m.Size)));
        var totalMb = Math.Max(1, (totalBytes + (1L << 20) - 1) >> 20);
        var gate = new object();
        var manifestDirty = manifestChanged;
        long lastSaveTicks = 0;
        void Report()
        {
            var mb = Interlocked.Read(ref bytes) >> 20;
            progress.Report($"Downloading mods {Volatile.Read(ref downloaded)}/{toFetch.Count}… " +
                            $"{mb} of {totalMb} MB");
        }
        void Received(long count)
        {
            var now = Interlocked.Add(ref bytes, count);
            var last = Interlocked.Read(ref lastReport);
            if (now - last >= 1 << 20 && Interlocked.CompareExchange(ref lastReport, now, last) == last)
                Report();
        }

        if (toFetch.Count > 0)
            Report();
        try
        {
            await Parallel.ForEachAsync(toFetch,
                new ParallelOptions { MaxDegreeOfParallelism = ParallelModDownloads, CancellationToken = ct },
                async (mod, token) =>
                {
                    await DownloadWithTransientRetryAsync(mod.Url, Path.Combine(ModsDirectory, mod.Name), mod.Size,
                        token, Received, expectedMd5Etag: mod.ETag, retryListingOnHttpStale: true);
                    lock (gate)
                    {
                        manifest.Mods.Remove(mod.Name);
                        manifest.Mods[mod.Name] = mod.ETag;
                        manifest.ParkedMods.Remove(mod.Name);
                        sessionDownloaded.Remove(mod.Name);
                        sessionDownloaded[mod.Name] = mod.ETag;
                        manifestDirty = true;
                        var nowTicks = Stopwatch.GetTimestamp();
                        if (lastSaveTicks == 0 || Stopwatch.GetElapsedTime(lastSaveTicks, nowTicks) >= ManifestFlushInterval)
                        {
                            SaveManifest(manifest);
                            manifestDirty = false;
                            lastSaveTicks = nowTicks;
                        }
                    }
                    Interlocked.Increment(ref downloaded);
                    Report();
                });
        }
        finally
        {
            lock (gate)
            {
                if (manifestDirty)
                {
                    SaveManifest(manifest);
                    manifestDirty = false;
                }
            }
        }

        // Mods the bucket no longer has: remove the copies this launcher put there.
        var names = wanted.Select(m => m.Name).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var removed = 0;
        var finalManifestDirty = manifestChanged;
        foreach (var gone in manifest.Mods.Keys.Where(n => !names.Contains(n)).ToList())
        {
            if (!DeprecatedModCleanup.IsDeprecatedModJar(gone) &&
                (ShaderConflictGuard.ShouldExcludeRemoteMod(gone, radianteInstalled) ||
                 PotatoModeService.ShouldExcludeRemoteMod(gone, potatoMode)))
            {
                if (manifest.Mods.Remove(gone, out var parkedEtag) && IsParkedJarPresent(ModsDirectory, gone))
                    manifest.ParkedMods[gone] = parkedEtag;
                sessionDownloaded.Remove(gone);
                finalManifestDirty = true;
                continue;
            }
            var gonePath = Path.Combine(ModsDirectory, gone);
            if (IsPlainJarName(gone) && TryDeleteFile(gonePath))
                removed++;
            // Keep locked jars in the manifest so the next sync retries deleting them instead of stranding stale jars.
            if (!IsPlainJarName(gone) || !File.Exists(gonePath))
            {
                manifest.Mods.Remove(gone);
                sessionDownloaded.Remove(gone);
                finalManifestDirty = true;
            }
        }
        if (finalManifestDirty || removed > 0)
            SaveManifest(manifest);
        return (downloaded, removed);
    }

    internal static void SortLargestFirst(List<RemoteMod> mods) =>
        mods.Sort(static (a, b) =>
        {
            var cmp = b.Size.CompareTo(a.Size);
            return cmp != 0 ? cmp : StringComparer.OrdinalIgnoreCase.Compare(a.Name, b.Name);
        });

    private static bool IsTransientStatus(HttpStatusCode statusCode) =>
        statusCode is HttpStatusCode.RequestTimeout
            or HttpStatusCode.TooManyRequests
            or HttpStatusCode.InternalServerError
            or HttpStatusCode.BadGateway
            or HttpStatusCode.ServiceUnavailable
            or HttpStatusCode.GatewayTimeout;

    private async Task DownloadWithTransientRetryAsync(Uri url, string destination, long expectedSize,
        CancellationToken ct, Action<long>? received, string? expectedMd5Etag, bool retryListingOnHttpStale)
    {
        const int maxAttempts = 3;
        for (var attempt = 1; ; attempt++)
        {
            long attemptBytes = 0;
            void TrackedReceived(long count)
            {
                attemptBytes += count;
                received?.Invoke(count);
            }
            try
            {
                await DownloadAsync(url, destination, expectedSize, label: null, progress: null,
                    ct, TrackedReceived, expectedMd5Etag: expectedMd5Etag, retryListingOnHttpStale: retryListingOnHttpStale);
                return;
            }
            catch (TransientModDownloadException) when (attempt < maxAttempts && !ct.IsCancellationRequested)
            {
                if (attemptBytes > 0)
                    received?.Invoke(-attemptBytes);
                await Task.Delay(300 * attempt, ct);
            }
            catch (TransientModDownloadException ex)
            {
                throw new InvalidOperationException(ex.Message, ex.InnerException);
            }
            catch (Exception ex) when (attempt < maxAttempts && !ct.IsCancellationRequested &&
                                       ex is IOException && ex is not InvalidDataException)
            {
                if (attemptBytes > 0)
                    received?.Invoke(-attemptBytes);
                await Task.Delay(300 * attempt, ct);
            }
        }
    }

    private sealed class TransientModDownloadException(string message, Exception? inner = null) : Exception(message, inner);

    internal static bool IsPlainJarName(string? name) =>
        !string.IsNullOrWhiteSpace(name) &&
        name == name.Trim() &&
        name.EndsWith(".jar", StringComparison.OrdinalIgnoreCase) &&
        name == Path.GetFileName(name) &&
        !name.Contains("..") &&
        !name.StartsWith('.') &&
        !name.Any(char.IsControl) &&
        name.IndexOfAny(Path.GetInvalidFileNameChars()) < 0;

    internal static string NormalizeETag(string? etag)
    {
        if (string.IsNullOrWhiteSpace(etag))
            return "";
        var trimmed = etag.Trim();
        if (trimmed.StartsWith("W/", StringComparison.OrdinalIgnoreCase))
            trimmed = trimmed[2..].Trim();
        return trimmed.Trim('"');
    }

    internal static bool ETagsMatch(string? left, string? right) =>
        string.Equals(NormalizeETag(left), NormalizeETag(right), StringComparison.OrdinalIgnoreCase);

    private sealed class StaleModDownloadException(string message) : Exception(message);

    // ------------------------------------------------------------------ downloads

    /// <summary>
    /// Downloads to a .part file beside the target, checks the size, then moves it into place. With a
    /// <paramref name="label"/> it reports its own progress; <paramref name="received"/> gets each chunk's size.
    /// </summary>
    private async Task DownloadAsync(Uri url, string destination, long expectedSize, string? label,
        IProgress<string>? progress, CancellationToken ct, Action<long>? received = null,
        string? expectedDigest = null, string? expectedMd5Etag = null, bool retryListingOnHttpStale = false)
    {
        var part = destination + ".part";
        var wantSha256 = !string.IsNullOrWhiteSpace(expectedDigest) &&
                         expectedDigest.StartsWith("sha256:", StringComparison.OrdinalIgnoreCase)
            ? expectedDigest["sha256:".Length..].Trim()
            : null;
        var hasMd5 = TryExtractSinglePartMd5(expectedMd5Etag, out var wantMd5);
        var checkExistingIdentical = File.Exists(destination);
        using var sha256 = (wantSha256 is not null || checkExistingIdentical)
            ? IncrementalHash.CreateHash(HashAlgorithmName.SHA256)
            : null;
        using var md5 = hasMd5 ? IncrementalHash.CreateHash(HashAlgorithmName.MD5) : null;
        var buffer = ArrayPool<byte>.Shared.Rent(1 << 16);
        try
        {
            using var response = await _http.GetAsync(url, HttpCompletionOption.ResponseHeadersRead, ct);
            if (!response.IsSuccessStatusCode)
            {
                var message = $"{Path.GetFileName(destination)} could not be downloaded ({(int)response.StatusCode}).";
                if (retryListingOnHttpStale &&
                    response.StatusCode is HttpStatusCode.Forbidden or HttpStatusCode.NotFound)
                    throw new StaleModDownloadException(message);
                if (retryListingOnHttpStale && IsTransientStatus(response.StatusCode))
                    throw new TransientModDownloadException(message);
                throw new InvalidOperationException(message);
            }
            await using (var source = await response.Content.ReadAsStreamAsync(ct))
            await using (var target = new FileStream(part, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 16,
                             FileOptions.Asynchronous | FileOptions.SequentialScan))
            {
                long total = 0, lastReport = -1;
                int read;
                if (label is not null)
                    progress?.Report(label + "…");
                while ((read = await source.ReadAsync(buffer.AsMemory(0, 1 << 16), ct)) > 0)
                {
                    sha256?.AppendData(buffer, 0, read);
                    md5?.AppendData(buffer, 0, read);
                    await target.WriteAsync(buffer.AsMemory(0, read), ct);
                    total += read;
                    received?.Invoke(read);
                    if (label is not null && expectedSize > 4 << 20 && total - lastReport >= 1 << 20)
                    {
                        lastReport = total;
                        progress?.Report($"{label}… {Math.Min(100, total * 100 / expectedSize)}%");
                    }
                }
                if (total == 0 || (expectedSize > 0 && total != expectedSize))
                    throw new InvalidDataException(
                        $"{Path.GetFileName(destination)} arrived incomplete ({total} of {expectedSize} bytes). Try again.");
            }
            byte[]? downloadedSha256 = null;
            if (sha256 is not null)
            {
                downloadedSha256 = sha256.GetHashAndReset();
                if (wantSha256 is not null)
                {
                    var got = Convert.ToHexString(downloadedSha256);
                    if (!got.Equals(wantSha256, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException(
                            $"{Path.GetFileName(destination)} failed SHA-256 verification. Try again.");
                }
            }
            if (md5 is not null)
            {
                var got = Convert.ToHexString(md5.GetHashAndReset());
                if (!got.Equals(wantMd5, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(
                        $"{Path.GetFileName(destination)} failed ETag MD5 verification. Try again.");
            }
            // Hash-compare before overwriting an existing file so Repair / re-downloads of identical
            // JARs or pack files preserve mtime and never trigger false PackIndex/Tag/AOT cache misses.
            if (downloadedSha256 is not null &&
                await LocalFileMatchesSha256Async(destination, new FileInfo(part).Length, downloadedSha256, ct))
            {
                return;
            }
            await MoveFileWithRetryAsync(part, destination, ct);
        }
        catch (HttpRequestException exception)
        {
            var message = $"{Path.GetFileName(destination)} could not be downloaded. Check your internet connection.";
            if (retryListingOnHttpStale)
                throw new TransientModDownloadException(message, exception);
            throw new InvalidOperationException(message, exception);
        }
        finally
        {
            ArrayPool<byte>.Shared.Return(buffer);
            TryDeleteFile(part);
        }
    }

    private static bool IsParkedJarPresent(string modsDirectory, string fileName) =>
        File.Exists(Path.Combine(modsDirectory, PotatoModeService.DisabledModsFolderName, fileName)) ||
        File.Exists(Path.Combine(modsDirectory, ShaderConflictGuard.DisabledShadersFolderName, fileName));

    private static void ExtractOrPreserveIfIdentical(ZipArchiveEntry entry, string destination, CancellationToken ct)
    {
        const long InMemoryCompareLimit = 4L << 20; // 4 MiB
        long existingLength;
        try
        {
            existingLength = new FileInfo(destination).Length;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            existingLength = -1;
        }

        if (existingLength == entry.Length && entry.Length >= 0)
        {
            if (entry.Length <= InMemoryCompareLimit)
            {
                var entryBytes = new byte[entry.Length];
                using (var entryStream = entry.Open())
                {
                    var offset = 0;
                    while (offset < entryBytes.Length)
                    {
                        ct.ThrowIfCancellationRequested();
                        var read = entryStream.Read(entryBytes, offset, entryBytes.Length - offset);
                        if (read <= 0)
                            break;
                        offset += read;
                    }
                    if (offset != entryBytes.Length)
                        entryBytes = entryBytes[..offset];
                }
                var entrySha256 = SHA256.HashData(entryBytes);
                if (LocalFileMatchesSha256(destination, entryBytes.Length, entrySha256))
                    return; // Byte-identical: preserve existing file and its mtime untouched.

                ClearReadOnlyIfPresent(destination);
                File.WriteAllBytes(destination, entryBytes);
                return;
            }

            // Large file (> 4 MiB): stream once into a sibling .part file while hashing, then skip move if identical.
            var part = $"{destination}.{Environment.ProcessId}.{Guid.NewGuid():N}.part";
            try
            {
                byte[] entrySha256;
                long written = 0;
                using (var hasher = IncrementalHash.CreateHash(HashAlgorithmName.SHA256))
                using (var entryStream = entry.Open())
                using (var partStream = new FileStream(part, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 16))
                {
                    var buffer = ArrayPool<byte>.Shared.Rent(1 << 16);
                    try
                    {
                        int read;
                        while ((read = entryStream.Read(buffer, 0, 1 << 16)) > 0)
                        {
                            ct.ThrowIfCancellationRequested();
                            hasher.AppendData(buffer, 0, read);
                            partStream.Write(buffer, 0, read);
                            written += read;
                        }
                    }
                    finally
                    {
                        ArrayPool<byte>.Shared.Return(buffer);
                    }
                    entrySha256 = hasher.GetHashAndReset();
                }

                if (LocalFileMatchesSha256(destination, written, entrySha256))
                    return; // Byte-identical: preserve existing file and its mtime untouched.

                MoveFileWithRetry(part, destination);
                return;
            }
            finally
            {
                TryDeleteFile(part);
            }
        }

        ClearReadOnlyIfPresent(destination);
        entry.ExtractToFile(destination, overwrite: true);
    }

    private static bool LocalFileMatchesSha256(string path, long expectedLength, byte[] expectedSha256)
    {
        try
        {
            var info = new FileInfo(path);
            if (!info.Exists || info.Length != expectedLength)
                return false;
            using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite, 1 << 16,
                FileOptions.SequentialScan);
            var digest = SHA256.HashData(stream);
            return CryptographicOperations.FixedTimeEquals(digest, expectedSha256);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    private static async Task<bool> LocalFileMatchesSha256Async(
        string path, long expectedLength, byte[] expectedSha256, CancellationToken ct)
    {
        try
        {
            var info = new FileInfo(path);
            if (!info.Exists || info.Length != expectedLength)
                return false;
            await using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite, 1 << 16,
                FileOptions.Asynchronous | FileOptions.SequentialScan);
            var digest = await SHA256.HashDataAsync(stream, ct);
            return CryptographicOperations.FixedTimeEquals(digest, expectedSha256);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    private static async Task<bool> LocalFileMatchesMd5Async(string path, string expectedMd5Hex, CancellationToken ct)
    {
        try
        {
            await using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite, 1 << 16,
                FileOptions.Asynchronous | FileOptions.SequentialScan);
            var digest = await MD5.HashDataAsync(stream, ct);
            return Convert.ToHexString(digest).Equals(expectedMd5Hex, StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    private static bool TryExtractSinglePartMd5(string? etag, out string md5Hex)
    {
        md5Hex = "";
        if (string.IsNullOrWhiteSpace(etag))
            return false;
        var trimmed = etag.Trim();
        if (trimmed.StartsWith("W/", StringComparison.OrdinalIgnoreCase))
            return false;
        trimmed = trimmed.Trim('"');
        if (trimmed.Length != 32)
            return false;
        foreach (var c in trimmed)
        {
            if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')))
                return false;
        }
        md5Hex = trimmed;
        return true;
    }

    // ------------------------------------------------------------------ install record

    private sealed class InstallManifest
    {
        /// <summary>The PackChannel the files belong to; empty while a switch is not finished.</summary>
        public string Channel { get; set; } = nameof(PackChannel.Main);
        public string? ReleaseTag { get; set; }
        public long ReleaseAssetId { get; set; }
        public string? ReleaseDigest { get; set; }
        public List<string> ReleaseFiles { get; set; } = [];
        public List<string> PendingDeleteFiles { get; set; } = [];
        public int OptionsMigrationVersion { get; set; }
        public int KeybindMigrationVersion { get; set; }
        public int KeybindClashMigrationVersion { get; set; }
        public Dictionary<string, string> Mods { get; set; } = new(StringComparer.OrdinalIgnoreCase);
        public Dictionary<string, string> ParkedMods { get; set; } = new(StringComparer.OrdinalIgnoreCase);
    }

    internal static Dictionary<string, string> LoadInstalledMods(string gameDirectory)
    {
        var manifest = LoadManifestFrom(Path.Combine(gameDirectory, ManifestName));
        if (manifest.ParkedMods.Count > 0)
        {
            var modsDir = Path.Combine(gameDirectory, "mods");
            foreach (var (name, etag) in manifest.ParkedMods)
            {
                if (!manifest.Mods.ContainsKey(name) && File.Exists(Path.Combine(modsDir, name)))
                    manifest.Mods[name] = etag;
            }
        }
        return manifest.Mods;
    }

    /// <summary>
    /// The jars in mods/ that belong to the pack: those from the R2 bucket and those unpacked from modpack.zip.
    /// Empty when there is no readable install record.
    /// </summary>
    internal static HashSet<string> LoadPackJarNames(string gameDirectory)
    {
        var manifest = LoadManifestFrom(Path.Combine(gameDirectory, ManifestName));
        var names = manifest.Mods.Keys.ToHashSet(StringComparer.OrdinalIgnoreCase);
        names.UnionWith(manifest.ParkedMods.Keys);
        names.UnionWith(manifest.ReleaseFiles
            .Where(file => file.StartsWith("mods/", StringComparison.OrdinalIgnoreCase))
            .Select(file => file["mods/".Length..])
            .Where(IsPlainJarName));
        return names;
    }

    private bool PruneDeprecatedManifestEntries(InstallManifest manifest)
    {
        var changed = false;
        foreach (var key in manifest.Mods.Keys.Where(DeprecatedModCleanup.IsDeprecatedModJar).ToList())
        {
            if (!File.Exists(Path.Combine(ModsDirectory, key)))
            {
                manifest.Mods.Remove(key);
                changed = true;
            }
        }
        foreach (var key in manifest.ParkedMods.Keys.Where(DeprecatedModCleanup.IsDeprecatedModJar).ToList())
        {
            manifest.ParkedMods.Remove(key);
            changed = true;
        }
        if (manifest.ReleaseFiles.RemoveAll(DeprecatedModCleanup.IsDeprecatedReleasePath) > 0)
            changed = true;
        if (manifest.PendingDeleteFiles.RemoveAll(rel =>
                DeprecatedModCleanup.IsDeprecatedReleasePath(rel) &&
                (SafePath(GameDirectory, rel) is not { } p || !File.Exists(p))) > 0)
            changed = true;
        return changed;
    }

    private InstallManifest LoadManifest() => LoadManifestFrom(ManifestPath);

    private static InstallManifest LoadManifestFrom(string manifestPath)
    {
        try
        {
            if (File.Exists(manifestPath))
            {
                var manifest = JsonSerializer.Deserialize<InstallManifest>(File.ReadAllText(manifestPath));
                if (manifest is not null)
                {
                    manifest.Mods = new Dictionary<string, string>(manifest.Mods ?? [], StringComparer.OrdinalIgnoreCase);
                    manifest.ParkedMods = new Dictionary<string, string>(manifest.ParkedMods ?? [], StringComparer.OrdinalIgnoreCase);
                    manifest.ReleaseFiles ??= [];
                    manifest.Channel ??= "";
                    manifest.PendingDeleteFiles ??= [];
                    return manifest;
                }
            }
        }
        catch (Exception exception) when (exception is JsonException or IOException)
        {
        }
        return new InstallManifest();
    }

    private static readonly JsonSerializerOptions IndentedJsonOptions = new() { WriteIndented = true };

    private void SaveManifest(InstallManifest manifest)
    {
        var temporary = $"{ManifestPath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            File.WriteAllText(temporary, JsonSerializer.Serialize(manifest, IndentedJsonOptions));
            MoveFileWithRetry(temporary, ManifestPath);
        }
        finally
        {
            TryDeleteFile(temporary);
        }
    }

    private static async Task MoveFileWithRetryAsync(string source, string destination, CancellationToken ct)
    {
        for (var attempt = 0; ; attempt++)
        {
            try
            {
                ClearReadOnlyIfPresent(destination);
                File.Move(source, destination, overwrite: true);
                return;
            }
            catch (Exception ex) when (attempt < 3 && !ct.IsCancellationRequested &&
                                       ex is IOException or UnauthorizedAccessException)
            {
                await Task.Delay(100 << attempt, ct);
            }
        }
    }

    private static void MoveFileWithRetry(string source, string destination)
    {
        for (var attempt = 0; ; attempt++)
        {
            try
            {
                ClearReadOnlyIfPresent(destination);
                File.Move(source, destination, overwrite: true);
                return;
            }
            catch (Exception ex) when (attempt < 3 && ex is IOException or UnauthorizedAccessException)
            {
                Thread.Sleep(100 << attempt);
            }
        }
    }

    // ------------------------------------------------------------------ files

    /// <summary>The full path of <paramref name="relative"/> inside <paramref name="root"/>, or null if it would leave it.</summary>
    private static string? SafePath(string root, string relative)
    {
        var fullRoot = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        var full = Path.GetFullPath(Path.Combine(fullRoot, relative));
        return full.StartsWith(fullRoot, StringComparison.OrdinalIgnoreCase) ? full : null;
    }

    /// <summary>True when a folder on the way from <paramref name="root"/> to the file is a link (junction or symlink).</summary>
    private static bool InLinkedFolder(string root, string relative)
    {
        var path = Path.GetFullPath(root);
        var parts = relative.Split('/', StringSplitOptions.RemoveEmptyEntries);
        for (var i = 0; i < parts.Length - 1; i++)
        {
            path = Path.Combine(path, parts[i]);
            var folder = new DirectoryInfo(path);
            if (folder.Exists && folder.Attributes.HasFlag(FileAttributes.ReparsePoint))
                return true;
        }
        return false;
    }

    private static void ClearReadOnlyIfPresent(string? path)
    {
        try
        {
            if (string.IsNullOrEmpty(path) || !File.Exists(path))
                return;
            var attrs = File.GetAttributes(path);
            if (!attrs.HasFlag(FileAttributes.ReparsePoint) && attrs.HasFlag(FileAttributes.ReadOnly))
                File.SetAttributes(path, attrs & ~FileAttributes.ReadOnly);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }

    private static bool TryDeleteFile(string? path)
    {
        try
        {
            if (path is null || !File.Exists(path))
                return false;
            ClearReadOnlyIfPresent(path);
            File.Delete(path);
            return true;
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            return false;
        }
    }

    private void PruneEmptyParentDirectories(string deletedFilePath)
    {
        try
        {
            var gameRoot = Path.GetFullPath(GameDirectory).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            var dir = Path.GetDirectoryName(Path.GetFullPath(deletedFilePath));
            while (!string.IsNullOrEmpty(dir) &&
                   !string.Equals(dir, gameRoot, StringComparison.OrdinalIgnoreCase) &&
                   dir.StartsWith(gameRoot + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            {
                var rel = Path.GetRelativePath(gameRoot, dir).Replace('\\', '/');
                if (GameFolders.Contains(rel))
                    break;
                var info = new DirectoryInfo(dir);
                if (!info.Exists || info.Attributes.HasFlag(FileAttributes.ReparsePoint) ||
                    Directory.EnumerateFileSystemEntries(dir).Any())
                    break;
                Directory.Delete(dir);
                dir = Path.GetDirectoryName(dir);
            }
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }

    private static void CleanOrphanedPartFiles(string modsDirectory)
    {
        try
        {
            foreach (var part in Directory.EnumerateFiles(modsDirectory, "*.jar.part", SearchOption.TopDirectoryOnly))
                TryDeleteFile(part);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }

    private static void TryDeleteDirectory(string path)
    {
        try
        {
            if (Directory.Exists(path) && !Directory.EnumerateFileSystemEntries(path).Any())
                Directory.Delete(path);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }

    public void Dispose()
    {
        if (_ownsReleaseClient)
            _releaseClient.Dispose();
        _developmentReleaseClient.Dispose();
        _http.Dispose();
    }
}
