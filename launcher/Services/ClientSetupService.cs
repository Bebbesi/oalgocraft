using System.Buffers;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace OalgoCraft.Launcher.Services;

/// <summary>
/// Installs what the game needs on a PC that has nothing yet, the first time Play is pressed:
/// the Java, Minecraft and NeoForge the pack names (LauncherPaths.Platform: scripts/platform.json in a checkout, built
/// in for players; now Java 25, Minecraft 26.4, NeoForge 26.4.0.32-beta). Java is a private copy, only when the PC has
/// no Java that new; NeoForge is set up by its own installer; then the vanilla libraries and the game assets. Every
/// download is checked against the hash its publisher gives (Mojang's sha1s, Adoptium's sha256, and for the NeoForge
/// installer a sha256 pinned here, or for a version not pinned yet the one NeoForge's maven publishes beside it).
/// Once done it writes _client/.setup-complete, so later starts skip all of it.
/// </summary>
public sealed class ClientSetupService : IDisposable
{
    private const string VersionManifestUrl = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json";
    private const string AssetHost = "https://resources.download.minecraft.net/";
    private const string NeoForgeMaven = "https://maven.neoforged.net/releases/net/neoforged/neoforge/";

    // Installer checksums checked by hand against NeoForge's maven.
    private static readonly Dictionary<string, string> PinnedNeoForgeInstallers = new()
    {
        ["26.4.0.32-beta"] = "417158586f1c0fa3a41362017d7bfc2659dc17ad995bd25e0857a8346edb03f2",
        ["21.1.268"] = "6e9da1f350ab34b303ebdec2d446389bd176632d84b61f7ba52eb5a80086c8ff",
    };

    private PackPlatform Platform => _paths.Platform;
    private string JavaName => $"Java {Platform.JavaMajor}";
    private string JavaListUrl =>
        $"https://api.adoptium.net/v3/assets/latest/{Platform.JavaMajor}/hotspot?architecture=x64&image_type=jre&os=windows&vendor=eclipse";
    private string NeoForgeInstallerUrl =>
        $"{NeoForgeMaven}{Platform.NeoForge}/neoforge-{Platform.NeoForge}-installer.jar";
    private string SetupStamp => $"minecraft-{Platform.Minecraft} neoforge-{Platform.NeoForge} java-{Platform.JavaMajor} setup-1";
    private const long SpaceNeeded = 3L << 30;

    private readonly LauncherPaths _paths;
    private readonly HttpClient _http;

    public ClientSetupService(LauncherPaths paths)
    {
        _paths = paths;
        _http = new HttpClient(new SocketsHttpHandler
        {
            ConnectTimeout = TimeSpan.FromSeconds(15),
            PooledConnectionLifetime = TimeSpan.FromMinutes(2),
            EnableMultipleHttp2Connections = true,
            MaxConnectionsPerServer = 16
        })
        {
            Timeout = TimeSpan.FromMinutes(20)
        };
        _http.DefaultRequestHeaders.UserAgent.ParseAdd("OalgoCraftLauncher/1.0");
    }

    private string ClientRoot => _paths.ClientRoot;
    private string Libraries => Path.Combine(ClientRoot, "libraries");
    private string Assets => Path.Combine(ClientRoot, "assets");
    private string Downloads => Path.Combine(ClientRoot, ".downloads");
    private string StampPath => Path.Combine(ClientRoot, ".setup-complete");

    /// <summary>
    /// Logical processor threshold at or below which the launcher applies the 4-core/8-thread fresh-install
    /// tuning profile (for example 4C/4T and 4C/8T CPUs).
    /// </summary>
    public const int FourCoreMaxLogicalProcessors = 8;

