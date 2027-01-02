using System.Buffers;
using System.Globalization;
using System.IO;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace OalgoCraft.Launcher.Services;

/// <summary>Differences between the remote R2 mod listing and the local mods/ folder.</summary>
public sealed record ModUpdateDiff(
    IReadOnlyList<RemoteMod> Added,
    IReadOnlyList<RemoteMod> Updated,
    IReadOnlyList<string> Removed,
    string RemoteFingerprint,
    IReadOnlyList<RemoteMod> RemoteListing,
    IReadOnlyList<RemoteMod>? AllRemoteListing = null)
{
    public bool HasChanges => Added.Count > 0 || Updated.Count > 0 || Removed.Count > 0;
    public int TotalChanges => Added.Count + Updated.Count + Removed.Count;

    public long DownloadBytes =>
        Added.Sum(m => Math.Max(0L, m.Size)) + Updated.Sum(m => Math.Max(0L, m.Size));

    public string SummaryText => FormatSummary(Added.Count, Updated.Count, Removed.Count, DownloadBytes);

    public string IndicatorText => HasChanges
        ? $"Mods: {TotalChanges} update{(TotalChanges == 1 ? "" : "s")} available"
        : "Mods: up to date";

    public IReadOnlyList<string> ChangeLines
    {
        get
        {
            var lines = new List<string>(TotalChanges);
            foreach (var mod in Updated)
                lines.Add($"~ {mod.Name} ({FormatBytes(mod.Size)})");
            foreach (var mod in Added)
                lines.Add($"+ {mod.Name} ({FormatBytes(mod.Size)})");
            foreach (var name in Removed)
                lines.Add($"- {name}");
            return lines;
        }
    }

    internal static string FormatSummary(int added, int updated, int removed, long downloadBytes)
    {
        var parts = new List<string>(3);
        if (updated > 0)
            parts.Add($"{updated} updated");
        if (added > 0)
            parts.Add($"{added} added");
        if (removed > 0)
            parts.Add($"{removed} removed");
        if (parts.Count == 0)
            return "Mods are up to date.";
        var sizePart = downloadBytes > 0 ? $" ({FormatBytes(downloadBytes)})" : "";
        return $"Mods changed: {string.Join(", ", parts)}{sizePart}";
    }

    internal static string FormatBytes(long bytes)
    {
        if (bytes < 0)
            bytes = 0;
        if (bytes >= 1024L * 1024 * 1024)
            return string.Create(CultureInfo.InvariantCulture, $"{bytes / (1024.0 * 1024 * 1024):0.00} GB");
        if (bytes >= 1024L * 1024)
            return string.Create(CultureInfo.InvariantCulture, $"{bytes / (1024.0 * 1024):0.0} MB");
        if (bytes >= 1024L)
            return string.Create(CultureInfo.InvariantCulture, $"{bytes / 1024.0:0.0} KB");
        return $"{bytes} B";
    }
}

/// <summary>
/// Persists the remote listing fingerprint the player chose to postpone ("Later") so background checks do not nag
/// again until the remote listing changes or a sync completes.
/// </summary>
internal sealed class ModUpdateStateStore
{
    private readonly string? _statePath;

    public ModUpdateStateStore(string? statePath = null)
    {
        _statePath = statePath;
    }

    public static string DefaultStatePath =>
        Path.Combine(LauncherUpdater.UpdaterDataDirectory, "mod-update-state.json");

    private sealed class StateRecord
    {
        public string? DismissedFingerprint { get; set; }
        public DateTimeOffset? DismissedAtUtc { get; set; }
    }

    public string? LoadDismissedFingerprint()
    {
        if (string.IsNullOrWhiteSpace(_statePath) || !File.Exists(_statePath))
            return null;
        try
        {
            var record = JsonSerializer.Deserialize<StateRecord>(File.ReadAllText(_statePath));
            return string.IsNullOrWhiteSpace(record?.DismissedFingerprint) ? null : record.DismissedFingerprint;
        }
        catch (Exception exception) when (exception is IOException or JsonException or UnauthorizedAccessException)
        {
            return null;
        }
    }

