using System.IO.Compression;
using System.Text;
using NeoForgeServerManager.Services;
using Xunit;

namespace NeoForgeServerManager.Tests;

public sealed class ServerFilesServiceTests : IDisposable
{
    private readonly string _tempDir = Path.Combine(Path.GetTempPath(), "oalgo-srv-files-" + Guid.NewGuid().ToString("N"));

    public ServerFilesServiceTests() => Directory.CreateDirectory(_tempDir);

    public void Dispose()
    {
        try { if (Directory.Exists(_tempDir)) Directory.Delete(_tempDir, recursive: true); } catch { }
    }

    [Fact]
    public void Eula_AcceptResetAndIsAccepted_HandleWhitespaceCommentsAndDuplicates()
    {
        var eula = Path.Combine(_tempDir, "eula.txt");
        File.WriteAllText(eula, "# eula=true\n! eula=true\neula = true\n");
        Assert.True(ServerFilesService.IsEulaAccepted(_tempDir));

        File.WriteAllText(eula, "eula=true\neula=false\n");
        Assert.False(ServerFilesService.IsEulaAccepted(_tempDir));

        File.WriteAllText(eula, "eula=false\neula = true\neula:true\n");
        ServerFilesService.ResetEulaToFalse(_tempDir);
        Assert.False(ServerFilesService.IsEulaAccepted(_tempDir));
        Assert.DoesNotContain("true", File.ReadAllText(eula), StringComparison.OrdinalIgnoreCase);

        File.WriteAllText(eula, "eula=false\neula = false\n");
        ServerFilesService.AcceptEula(_tempDir);
        Assert.True(ServerFilesService.IsEulaAccepted(_tempDir));
        Assert.Single(File.ReadAllLines(eula), l => l.StartsWith("eula=", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void SetHeap_PreservesLeadingCommentsAndNonHeapFlags_AndValidatesRange()
    {
        var jvmFile = Path.Combine(_tempDir, "user_jvm_args.txt");
        File.WriteAllText(jvmFile, "# header line 1\n# header line 2\n-Xms1G -Xmx4G -XX:+UseG1GC\n-Xmx6G\n-Dneoforge.readTimeout=300\n");

        ServerFilesService.SetHeap(_tempDir, 12);
        var lines = File.ReadAllLines(jvmFile);

        Assert.Equal("# header line 1", lines[0]);
        Assert.Equal("# header line 2", lines[1]);
        Assert.Equal("-Xms2G", lines[2]);
        Assert.Equal("-Xmx12G", lines[3]);
        Assert.Contains("-XX:+UseG1GC", lines);
        Assert.Contains("-Dneoforge.readTimeout=300", lines);
        Assert.Single(lines, l => l.StartsWith("-Xms", StringComparison.OrdinalIgnoreCase));
        Assert.Single(lines, l => l.StartsWith("-Xmx", StringComparison.OrdinalIgnoreCase));

        Assert.Throws<ArgumentOutOfRangeException>(() => ServerFilesService.SetHeap(_tempDir, 1));
        Assert.Throws<ArgumentOutOfRangeException>(() => ServerFilesService.SetHeap(_tempDir, 129));
    }

    [Fact]
    public void Properties_ReadAndUpdate_HandleSpacesCommentsDuplicatesAndNewlines()
    {
        var props = Path.Combine(_tempDir, "server.properties");
        File.WriteAllText(props, "# comment\n! bang comment\nlevel-name = oldworld\nlevel-name=shadowworld\nserver-port=25565\n");

        var parsed = ServerFilesService.ReadProperties(_tempDir);
        Assert.Equal("shadowworld", parsed["level-name"]);
        Assert.Equal("25565", parsed["server-port"]);
        Assert.Equal(2, parsed.Count);

        ServerFilesService.UpdateProperties(_tempDir, new Dictionary<string, string>
        {
            ["level-name"] = "new\r\nworld",
            ["motd"] = "OalgoCraft"
        });

        var after = ServerFilesService.ReadProperties(_tempDir);
        Assert.Equal("new  world", after["level-name"]);
        Assert.Equal("OalgoCraft", after["motd"]);
        Assert.Single(File.ReadAllLines(props), l => l.StartsWith("level-name=", StringComparison.OrdinalIgnoreCase));
    }

    [Fact]
    public void IsTargetNeoForge_ChecksRunBatAndLibraries()
    {
        var dirA = Path.Combine(_tempDir, "a");
        Directory.CreateDirectory(dirA);
        File.WriteAllText(Path.Combine(dirA, "run.bat"), "java @libraries\\net\\neoforged\\neoforge\\26.4.0.32-beta\\win_args.txt");
        Assert.True(ServerFilesService.IsTargetNeoForge(dirA));

        var dirB = Path.Combine(_tempDir, "b");
        Directory.CreateDirectory(dirB);
        File.WriteAllText(Path.Combine(dirB, "run.bat"), "java @libraries\\net\\neoforged\\neoforge\\21.1.268\\win_args.txt");
        Assert.False(ServerFilesService.IsTargetNeoForge(dirB));

        var dirC = Path.Combine(_tempDir, "c");
        Directory.CreateDirectory(Path.Combine(dirC, "libraries", "net", "neoforged", "neoforge", "26.4.0.32-beta"));
        Assert.True(ServerFilesService.IsTargetNeoForge(dirC));
    }

    [Fact]
    public void ModsAndWorlds_FilterListAddRemove()
    {
        var mods = Path.Combine(_tempDir, "mods");
        Directory.CreateDirectory(mods);
        var src = Path.Combine(_tempDir, "ExampleMod-1.0.jar");
        File.WriteAllText(src, "jar-bytes");
        File.WriteAllText(Path.Combine(mods, "Alpha.jar"), "a");

        ServerFilesService.AddMods(_tempDir, new[] { src });
        var listed = ServerFilesService.ListMods(_tempDir);
        Assert.Equal(2, listed.Count);
        Assert.True(ServerFilesService.MatchesModFilter(listed[1], "example"));
        Assert.Single(ServerFilesService.FilterMods(listed, "ALPHA"));
        Assert.Equal(2, ServerFilesService.FilterMods(listed, "   ").Count);

        ServerFilesService.RemoveMod(Path.Combine(mods, "ExampleMod-1.0.jar"));
        Assert.Single(ServerFilesService.ListMods(_tempDir));

        var world = Path.Combine(_tempDir, "overworld");
        Directory.CreateDirectory(world);
        File.WriteAllText(Path.Combine(world, "level.dat"), "nbt");
        Directory.CreateDirectory(Path.Combine(_tempDir, "not-a-world"));
        Assert.Equal(new[] { "overworld" }, ServerFilesService.ListWorlds(_tempDir));
    }

    [Fact]
    public async Task BackupAndRestore_SkipBackupsFolderAndRejectZipSlip()
    {
        var server = Path.Combine(_tempDir, "server");
        var backups = Path.Combine(server, "backups");
        Directory.CreateDirectory(backups);
        File.WriteAllText(Path.Combine(server, "server.properties"), "motd=hi");
        File.WriteAllText(Path.Combine(backups, "old.zip"), "ignored");

        var zipPath = await ServerFilesService.CreateBackupAsync(server);
        Assert.True(File.Exists(zipPath));
        using (var zip = ZipFile.OpenRead(zipPath))
        {
            Assert.Contains(zip.Entries, e => e.FullName == "server.properties");
            Assert.DoesNotContain(zip.Entries, e => e.FullName.StartsWith("backups/", StringComparison.OrdinalIgnoreCase));
        }

        var evilZip = Path.Combine(_tempDir, "evil.zip");
        using (var zip = ZipFile.Open(evilZip, ZipArchiveMode.Create))
        {
            var entry = zip.CreateEntry("../escape.txt");
            using var writer = new StreamWriter(entry.Open());
            writer.Write("nope");
        }
        var restoreTarget = Path.Combine(_tempDir, "restored");
        await Assert.ThrowsAsync<InvalidDataException>(() => ServerFilesService.RestoreBackupAsync(evilZip, restoreTarget));
        Assert.False(File.Exists(Path.Combine(_tempDir, "escape.txt")));
    }

    [Fact]
    public async Task ImportServerPack_ResetsEulaAndEnforcesByteLimit()
    {
        var packZip = Path.Combine(_tempDir, "pack.zip");
        using (var zip = ZipFile.Open(packZip, ZipArchiveMode.Create))
        {
            WriteEntry(zip, "sub/run.bat", "java @libraries/net/neoforged/neoforge/26.4.0.32-beta/win_args.txt");
            WriteEntry(zip, "sub/eula.txt", "eula=true\n");
            WriteEntry(zip, "sub/payload.bin", new string('A', 2048));
        }

        var targetOk = Path.Combine(_tempDir, "ok");
        await ServerFilesService.ImportServerPackAsync(packZip, targetOk);
        Assert.False(ServerFilesService.IsEulaAccepted(targetOk));
        Assert.True(File.Exists(Path.Combine(targetOk, "payload.bin")));

        var targetCap = Path.Combine(_tempDir, "cap");
        await Assert.ThrowsAsync<InvalidDataException>(() => ServerFilesService.ImportServerPackAsync(packZip, targetCap, maxExpandedBytes: 1024));

        // Directly verify streamed byte cap catches payloads even when no ZIP header is trusted.
        using var input = new MemoryStream(new byte[2048]);
        using var output = new MemoryStream();
        await Assert.ThrowsAsync<InvalidDataException>(() => ServerFilesService.CopyWithLimitAsync(input, output, remainingBytes: 1024, CancellationToken.None));
    }

    [Fact]
    public async Task BackupRestore_SkipsTmpFiles_EnforcesRestoreLimit_AndHandlesReadOnlyModsAndColonProps()
    {
        var server = Path.Combine(_tempDir, "srv-ro");
        Directory.CreateDirectory(server);
        File.WriteAllText(Path.Combine(server, "server.properties"), "server-port:25566\nmotd=Hello: World\n");
        var props = ServerFilesService.ReadProperties(server);
        Assert.Equal("25566", props["server-port"]);
        Assert.Equal("Hello: World", props["motd"]);

        var srcJar = Path.Combine(_tempDir, "ReadOnly.jar");
        File.WriteAllText(srcJar, "mod-content");
        File.SetAttributes(srcJar, FileAttributes.ReadOnly);
        ServerFilesService.AddMods(server, new[] { srcJar });
        File.SetAttributes(srcJar, FileAttributes.Normal);

        var installedJar = Path.Combine(server, "mods", "ReadOnly.jar");
        File.SetAttributes(installedJar, FileAttributes.ReadOnly);
        ServerFilesService.RemoveMod(installedJar);
        Assert.False(File.Exists(installedJar));

        File.WriteAllText(Path.Combine(server, "volatile.tmp"), "skip-me");
        File.WriteAllText(Path.Combine(server, "payload.txt"), new string('Z', 2048));
        var backupZip = await ServerFilesService.CreateBackupAsync(server);
        using (var zip = ZipFile.OpenRead(backupZip))
        {
            Assert.DoesNotContain(zip.Entries, e => e.FullName.EndsWith(".tmp", StringComparison.OrdinalIgnoreCase));
        }

        var capTarget = Path.Combine(_tempDir, "restore-cap");
        await Assert.ThrowsAsync<InvalidDataException>(() =>
            ServerFilesService.RestoreBackupAsync(backupZip, capTarget, maxExpandedBytes: 512));
        Assert.Empty(Directory.GetFiles(capTarget, "*.restore.tmp", SearchOption.AllDirectories));
    }

    [Fact]
    public void ServerRotatingLogWriter_RotatesLogsAtMaxBytes_AndBoundsArchives()
    {
        var logPath = Path.Combine(_tempDir, "logs", "oalgocraft-server-manager.log");
        using (var writer = new ServerRotatingLogWriter(logPath, maxBytes: 1024, maxArchived: 2))
        {
            for (var i = 0; i < 60; i++)
                writer.WriteLine($"line-{i:D3}-" + new string('X', 60));
        }

        Assert.True(File.Exists(logPath));
        Assert.True(File.Exists(ServerFilesService.RotatedLogPath(logPath, 1)));
        Assert.True(File.Exists(ServerFilesService.RotatedLogPath(logPath, 2)));
        Assert.False(File.Exists(ServerFilesService.RotatedLogPath(logPath, 3)));
        Assert.True(new FileInfo(logPath).Length <= 1024);
    }

    [Fact]
    public void ServerProcessService_Start_UsesConsistentEulaValidation()
    {
        var server = Path.Combine(_tempDir, "srv-eula");
        Directory.CreateDirectory(server);
        File.WriteAllText(Path.Combine(server, "run.bat"), "java @libraries\\net\\neoforged\\neoforge\\26.4.0.32-beta\\win_args.txt");
        File.WriteAllText(Path.Combine(server, "eula.txt"), "eula=true\neula=false\n");

        using var svc = new ServerProcessService();
        var ex = Assert.Throws<InvalidOperationException>(() => svc.Start(server, "java"));
        Assert.Contains("EULA", ex.Message, StringComparison.OrdinalIgnoreCase);

        // With spaced eula = true, EULA check passes and reaches the missing NeoForge argsFile check instead.
        File.WriteAllText(Path.Combine(server, "eula.txt"), "eula = true\n");
        var ex2 = Assert.Throws<InvalidOperationException>(() => svc.Start(server, "java"));
        Assert.Contains("argument file", ex2.Message, StringComparison.OrdinalIgnoreCase);
    }

    private static void WriteEntry(ZipArchive zip, string name, string content)
    {
        var entry = zip.CreateEntry(name);
        using var s = entry.Open();
        var bytes = Encoding.UTF8.GetBytes(content);
        s.Write(bytes, 0, bytes.Length);
    }
}
