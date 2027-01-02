using System.Diagnostics;
using System.Text;

namespace NeoForgeServerManager.Services;

public sealed class ServerProcessService : IDisposable
{
    private Process? _process;
    private ServerInstanceLock? _instanceLock;
    private readonly object _gate = new();
    private readonly object _eventGate = new();
    private long _sessionSeq;
    private long _startedEventSeq;
    private bool _detached;
    public event Action<string>? OutputReceived;
    public event Action<bool>? RunningChanged;
    public bool IsRunning { get { lock (_gate) return _process is { HasExited: false }; } }
    public int? ProcessId { get { lock (_gate) return _process is { HasExited: false } p ? p.Id : null; } }

    private void RaiseRunningChanged(bool running)
    {
        Action<bool>? handler;
        lock (_gate)
        {
            if (_detached) return;
            handler = RunningChanged;
        }
        handler?.Invoke(running);
    }

    private void RaiseOutputReceived(string line)
    {
        Action<string>? handler;
        lock (_gate)
        {
            if (_detached) return;
            handler = OutputReceived;
        }
        handler?.Invoke(line);
    }

    public void Start(string serverDirectory, string javaPath, string? additionalPath = null, int knownJavaMajor = 0) =>
        Start(serverDirectory, javaPath, additionalPath, knownJavaMajor, preAcquiredLock: null);