    private static readonly Regex DhLodRadiusPattern = new(
        @"^(\s*lodChunkRenderDistanceRadius\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);
    private static readonly Regex DhHorizontalQualityPattern = new(
        @"^(\s*horizontalQuality\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);
    private static readonly Regex DhVerticalQualityPattern = new(
        @"^(\s*verticalQuality\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);
    private static readonly Regex DhMaxHorizontalResolutionPattern = new(
        @"^(\s*maxHorizontalResolution\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);
    private static readonly Regex DhThreadsPattern = new(
        @"^(\s*numberOfThreads\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);
    private static readonly Regex DhRunTimeRatioPattern = new(
        @"^(\s*threadRunTimeRatio\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);
    private static readonly Regex DhChunkGeneratorModePattern = new(
        @"^(\s*chunkGeneratorMode\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);
    private static readonly Regex DhLogGcWarningPattern = new(
        @"^(\s*logGarbageCollectorWarning\s*=\s*)[^\r\n]*", RegexOptions.Multiline | RegexOptions.Compiled);

    private static readonly (string Key, string Value)[] FourCoreOptionsOverrides =
    [
        ("renderDistance", "8"),
        ("simulationDistance", "6"),
        ("entityDistanceScaling", "0.75"),
        ("biomeBlendRadius", "1"),
        ("mipmapLevels", "2"),
    ];

    /// <summary>
    /// Seeds a 4-core-friendly default profile on fresh installs when <paramref name="processorCount"/> is
    /// &lt;= <see cref="FourCoreMaxLogicalProcessors"/>. Strictly honors <see cref="UserSettingsGuard"/>:
    /// any existing <c>config/sodium-options.json</c>, <c>config/DistantHorizons.toml</c>, or <c>options.txt</c>
    /// is never overwritten.
    /// </summary>
    public static void ApplyFourCoreFreshInstallProfile(string gameDirectory, int processorCount)
    {
        if (processorCount > FourCoreMaxLogicalProcessors)
            return;

        var configDir = Path.Combine(gameDirectory, "config");
        Directory.CreateDirectory(configDir);

        var sodiumPath = Path.Combine(configDir, "sodium-options.json");
        if (!File.Exists(sodiumPath))
        {
            var root = new JsonObject
            {
                ["performance"] = new JsonObject
                {
                    ["chunk_builder_threads"] = 2,
                    ["chunk_build_defer_mode"] = "ONE_FRAME",
                }
            };
            File.WriteAllText(sodiumPath, root.ToJsonString(new JsonSerializerOptions { WriteIndented = true }) + "\n",
                new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
        }

        var dhPath = Path.Combine(configDir, "DistantHorizons.toml");
        if (!File.Exists(dhPath))
        {
            const string minimalDhToml =
                "_version = 6\n\n" +
                "[client]\n" +
                "\t[client.advanced.graphics]\n" +
                "\t\tenableSsao = false\n" +
                "\t\tenableAntiAliasing = false\n\n" +
                "\t[client.advanced.graphics.quality]\n" +
                "\t\tlodChunkRenderDistanceRadius = 96\n" +
                "\t\thorizontalQuality = \"MEDIUM\"\n" +
                "\t\tverticalQuality = \"MEDIUM\"\n" +
                "\t\tmaxHorizontalResolution = \"TWO_BLOCKS\"\n" +
                "\t\tvanillaFadeMode = \"SINGLE_PASS\"\n" +
                "\t\tditherDhFade = true\n" +
                "\t\tlodBiomeBlending = 1\n" +
                "\t\tgrassSideRendering = \"GRASS_TOP_BLOCK\"\n\n" +
                "\t[client.advanced.graphics.model]\n" +
                "\t\tenableNonCollidingBlockModels = false\n\n" +
                "\t[client.advanced.graphics.culling]\n" +
                "\t\tenableCaveCulling = true\n\n" +
                "\t[client.advanced.autoUpdater]\n" +
                "\t\tenableAutoUpdater = false\n" +
                "\t\tenableSilentUpdates = false\n\n" +
                "[common]\n" +
                "\t[common.worldGenerator]\n" +
                "\t\tgeneratorPlan = \"CHUNKS_ONLY\"\n" +
                "\t\tchunkGeneratorMode = \"PRE_EXISTING_ONLY\"\n" +
                "\t\tlimitIfServerUnhealthy = true\n" +
                "\t\tpauseIfMovingQuickly = true\n\n" +
                "\t[common.multiThreading]\n" +
                "\t\tnumberOfThreads = 2\n" +
                "\t\tthreadRunTimeRatio = \"0.35\"\n" +
                "\t\tthreadPriority = 2\n\n" +
                "\t[common.logging.warning]\n" +
                "\t\tlogGarbageCollectorWarning = false\n\n" +
                "[server]\n" +
                "\tgenerationRequestRateLimit = 20\n" +
                "\tmaxGenerationRequestDistance = 384\n" +
                "\trealTimeUpdateDistanceRadiusInChunks = 64\n" +
                "\tsyncOnLoadRateLimit = 60\n" +
                "\tmaxSyncOnLoadRequestDistance = 1024\n" +
                "\tplayerBandwidthLimit = 25000\n" +
                "\tglobalBandwidthLimit = 60000\n" +
                "\tenableAdaptiveTransferSpeed = false\n";
            File.WriteAllText(dhPath, minimalDhToml, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
        }

        SeedFreshOptionsTxt(gameDirectory);
    }

    /// <summary>
    /// Patches a freshly-unpacked <c>config/sodium-options.json</c> in place with 4-core chunk-builder settings.
    /// Callers must only invoke this on files newly created during fresh pack installation (never on existing
    /// user-customized files protected by <see cref="UserSettingsGuard"/>).
    /// </summary>
    internal static void PatchFreshSodiumOptions(string sodiumPath)
    {
        try
        {
            var root = JsonNode.Parse(File.ReadAllText(sodiumPath)) as JsonObject ?? new JsonObject();
            var perf = root["performance"] as JsonObject;
            if (perf is null)
            {
                perf = new JsonObject();
                root["performance"] = perf;
            }
            perf["chunk_builder_threads"] = 2;
            perf["chunk_build_defer_mode"] = "ONE_FRAME";
            File.WriteAllText(sodiumPath, root.ToJsonString(new JsonSerializerOptions { WriteIndented = true }) + "\n",
                new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
        }
        catch (Exception exception) when (exception is IOException or JsonException or UnauthorizedAccessException)
        {
            // Never fail pack installation over an optional tuning patch.
        }
    }

    /// <summary>
    /// Patches a freshly-unpacked <c>config/DistantHorizons.toml</c> in place with 4-core LOD/threading settings.
    /// Callers must only invoke this on files newly created during fresh pack installation (never on existing
    /// user-customized files protected by <see cref="UserSettingsGuard"/>).
    /// </summary>
    internal static void PatchFreshDistantHorizonsToml(string dhPath)
    {
        try
        {
            var text = File.ReadAllText(dhPath);
            text = DhLodRadiusPattern.Replace(text, "${1}96");
            text = DhHorizontalQualityPattern.Replace(text, "${1}\"MEDIUM\"");
            text = DhVerticalQualityPattern.Replace(text, "${1}\"MEDIUM\"");
            text = DhMaxHorizontalResolutionPattern.Replace(text, "${1}\"TWO_BLOCKS\"");
            text = DhThreadsPattern.Replace(text, "${1}2");
            text = DhRunTimeRatioPattern.Replace(text, "${1}\"0.35\"");
            text = DhChunkGeneratorModePattern.Replace(text, "${1}\"PRE_EXISTING_ONLY\"");
            text = DhLogGcWarningPattern.Replace(text, "${1}false");
            File.WriteAllText(dhPath, text, new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            // Never fail pack installation over an optional tuning patch.
        }
    }

    /// <summary>
    /// Seeds <c>options.txt</c> on a fresh 4-core install only when <c>options.txt</c> does not already exist,
    /// inheriting pack defaults from <c>config/defaultoptions/options.txt</c> when present.
    /// </summary>
    internal static void SeedFreshOptionsTxt(string gameDirectory)
    {
        var optionsPath = Path.Combine(gameDirectory, "options.txt");
        if (File.Exists(optionsPath))
            return;

        var defaultOptionsPath = Path.Combine(gameDirectory, "config", "defaultoptions", "options.txt");
        Directory.CreateDirectory(gameDirectory);
        var sourceLines = File.Exists(defaultOptionsPath)
            ? File.ReadAllLines(defaultOptionsPath).ToList()
            : new List<string>();
        WriteFourCoreOptions(optionsPath, sourceLines);
    }

    /// <summary>
    /// Patches a freshly-unpacked <c>options.txt</c> in place with 4-core defaults.
    /// Callers must only invoke this on files newly created during fresh pack installation (never on existing
    /// user-customized files protected by <see cref="UserSettingsGuard"/>).
    /// </summary>
    internal static void PatchFreshOptionsTxt(string optionsPath)
    {
        try
        {
            var lines = File.Exists(optionsPath) ? File.ReadAllLines(optionsPath).ToList() : new List<string>();
            WriteFourCoreOptions(optionsPath, lines);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
            // Never fail pack installation over an optional tuning patch.
        }
    }

    private static void WriteFourCoreOptions(string optionsPath, List<string> lines)
    {
        var seen = new HashSet<string>(StringComparer.Ordinal);
        for (var i = 0; i < lines.Count; i++)
        {
            var colon = lines[i].IndexOf(':');
            if (colon <= 0)
                continue;
            var key = lines[i][..colon];
            foreach (var (overrideKey, overrideValue) in FourCoreOptionsOverrides)
            {
                if (string.Equals(key, overrideKey, StringComparison.Ordinal))
                {
                    lines[i] = $"{overrideKey}:{overrideValue}";
                    seen.Add(overrideKey);
                    break;
                }
            }
        }

        foreach (var (overrideKey, overrideValue) in FourCoreOptionsOverrides)
        {
            if (!seen.Contains(overrideKey))
                lines.Add($"{overrideKey}:{overrideValue}");
        }

        File.WriteAllText(optionsPath, string.Join("\n", lines) + "\n",
            new UTF8Encoding(encoderShouldEmitUTF8Identifier: false));
    }

    /// <summary>The official launcher's asset objects, copied instead of downloaded when they match. Null: download all.</summary>
    public string? SharedAssetObjects { get; init; } = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), ".minecraft", "assets", "objects");

    /// <summary>True when nothing needs downloading before the game can start.</summary>
    public bool IsReady =>
        _paths.IsGameInstalled && JavaLocator.Find(_paths) is not null &&
        File.Exists(StampPath) && File.ReadAllText(StampPath).Trim() == SetupStamp;

    /// <summary>
    /// Makes sure everything is there. With <paramref name="verify"/> (Repair files) every library and the client jar
    /// are checked against their hashes and downloaded again if they differ.
    /// </summary>
    public async Task EnsureAsync(bool verify, IProgress<string> progress, CancellationToken ct)
    {
        if (!verify && IsReady)
            return;

        Directory.CreateDirectory(ClientRoot);
        CheckFreeSpace();
        var java = JavaLocator.Find(_paths) ?? await InstallJavaAsync(progress, ct);
        var vanilla = await EnsureVanillaAsync(verify, progress, ct);
        await EnsureNeoForgeAsync(java, progress, ct);
        await EnsureLibrariesAsync(verify, progress, ct);
        await EnsureAssetsAsync(vanilla, progress, ct);

        Directory.CreateDirectory(Path.Combine(_paths.GameDirectory, "mods"));
        Directory.CreateDirectory(Path.Combine(ClientRoot, "natives"));
        TryDeleteDirectory(Downloads, recursive: true); // also NeoForge's installer log
        File.WriteAllText(StampPath, SetupStamp);
    }

    private void CheckFreeSpace()
    {
        if (IsReadyPartly())
            return;
        try
        {
            var drive = new DriveInfo(Path.GetPathRoot(Path.GetFullPath(ClientRoot))!);
            if (drive.AvailableFreeSpace < SpaceNeeded)
                throw new InvalidOperationException(
                    $"OalgoCraft needs about 3 GB of free space on drive {drive.Name.TrimEnd('\\')}, and " +
                    $"{drive.AvailableFreeSpace / (1 << 20):N0} MB is free. Free some space and press Play again.");
        }
        catch (ArgumentException)
        {
        }
    }

    private bool IsReadyPartly() => _paths.IsGameInstalled && Directory.Exists(Path.Combine(Assets, "objects"));

    // ------------------------------------------------------------------ Java

    private async Task<string> InstallJavaAsync(IProgress<string> progress, CancellationToken ct)
    {
        progress.Report($"Finding {JavaName}…");
        using var listing = JsonDocument.Parse(await GetStringAsync(JavaListUrl, ct));
        var package = listing.RootElement.EnumerateArray()
            .Select(release => release.GetProperty("binary"))
            .Where(binary => binary.GetProperty("image_type").GetString() == "jre")
            .Select(binary => binary.GetProperty("package"))
            .FirstOrDefault();
        if (package.ValueKind != JsonValueKind.Object)
            throw new InvalidOperationException($"{JavaName} could not be found for download. Try again later.");
        var link = new Uri(package.GetProperty("link").GetString()!);
        if (link.Scheme != Uri.UriSchemeHttps)
            throw new InvalidOperationException("The Java download address is not secure.");

        Directory.CreateDirectory(Downloads);
        var zip = Path.Combine(Downloads, $"java-{Platform.JavaMajor}.zip");
        await DownloadAsync(link, zip, package.GetProperty("size").GetInt64(), sha1: null,
            sha256: package.GetProperty("checksum").GetString(), $"Downloading {JavaName}", progress, ct);

        progress.Report($"Unpacking {JavaName}…");
        var runtime = Path.GetDirectoryName(Path.GetDirectoryName(Path.GetDirectoryName(JavaLocator.PrivateJava(_paths))!)!)!;
        var unpacked = Path.Combine(runtime, ".unpacking");
        TryDeleteDirectory(unpacked, recursive: true);
        await Task.Run(() => ZipFile.ExtractToDirectory(zip, unpacked), ct); // refuses entries that leave the folder
        var home = Directory.GetDirectories(unpacked).SingleOrDefault(d => File.Exists(Path.Combine(d, "bin", "javaw.exe")))
                   ?? throw new InvalidDataException("The Java download did not contain Java.");
        var target = Path.GetDirectoryName(Path.GetDirectoryName(JavaLocator.PrivateJava(_paths))!)!;
        TryDeleteDirectory(target, recursive: true);
        Directory.Move(home, target);
        TryDeleteDirectory(unpacked, recursive: true);
        File.Delete(zip);
        return JavaLocator.PrivateJava(_paths);
    }

    // ------------------------------------------------------------------ Minecraft

    private async Task<JsonElement> EnsureVanillaAsync(bool verify, IProgress<string> progress, CancellationToken ct)
    {
        var json = _paths.MinecraftVersionJson;
        JsonElement? parsed = await TryReadJsonAsync(json, ct);
        if (parsed is null)
        {
            progress.Report($"Finding Minecraft {Platform.Minecraft}…");
            using var manifest = JsonDocument.Parse(await GetStringAsync(VersionManifestUrl, ct));
            var entry = manifest.RootElement.GetProperty("versions").EnumerateArray()
                .First(v => v.GetProperty("id").GetString() == Platform.Minecraft);
            await DownloadAsync(new Uri(entry.GetProperty("url").GetString()!), json, 0,
                entry.GetProperty("sha1").GetString(), null, null, progress, ct);
            parsed = await TryReadJsonAsync(json, ct)
                     ?? throw new InvalidDataException($"Minecraft {Platform.Minecraft} metadata could not be read.");
        }

        var root = parsed.Value;
        var client = root.GetProperty("downloads").GetProperty("client");
        var jar = Path.ChangeExtension(json, ".jar");
        if (NeedsDownload(jar, client.GetProperty("size").GetInt64(), client.GetProperty("sha1").GetString(), verify))
            await DownloadAsync(new Uri(client.GetProperty("url").GetString()!), jar, client.GetProperty("size").GetInt64(),
                client.GetProperty("sha1").GetString(), null, "Downloading Minecraft", progress, ct);
        return root;
    }

    private static async Task<JsonElement?> TryReadJsonAsync(string path, CancellationToken ct)
    {
        if (!File.Exists(path))
            return null;
        try
        {
            using var document = JsonDocument.Parse(await File.ReadAllTextAsync(path, ct));
            return document.RootElement.Clone();
        }
        catch (Exception exception) when (exception is JsonException or IOException)
        {
            return null;
        }
    }

    // ------------------------------------------------------------------ NeoForge

    private async Task EnsureNeoForgeAsync(string java, IProgress<string> progress, CancellationToken ct)
    {
        if (File.Exists(_paths.NeoForgeVersionJson) && MissingLibraries(_paths.NeoForgeVersionJson).Count == 0)
            return;

        Directory.CreateDirectory(Downloads);
        var installer = Path.Combine(Downloads, "neoforge-installer.jar");
        if (!PinnedNeoForgeInstallers.TryGetValue(Platform.NeoForge, out var installerSha256))
        {
            installerSha256 = (await GetStringAsync(NeoForgeInstallerUrl + ".sha256", ct)).Trim();
            if (!System.Text.RegularExpressions.Regex.IsMatch(installerSha256, "^[0-9a-fA-F]{64}$"))
                throw new InvalidDataException("NeoForge's checksum for its installer could not be read. Try again later.");
        }
        await DownloadAsync(new Uri(NeoForgeInstallerUrl), installer, 0, null, installerSha256,
            $"Downloading NeoForge {Platform.NeoForge}", progress, ct);

        // NeoForge's installer adds itself to a launcher profile file and refuses to run without one.
        var profiles = Path.Combine(ClientRoot, "launcher_profiles.json");
        if (!File.Exists(profiles))
            await File.WriteAllTextAsync(profiles, "{\"profiles\":{}}", ct);

        progress.Report("Installing NeoForge… (about a minute)");
        var console = Path.Combine(Path.GetDirectoryName(java)!, "java.exe");
        var info = new ProcessStartInfo(File.Exists(console) ? console : java)
        {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Downloads,
            RedirectStandardOutput = true, RedirectStandardError = true
        };
        foreach (var arg in new[] { "-jar", installer, "--installClient", ClientRoot })
            info.ArgumentList.Add(arg);
        var log = Path.Combine(ClientRoot, "neoforge-install.log");
        using var process = Process.Start(info) ?? throw new InvalidOperationException("Java could not start the NeoForge installer.");
        var output = process.StandardOutput.ReadToEndAsync(ct);
        var errors = process.StandardError.ReadToEndAsync(ct);
        using (var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct))
        {
            timeout.CancelAfter(TimeSpan.FromMinutes(20));
            try
            {
                await process.WaitForExitAsync(timeout.Token);
            }
            catch (OperationCanceledException)
            {
                try
                {
                    if (!process.HasExited)
                        process.Kill(entireProcessTree: true);
                }
                catch (Exception ex) when (ex is InvalidOperationException or System.ComponentModel.Win32Exception or NotSupportedException)
                {
                }
                ct.ThrowIfCancellationRequested();
                throw new TimeoutException("Installing NeoForge took too long. Check your connection and press Play again.");
            }
        }
        await File.WriteAllTextAsync(log, await output + Environment.NewLine + await errors, CancellationToken.None);
        if (process.ExitCode != 0 || !File.Exists(_paths.NeoForgeVersionJson))
            throw new InvalidOperationException($"NeoForge could not be installed (code {process.ExitCode}). Details are in {log}.");
        File.Delete(installer);
    }

    // ------------------------------------------------------------------ libraries

    private sealed record Artifact(string Path, Uri Url, string Sha1, long Size);

    private List<Artifact> AllowedArtifacts(string versionJson)
    {
        using var document = JsonDocument.Parse(File.ReadAllText(versionJson));
        var list = new List<Artifact>();
        foreach (var library in document.RootElement.GetProperty("libraries").EnumerateArray())
        {
            if (!MinecraftLaunchService.RulesAllow(library) || !library.TryGetProperty("downloads", out var downloads) ||
                !downloads.TryGetProperty("artifact", out var artifact) || !artifact.TryGetProperty("path", out var path))
                continue;
            var url = artifact.TryGetProperty("url", out var u) ? u.GetString() : null;
            if (string.IsNullOrEmpty(url))
                continue; // made by the NeoForge installer, not downloaded
            list.Add(new Artifact(path.GetString()!, new Uri(url),
                artifact.TryGetProperty("sha1", out var sha) ? sha.GetString() ?? "" : "",
                artifact.TryGetProperty("size", out var size) ? size.GetInt64() : 0));
        }
        return list;
    }

    private List<Artifact> MissingLibraries(string versionJson) =>
        AllowedArtifacts(versionJson).Where(a => !File.Exists(LibraryPath(a))).ToList();

    private string LibraryPath(Artifact artifact) =>
        SafePath(Libraries, artifact.Path) ?? throw new InvalidDataException("Unsafe library path: " + artifact.Path);

    private async Task EnsureLibrariesAsync(bool verify, IProgress<string> progress, CancellationToken ct)
    {
        var all = AllowedArtifacts(_paths.MinecraftVersionJson).Concat(AllowedArtifacts(_paths.NeoForgeVersionJson))
            .GroupBy(a => a.Path, StringComparer.OrdinalIgnoreCase).Select(g => g.First()).ToList();
        progress.Report("Checking Minecraft libraries…");
        var needed = await Task.Run(() =>
        {
            if (!verify)
                return all.Where(a => NeedsDownload(LibraryPath(a), a.Size, a.Sha1, verify: false)).ToList();

            var bag = new ConcurrentBag<Artifact>();
            Parallel.ForEach(
                all,
                new ParallelOptions { MaxDegreeOfParallelism = Math.Clamp(Environment.ProcessorCount, 1, 8), CancellationToken = ct },
                artifact =>
                {
                    if (NeedsDownload(LibraryPath(artifact), artifact.Size, artifact.Sha1, verify: true))
                        bag.Add(artifact);
                });
            return bag.ToList();
        }, ct);
        var done = 0;
        await Parallel.ForEachAsync(needed, new ParallelOptions { MaxDegreeOfParallelism = 6, CancellationToken = ct },
            async (artifact, token) =>
            {
                await DownloadAsync(artifact.Url, LibraryPath(artifact), artifact.Size, artifact.Sha1, null, null, null, token);
                progress.Report($"Downloading Minecraft libraries… {Interlocked.Increment(ref done)}/{needed.Count}");
            });

        var missing = all.Where(a => !File.Exists(LibraryPath(a))).Select(a => a.Path).ToList();
        if (missing.Count > 0)
            throw new InvalidOperationException($"{missing.Count} game libraries are missing, for example {missing[0]}. " +
                                                "Press Repair files.");
    }

    // ------------------------------------------------------------------ assets

    private async Task EnsureAssetsAsync(JsonElement vanilla, IProgress<string> progress, CancellationToken ct)
    {
        var indexInfo = vanilla.GetProperty("assetIndex");
        var id = indexInfo.GetProperty("id").GetString()!;
        var indexPath = Path.Combine(Assets, "indexes", id + ".json");
        if (NeedsDownload(indexPath, indexInfo.GetProperty("size").GetInt64(), indexInfo.GetProperty("sha1").GetString(), verify: true))
            await DownloadAsync(new Uri(indexInfo.GetProperty("url").GetString()!), indexPath, 0,
                indexInfo.GetProperty("sha1").GetString(), null, null, progress, ct);

        progress.Report("Checking game sounds and textures…");
        using var index = JsonDocument.Parse(await File.ReadAllTextAsync(indexPath, ct));
        var objects = index.RootElement.GetProperty("objects").EnumerateObject()
            .Select(o => (Hash: o.Value.GetProperty("hash").GetString()!, Size: o.Value.GetProperty("size").GetInt64()))
            .Where(o => o.Hash.Length == 40 && o.Hash.All(Uri.IsHexDigit))
            .DistinctBy(o => o.Hash).ToList();

        // The official launcher's copy is used when it has the same file, so nothing is downloaded twice.
        var official = SharedAssetObjects;
        var missingBag = new ConcurrentBag<(string Hash, long Size)>();
        var createdBuckets = new ConcurrentDictionary<string, byte>(StringComparer.OrdinalIgnoreCase);
        await Task.Run(() =>
        {
            Parallel.ForEach(
                objects,
                new ParallelOptions { MaxDegreeOfParallelism = Math.Clamp(Environment.ProcessorCount, 1, 4), CancellationToken = ct },
                o =>
                {
                    var target = ObjectPath(Assets, o.Hash);
                    var info = new FileInfo(target);
                    if (info.Exists && info.Length == o.Size)
                        return;
                    var local = official is null ? null : new FileInfo(Path.Combine(official, o.Hash[..2], o.Hash));
                    if (local is { Exists: true } && local.Length == o.Size)
                    {
                        var bucket = o.Hash[..2];
                        if (!createdBuckets.ContainsKey(bucket))
                        {
                            Directory.CreateDirectory(Path.GetDirectoryName(target)!);
                            createdBuckets.TryAdd(bucket, 0);
                        }
                        File.Copy(local.FullName, target, overwrite: true);
                        return;
                    }
                    missingBag.Add(o);
                });
        }, ct);
        var missing = missingBag.ToList();
        if (missing.Count == 0)
            return;

        var total = missing.Sum(o => o.Size);
        long received = 0;
        var lastPercent = -1;
        await Parallel.ForEachAsync(missing, new ParallelOptions { MaxDegreeOfParallelism = 8, CancellationToken = ct },
            async (o, token) =>
            {
                await DownloadAsync(new Uri($"{AssetHost}{o.Hash[..2]}/{o.Hash}"), ObjectPath(Assets, o.Hash), o.Size,
                    o.Hash, null, null, null, token);
                var now = Interlocked.Add(ref received, o.Size);
                var percent = (int)(now * 100 / Math.Max(1, total));
                if (Interlocked.Exchange(ref lastPercent, percent) != percent)
                    progress.Report($"Downloading game sounds and textures… {percent}% " +
                                    $"({now / (1 << 20):N0} of {total / (1 << 20):N0} MB)");
            });
    }

    private static string ObjectPath(string assets, string hash) => Path.Combine(assets, "objects", hash[..2], hash);

    // ------------------------------------------------------------------ downloads

    private async Task<string> GetStringAsync(string url, CancellationToken ct)
    {
        for (var attempt = 1; ; attempt++)
        {
            try
            {
                return await _http.GetStringAsync(url, ct);
            }
            catch (HttpRequestException) when (attempt < 3)
            {
                await Task.Delay(1500 * attempt, ct);
            }
            catch (HttpRequestException exception)
            {
                throw new InvalidOperationException(
                    $"{new Uri(url).Host} could not be reached. Check your internet connection and press Play again.", exception);
            }
        }
    }

    private static bool NeedsDownload(string path, long size, string? sha1, bool verify)
    {
        var info = new FileInfo(path);
        if (!info.Exists || (size > 0 && info.Length != size))
            return true;
        if (!verify || string.IsNullOrEmpty(sha1))
            return false;
        using var stream = File.OpenRead(path);
        return !Convert.ToHexString(SHA1.HashData(stream)).Equals(sha1, StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>
    /// Downloads to a .part file, checks the size and hash on the way, then moves it into place. Three tries.
    /// </summary>
    private async Task DownloadAsync(Uri url, string destination, long size, string? sha1, string? sha256, string? label,
        IProgress<string>? progress, CancellationToken ct)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
        var part = destination + ".part";
        var buffer = ArrayPool<byte>.Shared.Rent(1 << 16);
        try
        {
            for (var attempt = 1; ; attempt++)
            {
                try
                {
                    using var hash = IncrementalHash.CreateHash(sha256 is not null ? HashAlgorithmName.SHA256 : HashAlgorithmName.SHA1);
                    using (var response = await _http.GetAsync(url, HttpCompletionOption.ResponseHeadersRead, ct))
                    {
                        response.EnsureSuccessStatusCode();
                        var expected = size > 0 ? size : response.Content.Headers.ContentLength ?? 0;
                        await using var source = await response.Content.ReadAsStreamAsync(ct);
                        await using var target = new FileStream(part, FileMode.Create, FileAccess.Write, FileShare.None, 1 << 16, true);
                        long total = 0, reported = 0;
                        int read;
                        if (label is not null)
                            progress?.Report(label + "…");
                        while ((read = await source.ReadAsync(buffer.AsMemory(0, 1 << 16), ct)) > 0)
                        {
                            hash.AppendData(buffer, 0, read);
                            await target.WriteAsync(buffer.AsMemory(0, read), ct);
                            total += read;
                            if (label is not null && expected > 0 && total - reported >= 1 << 20)
                            {
                                reported = total;
                                progress?.Report($"{label}… {Math.Min(100, total * 100 / expected)}%");
                            }
                        }
                        if (size > 0 && total != size)
                            throw new InvalidDataException($"{Path.GetFileName(destination)} arrived incomplete.");
                    }

                    var actual = Convert.ToHexString(hash.GetHashAndReset());
                    var want = sha256 ?? sha1;
                    if (!string.IsNullOrEmpty(want) && !actual.Equals(want, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException($"{Path.GetFileName(destination)} did not match its checksum.");
                    File.Move(part, destination, overwrite: true);
                    return;
                }
                catch (Exception exception) when (attempt < 3 && !ct.IsCancellationRequested &&
                                                  exception is HttpRequestException or IOException or InvalidDataException)
                {
                    await Task.Delay(1500 * attempt, ct);
                }
                catch (HttpRequestException exception)
                {
                    throw new InvalidOperationException(
                        $"{Path.GetFileName(destination)} could not be downloaded from {url.Host}. Check your internet " +
                        "connection and press Play again.", exception);
                }
                finally
                {
                    try
                    {
                        if (File.Exists(part))
                            File.Delete(part);
                    }
                    catch (IOException)
                    {
                    }
                }
            }
        }
        finally
        {
            ArrayPool<byte>.Shared.Return(buffer);
        }
    }

    // ------------------------------------------------------------------ files

    private static string? SafePath(string root, string relative)
    {
        var fullRoot = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        var full = Path.GetFullPath(Path.Combine(fullRoot, relative.Replace('/', Path.DirectorySeparatorChar)));
        return full.StartsWith(fullRoot, StringComparison.OrdinalIgnoreCase) ? full : null;
    }

    private static void TryDeleteDirectory(string path, bool recursive = false)
    {
        try
        {
            if (Directory.Exists(path) && (recursive || !Directory.EnumerateFileSystemEntries(path).Any()))
                Directory.Delete(path, recursive);
        }
        catch (Exception exception) when (exception is IOException or UnauthorizedAccessException)
        {
        }
    }

    public void Dispose() => _http.Dispose();
}

/// <summary>
/// Finds a Java at least as new as the pack needs: the launcher's own copy first, then JAVA_HOME, PATH and the usual
/// install folders.
/// </summary>
public static class JavaLocator
{
    public static string PrivateJava(LauncherPaths paths) =>
        Path.Combine(paths.ClientRoot, "runtime", $"java-{paths.Platform.JavaMajor}", "bin", "javaw.exe");

    public static string? Find(LauncherPaths paths)
    {
        var minimum = paths.Platform.JavaMajor;
        var own = PrivateJava(paths);
        if (File.Exists(own) && MinecraftLaunchService.JavaMajorVersion(own) >= minimum)
            return own;

        var candidates = new List<string>();
        var javaHome = Environment.GetEnvironmentVariable("JAVA_HOME");
        if (!string.IsNullOrWhiteSpace(javaHome))
        {
            candidates.Add(Path.Combine(javaHome, "bin", "java.exe"));
            candidates.Add(Path.Combine(javaHome, "bin", "javaw.exe"));
        }
        var path = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (var directory in path.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries))
        {
            var trimmed = directory.Trim('"');
            candidates.Add(Path.Combine(trimmed, "java.exe"));
            candidates.Add(Path.Combine(trimmed, "javaw.exe"));
        }
        var found = candidates.Where(File.Exists).FirstOrDefault(c => MinecraftLaunchService.JavaMajorVersion(c) >= minimum);
        if (found is not null)
            return found;
        try
        {
            return MinecraftLaunchService.FindInstalledJava(minimum); // also looks in Program Files
        }
        catch (FileNotFoundException)
        {
            return null;
        }
    }
}
