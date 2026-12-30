using System.Text.Json;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class AccessServiceTests
{
    [Fact]
    public void ParseModFiles_AcceptsHttpsR2AndSkipsUntrustedHosts()
    {
        using var doc = JsonDocument.Parse("""
            {
              "files": [
                {"name":"Good.jar","size":123,"etag":"abc","url":"https://acct.r2.cloudflarestorage.com/mod/Good.jar"},
                {"name":"Http.jar","size":123,"etag":"abc","url":"http://acct.r2.cloudflarestorage.com/mod/Http.jar"},
                {"name":"Spoof.jar","size":123,"etag":"abc","url":"https://acct.r2.cloudflarestorage.com.evil.com/mod/Spoof.jar"}
              ]
            }
            """);

        var mods = AccessService.ParseModFiles(doc.RootElement);
        Assert.Single(mods);
        Assert.Equal("Good.jar", mods[0].Name);
        Assert.Equal(123, mods[0].Size);
        Assert.Equal("abc", mods[0].ETag);
    }

    [Theory]
    [InlineData("""{}""")]
    [InlineData("""[]""")]
    [InlineData("""{"files":"not-an-array"}""")]
    [InlineData("""{"files":[123]}""")]
    [InlineData("""{"files":[{"name":"A.jar","size":10,"etag":"x"}]}""")]
    [InlineData("""{"files":[{"name":"A.jar","size":-1,"etag":"x","url":"https://acct.r2.cloudflarestorage.com/mod/A.jar"}]}""")]
    [InlineData("""{"files":[{"name":"A.jar","size":"10","etag":"x","url":"https://acct.r2.cloudflarestorage.com/mod/A.jar"}]}""")]
    public void ParseModFiles_ThrowsAccessUnavailableOnMalformedPayload(string json)
    {
        using var doc = JsonDocument.Parse(json);
        Assert.Throws<AccessUnavailableException>(() => AccessService.ParseModFiles(doc.RootElement));
    }

    [Fact]
    public void ModListing_AsksForTheChannelAndRefusesAnAnswerForAnother()
    {
        Assert.Equal("api/mods", AccessService.ModListingPath(PackChannel.Main));
        Assert.Equal("api/mods?channel=development", AccessService.ModListingPath(PackChannel.Development));

        using var oldServer = JsonDocument.Parse("""{"files":[]}""");
        using var main = JsonDocument.Parse("""{"channel":"main","files":[]}""");
        using var development = JsonDocument.Parse("""{"channel":"development","files":[]}""");
        AccessService.CheckListingChannel(oldServer.RootElement, PackChannel.Main);
        AccessService.CheckListingChannel(development.RootElement, PackChannel.Development);
        Assert.Throws<AccessUnavailableException>(() => AccessService.CheckListingChannel(oldServer.RootElement, PackChannel.Development));
        Assert.Throws<AccessUnavailableException>(() => AccessService.CheckListingChannel(main.RootElement, PackChannel.Development));
    }

    [Fact]
    public void ReadState_ParsesPlayFlagAndRejectsInvalidUser()
    {
        using var openDoc = JsonDocument.Parse("""{"user":"Steve","access":true}""");
        var openState = AccessService.ReadState(openDoc.RootElement);
        Assert.Equal("Steve", openState.User);
        Assert.True(openState.HasAccess);
        Assert.True(openState.PlayEnabled);

        using var closedDoc = JsonDocument.Parse("""{"user":"Steve","access":true,"play":{"enabled":false,"message":"  Maintenance  "}}""");
        var closedState = AccessService.ReadState(closedDoc.RootElement);
        Assert.False(closedState.PlayEnabled);
        Assert.Equal("Maintenance", closedState.PlayMessage);

        Assert.False(openState.IsDeveloper); // a server without the role
        using var developerDoc = JsonDocument.Parse("""{"user":"Steve","access":true,"developer":true}""");
        Assert.True(AccessService.ReadState(developerDoc.RootElement).IsDeveloper);
        using var textDoc = JsonDocument.Parse("""{"user":"Steve","access":true,"developer":"true"}""");
        Assert.False(AccessService.ReadState(textDoc.RootElement).IsDeveloper);

        using var badUserDoc = JsonDocument.Parse("""{"user":123,"access":true}""");
        Assert.Throws<AccessUnavailableException>(() => AccessService.ReadState(badUserDoc.RootElement));
    }
}