    public void SaveDismissedFingerprint(string? fingerprint)
    {
        if (string.IsNullOrWhiteSpace(_statePath))
            return;
        if (string.IsNullOrWhiteSpace(fingerprint))
        {
            LauncherUpdater.TryDeleteFile(_statePath);
            return;
        }
        var temporary = $"{_statePath}.{Environment.ProcessId}.{Guid.NewGuid():N}.tmp";
        try
        {
            var dir = Path.GetDirectoryName(_statePath);
            if (!string.IsNullOrWhiteSpace(dir))
                Directory.CreateDirectory(dir);
            var payload = JsonSerializer.Serialize(new StateRecord
            {
                DismissedFingerprint = fingerprint,
                DismissedAtUtc = DateTimeOffset.UtcNow
            });
            File.WriteAllText(temporary, payload);
            File.Move(temporary, _statePath, overwrite: true);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            LauncherUpdater.TryDeleteFile(temporary);
        }
    }
}

/// <summary>
/// Pure prompt-gating state machine: tracks dismissed remote fingerprints, defers prompts while Minecraft is running
/// or the launcher is busy, and ensures Play re-asks once when the user previously chose "Later".
/// </summary>
internal sealed class ModUpdatePromptCoordinator
{
    private readonly ModUpdateStateStore _store;
    private string? _dismissedFingerprint;
    private string? _playDeclinedFingerprint;
    private ModUpdateDiff? _deferredDiff;

    public ModUpdatePromptCoordinator(ModUpdateStateStore store)
    {
        _store = store;
        _dismissedFingerprint = store.LoadDismissedFingerprint();
    }

    public string? DismissedFingerprint => _dismissedFingerprint;
    public bool HasDeferredPrompt => _deferredDiff is not null;

    public bool IsDismissed(string remoteFingerprint) =>
        !string.IsNullOrWhiteSpace(remoteFingerprint) &&
        string.Equals(_dismissedFingerprint, remoteFingerprint, StringComparison.OrdinalIgnoreCase);

    /// <summary>
    /// Decides whether a background check result should prompt now, be deferred until idle, or be suppressed because
    /// the user already chose "Later" for this exact remote listing fingerprint.
    /// </summary>
    public bool ShouldPromptNowOrDefer(ModUpdateDiff diff, bool isBusy, bool isGameRunning, bool isDialogOpen)
    {
        if (!diff.HasChanges)
        {
            RecordSynced();
            return false;
        }
        if (IsDismissed(diff.RemoteFingerprint))
        {
            _deferredDiff = null;
            return false;
        }
        if (isBusy || isGameRunning || isDialogOpen)
        {
            _deferredDiff = diff;
            return false;
        }
        _deferredDiff = null;
        return true;
    }

    /// <summary>Returns a deferred diff once the launcher is idle and no game/dialog is active, or null.</summary>
    public ModUpdateDiff? TryTakeDeferredPrompt(bool isBusy, bool isGameRunning, bool isDialogOpen)
    {
        if (isBusy || isGameRunning || isDialogOpen || _deferredDiff is null)
            return null;
        var diff = _deferredDiff;
        _deferredDiff = null;
        if (!diff.HasChanges || IsDismissed(diff.RemoteFingerprint))
            return null;
        return diff;
    }

    /// <summary>True when Play should re-ask once because the player previously chose "Later" for this update.</summary>
    public bool ShouldReaskOnPlay(ModUpdateDiff? latestDiff)
    {
        if (latestDiff is null || !latestDiff.HasChanges)
            return false;
        if (!IsDismissed(latestDiff.RemoteFingerprint))
            return false;
        return !string.Equals(_playDeclinedFingerprint, latestDiff.RemoteFingerprint, StringComparison.OrdinalIgnoreCase);
    }

    public bool ShouldSkipModSyncOnPlay(ModUpdateDiff? latestDiff) =>
        latestDiff is { HasChanges: true } &&
        IsDismissed(latestDiff.RemoteFingerprint) &&
        string.Equals(_playDeclinedFingerprint, latestDiff.RemoteFingerprint, StringComparison.OrdinalIgnoreCase);

    public void RecordDismissed(string remoteFingerprint)
    {
        _dismissedFingerprint = remoteFingerprint;
        _deferredDiff = null;
        _store.SaveDismissedFingerprint(remoteFingerprint);
    }

    public void RecordPlayDeclined(string remoteFingerprint)
    {
        _playDeclinedFingerprint = remoteFingerprint;
        RecordDismissed(remoteFingerprint);
    }

    public void RecordSynced()
    {
        _deferredDiff = null;
        _playDeclinedFingerprint = null;
        if (_dismissedFingerprint is not null)
        {
            _dismissedFingerprint = null;
            _store.SaveDismissedFingerprint(null);
        }
    }
}

