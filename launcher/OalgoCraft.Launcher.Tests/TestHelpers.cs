using System.IO;
using System.Runtime.CompilerServices;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

internal static class TestEnvironmentInitializer
{
    private static readonly string IsolatedUpdaterDir = Path.Combine(
        Path.GetTempPath(),
        $"oalgo-launcher-tests-data-{Environment.ProcessId}-{Guid.NewGuid():N}");

    [ModuleInitializer]
    internal static void Initialize()
    {
        // Keep updater.log and default cache/state files out of %LOCALAPPDATA%\OalgoCraftLauncher during tests.
        LauncherUpdater.DataDirectoryOverride = IsolatedUpdaterDir;
        AppDomain.CurrentDomain.ProcessExit += (_, _) => TestCleanup.DeleteDirectorySafe(IsolatedUpdaterDir);
    }
}

[CollectionDefinition("EnvVars", DisableParallelization = true)]
public sealed class EnvVarsCollection
{
}

internal static class TestCleanup
{
    public static void DeleteDirectorySafe(string path)
    {
        if (!Directory.Exists(path))
            return;
        try
        {
            foreach (var file in Directory.EnumerateFiles(path, "*", SearchOption.AllDirectories))
            {
                try
                {
                    var attrs = File.GetAttributes(file);
                    if ((attrs & FileAttributes.ReadOnly) != 0)
                        File.SetAttributes(file, attrs & ~FileAttributes.ReadOnly);
                }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException)
                {
                }
            }
            Directory.Delete(path, recursive: true);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
        }
    }
}