    internal void Start(
        string serverDirectory,
        string javaPath,
        string? additionalPath,
        int knownJavaMajor,
        ServerInstanceLock? preAcquiredLock)
    {
        var ownedLock = preAcquiredLock;
        var lockTransferredToProcess = false;
        try
        {
            if (!File.Exists(Path.Combine(serverDirectory, "run.bat")))
                throw new InvalidOperationException("This folder does not contain a NeoForge run.bat. Install the server first.");
            if (!ServerFilesService.IsTargetNeoForge(serverDirectory))
                throw new InvalidOperationException($"This manager only starts {PackPlatform.Label} servers.");
            if (!ServerFilesService.IsEulaAccepted(serverDirectory))
                throw new InvalidOperationException("The Minecraft EULA has not been accepted for this server. Review it in the EULA section before starting.");

            if (ownedLock is null)
            {
                if (!ServerInstanceLock.TryAcquire(serverDirectory, out ownedLock, out var conflictReason))
                    throw new InvalidOperationException(conflictReason ?? "Another server instance is already starting or running in this folder.");
                if (ServerFilesService.IsServerSessionActive(serverDirectory, includeInstanceLock: false))
                    throw new InvalidOperationException("The selected world is already open by another server process. Shut that server down before starting another instance.");
            }
            else if (!string.Equals(ownedLock.ServerDirectory, ServerInstanceLock.NormalizeDirectory(serverDirectory), StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidOperationException("The acquired server instance lock does not match the target server folder.");
            }

            // Resolve executable, AOT plan, and JVM safety warnings OUTSIDE _gate so IsRunning/ProcessId/ForceStop never stall on disk scans.
            var argsFile = OalgoPackService.FindArgsFile(serverDirectory)
                ?? throw new InvalidOperationException("NeoForge's argument file was not found in libraries/. Install the server first.");
            var resolvedJava = JavaDiscovery.ResolveExecutable(javaPath);
            var javaMajor = knownJavaMajor > 0 ? knownJavaMajor : AotCacheService.ReadJavaMajorFromRelease(resolvedJava);
            var aotPlan = AotCacheService.Prepare(serverDirectory, resolvedJava, argsFile, javaMajor);
            var userJvmArgsPath = Path.Combine(serverDirectory, "user_jvm_args.txt");
            var jvmWarnings = InspectUserJvmArgsSafety(userJvmArgsPath, javaMajor);

            long seq;
            bool shouldRaiseStarted;
            lock (_gate)
            {
                if (_process is { HasExited: false }) throw new InvalidOperationException("The server is already running.");
                _detached = false;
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
                var pipesDrainedDisposed = false;
                var pipesDrained = new ManualResetEventSlim(false);
                void TryDisposeLogWriter()
                {
                    var shouldDispose = false;
                    lock (logStateLock)
                    {
                        if (stdoutClosed && stderrClosed && !pipesDrainedDisposed)
                            pipesDrained.Set();
                        if (!logDisposed && processExited && stdoutClosed && stderrClosed)
                        {
                            logDisposed = true;
                            shouldDispose = true;
                        }
                    }
                    if (shouldDispose)
                    {
                        logWriter.Dispose();
                    }
                }

                var launchedProcess = new Process { StartInfo = start, EnableRaisingEvents = true };
                seq = Interlocked.Increment(ref _sessionSeq);
                launchedProcess.OutputDataReceived += (_, e) =>
                {
                    if (e.Data is null)
                    {
                        lock (logStateLock) stdoutClosed = true;
                        TryDisposeLogWriter();
                        return;
                    }
                    logWriter.WriteLine(e.Data);
                    RaiseOutputReceived(e.Data);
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
                    RaiseOutputReceived(e.Data);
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
                    // Wait for async stdout/stderr EOF callbacks (bounded) before disposing Process so trailing crash lines are not lost.
                    try { launchedProcess.WaitForExit(1500); } catch { }
                    try { pipesDrained.Wait(1500); } catch { }
                    ServerInstanceLock? lockToRelease = null;
                    lock (_gate)
                    {
                        if (ReferenceEquals(_process, launchedProcess))
                        {
                            _process = null;
                            lockToRelease = _instanceLock;
                            _instanceLock = null;
                        }
                    }
                    try { launchedProcess.Dispose(); } catch { }
                    var promotedBytes = AotCacheService.FinalizeAfterExit(aotPlan, exitCode);
                    if (promotedBytes > 0)
                    {
                        var aotMsg = $"Project Leyden AOT cache trained ({promotedBytes / (1024.0 * 1024.0):F1} MiB) — subsequent restarts will boot faster.";
                        logWriter.WriteLine(aotMsg);
                        RaiseOutputReceived(aotMsg);
                    }
                    var exitMsg = $"Server process exited with code {exitCode}.";
                    logWriter.WriteLine(exitMsg);
                    var shouldDisposePipes = false;
                    lock (logStateLock)
                    {
                        processExited = true;
                        if (!pipesDrainedDisposed)
                        {
                            pipesDrainedDisposed = true;
                            shouldDisposePipes = true;
                        }
                    }
                    TryDisposeLogWriter();
                    if (shouldDisposePipes)
                        pipesDrained.Dispose();
                    // Release per-directory lock BEFORE firing RunningChanged(false) so immediate Restart can re-acquire cleanly.
                    lockToRelease?.ClearAndDispose();
                    RaiseOutputReceived(exitMsg);

                    bool emitStartedBeforeStopped;
                    lock (_eventGate)
                    {
                        emitStartedBeforeStopped = _startedEventSeq < seq;
                        if (emitStartedBeforeStopped) _startedEventSeq = seq;
                    }
                    // Invoke events outside ALL locks to prevent _gate <-> _eventGate lock-order inversion.
                    if (emitStartedBeforeStopped) RaiseRunningChanged(true);
                    RaiseRunningChanged(false);
                };
                try
                {
                    if (!launchedProcess.Start())
                    {
                        throw new InvalidOperationException("The server process could not be started.");
                    }
                }
                catch
                {
                    lock (logStateLock) pipesDrainedDisposed = true;
                    pipesDrained.Dispose();
                    logWriter.Dispose();
                    launchedProcess.Dispose();
                    throw;
                }
                ownedLock.RecordRunningServer(launchedProcess);
                _process = launchedProcess;
                _instanceLock = ownedLock;
                lockTransferredToProcess = true;
                foreach (var warning in jvmWarnings)
                    logWriter.WriteLine(warning);
                launchedProcess.BeginOutputReadLine();
                launchedProcess.BeginErrorReadLine();
                lock (_eventGate)
                {
                    shouldRaiseStarted = _startedEventSeq < seq;
                    if (shouldRaiseStarted) _startedEventSeq = seq;
                }
            }
            foreach (var warning in jvmWarnings)
                RaiseOutputReceived(warning);
            if (aotPlan.Action == ServerAotAction.UseCache)
                RaiseOutputReceived($"Using Project Leyden AOT cache ({Path.GetFileName(aotPlan.CachePath)}).");
            else if (aotPlan.Action == ServerAotAction.TrainCache)
                RaiseOutputReceived("Training Project Leyden AOT cache on this run (saved automatically on clean /stop).");
            if (shouldRaiseStarted) RaiseRunningChanged(true);
            RaiseOutputReceived("Starting the OalgoCraft server (first start takes 2–3 minutes; ready at 'Done (…)! For help')…");
        }
        finally
        {
            if (!lockTransferredToProcess)
                ownedLock?.ClearAndDispose();
        }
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
        var hasZgcMiscased = false;
        var hasShenandoah = false;
        var hasCompactHeaders = false;
        var hasBadCiCount = false;
        var hasZGenerational = false;
        var hasG1PeriodicGc = false;
        var hasLowMaxHeapFreeRatio = false;
        var hasSoftMaxHeap = false;
        var hasNonNMethod = false;
        var hasZAllocationSpikeTolerance = false;
        var hasAotFlag = false;
        var aotExplicitlyOff = false;
        var hasNettyPoolTuning = false;
        var hasNettyAllocatorType = false;
        var hasNettyAdaptiveType = false;
        int? codeCacheMb = null;
        int? maxHeapMb = null;

        foreach (var raw in tokens)
        {
            if (string.IsNullOrWhiteSpace(raw))
                continue;
            var token = raw.Trim();
            if (token.Equals("-XX:+UseG1GC", StringComparison.OrdinalIgnoreCase))
                hasG1 = true;
            else if (token.Equals("-XX:+UseZGC", StringComparison.Ordinal))
                hasZgc = true;
            else if (token.Equals("-XX:+UseZGC", StringComparison.OrdinalIgnoreCase))
            {
                hasZgc = true;
                hasZgcMiscased = true;
            }
            else if (token.Equals("-XX:+UseShenandoahGC", StringComparison.OrdinalIgnoreCase))
                hasShenandoah = true;
            else if (token.Equals("-XX:+UseCompactObjectHeaders", StringComparison.OrdinalIgnoreCase))
                hasCompactHeaders = true;
            else if (token.Equals("-XX:+ZGenerational", StringComparison.OrdinalIgnoreCase))
                hasZGenerational = true;
            else if (token.StartsWith("-XX:CICompilerCount=", StringComparison.OrdinalIgnoreCase) &&
                     int.TryParse(token["-XX:CICompilerCount=".Length..], out var count) && count < 2)
                hasBadCiCount = true;
            else if (token.StartsWith("-XX:G1PeriodicGCInterval=", StringComparison.OrdinalIgnoreCase) &&
                     int.TryParse(token["-XX:G1PeriodicGCInterval=".Length..], out var interval) && interval > 0)
                hasG1PeriodicGc = true;
            else if (token.StartsWith("-XX:MaxHeapFreeRatio=", StringComparison.OrdinalIgnoreCase) &&
                     int.TryParse(token["-XX:MaxHeapFreeRatio=".Length..], out var freeRatio) && freeRatio <= 65)
                hasLowMaxHeapFreeRatio = true;
            else if (token.StartsWith("-XX:SoftMaxHeapSize=", StringComparison.OrdinalIgnoreCase))
                hasSoftMaxHeap = true;
            else if (token.StartsWith("-XX:ZAllocationSpikeTolerance=", StringComparison.OrdinalIgnoreCase))
                hasZAllocationSpikeTolerance = true;
            else if (token.StartsWith("-XX:AOT", StringComparison.OrdinalIgnoreCase) ||
                     token.StartsWith("-XX:+AOT", StringComparison.OrdinalIgnoreCase) ||
                     token.StartsWith("-XX:-AOT", StringComparison.OrdinalIgnoreCase))
            {
                hasAotFlag = true;
                if (token.Equals("-XX:AOTMode=off", StringComparison.OrdinalIgnoreCase))
                    aotExplicitlyOff = true;
                else if (token.StartsWith("-XX:AOTMode=", StringComparison.OrdinalIgnoreCase) ||
                         token.StartsWith("-XX:AOTCache", StringComparison.OrdinalIgnoreCase) ||
                         token.StartsWith("-XX:AOTConfiguration=", StringComparison.OrdinalIgnoreCase))
                    aotExplicitlyOff = false;
            }
            else if (token.StartsWith("-Dio.netty.allocator.type=", StringComparison.OrdinalIgnoreCase))
            {
                hasNettyAllocatorType = true;
                if (token["-Dio.netty.allocator.type=".Length..].Equals("adaptive", StringComparison.OrdinalIgnoreCase))
                    hasNettyAdaptiveType = true;
            }
            else if (token.StartsWith("-Dio.netty.allocator.maxOrder=", StringComparison.OrdinalIgnoreCase) ||
                     token.StartsWith("-Dio.netty.allocator.numHeapArenas=", StringComparison.OrdinalIgnoreCase) ||
                     token.StartsWith("-Dio.netty.allocator.numDirectArenas=", StringComparison.OrdinalIgnoreCase) ||
                     token.StartsWith("-Dio.netty.allocator.smallCacheSize=", StringComparison.OrdinalIgnoreCase) ||
                     token.StartsWith("-Dio.netty.allocator.normalCacheSize=", StringComparison.OrdinalIgnoreCase) ||
                     token.StartsWith("-Dio.netty.allocator.maxCachedBufferCapacity=", StringComparison.OrdinalIgnoreCase) ||
                     token.StartsWith("-Dio.netty.allocator.cacheTrimIntervalMillis=", StringComparison.OrdinalIgnoreCase))
                hasNettyPoolTuning = true;
            else if (token.StartsWith("-XX:NonNMethodCodeHeapSize=", StringComparison.OrdinalIgnoreCase))
                hasNonNMethod = true;
            else if (token.StartsWith("-XX:ReservedCodeCacheSize=", StringComparison.OrdinalIgnoreCase))
                codeCacheMb = ServerFilesService.ParseSizeMb(token["-XX:ReservedCodeCacheSize=".Length..]);
            else if (token.StartsWith("-Xmx", StringComparison.OrdinalIgnoreCase))
                maxHeapMb = ServerFilesService.ParseSizeMb(token[4..]);
        }

        // G1 is also the JVM default when no collector flag is given.
        var effectiveG1 = hasG1 || (!hasZgc && !hasShenandoah);
        if (hasZgcMiscased)
            warnings.Add("[JVM WARNING] user_jvm_args.txt uses miscased -XX:+UseZGC; HotSpot flags are case-sensitive.");
        if (effectiveG1 && hasCompactHeaders)
            warnings.Add("[JVM WARNING] user_jvm_args.txt combines G1GC with -XX:+UseCompactObjectHeaders (known Temurin 25 G1 concurrent-mark crash risk). Switch to -XX:+UseZGC or remove -XX:+UseCompactObjectHeaders.");
        if (hasBadCiCount)
            warnings.Add("[JVM WARNING] user_jvm_args.txt sets -XX:CICompilerCount < 2, which HotSpot TieredCompilation refuses to start with. Use -XX:CICompilerCount=2 or remove it.");
        if (javaMajor >= 24 && hasZGenerational)
            warnings.Add($"[JVM WARNING] user_jvm_args.txt contains deprecated/removed -XX:+ZGenerational on Java {javaMajor} (Generational ZGC is already the default with -XX:+UseZGC).");
        if (effectiveG1 && (hasG1PeriodicGc || hasLowMaxHeapFreeRatio))
            warnings.Add("[JVM WARNING] user_jvm_args.txt sets G1PeriodicGCInterval or MaxHeapFreeRatio<=65 on the server (causes Remark heap-shrinking stalls). Use OalgoCraft ZGC or fixed-heap G1.");
        if (hasZgc && hasSoftMaxHeap && maxHeapMb is > 0 and <= 12 * 1024)
            warnings.Add("[JVM WARNING] user_jvm_args.txt sets -XX:SoftMaxHeapSize on a <=12 GB ZGC server (causes boot allocation stalls). Remove SoftMaxHeapSize or use >=16 GB heap.");
        if (hasZgc && !hasZAllocationSpikeTolerance)
            warnings.Add("[JVM WARNING] user_jvm_args.txt omits -XX:ZAllocationSpikeTolerance=5 on ZGC (risk of Minor:High Usage waves and allocation stalls during allocation bursts).");
        if (javaMajor >= 25 && !hasAotFlag)
            warnings.Add($"[JVM WARNING] user_jvm_args.txt omits -XX:AOTMode=off on Java {javaMajor} (direct run.bat launches may hit Project Leyden AOT hazards).");
        else if (javaMajor >= 25 && hasAotFlag && !aotExplicitlyOff)
            warnings.Add($"[JVM WARNING] user_jvm_args.txt enables Project Leyden AOT flags instead of -XX:AOTMode=off on Java {javaMajor} (dynamic NeoForge class unloading may hit JDK-8397398 C2 crashes or bootstrap hangs).");
        if (hasNettyAdaptiveType || (hasNettyPoolTuning && !hasNettyAllocatorType))
            warnings.Add("[JVM WARNING] user_jvm_args.txt sets Netty pooled allocator caps without -Dio.netty.allocator.type=pooled (Netty 4.2 defaults to adaptive and ignores arena/maxOrder caps).");
        if (codeCacheMb is > 0 and < 768 || !hasNonNMethod)
            warnings.Add("[JVM WARNING] user_jvm_args.txt sets ReservedCodeCacheSize < 768m or omits -XX:NonNMethodCodeHeapSize=16m (risk of CodeCache overflow pauses on large modpacks).");
        if (effectiveG1 && maxHeapMb is > 30 * 1024)
            warnings.Add("[JVM WARNING] user_jvm_args.txt sets -Xmx > 30 GB on G1GC (crosses the CompressedOops cliff). Consider <=30 GB or Generational ZGC.");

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

    public void RequestStop() => _ = TryRequestStop();

    public bool TryRequestStop()
    {
        lock (_gate)
        {
            if (_process is not { HasExited: false }) return false;
            try
            {
                _process.StandardInput.WriteLine("stop");
                _process.StandardInput.Flush();
                return true;
            }
            catch (Exception ex) when (ex is IOException or ObjectDisposedException or InvalidOperationException)
            {
                return false;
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
        RaiseOutputReceived("Server process was force-stopped.");
    }

    /// <summary>
    /// Detaches event listeners and stops tracking the managed process when closing the manager UI while leaving the server running,
    /// avoiding disposing the live Process handles prematurely.
    /// </summary>
    public void Detach()
    {
        ServerInstanceLock? lockToDetach;
        lock (_gate)
        {
            _detached = true;
            OutputReceived = null;
            RunningChanged = null;
            _process = null;
            lockToDetach = _instanceLock;
            _instanceLock = null;
        }
        // Keep live ServerPid metadata on disk so another manager refuses to spawn a duplicate JVM while detached.
        lockToDetach?.DisposeKeepMetadata();
    }

    public void Dispose()
    {
        ServerInstanceLock? lockToRelease;
        bool stillRunning;
        lock (_gate)
        {
            _detached = true;
            OutputReceived = null;
            RunningChanged = null;
            stillRunning = _process is { HasExited: false };
            _process?.Dispose();
            _process = null;
            lockToRelease = _instanceLock;
            _instanceLock = null;
        }
        if (stillRunning)
            lockToRelease?.DisposeKeepMetadata();
        else
            lockToRelease?.ClearAndDispose();
    }
}