/// <summary>
/// Checks the remote R2 mod listing against the local mods/ folder without downloading jars, using conditional
/// If-None-Match when supported and silencing offline/API errors so startup and Play are never blocked.
/// </summary>
public sealed class ModUpdateService : IDisposable
{
    public static readonly TimeSpan FocusRecheckInterval = TimeSpan.FromMinutes(10);
    public static readonly TimeSpan FailedRecheckInterval = TimeSpan.FromMinutes(1);

    private readonly LauncherPaths _paths;
    private readonly IModListingClient _listingClient;
    private readonly Func<DateTimeOffset> _utcNow;
    private readonly SemaphoreSlim _gate = new(1, 1);
    private readonly CancellationTokenSource _disposeCts = new();
    private readonly object _stateLock = new();
    // Starts at 1 representing the undisposed instance; decremented by Dispose() and by every in-flight
    // CheckForUpdatesAsync call so _disposeCts is only disposed after all callers finish (never racing
    // CreateLinkedTokenSource). _gate never accesses AvailableWaitHandle so it allocates no OS handle and
    // is intentionally left undisposed to eliminate SemaphoreSlim ObjectDisposedException races.
    private int _aliveRefCount = 1;
    private int _disposed;
    private long _syncGeneration;

    private bool _hasAttemptedCheck;
    private DateTimeOffset _lastAttemptUtc = DateTimeOffset.MinValue;
    private DateTimeOffset _lastCheckUtc = DateTimeOffset.MinValue;
    private string? _lastHttpETag;
    private IReadOnlyList<RemoteMod>? _lastRemoteListing;
    private ModUpdateDiff? _latestDiff;

    internal ModUpdatePromptCoordinator Prompts { get; }

    public ModUpdateService(LauncherPaths paths, AccessService access)
        : this(paths, access, new ModUpdateStateStore(ModUpdateStateStore.DefaultStatePath), () => DateTimeOffset.UtcNow)
    {
    }

    internal ModUpdateService(
        LauncherPaths paths,
        IModListingClient listingClient,
        ModUpdateStateStore stateStore,
        Func<DateTimeOffset>? utcNow = null)
    {
        _paths = paths;
        _listingClient = listingClient;
        _utcNow = utcNow ?? (() => DateTimeOffset.UtcNow);
        Prompts = new ModUpdatePromptCoordinator(stateStore);
    }

    public ModUpdateDiff? LatestDiff
    {
        get
        {
            lock (_stateLock)
                return _latestDiff;
        }
    }

    public bool ShouldRecheckOnFocus()
    {
        DateTimeOffset lastCheckUtc;
        DateTimeOffset lastAttemptUtc;
        bool hasAttempted;
        lock (_stateLock)
        {
            lastCheckUtc = _lastCheckUtc;
            lastAttemptUtc = _lastAttemptUtc;
            hasAttempted = _hasAttemptedCheck;
        }
        if (!hasAttempted && lastCheckUtc == DateTimeOffset.MinValue)
            return false;
        var now = _utcNow();
        if (lastCheckUtc == DateTimeOffset.MinValue)
            return (now - lastAttemptUtc) >= FailedRecheckInterval;
        return (now - lastCheckUtc) >= FocusRecheckInterval;
    }

    /// <summary>Recomputes the diff against the last fetched remote listing without making a network request.</summary>
    public ModUpdateDiff? RefreshLocalDiff()
    {
        IReadOnlyList<RemoteMod>? cached;
        long generation;
        lock (_stateLock)
        {
            cached = _lastRemoteListing;
            generation = _syncGeneration;
        }
        if (cached is null)
            return null;
        var potatoMode = LauncherSettings.PotatoMode;
        var recomputed = ComputeDiff(_paths.GameDirectory, cached, potatoMode);
        lock (_stateLock)
        {
            if (generation != _syncGeneration)
                return _latestDiff;
            _latestDiff = recomputed;
            return _latestDiff;
        }
    }

    private bool TryEnterCall()
    {
        while (true)
        {
            var current = Volatile.Read(ref _aliveRefCount);
            if (current <= 0 || Volatile.Read(ref _disposed) != 0)
                return false;
            if (Interlocked.CompareExchange(ref _aliveRefCount, current + 1, current) == current)
                return true;
        }
    }

    private void ExitCall()
    {
        if (Interlocked.Decrement(ref _aliveRefCount) == 0)
            _disposeCts.Dispose();
    }

