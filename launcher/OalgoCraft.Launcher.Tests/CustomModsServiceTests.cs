using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class CustomModsServiceTests : IDisposable
{
    private readonly string _root;
    private readonly LauncherPaths _paths;
    private readonly string _modsDir;
    private readonly string _outside;

    public CustomModsServiceTests()
    {
        _root = Path.Combine(Path.GetTempPath(), "oalgo-custommods-tests-" + Guid.NewGuid().ToString("N"));
        _paths = new LauncherPaths(_root, developerCopy: false);
        _modsDir = Path.Combine(_paths.GameDirectory, "mods");
        _outside = Path.Combine(_root, "downloads");
        Directory.CreateDirectory(_modsDir);
        Directory.CreateDirectory(_outside);
    }

    public void Dispose()
    {
        try
        {
            Directory.Delete(_root, recursive: true);
        }
        catch (IOException)
        {
        }
    }

    private void WriteManifest(string json) =>
        File.WriteAllText(Path.Combine(_paths.GameDirectory, ".oalgocraft-install.json"), json);

    private void InstallPack()
    {
        WriteManifest("""{"ReleaseTag":"v1","ReleaseFiles":["config/a.toml","mods/FromZip.jar"],"Mods":{"Pack.jar":"etag-1"}}""");
        Jar(_modsDir, "Pack.jar");
        Jar(_modsDir, "FromZip.jar");
    }

    private static string Jar(string folder, string name, string content = "x")
    {
        var path = Path.Combine(folder, name);
        File.WriteAllBytes(path, JarBytes(content));
        return path;
    }

    private static byte[] JarBytes(string content)
    {
        using var stream = new MemoryStream();
        using (var zip = new ZipArchive(stream, ZipArchiveMode.Create, leaveOpen: true))
        {
            using var writer = new StreamWriter(zip.CreateEntry("META-INF/neoforge.mods.toml").Open());
            writer.Write(content);
        }
        return stream.ToArray();
    }

    private CustomModsService Service(params string[] remoteNames) => new(_paths.GameDirectory, () => remoteNames);

    [Fact]
    public void List_ShowsOnlyJarsThePackDoesNotOwn()
    {
        InstallPack();
        Jar(_modsDir, "Mine.jar");
        File.WriteAllText(Path.Combine(_modsDir, "notes.txt"), "");

        Assert.Equal(["Mine.jar"], Service().List().Select(mod => mod.Name));
    }

    [Theory]
    [InlineData(null)]
    [InlineData("{ damaged")]
    public void WithoutAnInstallRecord_PackJarsAreNeverOfferedOrRemoved(string? manifest)
    {
        if (manifest is not null)
            WriteManifest(manifest);
        var pack = Jar(_modsDir, "Pack.jar");

        Assert.False(Service().IsReady);
        Assert.Empty(Service().List());
        Assert.Throws<InvalidOperationException>(() => Service().Remove("Pack.jar"));
        Assert.Throws<InvalidOperationException>(() => Service().Add([Jar(_outside, "Mine.jar")]));
        Assert.True(File.Exists(pack));
    }

    [Fact]
    public void Add_CopiesTheJarAndReplacesAnOlderCopy()
    {
        InstallPack();
        Jar(_modsDir, "Mine.jar", "old");
        var source = Jar(_outside, "Mine.jar", "new");
        File.SetAttributes(source, FileAttributes.ReadOnly);

        var result = Service().Add([source]);
        File.SetAttributes(source, FileAttributes.Normal);

        Assert.Equal(["Mine.jar"], result.Added);
        Assert.Empty(result.Problems);
        Assert.Equal(File.ReadAllBytes(source), File.ReadAllBytes(Path.Combine(_modsDir, "Mine.jar")));
        Assert.Empty(Directory.GetFiles(_modsDir, "*.part"));
        Service().Remove("Mine.jar"); // the read-only flag was not copied
        Assert.Empty(Service().List());
        Assert.True(File.Exists(source));
    }

    [Fact]
    public void Add_RefusesPackModsAndFilesThatAreNotJars_ButKeepsTheRest()
    {
        InstallPack();
        var packBytes = File.ReadAllBytes(Path.Combine(_modsDir, "Pack.jar"));
        var broken = Path.Combine(_outside, "Broken.jar");
        File.WriteAllText(broken, "<html>not a jar</html>");
        var text = Path.Combine(_outside, "readme.txt");
        File.WriteAllText(text, "");

        var result = Service("Upcoming.jar").Add([
            Jar(_outside, "pack.jar", "other"), Jar(_outside, "FromZip.jar", "other"),
            Jar(_outside, "Upcoming.jar"), broken, text, Jar(_outside, "Good.jar")]);

        Assert.Equal(["Good.jar"], result.Added);
        Assert.Equal(5, result.Problems.Count);
        Assert.Equal(packBytes, File.ReadAllBytes(Path.Combine(_modsDir, "Pack.jar")));
        Assert.False(File.Exists(Path.Combine(_modsDir, "Broken.jar")));
        Assert.False(File.Exists(Path.Combine(_modsDir, "Upcoming.jar")));
    }

    [Fact]
    public void Add_AcceptsAJarPickedFromTheModsFolder()
    {
        InstallPack();
        var mine = Jar(_modsDir, "Mine.jar");

        Assert.Equal(["Mine.jar"], Service().Add([mine]).Added);
        Assert.True(File.Exists(mine));
    }

    [Theory]
    [InlineData("Pack.jar")]
    [InlineData("FromZip.jar")]
    [InlineData("..\\options.jar")]
    public void Remove_RefusesPackModsAndPaths(string name)
    {
        InstallPack();
        Jar(_paths.GameDirectory, "options.jar");

        Assert.Throws<InvalidOperationException>(() => Service().Remove(name));
        Assert.True(File.Exists(Path.Combine(_modsDir, name)));
    }

    [Fact]
    public void Remove_ReportsAJarTheGameHoldsOpen()
    {
        InstallPack();
        var mine = Jar(_modsDir, "Mine.jar");
        using var held = new FileStream(mine, FileMode.Open, FileAccess.Read, FileShare.Read);

        var error = Assert.Throws<InvalidOperationException>(() => Service().Remove("Mine.jar"));
        Assert.Contains("Close the game", error.Message);
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task CustomMods_StayAfterAnUpdateAndARepair(bool repair)
    {
        // The update installs a new release and a changed mod, and drops one mod from the zip and one from the bucket.
        WriteManifest("""
            {"ReleaseTag":"v1","ReleaseAssetId":1,"ReleaseFiles":["mods/FromZip.jar"],
             "Mods":{"Pack.jar":"etag-1","Dropped.jar":"etag-d"}}
            """);
        foreach (var name in new[] { "Pack.jar", "FromZip.jar", "Dropped.jar" })
            Jar(_modsDir, name);
        Service().Add([Jar(_outside, "Mine.jar", "mine")]);
        var mine = File.ReadAllBytes(Path.Combine(_modsDir, "Mine.jar"));

        byte[] packZip;
        using (var stream = new MemoryStream())
        {
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Create, leaveOpen: true))
                zip.CreateEntry("config/a.toml").Open().Dispose();
            packZip = stream.ToArray();
        }
        var release = $$"""
            {"tag_name":"v2","assets":[{"id":2,"name":"modpack.zip","size":{{packZip.Length}},
             "digest":"sha256:{{Convert.ToHexString(SHA256.HashData(packZip))}}",
             "browser_download_url":"https://github.com/Bebbesi/oalgocraft/releases/download/v2/modpack.zip"}]}
            """;
        var newPack = JarBytes("new pack version");
        using var handler = new StubHandler(uri => uri.Host switch
        {
            "api.github.com" => Encoding.UTF8.GetBytes(release),
            "github.com" => packZip,
            _ => newPack
        });
        using var sync = new PackSyncService(_paths, handler);
        var listing = new Listing([new RemoteMod("Pack.jar", newPack.Length, "etag-2",
            new Uri("https://example.r2.cloudflarestorage.com/mod/pack.jar"))]);

        await sync.SyncAsync(listing, reinstall: repair, new Progress<string>(), CancellationToken.None);

        Assert.Equal(newPack, File.ReadAllBytes(Path.Combine(_modsDir, "Pack.jar")));
        Assert.False(File.Exists(Path.Combine(_modsDir, "FromZip.jar")));
        Assert.False(File.Exists(Path.Combine(_modsDir, "Dropped.jar")));
        Assert.Equal(mine, File.ReadAllBytes(Path.Combine(_modsDir, "Mine.jar")));
        Assert.Equal(["Mine.jar"], Service().List().Select(mod => mod.Name));
    }

    [Fact]
    public void AddAndRemove_HandleReadOnlyExistingDestination_Duplicates_MissingPaths_AndRadianteConflict()
    {
        InstallPack();
        var existingRo = Jar(_modsDir, "ReadOnlyMod.jar", "v1");
        File.SetAttributes(existingRo, FileAttributes.ReadOnly);
        Jar(_modsDir, "Radiante-NeoForge-26.4.jar", "rtx");

        var replacement = Jar(_outside, "ReadOnlyMod.jar", "v2");
        var irisConflict = Jar(_outside, "iris-neoforge-1.12.5.jar", "iris");
        var folderAsJar = Path.Combine(_outside, "Folder.jar");
        Directory.CreateDirectory(folderAsJar);
        var missingJar = Path.Combine(_outside, "Missing.jar");

        var result = Service().Add([
            "",
            replacement,
            replacement,
            irisConflict,
            folderAsJar,
            missingJar
        ]);

        Assert.Equal(["ReadOnlyMod.jar"], result.Added);
        Assert.Equal(5, result.Problems.Count);
        Assert.Contains(result.Problems, p => p.Contains("Radiante", StringComparison.OrdinalIgnoreCase));
        Assert.Contains(result.Problems, p => p.Contains("more than once", StringComparison.OrdinalIgnoreCase));
        Assert.Contains(result.Problems, p => p.Contains("folder", StringComparison.OrdinalIgnoreCase));
        Assert.Contains(result.Problems, p => p.Contains("could not be found", StringComparison.OrdinalIgnoreCase));

        // Re-mark read-only and verify Remove clears read-only cleanly.
        File.SetAttributes(existingRo, FileAttributes.ReadOnly);
        Service().Remove("ReadOnlyMod.jar");
        Assert.False(File.Exists(existingRo));
    }

    [Fact]
    public void Add_SameBatchRadianteAndIris_EnforcesMutualExclusionRegardlessOfOrder()
    {
        InstallPack();
        var iris1 = Jar(_outside, "iris-neoforge-1.12.5.jar", "iris-1");
        var radiante1 = Jar(_outside, "Radiante-NeoForge-26.4.jar", "radiante-1");

        // Iris listed BEFORE Radiante in the same batch: Radiante wins and Iris is moved to _disabled_shaders/.
        var result = Service().Add([iris1, radiante1]);
        Assert.Equal(["Radiante-NeoForge-26.4.jar"], result.Added);
        Assert.Single(result.Problems);
        Assert.Contains("Radiante", result.Problems[0], StringComparison.OrdinalIgnoreCase);
        Assert.True(File.Exists(Path.Combine(_modsDir, "Radiante-NeoForge-26.4.jar")));
        Assert.False(File.Exists(Path.Combine(_modsDir, "iris-neoforge-1.12.5.jar")));
        Assert.True(File.Exists(Path.Combine(_modsDir, ShaderConflictGuard.DisabledShadersFolderName, "iris-neoforge-1.12.5.jar")));
    }

    private sealed class Listing(IReadOnlyList<RemoteMod> mods) : IModListingClient
    {
        public Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default) =>
            Task.FromResult(new ModListingFetchResult(mods, "listing", NotModified: false));
    }

    private sealed class StubHandler(Func<Uri, byte[]> respond) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct) =>
            Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new ByteArrayContent(respond(request.RequestUri!))
            });
    }
}
