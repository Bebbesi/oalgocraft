using System.Diagnostics;
using System.Text;

namespace NeoForgeServerManager.Services;

public sealed class ServerProcessService : IDisposable
{
    private Process? _process;
    private readonly object _gate = new();
    private readonly object _eventGate = new();
    private long _sessionSeq;
    private long _startedEventSeq;
    public event Action<string>? OutputReceived;
    public event Action<bool>? RunningChanged;
    public bool IsRunning { get { lock (_gate) return _process is { HasExited: false }; } }
    public int? ProcessId { get { lock (_gate) return _process is { HasExited: false } p ? p.Id : null; } }

    public void Start(string serverDirectory, string javaPath, string? additionalPath = null, int knownJavaMajor = 0)
    {
        if (!File.Exists(Path.Combine(serverDirectory, "run.bat")))
            throw new InvalidOperationException("This folder does not contain a NeoForge run.bat. Install the server first.");
        if (!ServerFilesService.IsTargetNeoForge(serverDirectory))
            throw new InvalidOperationException($"This manager only starts {PackPlatform.Label} servers.");
        if (!ServerFilesService.IsEulaAccepted(serverDirectory))
            throw new InvalidOperationException("The Minecraft EULA has not been accepted for this server. Review it in the EULA section before starting.");

        lock (_gate)
        {
            if (_process is { HasExited: false }) throw new InvalidOperationException("The server is already running.");
            // OalgoCraft: launch Java with NeoForge's argument files instead of "cmd /c run.bat". run.bat ends with
            // "pause", which waits on the redirected stdin after the server exits, so the manager never saw it stop.
            // This is the same command scripts/server_loader.py and the test scripts use.
            var argsFile = OalgoPackService.FindArgsFile(serverDirectory)
                ?? throw new InvalidOperationException("NeoForge's argument file was not found in libraries/. Install the server first.");
            var resolvedJava = JavaDiscovery.ResolveExecutable(javaPath);
            var javaMajor = knownJavaMajor > 0 ? knownJavaMajor : AotCacheService.ReadJavaMajorFromRelease(resolvedJava);
            var aotPlan = AotCacheService.Prepare(serverDirectory, resolvedJava, argsFile, javaMajor);
            var start = new ProcessStartInfo
            {
                FileName = resolvedJava,
                WorkingDirectory = serverDirectory,
                UseShellExecute = false,
                RedirectStandardInput = true,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
                // Explicit BOM-less UTF-8: Encoding.UTF8 writes a 3-byte preamble (\uFEFF) before the first command.
                StandardInputEncoding = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false),
                StandardOutputEncoding = Encoding.UTF8,
                StandardErrorEncoding = Encoding.UTF8
            };
            var userJvmArgsPath = Path.Combine(serverDirectory, "user_jvm_args.txt");
            var jvmWarnings = InspectUserJvmArgsSafety(userJvmArgsPath, javaMajor);
            start.ArgumentList.Add("@user_jvm_args.txt");
            if (javaMajor >= 25)
            {
                if (!AotCacheService.HasFlagPrefix(userJvmArgsPath, "--enable-native-access"))
                    start.ArgumentList.Add("--enable-native-access=ALL-UNNAMED");
                if (!AotCacheService.HasFlagPrefix(userJvmArgsPath, "--sun-misc-unsafe-memory-access"))
                    start.ArgumentList.Add("--sun-misc-unsafe-memory-access=allow");
            }
            foreach (var aotArg in aotPlan.JvmArgs)
                start.ArgumentList.Add(aotArg);
            start.ArgumentList.Add("@" + Path.GetRelativePath(serverDirectory, argsFile).Replace('\\', '/'));
            start.ArgumentList.Add("nogui");
            var pathEntries = new[] { Path.GetDirectoryName(resolvedJava), additionalPath, Environment.GetEnvironmentVariable("PATH") }
                .Where(entry => !string.IsNullOrWhiteSpace(entry));
            start.Environment["PATH"] = string.Join(Path.PathSeparator, pathEntries);
            var logWriter = new ServerRotatingLogWriter(Path.Combine(serverDirectory, "logs", "oalgocraft-server-manager.log"));
            var logStateLock = new object();
            var processExited = false;
            var stdoutClosed = false;
            var stderrClosed = false;
            var logDisposed = false;
            void TryDisposeLogWriter()
            {
                var shouldDispose = false;
                lock (logStateLock)
                {
                    if (!logDisposed && processExited && stdoutClosed && stderrClosed)
                    {
                        logDisposed = true;
                        shouldDispose = true;
                    }
                }
                if (shouldDispose)
                    logWriter.Dispose();
            }

            var launchedProcess = new Process { StartInfo = start, EnableRaisingEvents = true };
            var seq = Interlocked.Increment(ref _sessionSeq);
            launchedProcess.OutputDataReceived += (_, e) =>
            {
                if (e.Data is null)
                {
                    lock (logStateLock) stdoutClosed = true;
                    TryDisposeLogWriter();
                    return;
                }
                logWriter.WriteLine(e.Data);
                OutputReceived?.Invoke(e.Data);
            };
            launchedProcess.ErrorDataReceived += (_, e) =>
            {
                if (e.Data is null)
                {
                    lock (logStateLock) stderrClosed = true;
                    TryDisposeLogWriter();
                    return;
                }
                logWriter.WriteLine(e.Data);
                OutputReceived?.Invoke(e.Data);
            };
            launchedProcess.Exited += (_, _) =>
            {
                int exitCode;
                try
                {
                    exitCode = launchedProcess.ExitCode;
                }
                catch (Exception ex) when (ex is InvalidOperationException or ObjectDisposedException)
                {
                    exitCode = -1;
                }
                // Allow trailing async stdout/stderr callbacks (crash report path, exit error) to flush before dispose.
                try { launchedProcess.WaitForExit(1500); } catch { }
                lock (_gate)
                {
                    if (ReferenceEquals(_process, launchedProcess))
                        _process = null;
                }
                launchedProcess.Dispose();
                var promotedBytes = AotCacheService.FinalizeAfterExit(aotPlan, exitCode);
                if (promotedBytes > 0)
                {
                    var aotMsg = $"Project Leyden AOT cache trained ({promotedBytes / (1024.0 * 1024.0):F1} MiB) — subsequent restarts will boot faster.";
                    logWriter.WriteLine(aotMsg);
                    OutputReceived?.Invoke(aotMsg);
                }
                var exitMsg = $"Server process exited with code {exitCode}.";
                logWriter.WriteLine(exitMsg);
                lock (logStateLock) processExited = true;
                TryDisposeLogWriter();
                OutputReceived?.Invoke(exitMsg);
                lock (_eventGate)
                {
                    if (_startedEventSeq < seq)
                    {
                        _startedEventSeq = seq;
                        RunningChanged?.Invoke(true);
                    }
                    RunningChanged?.Invoke(false);
                }
            };
            try
            {
                if (!launchedProcess.Start())
                {
                    logWriter.Dispose();
                    launchedProcess.Dispose();
                    throw new InvalidOperationException("The server process could not be started.");
                }
            }
            catch
            {
                logWriter.Dispose();
                launchedProcess.Dispose();
                throw;
            }
            _process = launchedProcess;
            foreach (var warning in jvmWarnings)
            {
                logWriter.WriteLine(warning);
                OutputReceived?.Invoke(warning);
            }
            if (aotPlan.Action == ServerAotAction.UseCache)
                OutputReceived?.Invoke($"Using Project Leyden AOT cache ({Path.GetFileName(aotPlan.CachePath)}).");
            else if (aotPlan.Action == ServerAotAction.TrainCache)
                OutputReceived?.Invoke("Training Project Leyden AOT cache on this run (saved automatically on clean /stop).");
            launchedProcess.BeginOutputReadLine();
            launchedProcess.BeginErrorReadLine();
            lock (_eventGate)
            {
                if (_startedEventSeq < seq)
                {
                    _startedEventSeq = seq;
                    RunningChanged?.Invoke(true);
                }
            }
        }
        OutputReceived?.Invoke("Starting the OalgoCraft server (first start takes 2–3 minutes; ready at 'Done (…)! For help')…");
    }

    /// <summary>
    /// Inspects <c>user_jvm_args.txt</c> for known JDK 25+ crash/refusal hazards (G1GC + UseCompactObjectHeaders
    /// Temurin 25 nKlass segfault, <c>-XX:CICompilerCount=1</c> TieredCompilation refusal, and obsolete
    /// <c>-XX:+ZGenerational</c> on JDK 24+) and returns actionable pre-launch warnings.
    /// </summary>
    internal static IReadOnlyList<string> InspectUserJvmArgsSafety(string userJvmArgsPath, int javaMajor)
    {
        if (!File.Exists(userJvmArgsPath))
            return Array.Empty<string>();
        List<string> tokens;
        try
        {
            tokens = AotCacheService.ReadActiveJvmArgs(userJvmArgsPath);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException)
        {
            return Array.Empty<string>();
        }
        return InspectUserJvmArgTokens(tokens, javaMajor);
    }

    internal static IReadOnlyList<string> InspectUserJvmArgTokens(IEnumerable<string> tokens, int javaMajor)
    {
        var warnings = new List<string>();
        var hasG1 = false;
        var hasZgc = false;
        var hasShenandoah = false;
        var hasCompactHeaders = false;
        var hasBadCiCount = false;
        var hasZGenerational = false;

        foreach (var raw in tokens)
        {
            if (string.IsNullOrWhiteSpace(raw))
                continue;
            var token = raw.Trim();
            if (token.Equals("-XX:+UseG1GC", StringComparison.OrdinalIgnoreCase))
                hasG1 = true;
            else if (token.Equals("-XX:+UseZGC", StringComparison.OrdinalIgnoreCase))
                hasZgc = true;
            else if (token.Equals("-XX:+UseShenandoahGC", StringComparison.OrdinalIgnoreCase))
                hasShenandoah = true;
            else if (token.Equals("-XX:+UseCompactObjectHeaders", StringComparison.OrdinalIgnoreCase))
                hasCompactHeaders = true;
            else if (token.Equals("-XX:+ZGenerational", StringComparison.OrdinalIgnoreCase))
                hasZGenerational = true;
            else if (token.StartsWith("-XX:CICompilerCount=", StringComparison.OrdinalIgnoreCase) &&
                     int.TryParse(token["-XX:CICompilerCount=".Length..], out var count) && count < 2)
                hasBadCiCount = true;
        }

        // G1 is also the JVM default when no collector flag is given.
        var effectiveG1 = hasG1 || (!hasZgc && !hasShenandoah);
        if (effectiveG1 && hasCompactHeaders)
            warnings.Add("[JVM WARNING] user_jvm_args.txt combines G1GC with -XX:+UseCompactObjectHeaders (known Temurin 25 G1 concurrent-mark crash risk). Switch to -XX:+UseZGC or remove -XX:+UseCompactObjectHeaders.");
        if (hasBadCiCount)
            warnings.Add("[JVM WARNING] user_jvm_args.txt sets -XX:CICompilerCount < 2, which HotSpot TieredCompilation refuses to start with. Use -XX:CICompilerCount=2 or remove it.");
        if (javaMajor >= 24 && hasZGenerational)
            warnings.Add($"[JVM WARNING] user_jvm_args.txt contains deprecated/removed -XX:+ZGenerational on Java {javaMajor} (Generational ZGC is already the default with -XX:+UseZGC).");

        return warnings;
    }

    public void SendCommand(string command)
    {
        lock (_gate)
        {
            if (_process is not { HasExited: false }) throw new InvalidOperationException("The server is not running.");
            try
            {
                _process.StandardInput.WriteLine(command);
                _process.StandardInput.Flush();
            }
            catch (Exception ex) when (ex is IOException or ObjectDisposedException or InvalidOperationException)
            {
                throw new InvalidOperationException("The server is no longer accepting commands.", ex);
            }
        }
    }

    public void RequestStop()
    {
        lock (_gate)
        {
            if (_process is not { HasExited: false }) return;
            try
            {
                _process.StandardInput.WriteLine("stop");
                _process.StandardInput.Flush();
            }
            catch (Exception ex) when (ex is IOException or ObjectDisposedException or InvalidOperationException)
            {
            }
        }
    }

    public void ForceStop()
    {
        lock (_gate)
        {
            if (_process is not { HasExited: false }) return;
            try
            {
                _process.Kill(entireProcessTree: true);
            }
            catch (Exception ex) when (ex is InvalidOperationException or System.ComponentModel.Win32Exception or ObjectDisposedException)
            {
                return;
            }
        }
        OutputReceived?.Invoke("Server process was force-stopped.");
    }

    public void Dispose()
    {
        lock (_gate)
        {
            _process?.Dispose();
            _process = null;
        }
    }
}