    /// <summary>
    /// Fetches the remote mod listing (sending If-None-Match when cached) and computes the local diff.
    /// Returns null silently on offline/timeout/auth/API errors after logging to updater.log.
    /// </summary>
    public async Task<ModUpdateDiff?> CheckForUpdatesAsync(bool forceFetch, CancellationToken ct)
    {
        if (!TryEnterCall())
            return null;

        try
        {
            using var linkedCts = CancellationTokenSource.CreateLinkedTokenSource(ct, _disposeCts.Token);
            var linkedCt = linkedCts.Token;
            var acquired = false;
            try
            {
                await _gate.WaitAsync(linkedCt);
                acquired = true;
            }
            catch (ObjectDisposedException)
            {
                return null;
            }
            catch (OperationCanceledException) when (!ct.IsCancellationRequested && Volatile.Read(ref _disposed) != 0)
            {
                return null;
            }

            try
            {
                if (Volatile.Read(ref _disposed) != 0)
                    return null;

                IReadOnlyList<RemoteMod>? cachedListing;
                string? cachedETag;
                DateTimeOffset lastCheckUtc;
                long generation;
                lock (_stateLock)
                {
                    cachedListing = _lastRemoteListing;
                    cachedETag = _lastHttpETag;
                    lastCheckUtc = _lastCheckUtc;
                    generation = _syncGeneration;
                }

                var potatoMode = LauncherSettings.PotatoMode;
                var now = _utcNow();
                if (!forceFetch && cachedListing is not null && (now - lastCheckUtc) < FocusRecheckInterval)
                {
                    var diff = await Task.Run(() => ComputeDiff(_paths.GameDirectory, cachedListing, potatoMode), linkedCt);
                    lock (_stateLock)
                    {
                        if (generation != _syncGeneration)
                            return _latestDiff;
                        _latestDiff = diff;
                        return _latestDiff;
                    }
                }

                ModListingFetchResult result;
                try
                {
                    result = await _listingClient.GetModListingAsync(cachedETag, linkedCt);
                }
                catch (Exception exception) when (exception is AccessUnavailableException or AccessDeniedException
                                                      or HttpRequestException or TaskCanceledException
                                                      or IOException or JsonException && !ct.IsCancellationRequested)
                {
                    if (Volatile.Read(ref _disposed) != 0)
                        return null;
                    var failedAt = _utcNow();
                    lock (_stateLock)
                    {
                        _hasAttemptedCheck = true;
                        _lastAttemptUtc = failedAt;
                    }
                    LauncherUpdater.Log($"ModUpdateService check skipped ({exception.GetType().Name}): {exception.Message}");
                    return null;
                }

                IReadOnlyList<RemoteMod> listing;
                string? nextETag = cachedETag;
                if (result.NotModified && cachedListing is not null)
                {
                    listing = cachedListing;
                }
                else if (result.Mods is not null)
                {
                    listing = result.Mods;
                    nextETag = string.IsNullOrWhiteSpace(result.ETag) ? null : result.ETag;
                }
                else
                {
                    var failedAt = _utcNow();
                    lock (_stateLock)
                    {
                        _hasAttemptedCheck = true;
                        _lastAttemptUtc = failedAt;
                    }
                    return null;
                }

                var checkedAt = _utcNow();
                var computed = await Task.Run(() => ComputeDiff(_paths.GameDirectory, listing, potatoMode), linkedCt);
                lock (_stateLock)
                {
                    if (generation != _syncGeneration)
                        return null;
                    _hasAttemptedCheck = true;
                    _lastAttemptUtc = checkedAt;
                    _lastRemoteListing = listing;
                    _lastHttpETag = nextETag;
                    _lastCheckUtc = checkedAt;
                    _latestDiff = computed;
                }
                LauncherUpdater.Log(
                    $"ModUpdateService check: added={computed.Added.Count}, updated={computed.Updated.Count}, " +
                    $"removed={computed.Removed.Count}, notModified={result.NotModified}, fp={computed.RemoteFingerprint[..12]}.");
                return computed;
            }
            catch (OperationCanceledException) when (!ct.IsCancellationRequested && Volatile.Read(ref _disposed) != 0)
            {
                return null;
            }
            finally
            {
                if (acquired)
                {
                    try { _gate.Release(); }
                    catch (ObjectDisposedException) { }
                }
            }
        }
        catch (ObjectDisposedException)
        {
            return null;
        }
        finally
        {
            ExitCall();
        }
    }

