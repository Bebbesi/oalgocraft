using System.IO;
using System.Text;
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

    private string OptionsPath => Path.Combine(_game, "options.txt");

    private void WritePackFiles(string released)
    {
        File.WriteAllText(Path.Combine(_game, KeybindMigration.DefaultsRelativePath), Defaults, Encoding.UTF8);
        File.WriteAllText(Path.Combine(_game, KeybindMigration.ReleasedRelativePath), released);
    }
}
