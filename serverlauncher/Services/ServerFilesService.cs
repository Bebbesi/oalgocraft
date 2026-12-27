using System.IO.Compression;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;

namespace NeoForgeServerManager.Services;

public static class ServerFilesService
{
    private const int RestartManagerMoreData = 234;
    public static bool IsInstalled(string directory) => File.Exists(Path.Combine(directory, "run.bat"));
    /// <summary>True when the folder holds a NeoForge server for the pack's Minecraft version (scripts/platform.json).</summary>
    public static bool IsTargetNeoForge(string directory)
    {
        var launcher = Path.Combine(directory, "run.bat");
        try
        {
            var text = File.ReadAllText(launcher);
            var declaredVersion = Regex.Match(text, @"neoforge[\\/](?<version>\d+(?:\.\d+){2,3})", RegexOptions.IgnoreCase);
            if (declaredVersion.Success) return PackPlatform.IsTargetNeoForge(declaredVersion.Groups["version"].Value);
        }
        catch { }
        var versions = Path.Combine(directory, "libraries", "net", "neoforged", "neoforge");
        try { if (Directory.Exists(versions) && Directory.GetDirectories(versions).Any(path => PackPlatform.IsTargetNeoForge(Path.GetFileName(path)))) return true; }
        catch { }
        return false;
    }
    private static readonly Regex EulaLineRegex = new(@"^\s*eula\s*[=:]\s*(?<val>.*)$", RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private const long MaxServerPackExpandedBytes = 20L * 1024 * 1024 * 1024;

    public static bool IsEulaAccepted(string directory)
    {
        var path = Path.Combine(directory, "eula.txt");
        if (!File.Exists(path)) return false;
        string? lastValue = null;
        foreach (var line in File.ReadLines(path))
        {
            var trimmed = line.TrimStart();
            if (trimmed.Length == 0 || trimmed.StartsWith('#') || trimmed.StartsWith('!')) continue;
            var match = EulaLineRegex.Match(line);
            if (match.Success) lastValue = match.Groups["val"].Value.Trim();
        }
        return string.Equals(lastValue, "true", StringComparison.OrdinalIgnoreCase);
    }

    /// <summary>Detects a server started outside this manager by probing Minecraft's exclusive session.lock.</summary>
    public static bool IsServerSessionActive(string serverDirectory)
    {
        try
        {
            var root = Path.GetFullPath(serverDirectory);
            if (!Directory.Exists(root)) return false;
            var worldName = ReadProperties(root).GetValueOrDefault("level-name", "world");
            if (string.IsNullOrWhiteSpace(worldName) || worldName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || worldName.Contains('/') || worldName.Contains('\\')) return true;
            var worldDirectory = Path.GetFullPath(Path.Combine(root, worldName));
            if (!worldDirectory.StartsWith(EnsureTrailingSeparator(root), StringComparison.OrdinalIgnoreCase)) return true;
            var sessionLock = Path.Combine(worldDirectory, "session.lock");
            if (File.Exists(sessionLock) && IsFileHeldOpen(sessionLock)) return true;
            var activeLog = Path.Combine(root, "logs", "latest.log");
            if (File.Exists(activeLog) && IsFileHeldOpen(activeLog)) return true;
            return false;
        }
        catch (IOException) { return true; }
        catch (UnauthorizedAccessException) { return true; }
    }

    private static bool IsFileHeldOpen(string path)
    {
        var restartManagerResult = RestartManagerFindsExternalOwner(path);
        if (restartManagerResult.HasValue) return restartManagerResult.Value;
        try
        {
            using var stream = new FileStream(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
            return false;
        }
        catch (FileNotFoundException) { return false; }
        catch (IOException) { return true; }
        catch (UnauthorizedAccessException) { return true; }
    }

    // FileShare.None alone is not reliable for Minecraft's session.lock on Windows:
    // Java holds a byte-range lock, which may still allow another process to open it.
    // Restart Manager reports the processes that have registered handles on a resource.
    private static bool? RestartManagerFindsExternalOwner(string path)
    {
        uint session = 0;
        var key = new StringBuilder(33);
        var result = RmStartSession(out session, 0, key);
        if (result != 0) return null;
        try
        {
            var files = new[] { Path.GetFullPath(path) };
            result = RmRegisterResources(session, 1, files, 0, IntPtr.Zero, 0, IntPtr.Zero);
            if (result != 0) return null;

            uint needed = 0;
            uint count = 0;
            uint rebootReasons = 0;
            result = RmGetList(session, out needed, ref count, IntPtr.Zero, ref rebootReasons);
            if (result == 0) return false;
            if (result != RestartManagerMoreData || needed == 0) return null;

            var itemSize = Marshal.SizeOf<RestartManagerProcessInfo>();
            var buffer = Marshal.AllocHGlobal(checked((int)needed * itemSize));
            try
            {
                count = needed;
                result = RmGetList(session, out needed, ref count, buffer, ref rebootReasons);
                if (result != 0) return null;
                for (var index = 0; index < count; index++)
                {
                    var item = Marshal.PtrToStructure<RestartManagerProcessInfo>(IntPtr.Add(buffer, index * itemSize));
                    if (item.Process.ProcessId != 0 && item.Process.ProcessId != Environment.ProcessId) return true;
                }
                return false;
            }
            finally { Marshal.FreeHGlobal(buffer); }
        }
        catch { return null; }
        finally { _ = RmEndSession(session); }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RestartManagerUniqueProcess
    {
        public uint ProcessId;
        public System.Runtime.InteropServices.ComTypes.FILETIME ProcessStartTime;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct RestartManagerProcessInfo
    {
        public RestartManagerUniqueProcess Process;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string ApplicationName;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string ServiceShortName;
        public int ApplicationType;
        public uint ApplicationStatus;
        public uint TerminalServicesSessionId;
        [MarshalAs(UnmanagedType.Bool)] public bool Restartable;
    }

    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
    private static extern int RmStartSession(out uint sessionHandle, int sessionFlags, StringBuilder sessionKey);

    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
    private static extern int RmRegisterResources(uint sessionHandle, uint fileCount,
        [MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] fileNames,
        uint applicationCount, IntPtr applications, uint serviceCount, IntPtr serviceNames);

    [DllImport("rstrtmgr.dll")]
    private static extern int RmGetList(uint sessionHandle, out uint processInfoNeeded, ref uint processInfoCount,
        IntPtr affectedApplications, ref uint rebootReasons);

    [DllImport("rstrtmgr.dll")]
    private static extern int RmEndSession(uint sessionHandle);

    public static void PrepareEulaFile(string directory)
    {
        var path = Path.Combine(directory, "eula.txt");
        if (File.Exists(path)) return;
        Directory.CreateDirectory(directory);
        File.WriteAllText(path, "# Review the Minecraft EULA before starting a server.\r\n# EULA information: https://www.minecraft.net/en-us/eula\r\neula=false\r\n", new UTF8Encoding(false));
    }

    public static void ResetEulaToFalse(string directory) => SetEulaValue(directory, "false", requireExisting: false);

    public static void AcceptEula(string directory) => SetEulaValue(directory, "true", requireExisting: true);

    private static void SetEulaValue(string directory, string value, bool requireExisting)
    {
        var path = Path.Combine(directory, "eula.txt");
        if (requireExisting && !File.Exists(path))
            throw new FileNotFoundException("eula.txt has not been generated. Install the server first.", path);
        var lines = File.Exists(path) ? File.ReadAllLines(path).ToList() : new List<string>();
        var replaced = false;
        var updated = new List<string>(lines.Count + 1);
        foreach (var line in lines)
        {
            var trimmed = line.TrimStart();
            var isComment = trimmed.Length == 0 || trimmed.StartsWith('#') || trimmed.StartsWith('!');
            if (!isComment && EulaLineRegex.IsMatch(line))
            {
                if (!replaced)
                {
                    updated.Add($"eula={value}");
                    replaced = true;
                }
                continue;
            }
            updated.Add(line);
        }
        if (!replaced) updated.Add($"eula={value}");
        Directory.CreateDirectory(directory);
        File.WriteAllLines(path, updated, new UTF8Encoding(false));
    }

    public static void SetHeap(string directory, int gigabytes)
    {
        if (gigabytes is < 2 or > 128) throw new ArgumentOutOfRangeException(nameof(gigabytes), "Heap size must be between 2 and 128 GB.");
        var path = Path.Combine(directory, "user_jvm_args.txt");
        var lines = File.Exists(path) ? File.ReadAllLines(path).ToList() : new List<string>();
        var updated = new List<string>(lines.Count + 2);
        foreach (var line in lines)
        {
            var trimmed = line.TrimStart();
            if (trimmed.Length == 0 || trimmed.StartsWith('#'))
            {
                updated.Add(line);
                continue;
            }
            var rawTokens = trimmed.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
            var tokens = rawTokens
                .Where(token => !Regex.IsMatch(token, @"^-Xm[sx]\S*", RegexOptions.IgnoreCase))
                .ToArray();
            if (tokens.Length == 0) continue;
            updated.Add(tokens.Length == rawTokens.Length
                ? line
                : string.Join(' ', tokens));
        }
        // Keep leading comment headers (e.g. scripts/server_loader.py's managed header) on line 0.
        var insertAt = 0;
        while (insertAt < updated.Count && updated[insertAt].TrimStart().StartsWith('#'))
            insertAt++;
        updated.Insert(insertAt, $"-Xmx{gigabytes}G");
        updated.Insert(insertAt, $"-Xms{Math.Min(2, gigabytes)}G");
        File.WriteAllLines(path, updated, new UTF8Encoding(false));
    }

    public static Dictionary<string, string> ReadProperties(string directory)
    {
        var path = Path.Combine(directory, "server.properties");
        var values = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        if (!File.Exists(path)) return values;
        foreach (var line in File.ReadLines(path))
        {
            var trimmed = line.Trim();
            if (trimmed.Length == 0 || trimmed.StartsWith('#') || trimmed.StartsWith('!')) continue;
            var separator = trimmed.IndexOf('=');
            if (separator <= 0) continue;
            values[trimmed[..separator].Trim()] = trimmed[(separator + 1)..].Trim();
        }
        return values;
    }

    public static void UpdateProperties(string directory, IReadOnlyDictionary<string, string> updates)
    {
        var path = Path.Combine(directory, "server.properties");
        if (!File.Exists(path)) throw new FileNotFoundException("server.properties has not been generated. Start the server once, then edit settings.", path);
        var lines = File.ReadAllLines(path).ToList();
        foreach (var (key, value) in updates)
        {
            var pattern = new Regex($@"^\s*{Regex.Escape(key)}\s*[=:]", RegexOptions.IgnoreCase);
            var safeValue = value.Replace("\r", " ").Replace("\n", " ");
            var replaced = false;
            var next = new List<string>(lines.Count + 1);
            foreach (var line in lines)
            {
                var trimmed = line.TrimStart();
                var isComment = trimmed.Length == 0 || trimmed.StartsWith('#') || trimmed.StartsWith('!');
                if (!isComment && pattern.IsMatch(line))
                {
                    if (!replaced)
                    {
                        next.Add(key + "=" + safeValue);
                        replaced = true;
                    }
                    continue;
                }
                next.Add(line);
            }
            if (!replaced) next.Add(key + "=" + safeValue);
            lines = next;
        }
        File.WriteAllLines(path, lines, new UTF8Encoding(false));
    }

    public static IReadOnlyList<string> ListMods(string directory)
    {
        var mods = Path.Combine(directory, "mods");
        if (!Directory.Exists(mods)) return Array.Empty<string>();
        return Directory.GetFiles(mods, "*.jar").OrderBy(Path.GetFileName, StringComparer.OrdinalIgnoreCase).ToArray();
    }

    public static bool MatchesModFilter(string modNameOrPath, string? query)
    {
        if (string.IsNullOrWhiteSpace(query)) return true;
        var trimmed = query.Trim();
        var fileName = Path.GetFileName(modNameOrPath);
        if (string.IsNullOrEmpty(fileName)) return false;
        return fileName.Contains(trimmed, StringComparison.OrdinalIgnoreCase);
    }

    public static IReadOnlyList<string> FilterMods(IEnumerable<string> modPaths, string? query)
    {
        if (string.IsNullOrWhiteSpace(query))
            return modPaths as IReadOnlyList<string> ?? modPaths.ToArray();
        return modPaths.Where(path => MatchesModFilter(path, query)).ToArray();
    }

    public static void AddMods(string directory, IEnumerable<string> sourceFiles)
    {
        var mods = Path.Combine(directory, "mods");
        Directory.CreateDirectory(mods);
        foreach (var source in sourceFiles)
        {
            if (!File.Exists(source) || !source.EndsWith(".jar", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException($"Select a valid .jar mod file: {Path.GetFileName(source)}");
            var destination = Path.Combine(mods, Path.GetFileName(source));
            if (File.Exists(destination)) throw new IOException($"A mod named {Path.GetFileName(source)} is already installed.");
            File.Copy(source, destination);
        }
    }

    public static void RemoveMod(string modPath)
    {
        if (!File.Exists(modPath) || !string.Equals(Path.GetExtension(modPath), ".jar", StringComparison.OrdinalIgnoreCase))
            throw new FileNotFoundException("The selected mod file no longer exists.", modPath);
        File.Delete(modPath);
    }

    public static IReadOnlyList<string> ListWorlds(string directory)
    {
        if (!Directory.Exists(directory)) return Array.Empty<string>();
        return Directory.GetDirectories(directory)
            .Where(item => File.Exists(Path.Combine(item, "level.dat")))
            .Select(Path.GetFileName)
            .Where(name => !string.IsNullOrWhiteSpace(name))
            .Cast<string>()
            .OrderBy(name => name, StringComparer.OrdinalIgnoreCase)
            .ToArray();
    }

    public static async Task<string> CreateBackupAsync(string serverDirectory, CancellationToken cancellationToken = default)
    {
        var root = Path.GetFullPath(serverDirectory);
        if (!Directory.Exists(root)) throw new DirectoryNotFoundException(root);
        var backupDirectory = Path.Combine(root, "backups");
        Directory.CreateDirectory(backupDirectory);
        // Include a random suffix so two backups started in the same second cannot
        // contend for the same final or temporary filename.
        var fileName = $"server-backup-{DateTime.Now:yyyyMMdd-HHmmss}-{Guid.NewGuid():N}.zip";
        var destination = Path.Combine(backupDirectory, fileName);
        var temporary = destination + ".tmp";
        try
        {
            await using (var file = new FileStream(temporary, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None, 65536, useAsync: true))
            {
                using (var archive = new ZipArchive(file, ZipArchiveMode.Create, leaveOpen: true))
                {
                    foreach (var source in Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories))
                    {
                        cancellationToken.ThrowIfCancellationRequested();
                        var fullPath = Path.GetFullPath(source);
                        if (fullPath.StartsWith(backupDirectory + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) continue;
                        var relative = Path.GetRelativePath(root, fullPath);
                        var entry = archive.CreateEntry(relative.Replace(Path.DirectorySeparatorChar, '/'), CompressionLevel.Fastest);
                        FileStream input;
                        try
                        {
                            input = new FileStream(fullPath, FileMode.Open, FileAccess.Read, FileShare.Read, 65536, useAsync: true);
                        }
                        catch (IOException ex)
                        {
                            throw new IOException(
                                $"The safety backup could not read '{relative}'. Another program may still be using this server file. Stop any server or file-sync program that has this folder open, then try again.", ex);
                        }
                        catch (UnauthorizedAccessException ex)
                        {
                            throw new IOException(
                                $"The safety backup could not read '{relative}' because access was denied. Check the file permissions, then try again.", ex);
                        }
                        await using (input)
                        {
                            await using var output = entry.Open();
                            await input.CopyToAsync(output, cancellationToken);
                        }
                    }
                }
                await file.FlushAsync(cancellationToken);
            }
            // Close the exclusive temp-file handle before moving it on Windows.
            File.Move(temporary, destination);
            return destination;
        }
        finally
        {
            // Preserve the original backup error if cleanup itself is blocked.
            try { if (File.Exists(temporary)) File.Delete(temporary); }
            catch { }
        }
    }

    public static async Task RestoreBackupAsync(string backupZip, string serverDirectory, CancellationToken cancellationToken = default)
    {
        if (!File.Exists(backupZip)) throw new FileNotFoundException("Backup archive was not found.", backupZip);
        var root = Path.GetFullPath(serverDirectory);
        Directory.CreateDirectory(root);
        using var archive = ZipFile.OpenRead(backupZip);
        foreach (var entry in archive.Entries)
        {
            cancellationToken.ThrowIfCancellationRequested();
            if (string.IsNullOrEmpty(entry.Name)) continue;
            var destination = Path.GetFullPath(Path.Combine(root, entry.FullName.Replace('/', Path.DirectorySeparatorChar)));
            if (!destination.StartsWith(EnsureTrailingSeparator(root), StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("The selected archive contains a path outside the server folder.");
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            await using var input = entry.Open();
            await using var output = new FileStream(destination, FileMode.Create, FileAccess.Write, FileShare.None, 65536, useAsync: true);
            await input.CopyToAsync(output, cancellationToken);
        }
    }

    public static Task ImportServerPackAsync(string packZip, string serverDirectory, CancellationToken cancellationToken = default) =>
        ImportServerPackAsync(packZip, serverDirectory, MaxServerPackExpandedBytes, cancellationToken);

    internal static async Task ImportServerPackAsync(string packZip, string serverDirectory, long maxExpandedBytes, CancellationToken cancellationToken = default)
    {
        if (!File.Exists(packZip)) throw new FileNotFoundException("Server-pack archive was not found.", packZip);
        var root = Path.GetFullPath(serverDirectory);
        Directory.CreateDirectory(root);
        using var archive = ZipFile.OpenRead(packZip);
        var fileEntries = archive.Entries.Where(entry => !string.IsNullOrEmpty(entry.Name)).ToArray();
        var launchers = fileEntries.Where(entry => Path.GetFileName(entry.FullName.Replace('\\', '/')).Equals("run.bat", StringComparison.OrdinalIgnoreCase)).ToArray();
        if (launchers.Length != 1)
            throw new InvalidDataException("Choose a Windows server-pack ZIP with exactly one run.bat at its server root. Client modpack exports are not converted by this app.");
        var launcherPath = launchers[0].FullName.Replace('\\', '/');
        var prefix = launcherPath[..(launcherPath.LastIndexOf('/') + 1)];
        using (var launcherReader = new StreamReader(launchers[0].Open()))
        {
            var launcherText = await launcherReader.ReadToEndAsync(cancellationToken);
            if (!launcherText.Contains(PackPlatform.NeoForgePrefix, StringComparison.Ordinal))
                throw new InvalidDataException($"The selected server pack does not appear to target {PackPlatform.Label}.");
        }
        var selectedEntries = fileEntries.Where(entry => entry.FullName.Replace('\\', '/').StartsWith(prefix, StringComparison.Ordinal)).ToArray();
        long declaredBytes = 0;
        foreach (var entry in selectedEntries)
        {
            declaredBytes = checked(declaredBytes + Math.Max(0, entry.Length));
            if (declaredBytes > maxExpandedBytes) throw new InvalidDataException("Server-pack archive expands beyond the 20 GB safety limit.");
        }

        // Enforce the cap on actual decompressed bytes as well, because ZIP entry headers can under-report size.
        long totalWritten = 0;
        foreach (var entry in selectedEntries)
        {
            cancellationToken.ThrowIfCancellationRequested();
            var normalized = entry.FullName.Replace('\\', '/');
            var relative = normalized[prefix.Length..];
            if (string.IsNullOrEmpty(relative)) continue;
            var destination = Path.GetFullPath(Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar)));
            if (!destination.StartsWith(EnsureTrailingSeparator(root), StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("The selected archive contains a path outside the server folder.");
            Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
            var completed = false;
            try
            {
                await using var input = entry.Open();
                await using var output = new FileStream(destination, FileMode.Create, FileAccess.Write, FileShare.None, 65536, useAsync: true);
                totalWritten += await CopyWithLimitAsync(input, output, maxExpandedBytes - totalWritten, cancellationToken);
                completed = true;
            }
            finally
            {
                if (!completed)
                {
                    try { if (File.Exists(destination)) File.Delete(destination); }
                    catch { }
                }
            }
        }
        // A server-pack archive cannot carry this user's EULA acceptance.
        ResetEulaToFalse(root);
    }

    internal static async Task<long> CopyWithLimitAsync(Stream input, Stream output, long remainingBytes, CancellationToken cancellationToken)
    {
        var buffer = new byte[81920];
        long copied = 0;
        int read;
        while ((read = await input.ReadAsync(buffer, cancellationToken)) > 0)
        {
            copied += read;
            if (copied > remainingBytes)
                throw new InvalidDataException("Server-pack archive expands beyond the 20 GB safety limit.");
            await output.WriteAsync(buffer.AsMemory(0, read), cancellationToken);
        }
        return copied;
    }

    private static string EnsureTrailingSeparator(string path) =>
        path.EndsWith(Path.DirectorySeparatorChar) ? path : path + Path.DirectorySeparatorChar;
}
