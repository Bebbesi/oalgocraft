using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

[Collection("EnvVars")]
public sealed class JavaDiscoveryAndPlatformTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-java-" + Guid.NewGuid().ToString("N"));

    public JavaDiscoveryAndPlatformTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try { if (Directory.Exists(_tempDir)) Directory.Delete(_tempDir, recursive: true); } catch { }
    }

    [Theory]
    [InlineData("openjdk version \"25.0.1\" 2025-10-21 LTS", 25, "25.0.1", true)]
    [InlineData("openjdk version \"25-ea\" 2025-09-16", 25, "25-ea", true)]
    [InlineData("openjdk 25 2025-09-16", 25, "25", true)]
    [InlineData("java version \"21.0.4\" 2024-07-16 LTS", 21, "21.0.4", false)]
    [InlineData("java version \"1.8.0_402\"", 8, "1.8.0_402", false)]
    public void ParseVersionOutput_ExtractsMajorAndCompatibility(string output, int expectedMajor, string expectedVersion, bool expectedCompat)
    {
        var info = JavaDiscovery.ParseVersionOutput("java", output, exitCode: 0);
        Assert.Equal(expectedMajor, info.MajorVersion);
        Assert.Equal(expectedVersion, info.VersionText);
        Assert.Equal(expectedCompat, info.IsCompatible);
    }

    [Fact]
    public void ParseVersionOutput_NonZeroExitCode_IsIncompatibleEvenIfOutputMentionsVersion()
    {
        var info = JavaDiscovery.ParseVersionOutput("java", "Error: expected openjdk version \"25.0.1\" but failed", exitCode: 1);
        Assert.Equal(-1, info.MajorVersion);
        Assert.False(info.IsCompatible);
    }

    [Fact]
    public void ResolveExecutable_AcceptsExistingFileAndBareJavaExeOnWindows()
    {
        var fakeJava = Path.Combine(_tempDir, "java.exe");
        File.WriteAllText(fakeJava, "stub");
        Assert.Equal(Path.GetFullPath(fakeJava), JavaDiscovery.ResolveExecutable(fakeJava));

        var prevPath = Environment.GetEnvironmentVariable("PATH");
        try
        {
            Environment.SetEnvironmentVariable("PATH", _tempDir);
            Assert.Equal(fakeJava, JavaDiscovery.ResolveExecutable("java"));
            if (OperatingSystem.IsWindows())
                Assert.Equal(fakeJava, JavaDiscovery.ResolveExecutable("java.exe"));
        }
        finally
        {
            Environment.SetEnvironmentVariable("PATH", prevPath);
        }

        Assert.Throws<FileNotFoundException>(() => JavaDiscovery.ResolveExecutable(Path.Combine(_tempDir, "missing-java.exe")));
    }

    [Fact]
    public void PackPlatform_CompareVersions_OrdersNumericallyAndReleaseAboveBeta()
    {
        Assert.True(PackPlatform.CompareVersions("26.4.0.9-beta", "26.4.0.32-beta") < 0);
        Assert.True(PackPlatform.CompareVersions("26.4.0.32-beta", "26.4.0.32") < 0);
        Assert.Equal(0, PackPlatform.CompareVersions("26.4.0.32", "26.4.0.32"));
        Assert.True(PackPlatform.IsTargetNeoForge("26.4.0.32-beta"));
        Assert.False(PackPlatform.IsTargetNeoForge("26.40.0.1"));
        Assert.False(PackPlatform.IsTargetNeoForge("21.1.268"));
    }

    [Fact]
    public void PackPlatform_ParseJson_ValidAndNonStringFields()
    {
        var valid = PackPlatform.ParseJson("""{"minecraft":"26.5","neoforge":"26.5.0.1-beta","java":26}""", "26.4", "26.4.0.32-beta", 25);
        Assert.Equal(("26.5", "26.5.0.1-beta", 26), valid);

        var wrongTypes = PackPlatform.ParseJson("""{"minecraft":264,"neoforge":null,"java":"25"}""", "26.4", "26.4.0.32-beta", 25);
        Assert.Equal(("26.4", "26.4.0.32-beta", 25), wrongTypes);

        var nonObject = PackPlatform.ParseJson("[1,2,3]", "26.4", "26.4.0.32-beta", 25);
        Assert.Equal(("26.4", "26.4.0.32-beta", 25), nonObject);
    }
}