    /// <summary>
    /// Updates cached listing and clears dismissed state after a sync completes.
    /// Pass <paramref name="syncedRemoteListing"/> from PackSyncService so a newer synced listing never gets diffed
    /// against an older cached listing.
    /// </summary>
    public void MarkSynced(IReadOnlyList<RemoteMod>? syncedRemoteListing = null)
    {
        Prompts.RecordSynced();
        var potatoMode = LauncherSettings.PotatoMode;
        var diff = syncedRemoteListing is not null
            ? ComputeDiff(_paths.GameDirectory, syncedRemoteListing, potatoMode)
            : null;
        var syncedAt = _utcNow();
        lock (_stateLock)
        {
            _syncGeneration++;
            _lastHttpETag = null;
            if (syncedRemoteListing is not null)
            {
                _lastRemoteListing = syncedRemoteListing;
                _lastCheckUtc = syncedAt;
                _latestDiff = diff;
            }
            else
            {
                _lastRemoteListing = null;
                _latestDiff = null;
            }
        }
    }

    /// <summary>
    /// Forgets the listing after a channel change: it belongs to the other bucket. A check that is still running for
    /// that bucket is thrown away too.
    /// </summary>
    public void ResetForChannelChange() => MarkSynced();

    /// <summary>
    /// Computes the exact diff matching PackSyncService.SyncModsAsync rules:
    /// - Only plain .jar names from R2 are tracked (ignoring *.disabled and user-added extra local jars).
    /// - Missing local jar -> Added; existing jar with changed/untracked ETag or Size -> Updated.
    /// - Manifest-tracked jar absent from R2 and still present on disk -> Removed.
    /// </summary>
    internal static ModUpdateDiff ComputeDiff(string gameDirectory, IReadOnlyList<RemoteMod> remoteMods) =>
        ComputeDiff(gameDirectory, remoteMods, LauncherSettings.PotatoMode);

    internal static ModUpdateDiff ComputeDiff(string gameDirectory, IReadOnlyList<RemoteMod> remoteMods, bool potatoMode)
    {
        var manifestMods = PackSyncService.LoadInstalledMods(gameDirectory);
        var modsDir = Path.Combine(gameDirectory, "mods");
        return ComputeDiff(modsDir, manifestMods, remoteMods, potatoMode);
    }

    internal static ModUpdateDiff ComputeDiff(
        string modsDirectory,
        IReadOnlyDictionary<string, string> manifestMods,
        IReadOnlyList<RemoteMod> remoteMods,
        bool potatoMode = false)
    {
        // Single directory enumeration gathers both local jar sizes and Radiante presence, avoiding
        // hundreds of individual File.Exists/FileInfo syscalls per check.
        var localJarSizes = new Dictionary<string, long>(StringComparer.OrdinalIgnoreCase);
        var radianteInstalled = false;
        if (!string.IsNullOrWhiteSpace(modsDirectory) && Directory.Exists(modsDirectory))
        {
            try
            {
                foreach (var info in new DirectoryInfo(modsDirectory).EnumerateFiles("*.jar", SearchOption.TopDirectoryOnly))
                {
                    localJarSizes[info.Name] = info.Length;
                    if (!radianteInstalled && ShaderConflictGuard.IsRadianteJar(info.Name))
                        radianteInstalled = true;
                }
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
            {
            }
        }

        var allPlainByName = new Dictionary<string, RemoteMod>(StringComparer.OrdinalIgnoreCase);
        var wantedByName = new Dictionary<string, RemoteMod>(StringComparer.OrdinalIgnoreCase);
        foreach (var mod in remoteMods)
        {
            if (!PackSyncService.IsPlainJarName(mod.Name) ||
                DeprecatedModCleanup.IsDeprecatedModJar(mod.Name))
                continue;
            allPlainByName[mod.Name] = mod;
            if (!ShaderConflictGuard.ShouldExcludeRemoteMod(mod.Name, radianteInstalled) &&
                !PotatoModeService.ShouldExcludeRemoteMod(mod.Name, potatoMode))
                wantedByName[mod.Name] = mod;
        }

        var allPlain = allPlainByName.Values
            .OrderBy(m => m.Name, StringComparer.OrdinalIgnoreCase)
            .ToArray();
        var wanted = wantedByName.Values
            .OrderBy(m => m.Name, StringComparer.OrdinalIgnoreCase)
            .ToArray();

        var added = new List<RemoteMod>();
        var updated = new List<RemoteMod>();

        foreach (var mod in wanted)
        {
            if (!localJarSizes.TryGetValue(mod.Name, out var localSize))
            {
                added.Add(mod);
                continue;
            }

            var tracked = manifestMods.TryGetValue(mod.Name, out var localEtag);
            if (!tracked || !PackSyncService.ETagsMatch(localEtag, mod.ETag) || localSize != mod.Size)
                updated.Add(mod);
        }

        var removedSet = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var trackedName in manifestMods.Keys.OrderBy(n => n, StringComparer.OrdinalIgnoreCase))
        {
            if (!PackSyncService.IsPlainJarName(trackedName) ||
                wantedByName.ContainsKey(trackedName))
                continue;
            if (!DeprecatedModCleanup.IsDeprecatedModJar(trackedName) &&
                (ShaderConflictGuard.ShouldExcludeRemoteMod(trackedName, radianteInstalled) ||
                 PotatoModeService.ShouldExcludeRemoteMod(trackedName, potatoMode)))
                continue;
            if (localJarSizes.ContainsKey(trackedName))
                removedSet.Add(trackedName);
        }
        foreach (var localName in localJarSizes.Keys)
        {
            if (DeprecatedModCleanup.IsDeprecatedModJar(localName))
                removedSet.Add(localName);
        }
        var removed = removedSet.OrderBy(n => n, StringComparer.OrdinalIgnoreCase).ToList();

        var fingerprint = ComputeRemoteFingerprintSorted(wanted);
        return new ModUpdateDiff(added, updated, removed, fingerprint, wanted, allPlain);
    }

