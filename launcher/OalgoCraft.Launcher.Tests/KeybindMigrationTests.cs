using System.IO;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class KeybindMigrationTests : IDisposable
{
    // Two releases. "added" belongs to a mod that joined after the first one.
    private const string Released = """
        {"releases": ["v1", "v2"], "keys": {
          "jump": {"mod": ["key.keyboard.space"], "pack": [null, null]},
          "map": {"mod": ["key.keyboard.j"], "pack": [null, "key.keyboard.j:ALT"]},
          "reload": {"mod": ["key.keyboard.r"], "pack": ["key.keyboard.r:SHIFT", "key.keyboard.unknown"]},
          "added": {"mod": ["key.keyboard.g"], "pack": [null, "key.keyboard.h"], "late": true}
        }}
        """;

    private const string Defaults = "key_map:key.keyboard.m\nkey_reload:key.keyboard.r\nkey_added:key.keyboard.unknown\n";

    private const string FirstRelease =
        "version:5136\r\nkey_jump:key.keyboard.space\r\nkey_map:key.keyboard.j\r\nkey_reload:key.keyboard.r:SHIFT\r\nfov:0.5\r\n";

    private readonly string _game = Path.Combine(Path.GetTempPath(), "oalgo-keybind-tests-" + Guid.NewGuid().ToString("N"));

    public KeybindMigrationTests() => Directory.CreateDirectory(Path.Combine(_game, "config", "defaultoptions"));

    public void Dispose() => Directory.Delete(_game, recursive: true);

    [Fact]
    public void UntouchedPlayer_GetsTheNewKeys_AndNothingElseChanges()
    {
        var (content, changed) = KeybindMigration.MigrateContent(FirstRelease, Defaults, Released);

        Assert.True(changed);
        Assert.Equal(
            "version:5136\r\nkey_jump:key.keyboard.space\r\nkey_map:key.keyboard.m\r\nkey_reload:key.keyboard.r\r\nfov:0.5\r\n",
            content);
        Assert.False(KeybindMigration.MigrateContent(content, Defaults, Released).Changed);
    }

    [Theory]
    [InlineData("key_jump:key.keyboard.space", "key_jump:key.keyboard.c")] // a key the new layout does not even touch
    [InlineData("key_map:key.keyboard.j", "key_map:key.keyboard.p")]
    [InlineData("key_map:key.keyboard.j", "key_map:key.keyboard.unknown")]
    [InlineData("key_map:key.keyboard.j", "key_map:key.keyboard.j:ALT")] // the default of another release
    [InlineData("key_reload:key.keyboard.r:SHIFT", "key_reload:key.keyboard.r")] // back to the mod's own default
    public void OneChangedKey_KeepsEveryKey(string from, string to)
    {
        var options = FirstRelease.Replace(from + "\r\n", to + "\r\n");
        Assert.NotEqual(FirstRelease, options);

        var (content, changed) = KeybindMigration.MigrateContent(options, Defaults, Released);

        Assert.False(changed);
        Assert.Equal(options, content);
    }

    [Theory]
    [InlineData("key.keyboard.g", true)] // installed when the mod had no pack key yet
    [InlineData("key.keyboard.h", true)] // the mod came with a later update
    [InlineData("key.keyboard.k", false)]
    public void KeyOfALaterMod_MayHaveTheDefaultOfALaterRelease(string value, bool untouched) =>
        Assert.Equal(untouched,
            KeybindMigration.MigrateContent(FirstRelease + $"key_added:{value}\r\n", Defaults, Released).Changed);

    [Fact]
    public void KeysOfThePlayersOwnMods_StayAsTheyAre()
    {
        var (content, changed) = KeybindMigration.MigrateContent(FirstRelease + "key_own.mod:key.keyboard.b\r\n", Defaults, Released);

        Assert.True(changed);
        Assert.EndsWith("key_own.mod:key.keyboard.b\r\n", content);
    }

    [Fact]
    public void MigrateGame_RetriesWithoutPackFiles_AndLeavesAFreshInstallToDefaultOptions()
    {
        Assert.False(KeybindMigration.MigrateGame(_game));

        WritePackFiles(Released);
        Assert.True(KeybindMigration.MigrateGame(_game));
        Assert.False(File.Exists(OptionsPath));
    }

    [Fact]
    public void MigrateGame_RewritesTheFile_AndKeepsItWhenPackDataIsBroken()
    {
        File.WriteAllText(OptionsPath, FirstRelease);
        WritePackFiles("{ broken");
        Assert.False(KeybindMigration.MigrateGame(_game));
        Assert.Equal(FirstRelease, File.ReadAllText(OptionsPath));

        WritePackFiles(Released);
        Assert.True(KeybindMigration.MigrateGame(_game));
        Assert.Contains("key_map:key.keyboard.m\r\n", File.ReadAllText(OptionsPath));
        Assert.False(File.Exists(OptionsPath + ".tmp"));
    }

    [Fact]
    public void MigrateKnownClashesContent_RemapsCollidingIrisAndSkyAestheticsOffK_PreservesCustomKeys()
    {
        const string collidingOptions =
            "version:5136\r\n" +
            "key_key.jump:key.keyboard.c\r\n" +
            "key_iris.keybind.toggleShaders:key.keyboard.k\r\n" +
            "key_key.sky_aesthetics.open_editor:key.keyboard.k\r\n" +
            "key_key.puffish_skills.open:key.keyboard.k\r\n" +
            "key_key.craftingtweaks.compress_all:key.keyboard.k\r\n";

        const string packDefaults =
            "key_iris.keybind.toggleShaders:key.keyboard.f8\n" +
            "key_key.sky_aesthetics.open_editor:key.keyboard.unknown\n";

        var (updated, changed) = KeybindMigration.MigrateKnownClashesContent(collidingOptions, packDefaults);
        Assert.True(changed);
        Assert.Contains("key_key.jump:key.keyboard.c\r\n", updated);
        Assert.Contains("key_iris.keybind.toggleShaders:key.keyboard.f8\r\n", updated);
        Assert.Contains("key_key.sky_aesthetics.open_editor:key.keyboard.unknown\r\n", updated);
        Assert.Contains("key_key.puffish_skills.open:key.keyboard.k\r\n", updated);
        Assert.Contains("key_key.craftingtweaks.compress_all:key.keyboard.k\r\n", updated);

        // Idempotent second pass
        Assert.False(KeybindMigration.MigrateKnownClashesContent(updated, packDefaults).Changed);
    }

    [Fact]
    public void MigrateKnownClashesContent_DoesNotTouchSoloIrisOnK_OrOverwriteOccupiedF8()
    {
        // Player deliberately unbound every other K bind so Iris is the sole user of K -> preserve it.
        const string soloIrisOnK =
            "key_iris.keybind.toggleShaders:key.keyboard.k\n" +
            "key_key.puffish_skills.open:key.keyboard.p\n";
        var (soloOut, soloChanged) = KeybindMigration.MigrateKnownClashesContent(soloIrisOnK);
        Assert.False(soloChanged);
        Assert.Equal(soloIrisOnK, soloOut);

        // F8 is already bound to another action -> do not move Iris onto F8 (still unbind colliding SkyAesthetics).
        const string f8Occupied =
            "key_iris.keybind.toggleShaders:key.keyboard.k\n" +
            "key_key.sky_aesthetics.open_editor:key.keyboard.k\n" +
            "key_key.puffish_skills.open:key.keyboard.k\n" +
            "key_custom.action:key.keyboard.f8\n";
        var (occOut, occChanged) = KeybindMigration.MigrateKnownClashesContent(f8Occupied);
        Assert.True(occChanged);
        Assert.Contains("key_iris.keybind.toggleShaders:key.keyboard.k\n", occOut);
        Assert.Contains("key_key.sky_aesthetics.open_editor:key.keyboard.unknown\n", occOut);
    }

    [Fact]
    public async Task PackSync_ResolvesLegacyKClashOnce_EvenWhenKeybindMigrationVersionAlready1_AndRespectsLaterRebind()
    {
        var root = Path.Combine(Path.GetTempPath(), "oalgo-keybind-sync-tests-" + Guid.NewGuid().ToString("N"));
        try
        {
            var paths = new LauncherPaths(root, developerCopy: false);
            var defaultOptsDir = Path.Combine(paths.GameDirectory, "config", "defaultoptions");
            Directory.CreateDirectory(defaultOptsDir);
            await File.WriteAllTextAsync(
                Path.Combine(defaultOptsDir, "keybindings.txt"),
                "key_iris.keybind.toggleShaders:key.keyboard.f8\nkey_key.sky_aesthetics.open_editor:key.keyboard.unknown\n");
            await File.WriteAllTextAsync(
                Path.Combine(paths.GameDirectory, ".oalgocraft-install.json"),
                """{"ReleaseTag":"v1.0.74","ReleaseAssetId":7401,"KeybindMigrationVersion":1,"ReleaseFiles":[],"Mods":{}}""");

            var optionsPath = Path.Combine(paths.GameDirectory, "options.txt");
            await File.WriteAllTextAsync(optionsPath,
                "key_key.sprint:key.keyboard.left.alt\n" +
                "key_iris.keybind.toggleShaders:key.keyboard.k\n" +
                "key_key.sky_aesthetics.open_editor:key.keyboard.k\n" +
                "key_key.puffish_skills.open:key.keyboard.k\n");

            var releaseJson = JsonSerializer.Serialize(new
            {
                tag_name = "v1.0.74",
                assets = new[]
                {
                    new
                    {
                        id = 7401L,
                        name = "modpack.zip",
                        size = 10L,
                        browser_download_url = "https://github.com/Bebbesi/oalgocraft/releases/download/v1.0.74/modpack.zip"
                    }
                }
            });

            using var handler = new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(releaseJson, Encoding.UTF8, "application/json")
            });
            using var sync = new PackSyncService(paths, handler)
            {
                ProcessorCount = 16,
                ConfiguredMemoryGbOverride = 12,
                PotatoModeOverride = false
            };

            await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);

            var afterFirst = File.ReadAllText(optionsPath);
            Assert.Contains("key_key.sprint:key.keyboard.left.alt\n", afterFirst);
            Assert.Contains("key_iris.keybind.toggleShaders:key.keyboard.f8\n", afterFirst);
            Assert.Contains("key_key.sky_aesthetics.open_editor:key.keyboard.unknown\n", afterFirst);

            // If the player explicitly rebinds Iris back to K later, subsequent syncs must NOT overwrite it again.
            var reboundByUser = afterFirst.Replace("key_iris.keybind.toggleShaders:key.keyboard.f8", "key_iris.keybind.toggleShaders:key.keyboard.k");
            await File.WriteAllTextAsync(optionsPath, reboundByUser);
            await sync.SyncAsync(new EmptyListingClient(), reinstall: false, new NullProgress(), CancellationToken.None);
            Assert.Contains("key_iris.keybind.toggleShaders:key.keyboard.k\n", File.ReadAllText(optionsPath));
        }
        finally
        {
            if (Directory.Exists(root))
                Directory.Delete(root, recursive: true);
        }
    }

    private sealed class EmptyListingClient : IModListingClient
    {
        public Task<ModListingFetchResult> GetModListingAsync(string? ifNoneMatch = null, CancellationToken ct = default) =>
            Task.FromResult(new ModListingFetchResult([], "etag-empty", NotModified: false));
    }

    private sealed class StubHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct) =>
            Task.FromResult(respond(request));
    }

    private sealed class NullProgress : IProgress<string>
    {
        public void Report(string value) { }
    }

    private string OptionsPath => Path.Combine(_game, "options.txt");

    private void WritePackFiles(string released)
    {
        File.WriteAllText(Path.Combine(_game, KeybindMigration.DefaultsRelativePath), Defaults, Encoding.UTF8);
        File.WriteAllText(Path.Combine(_game, KeybindMigration.ReleasedRelativePath), released);
    }
}
