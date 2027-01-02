using System.Diagnostics;
using System.IO.Compression;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class ServerInstanceLockTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-lock-" + Guid.NewGuid().ToString("N"));

    public ServerInstanceLockTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try { if (Directory.Exists(_tempDir)) Directory.Delete(_tempDir, recursive: true); } catch { }
    }

    [Fact]
    public void TryAcquire_BlocksSameThreadReentryAndNormalizedPathAliases_AllowsIndependentFolders()
    {
        var dirA = Path.Combine(_tempDir, "server-a");
        var dirB = Path.Combine(_tempDir, "server-b");
        Directory.CreateDirectory(dirA);
        Directory.CreateDirectory(dirB);

        Assert.False(ServerInstanceLock.IsActive(dirA));
        Assert.True(ServerInstanceLock.TryAcquire(dirA, out var lockA, out var errA));
        Assert.NotNull(lockA);
        Assert.Null(errA);

        try
        {
            Assert.True(ServerInstanceLock.IsActive(dirA));
            Assert.True(ServerFilesService.IsServerSessionActive(dirA));

            // Non-reentrant even on the exact same thread and through trailing-separator / case aliases.
            Assert.False(ServerInstanceLock.TryAcquire(dirA, out var dup1, out var dupErr1));
            Assert.Null(dup1);
            Assert.NotNull(dupErr1);
            Assert.Contains("already starting or running", dupErr1, StringComparison.OrdinalIgnoreCase);

            var aliasPath = dirA.ToUpperInvariant() + Path.DirectorySeparatorChar;
            Assert.False(ServerInstanceLock.TryAcquire(aliasPath, out var dup2, out _));
            Assert.Null(dup2);

            // Different server directory acquires independently without interference.
            Assert.True(ServerInstanceLock.TryAcquire(dirB, out var lockB, out var errB));
            Assert.NotNull(lockB);
            Assert.Null(errB);
            lockB!.Dispose();
        }
        finally
        {
            lockA!.ClearAndDispose();
        }

        Assert.False(ServerInstanceLock.IsActive(dirA));
        Assert.True(ServerInstanceLock.TryAcquire(dirA, out var reacquired, out _));
        reacquired!.Dispose();
    }

    [Fact]
    public async Task TryAcquire_ParallelRace_AllowsExactlyOneWinner()
    {
        var dir = Path.Combine(_tempDir, "race");
        Directory.CreateDirectory(dir);

        var barrier = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var tasks = Enumerable.Range(0, 16).Select(async _ =>
        {
            await barrier.Task;
            return ServerInstanceLock.TryAcquire(dir, out var lck, out var _) ? lck : null;
        }).ToArray();

        barrier.SetResult();
        var results = await Task.WhenAll(tasks);

        var winners = results.Where(l => l is not null).ToList();
        try
        {
            Assert.Single(winners);
        }
        finally
        {
            foreach (var winner in winners)
                winner!.Dispose();
        }
    }

    [Fact]
    public void DetachedServerPid_BlocksReacquireWhileAlive_AndRecoversWhenDeadOrStartTimeMismatches()
    {
        var dir = Path.Combine(_tempDir, "detached");
        Directory.CreateDirectory(dir);

        // Record the currently running test process as a "detached server" and release manager handle.
        using var currentProc = Process.GetCurrentProcess();
        var currentStartTicks = currentProc.StartTime.ToUniversalTime().Ticks;

        Assert.True(ServerInstanceLock.TryAcquire(dir, out var initial, out _));
        initial!.RecordRunningServer(currentProc.Id, currentStartTicks);
        initial.DisposeKeepMetadata();

        // Even though the manager handle is closed, the live detached PID blocks another launch.
        Assert.True(ServerInstanceLock.IsActive(dir));
        Assert.True(ServerFilesService.IsServerSessionActive(dir));
        Assert.False(ServerInstanceLock.TryAcquire(dir, out var blocked, out var reason));
        Assert.Null(blocked);
        Assert.Contains(currentProc.Id.ToString(), reason ?? "");

        // If the recorded StartTime does not match (simulating OS PID reuse after the server exited), lock recovers cleanly.
        var lockPath = ServerInstanceLock.GetLockFilePath(dir);
        File.WriteAllText(lockPath,
            $$"""{"ManagerPid":999999,"ServerPid":{{currentProc.Id}},"ServerStartTimeUtcTicks":{{currentStartTicks - TimeSpan.TicksPerHour}},"UpdatedUtc":"2026-01-01T00:00:00Z"}""");

        Assert.False(ServerInstanceLock.IsActive(dir));
        Assert.True(ServerInstanceLock.TryAcquire(dir, out var recovered, out _));
        Assert.NotNull(recovered);
        recovered!.Dispose();
    }

    [Fact]
    public async Task ServerFilesService_CreateBackupAsync_SkipsInstanceLockFile()
    {
        var dir = Path.Combine(_tempDir, "backup-skip");
        Directory.CreateDirectory(dir);
        File.WriteAllText(Path.Combine(dir, "server.properties"), "motd=test\n");

        Assert.True(ServerInstanceLock.TryAcquire(dir, out var lck, out _));
        try
        {
            var zipPath = await ServerFilesService.CreateBackupAsync(dir);
            using var archive = ZipFile.OpenRead(zipPath);
            Assert.Contains(archive.Entries, e => e.FullName == "server.properties");
            Assert.DoesNotContain(archive.Entries, e => e.FullName.Equals(ServerInstanceLock.LockFileName, StringComparison.OrdinalIgnoreCase));
        }
        finally
        {
            lck!.Dispose();
        }
    }

    [Fact]
    public void ServerProcessService_Start_RejectsWhenDirectoryLockHeld_AndReleasesOnValidationFailure()
    {
        var dir = Path.Combine(_tempDir, "svc-lock-check");
        Directory.CreateDirectory(dir);
        File.WriteAllText(Path.Combine(dir, "run.bat"), "java @libraries\\net\\neoforged\\neoforge\\26.4.0.32-beta\\win_args.txt");
        File.WriteAllText(Path.Combine(dir, "eula.txt"), "eula=true\n");

        // Pre-hold directory lock (simulating another manager starting the server).
        Assert.True(ServerInstanceLock.TryAcquire(dir, out var held, out _));
        try
        {
            using var svc = new ServerProcessService();
            var ex = Assert.Throws<InvalidOperationException>(() => svc.Start(dir, "java"));
            Assert.Contains("already starting or running", ex.Message, StringComparison.OrdinalIgnoreCase);
        }
        finally
        {
            held!.ClearAndDispose();
        }

        // After releasing, ServerProcessService.Start acquires and releases the lock cleanly when argsFile is missing.
        using var svc2 = new ServerProcessService();
        var ex2 = Assert.Throws<InvalidOperationException>(() => svc2.Start(dir, "java"));
        Assert.Contains("argument file", ex2.Message, StringComparison.OrdinalIgnoreCase);
        Assert.False(ServerInstanceLock.IsActive(dir));
    }

    [Fact]
    public async Task ServerProcessService_LiveProcessLifecycle_PreventsConcurrentLaunchAndSurvivesDetach()
    {
        var comSpec = Environment.GetEnvironmentVariable("ComSpec");
        if (string.IsNullOrWhiteSpace(comSpec) || !File.Exists(comSpec))
            return;

        var dir = Path.Combine(_tempDir, "svc-live");
        var argsDir = Path.Combine(dir, "libraries", "net", "neoforged", "neoforge", "26.4.0.32-beta");
        Directory.CreateDirectory(argsDir);
        File.WriteAllText(Path.Combine(dir, "run.bat"), "java @libraries\\net\\neoforged\\neoforge\\26.4.0.32-beta\\win_args.txt");
        File.WriteAllText(Path.Combine(dir, "eula.txt"), "eula=true\n");
        File.WriteAllText(Path.Combine(argsDir, "win_args.txt"), "");
        File.WriteAllText(Path.Combine(dir, "user_jvm_args.txt"), "");

        // 1. Live managed process blocks a second ServerProcessService on the same directory, then releases lock on clean exit.
        using (var svc1 = new ServerProcessService())
        {
            var stopped = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            svc1.RunningChanged += running => { if (!running) stopped.TrySetResult(); };

            svc1.Start(dir, comSpec, additionalPath: null, knownJavaMajor: 21);
            Assert.True(svc1.IsRunning);
            Assert.True(ServerInstanceLock.IsActive(dir));

            using (var svc2 = new ServerProcessService())
            {
                var conflict = Assert.Throws<InvalidOperationException>(() => svc2.Start(dir, comSpec, null, 21));
                Assert.Contains("already", conflict.Message, StringComparison.OrdinalIgnoreCase);
            }

            svc1.SendCommand("exit");
            await stopped.Task.WaitAsync(TimeSpan.FromSeconds(10));
            Assert.False(svc1.IsRunning);
            Assert.False(ServerInstanceLock.IsActive(dir));
        }

        // 2. Detaching keeps the live PID recorded so a second manager STILL refuses to start until that process exits.
        int detachedPid;
        using (var svcDetach = new ServerProcessService())
        {
            svcDetach.Start(dir, comSpec, additionalPath: null, knownJavaMajor: 21);
            Assert.NotNull(svcDetach.ProcessId);
            detachedPid = svcDetach.ProcessId!.Value;
            svcDetach.Detach();
        }

        try
        {
            Assert.True(ServerInstanceLock.IsActive(dir));
            using var svcAfterDetach = new ServerProcessService();
            var conflict = Assert.Throws<InvalidOperationException>(() => svcAfterDetach.Start(dir, comSpec, null, 21));
            Assert.Contains(detachedPid.ToString(), conflict.Message);
        }
        finally
        {
            try
            {
                using var p = Process.GetProcessById(detachedPid);
                if (!p.HasExited)
                {
                    p.Kill(entireProcessTree: true);
                    p.WaitForExit(5000);
                }
            }
            catch { }
        }

        Assert.False(ServerInstanceLock.IsActive(dir));
        Assert.True(ServerInstanceLock.TryAcquire(dir, out var afterKill, out _));
        afterKill!.Dispose();
    }
}