    internal static string ComputeRemoteFingerprint(IReadOnlyList<RemoteMod> plainSortedRemoteMods) =>
        ComputeRemoteFingerprintSorted(plainSortedRemoteMods
            .OrderBy(m => m.Name, StringComparer.OrdinalIgnoreCase)
            .ToArray());

    private static string ComputeRemoteFingerprintSorted(IReadOnlyList<RemoteMod> sortedMods)
    {
        using var sha = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        var byteBuf = ArrayPool<byte>.Shared.Rent(256);
        var charBuf = ArrayPool<char>.Shared.Rent(256);
        try
        {
            Span<char> sizeChars = stackalloc char[32];
            for (var i = 0; i < sortedMods.Count; i++)
            {
                var mod = sortedMods[i];
                var name = mod.Name;
                var etag = mod.ETag ?? "";
                if (name.Length > charBuf.Length)
                {
                    ArrayPool<char>.Shared.Return(charBuf);
                    charBuf = ArrayPool<char>.Shared.Rent(name.Length);
                }
                for (var c = 0; c < name.Length; c++)
                    charBuf[c] = char.ToLowerInvariant(name[c]);
                AppendUtf8(sha, charBuf.AsSpan(0, name.Length), ref byteBuf);
                sha.AppendData("|"u8);
                AppendUtf8(sha, etag.AsSpan(), ref byteBuf);
                sha.AppendData("|"u8);
                mod.Size.TryFormat(sizeChars, out var sizeLen, provider: CultureInfo.InvariantCulture);
                AppendUtf8(sha, sizeChars[..sizeLen], ref byteBuf);
                sha.AppendData("\n"u8);
            }
            return Convert.ToHexString(sha.GetHashAndReset());
        }
        finally
        {
            ArrayPool<char>.Shared.Return(charBuf);
            ArrayPool<byte>.Shared.Return(byteBuf);
        }
    }

    private static void AppendUtf8(IncrementalHash sha, ReadOnlySpan<char> chars, ref byte[] byteBuf)
    {
        if (chars.IsEmpty)
            return;
        var maxBytes = Encoding.UTF8.GetMaxByteCount(chars.Length);
        if (maxBytes > byteBuf.Length)
        {
            ArrayPool<byte>.Shared.Return(byteBuf);
            byteBuf = ArrayPool<byte>.Shared.Rent(maxBytes);
        }
        var written = Encoding.UTF8.GetBytes(chars, byteBuf);
        sha.AppendData(byteBuf, 0, written);
    }

    public void Dispose()
    {
        if (Interlocked.Exchange(ref _disposed, 1) != 0)
            return;
        try { _disposeCts.Cancel(); }
        catch (ObjectDisposedException) { }
        ExitCall();
    }
}
