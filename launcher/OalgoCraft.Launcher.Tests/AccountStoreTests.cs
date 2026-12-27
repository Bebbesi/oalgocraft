using System.IO;
using System.Text.Json;
using OalgoCraft.Launcher.Models;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class AccountStoreTests : IDisposable
{
    private readonly string _tempRoot;
    private readonly string _accountFile;

    public AccountStoreTests()
    {
        _tempRoot = Path.Combine(Path.GetTempPath(), "oalgo-account-tests-" + Guid.NewGuid().ToString("N"));
        _accountFile = Path.Combine(_tempRoot, "account.json");
        Directory.CreateDirectory(_tempRoot);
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

    [Fact]
    public void CreateOfflineUuid_MatchesRfc4122Version3FormatAndIsDeterministic()
    {
        var first = AccountStore.CreateOfflineUuid("Steve");
        var second = AccountStore.CreateOfflineUuid("Steve");
        var other = AccountStore.CreateOfflineUuid("Alex");

        Assert.Equal(first, second);
        Assert.NotEqual(first, other);
        Assert.True(Guid.TryParseExact(first, "D", out _));
        // Version nibble = 3, variant bits = 10xx (8, 9, a, or b).
        Assert.Equal('3', first[14]);
        Assert.Contains(first[19], new[] { '8', '9', 'a', 'b' });
    }

    [Theory]
    [InlineData("550e8400e29b41d4a716446655440000", "550e8400-e29b-41d4-a716-446655440000")]
    [InlineData("550E8400-E29B-41D4-A716-446655440000", "550e8400-e29b-41d4-a716-446655440000")]
    public void NormalizeUuid_AcceptsHexWithOrWithoutDashes(string input, string expected)
    {
        Assert.Equal(expected, AccountStore.NormalizeUuid(input));
    }

    [Theory]
    [InlineData("")]
    [InlineData("too-short")]
    [InlineData("zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz")]
    [InlineData("550e8400e29b41d4a71644665544000g")]
    public void NormalizeUuid_RejectsInvalidLengthAndNonHex(string input)
    {
        Assert.Throws<InvalidOperationException>(() => AccountStore.NormalizeUuid(input));
    }

    [Fact]
    public void ProtectAndUnprotect_RoundTripsUnicodeSecrets()
    {
        const string secret = "refresh-token-value-12345-✓";
        var cipher = AccountStore.Protect(secret);

        Assert.NotEqual(secret, cipher);
        Assert.DoesNotContain(secret, cipher, StringComparison.Ordinal);
        Assert.Equal(secret, AccountStore.Unprotect(cipher));
    }

    [Fact]
    public void SaveOffline_Load_AndSignOut_WorkEndToEnd()
    {
        Assert.Null(AccountStore.LoadFrom(_accountFile));

        var saved = AccountStore.SaveOfflineTo(_accountFile, "Builder");
        Assert.Equal(AccountMode.Offline, saved.Mode);
        Assert.Equal("Builder", saved.Name);
        Assert.Equal(AccountStore.CreateOfflineUuid("Builder"), saved.Uuid);
        Assert.Null(saved.RefreshToken);
        Assert.False(File.Exists(_accountFile + ".tmp"));

        var loaded = AccountStore.LoadFrom(_accountFile);
        Assert.Equal(saved, loaded);

        AccountStore.SignOutAt(_accountFile);
        Assert.False(File.Exists(_accountFile));
        Assert.Null(AccountStore.LoadFrom(_accountFile));
        // Signing out when already signed out must not throw.
        AccountStore.SignOutAt(_accountFile);
    }

    [Fact]
    public void SaveMicrosoft_EncryptsRefreshTokenOnDiskAndRoundTrips()
    {
        const string refreshToken = "M.C500_BL2.secret-refresh-token";
        var saved = AccountStore.SaveMicrosoftTo(
            _accountFile,
            "PlayerOne",
            "0123456789ABCDEF0123456789ABCDEF",
            refreshToken);

        Assert.Equal(AccountMode.Microsoft, saved.Mode);
        Assert.Equal("01234567-89ab-cdef-0123-456789abcdef", saved.Uuid);
        Assert.Equal(refreshToken, saved.RefreshToken);

        var rawJson = File.ReadAllText(_accountFile);
        Assert.DoesNotContain(refreshToken, rawJson, StringComparison.Ordinal);
        using (var doc = JsonDocument.Parse(rawJson))
            Assert.False(string.IsNullOrWhiteSpace(doc.RootElement.GetProperty("refreshToken").GetString()));

        var loaded = AccountStore.LoadFrom(_accountFile);
        Assert.Equal(saved, loaded);
    }

    [Fact]
    public void SaveMicrosoft_RejectsBlankRefreshTokenOrInvalidUuid()
    {
        Assert.Throws<InvalidOperationException>(() =>
            AccountStore.SaveMicrosoftTo(_accountFile, "PlayerOne", "0123456789abcdef0123456789abcdef", "  "));
        Assert.Throws<InvalidOperationException>(() =>
            AccountStore.SaveMicrosoftTo(_accountFile, "PlayerOne", "not-a-hex-uuid-00000000000000000", "tok"));
        Assert.False(File.Exists(_accountFile));
    }

    [Theory]
    [InlineData("{ broken json")]
    [InlineData("[]")]
    [InlineData("""{"mode":"Microsoft","name":"P","uuid":"01234567-89ab-cdef-0123-456789abcdef"}""")]
    [InlineData("""{"mode":"Microsoft","name":"P","uuid":"01234567-89ab-cdef-0123-456789abcdef","refreshToken":"!!!"}""")]
    [InlineData("""{"mode":"Unknown","name":"P","uuid":"01234567-89ab-cdef-0123-456789abcdef"}""")]
    [InlineData("""{"mode":"Offline","name":123,"uuid":"01234567-89ab-cdef-0123-456789abcdef"}""")]
    public void LoadFrom_ReturnsNullForDamagedOrIncompleteFiles(string content)
    {
        File.WriteAllText(_accountFile, content);
        Assert.Null(AccountStore.LoadFrom(_accountFile));
    }
}
