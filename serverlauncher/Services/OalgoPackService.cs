using System.Diagnostics;
using System.Text;
using System.Text.Json;

namespace NeoForgeServerManager.Services;

/// <summary>
/// The OalgoCraft layer on top of GPUcraft: finds the OalgoCraft clone this app runs from, reads the pack's pinned
/// NeoForge version, and installs or updates the pack with scripts/server_loader.py (the same tested installer the
/// command line uses), streaming its output into the console.
/// </summary>
public static class OalgoPackService
{
    public const string StateFileName = ".oalgocraft-loader.json";
    private static readonly Lazy<string?> Root = new(FindRepoRoot);

    /// <summary>The OalgoCraft clone (the folder holding scripts/modlist.lock.json), or null when the app runs elsewhere.</summary>
    public static string? RepoRoot => Root.Value;

    public static string DefaultServerDirectory => RepoRoot is { } root
        ? Path.Combine(root, "_dedicated")
        : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments), "OalgoCraft Server");

    private static string? FindRepoRoot()
    {
        for (var directory = new DirectoryInfo(AppContext.BaseDirectory); directory is not null; directory = directory.Parent)
        {
            if (File.Exists(Path.Combine(directory.FullName, "scripts", "modlist.lock.json")) &&
                File.Exists(Path.Combine(directory.FullName, "scripts", "server_loader.py")))
                return directory.FullName;
        }
        return null;
    }

    public static string RequireRepoRoot() => RepoRoot ?? throw new InvalidOperationException(
        "This app must run from a clone of the OalgoCraft repository (it reads scripts/modlist.lock.json and the pack " +
        "folders from there). Start it with 'Start OalgoCraft Server.bat' in the clone.");

    /// <summary>The NeoForge version the pack installs (scripts/platform.json), e.g. 26.4.0.32-beta.</summary>
    public static string? PackNeoForgeVersion() => PackPlatform.NeoForge;

    /// <summary>"updated" from the loader's state file in the server folder, or null if the loader never ran there.</summary>
    public static string? LastUpdate(string serverDirectory)
    {
        try
        {
            var path = Path.Combine(serverDirectory, StateFileName);
            if (!File.Exists(path)) return null;
            using var state = JsonDocument.Parse(File.ReadAllText(path));
            return state.RootElement.TryGetProperty("updated", out var value) ? value.GetString() : "unknown date";
        }
        catch { return null; }
    }

    /// <summary>
    /// The NeoForge argument file to launch with: the pack's version when installed, otherwise the newest build for the pack's Minecraft version.
    /// </summary>
    public static string? FindArgsFile(string serverDirectory)
    {
        var name = OperatingSystem.IsWindows() ? "win_args.txt" : "unix_args.txt";
        var versions = Path.Combine(serverDirectory, "libraries", "net", "neoforged", "neoforge");
        if (PackNeoForgeVersion() is { } pinned && File.Exists(Path.Combine(versions, pinned, name)))
            return Path.Combine(versions, pinned, name);
        if (!Directory.Exists(versions)) return null;
        return Directory.GetDirectories(versions)
            .Where(path => PackPlatform.IsTargetNeoForge(Path.GetFileName(path)) && File.Exists(Path.Combine(path, name)))
            // Compare as numbers: as text, 26.4.0.9 would sort above 26.4.0.32.
            .Order(Comparer<string>.Create((a, b) => PackPlatform.CompareVersions(Path.GetFileName(a), Path.GetFileName(b))))
            .Reverse()
            .Select(path => Path.Combine(path, name))
            .FirstOrDefault();
    }

    /// <summary>
    /// Finds a Python 3.9+ that really runs. On Windows "python" can be the Microsoft Store stub, which exists on PATH
    /// but only prints an install hint, so each candidate is executed.
    /// </summary>
    public static async Task<(string File, string[] PrefixArgs)> FindPythonAsync(CancellationToken cancellationToken = default)
    {
        var candidates = OperatingSystem.IsWindows()
            ? new (string, string[])[] { ("python", Array.Empty<string>()), ("py", new[] { "-3" }), ("python3", Array.Empty<string>()) }
            : new (string, string[])[] { ("python3", Array.Empty<string>()), ("python", Array.Empty<string>()) };
        foreach (var (file, prefix) in candidates)
        {
            try
            {
                var start = new ProcessStartInfo { FileName = file, UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
                foreach (var argument in prefix) start.ArgumentList.Add(argument);
                start.ArgumentList.Add("-c");
                start.ArgumentList.Add("import sys; sys.exit(sys.version_info < (3, 9))");
                using var process = Process.Start(start);
                if (process is null) continue;
                using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
                timeout.CancelAfter(TimeSpan.FromSeconds(20));
                try
                {
                    await process.WaitForExitAsync(timeout.Token);
                }
                catch (OperationCanceledException)
                {
                    try { process.Kill(entireProcessTree: true); } catch { }
                    if (cancellationToken.IsCancellationRequested) throw;
                    continue;
                }
                if (process.ExitCode == 0) return (file, prefix);
            }
            catch (System.ComponentModel.Win32Exception) { }
        }
        throw new InvalidOperationException("Installing OalgoCraft needs Python 3.9 or newer (python.org). Install it, then try again.");
    }

    /// <summary>
    /// Runs scripts/server_loader.py --no-start for the server folder: installs NeoForge, the pack's server-side mods,
    /// oalgocraft-core and the pack's config/defaultconfigs/kubejs. Never touches the world, server.properties or eula.txt.
    /// </summary>
    public static async Task InstallOrUpdateAsync(string serverDirectory, string javaPath, bool gitPull, IProgress<string> progress, CancellationToken cancellationToken = default)
    {
        var root = RequireRepoRoot();
        var (python, prefix) = await FindPythonAsync(cancellationToken);
        var start = new ProcessStartInfo
        {
            FileName = python,
            WorkingDirectory = root,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            RedirectStandardInput = true,
            CreateNoWindow = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        foreach (var argument in prefix) start.ArgumentList.Add(argument);
        start.ArgumentList.Add("-u");
        start.ArgumentList.Add(Path.Combine(root, "scripts", "server_loader.py"));
        start.ArgumentList.Add("--dir");
        start.ArgumentList.Add(Path.GetFullPath(serverDirectory));
        start.ArgumentList.Add("--java");
        start.ArgumentList.Add(JavaDiscovery.ResolveExecutable(javaPath));
        start.ArgumentList.Add("--no-start");
        if (gitPull) start.ArgumentList.Add("--update");
        start.Environment["PYTHONUNBUFFERED"] = "1";
        start.Environment["PYTHONIOENCODING"] = "utf-8";

        using var process = Process.Start(start) ?? throw new InvalidOperationException("Could not start the OalgoCraft installer.");
        process.StandardInput.Close();   // nothing to answer: --no-start never asks about the EULA
        var tail = new Queue<string>();
        void OnLine(string? line)
        {
            if (line is null) return;
            lock (tail) { tail.Enqueue(line); while (tail.Count > 15) tail.Dequeue(); }
            progress.Report(line);
        }
        process.OutputDataReceived += (_, e) => OnLine(e.Data);
        process.ErrorDataReceived += (_, e) => OnLine(e.Data);
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
        try
        {
            await process.WaitForExitAsync(cancellationToken);
            // Bounded wait flushes trailing OutputDataReceived/ErrorDataReceived callbacks before reading tail.
            try { process.WaitForExit(1500); } catch { }
        }
        catch (OperationCanceledException) { try { process.Kill(entireProcessTree: true); } catch { } throw; }
        if (process.ExitCode != 0)
        {
            string last;
            lock (tail) last = string.Join(Environment.NewLine, tail.Where(line => line.Contains("ERROR", StringComparison.OrdinalIgnoreCase)).DefaultIfEmpty(tail.LastOrDefault() ?? ""));
            throw new InvalidOperationException($"The OalgoCraft installer stopped with code {process.ExitCode}. {last}".Trim());
        }
    }
}
