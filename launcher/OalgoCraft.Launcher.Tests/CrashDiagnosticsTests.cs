using System.IO;
using System.Text;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class CrashDiagnosticsTests : IDisposable
{
    private readonly string _tempRoot;

    public CrashDiagnosticsTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-crash-diag-tests-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(_tempRoot, "logs"));
    }

    public void Dispose()
    {
        try
        {
            if (Directory.Exists(_tempRoot))
                Directory.Delete(_tempRoot, recursive: true);
        }
        catch (IOException)
        {
        }
    }

    private string LauncherLogPath => Path.Combine(_tempRoot, "logs", "oalgocraft-launcher.log");

    [Theory]
    [InlineData(0, "0")]
    [InlineData(1, "1")]
    [InlineData(-1073741819, "0xC0000005 (ACCESS_VIOLATION)")]
    [InlineData(-1073740791, "0xC0000409 (STACK_BUFFER_OVERRUN)")]
    [InlineData(-1073741571, "0xC00000FD (STACK_OVERFLOW)")]
    [InlineData(-1073741510, "0xC000013A (CONTROL_C_EXIT)")]
    [InlineData(unchecked((int)0xDEAD0001), "0xDEAD0001")]
    public void FormatExitCode_FormatsStandardAndWindowsNtStatusCodes(int code, string expected)
    {
        Assert.Equal(expected, CrashDiagnostics.FormatExitCode(code));
    }

    [Fact]
    public void Analyze_DetectsOutOfMemoryError_FromLauncherLog()
    {
        File.WriteAllText(LauncherLogPath,
            "[Launcher] Starting OalgoCraft\n" +
            "Exception in thread \"Render thread\" java.lang.OutOfMemoryError: Java heap space\n" +
            "[Launcher] Minecraft exited with code 1\n");

        var diag = CrashDiagnostics.Analyze(_tempRoot, exitCode: 1, DateTimeOffset.UtcNow);
        Assert.Equal(CrashCategory.OutOfMemory, diag.Category);
        Assert.Contains("OutOfMemoryError", diag.Detail);
        Assert.Contains("Potato Mode", diag.Hint);
        Assert.Contains("Suggestion:", diag.FormatTooltip());
    }

    [Fact]
    public void Analyze_DetectsJvmStartupFlagRefusal()
    {
        File.WriteAllText(LauncherLogPath,
            "intx CICompilerCount=1 is outside the allowed range [ 2 ... 2147483647 ]\n" +
            "Improperly specified VM option 'CICompilerCount=1'\n" +
            "Error: Could not create the Java Virtual Machine.\n");

        var diag = CrashDiagnostics.Analyze(_tempRoot, exitCode: 1, DateTimeOffset.UtcNow);
        Assert.Equal(CrashCategory.JvmStartupFailure, diag.Category);
        Assert.Contains("CICompilerCount=1", diag.Detail);
        Assert.Contains("G1", diag.Hint);
    }

    [Theory]
    [InlineData("Vulkan error: VK_ERROR_DEVICE_LOST during queue submit", "overlays")]
    [InlineData("Vulkan error: VK_ERROR_OUT_OF_DEVICE_MEMORY allocating image", "video memory")]
    public void Analyze_DetectsVulkanGpuFailures_WithTailoredHints(string logLine, string expectedHintWord)
    {
        File.WriteAllText(LauncherLogPath, logLine + "\n");

        var diag = CrashDiagnostics.Analyze(_tempRoot, exitCode: -1, DateTimeOffset.UtcNow);
        Assert.Equal(CrashCategory.VulkanOrGpuFailure, diag.Category);
        Assert.Contains(expectedHintWord, diag.Hint, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public void Analyze_DetectsNativeCrash_ExtractsProblematicFrame_AndIgnoresStaleHsErr()
    {
        var sessionStart = DateTimeOffset.UtcNow;

        // Pre-existing stale hs_err from an hour ago must be ignored when exitCode is generic 1.
        var stalePath = Path.Combine(_tempRoot, "hs_err_pid1000.log");
        File.WriteAllText(stalePath, "# A fatal error has been detected\n# Problematic frame:\n# C  [stale.dll+0x1]\n");
        File.SetLastWriteTimeUtc(stalePath, sessionStart.UtcDateTime - TimeSpan.FromHours(1));

        var freshPath = Path.Combine(_tempRoot, "hs_err_pid4242.log");
        File.WriteAllText(freshPath,
            "# A fatal error has been detected by the Java Runtime Environment:\n" +
            "#  EXCEPTION_ACCESS_VIOLATION (0xc0000005)\n" +
            "# Problematic frame:\n" +
            "# C  [nvoglv64.dll+0x12345]\n");

        var diag = CrashDiagnostics.Analyze(_tempRoot, exitCode: unchecked((int)0xC0000005), sessionStart);
        Assert.Equal(CrashCategory.NativeCrash, diag.Category);
        Assert.Equal("0xC0000005 (ACCESS_VIOLATION)", diag.FormattedExitCode);
        Assert.Contains("hs_err_pid4242.log", diag.Headline);
        Assert.Contains("nvoglv64.dll+0x12345", diag.Detail);
        Assert.Equal(freshPath, diag.ReportPath);
    }

    [Fact]
    public void Analyze_DetectsModCrashReport_ExtractsDescription_AndIgnoresOldReports()
    {
        var sessionStart = DateTimeOffset.UtcNow;
        var reportsDir = Path.Combine(_tempRoot, "crash-reports");
        Directory.CreateDirectory(reportsDir);

        var oldReport = Path.Combine(reportsDir, "crash-2026-01-01-client.txt");
        File.WriteAllText(oldReport, "Description: Old unrelated crash\n");
        File.SetLastWriteTimeUtc(oldReport, sessionStart.UtcDateTime - TimeSpan.FromDays(1));

        var newReport = Path.Combine(reportsDir, "crash-2026-12-29-client.txt");
        File.WriteAllText(newReport,
            "---- Minecraft Crash Report ----\n" +
            "Description: Rendering entity in world\n\n" +
            "java.lang.VerifyError: Bad type on operand stack\n");

        var diag = CrashDiagnostics.Analyze(_tempRoot, exitCode: -1, sessionStart);
        Assert.Equal(CrashCategory.ModOrMixinFailure, diag.Category);
        Assert.Contains("crash-2026-12-29-client.txt", diag.Headline);
        Assert.Contains("Rendering entity in world", diag.Detail);
        Assert.Equal(newReport, diag.ReportPath);
    }

    [Fact]
    public void Analyze_ReadsTailOfHugeActivelyWrittenLog_WithoutLockingOrOom()
    {
        // Write >128 KiB of noise followed by an OOM at the tail while keeping a FileShare.ReadWrite writer open.
        using var writer = new StreamWriter(
            new FileStream(LauncherLogPath, FileMode.Create, FileAccess.Write, FileShare.ReadWrite),
            new UTF8Encoding(false)) { AutoFlush = true };
        var filler = new string('x', 1000);
        for (var i = 0; i < 140; i++)
            writer.WriteLine(filler);
        writer.WriteLine("java.lang.OutOfMemoryError: Direct buffer memory");

        var diag = CrashDiagnostics.Analyze(_tempRoot, exitCode: 1, DateTimeOffset.UtcNow);
        Assert.Equal(CrashCategory.OutOfMemory, diag.Category);
        Assert.Contains("Direct buffer memory", diag.Detail);
    }

    [Fact]
    public void Analyze_MissingLogs_ReturnsUnknownFallbackGracefully()
    {
        var emptyDir = Path.Combine(_tempRoot, "does-not-exist");
        var diag = CrashDiagnostics.Analyze(emptyDir, exitCode: 42, DateTimeOffset.UtcNow);
        Assert.Equal(CrashCategory.Unknown, diag.Category);
        Assert.Equal("42", diag.FormattedExitCode);
        Assert.Contains("42", diag.Headline);
    }
}
