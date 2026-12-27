using System.IO;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OalgoCraft.Launcher.Services;
using Xunit;

namespace OalgoCraft.Launcher.Tests;

public sealed class SkinServiceTests
{
    private static string BuildProfileJson(string skinUrl)
    {
        var texturesJson = JsonSerializer.Serialize(new
        {
            textures = new
            {
                SKIN = new { url = skinUrl }
            }
        });
        var base64 = Convert.ToBase64String(Encoding.UTF8.GetBytes(texturesJson));
        return JsonSerializer.Serialize(new
        {
            properties = new[]
            {
                new { name = "textures", value = base64 }
            }
        });
    }

    private static byte[] CreatePng(int width, int height)
    {
        var stride = width * 4;
        var pixels = new byte[stride * height];
        for (var y = 0; y < height; y++)
        {
            for (var x = 0; x < width; x++)
            {
                var i = y * stride + x * 4;
                pixels[i] = (byte)(x * 2 % 256);     // B
                pixels[i + 1] = (byte)(y * 2 % 256); // G
                pixels[i + 2] = 200;                 // R
                pixels[i + 3] = 255;                 // A
            }
        }
        var bitmap = BitmapSource.Create(width, height, 96, 96, PixelFormats.Bgra32, null, pixels, stride);
        bitmap.Freeze();
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        using var stream = new MemoryStream();
        encoder.Save(stream);
        return stream.ToArray();
    }

    [Fact]
    public void ParseSkinUri_UpgradesMinecraftNetHttpToHttps()
    {
        var uri = SkinService.ParseSkinUri(BuildProfileJson("http://textures.minecraft.net/texture/abcdef1234"));
        Assert.NotNull(uri);
        Assert.Equal("https://textures.minecraft.net/texture/abcdef1234", uri!.AbsoluteUri);
    }

    [Theory]
    [InlineData("https://evilminecraft.net/texture/abcdef")]
    [InlineData("https://minecraft.net.evil.example/texture/abcdef")]
    [InlineData("https://example.com/texture/abcdef")]
    [InlineData("ftp://textures.minecraft.net/texture/abcdef")]
    [InlineData("file:///C:/skin.png")]
    public void ParseSkinUri_RejectsLookalikeHostsAndNonHttpSchemes(string url)
    {
        Assert.Null(SkinService.ParseSkinUri(BuildProfileJson(url)));
    }

    [Theory]
    [InlineData(64, 64, 8)]
    [InlineData(64, 32, 8)]
    [InlineData(128, 128, 16)]
    public void DecodeAndCropFace_CropsFaceAndHatForStandardLegacyAndHdSkins(int width, int height, int expectedSize)
    {
        var face = SkinService.DecodeAndCropFace(CreatePng(width, height));

        Assert.NotNull(face);
        Assert.Equal(expectedSize, face!.Face.PixelWidth);
        Assert.Equal(expectedSize, face.Face.PixelHeight);
        Assert.Equal(expectedSize, face.Hat.PixelWidth);
        Assert.Equal(expectedSize, face.Hat.PixelHeight);
        Assert.True(face.Face.IsFrozen);
        Assert.True(face.Hat.IsFrozen);
    }

    [Fact]
    public void DecodeAndCropFace_ReturnsNullForTooSmallOrEmptyImage()
    {
        Assert.Null(SkinService.DecodeAndCropFace([]));
        Assert.Null(SkinService.DecodeAndCropFace(CreatePng(4, 4)));
        Assert.Null(SkinService.DecodeAndCropFace(CreatePng(64, 10)));
    }

    [Fact]
    public async Task LoadFaceAsync_FetchesProfileAndCropsSkinOverHttps()
    {
        var png = CreatePng(64, 64);
        var profile = BuildProfileJson("http://textures.minecraft.net/texture/demo");
        var seenUris = new List<Uri>();
        using var http = new HttpClient(new StubHandler(req =>
        {
            seenUris.Add(req.RequestUri!);
            if (req.RequestUri!.Host == "sessionserver.mojang.com")
                return new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(profile, Encoding.UTF8, "application/json") };
            return new HttpResponseMessage(HttpStatusCode.OK) { Content = new ByteArrayContent(png) };
        }));

        var result = await SkinService.LoadFaceAsync("550e8400-e29b-41d4-a716-446655440000", http);

        Assert.NotNull(result);
        Assert.Equal(2, seenUris.Count);
        Assert.Equal("https://sessionserver.mojang.com/session/minecraft/profile/550e8400e29b41d4a716446655440000", seenUris[0].AbsoluteUri);
        Assert.Equal("https://textures.minecraft.net/texture/demo", seenUris[1].AbsoluteUri);
    }

    [Theory]
    [InlineData("")]
    [InlineData("not-a-uuid")]
    [InlineData("550e8400-e29b-41d4-a716-44665544000g")]
    public async Task LoadFaceAsync_RejectsInvalidUuidWithoutHttpCall(string uuid)
    {
        var calls = 0;
        using var http = new HttpClient(new StubHandler(_ =>
        {
            calls++;
            return new HttpResponseMessage(HttpStatusCode.NotFound);
        }));

        Assert.Null(await SkinService.LoadFaceAsync(uuid, http));
        Assert.Equal(0, calls);
    }

    [Fact]
    public async Task LoadFaceAsync_ReturnsNullOnLookalikeHostOrServerError()
    {
        using var evilHttp = new HttpClient(new StubHandler(_ =>
            new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(BuildProfileJson("https://evilminecraft.net/skin.png"))
            }));
        Assert.Null(await SkinService.LoadFaceAsync("550e8400e29b41d4a716446655440000", evilHttp));

        using var failingHttp = new HttpClient(new StubHandler(_ => new HttpResponseMessage(HttpStatusCode.NotFound)));
        Assert.Null(await SkinService.LoadFaceAsync("550e8400e29b41d4a716446655440000", failingHttp));
    }

    private sealed class StubHandler(Func<HttpRequestMessage, HttpResponseMessage> respond) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct) =>
            Task.FromResult(respond(request));
    }
}
