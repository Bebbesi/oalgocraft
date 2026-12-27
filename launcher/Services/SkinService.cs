using System.IO;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Media.Imaging;

namespace OalgoCraft.Launcher.Services;

/// <summary>Loads the face of a Microsoft account's skin from Mojang's session server, the same source the game uses.</summary>
public static class SkinService
{
    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(10) };

    public sealed record SkinFace(BitmapSource Face, BitmapSource Hat);

    public static async Task<SkinFace?> LoadFaceAsync(string uuid, CancellationToken cancellationToken = default) =>
        await LoadFaceAsync(uuid, Http, cancellationToken);

    internal static async Task<SkinFace?> LoadFaceAsync(string uuid, HttpClient http,
        CancellationToken cancellationToken = default)
    {
        try
        {
            if (string.IsNullOrWhiteSpace(uuid))
                return null;
            var id = uuid.Replace("-", "", StringComparison.Ordinal).Trim();
            if (id.Length != 32 || !id.All(char.IsAsciiHexDigit))
                return null;

            var profileJson = await http.GetStringAsync(
                $"https://sessionserver.mojang.com/session/minecraft/profile/{id}", cancellationToken);
            var skinUri = ParseSkinUri(profileJson);
            if (skinUri is null)
                return null;

            var bytes = await http.GetByteArrayAsync(skinUri, cancellationToken);
            return DecodeAndCropFace(bytes);
        }
        catch
        {
            return null; // No skin is fine: the launcher shows the name's initial instead.
        }
    }

    internal static Uri? ParseSkinUri(string profileJson)
    {
        using var profile = JsonDocument.Parse(profileJson);
        if (!profile.RootElement.TryGetProperty("properties", out var properties) ||
            properties.ValueKind != JsonValueKind.Array)
            return null;

        string? texturesValue = null;
        foreach (var property in properties.EnumerateArray())
        {
            if (property.ValueKind == JsonValueKind.Object &&
                property.TryGetProperty("name", out var nameEl) &&
                nameEl.ValueKind == JsonValueKind.String &&
                nameEl.GetString() == "textures" &&
                property.TryGetProperty("value", out var valueEl) &&
                valueEl.ValueKind == JsonValueKind.String)
            {
                texturesValue = valueEl.GetString();
                break;
            }
        }
        if (string.IsNullOrWhiteSpace(texturesValue))
            return null;

        using var textures = JsonDocument.Parse(Encoding.UTF8.GetString(Convert.FromBase64String(texturesValue)));
        if (!textures.RootElement.TryGetProperty("textures", out var texObj) ||
            texObj.ValueKind != JsonValueKind.Object ||
            !texObj.TryGetProperty("SKIN", out var skinObj) ||
            skinObj.ValueKind != JsonValueKind.Object ||
            !skinObj.TryGetProperty("url", out var urlEl) ||
            urlEl.ValueKind != JsonValueKind.String)
            return null;

        var skinUrl = urlEl.GetString();
        if (skinUrl is null || !Uri.TryCreate(skinUrl, UriKind.Absolute, out var skinUri))
            return null;
        if (skinUri.Scheme != Uri.UriSchemeHttp && skinUri.Scheme != Uri.UriSchemeHttps)
            return null;
        // Require exact domain or subdomain match so lookalike hosts such as evilminecraft.net are rejected.
        if (!skinUri.Host.Equals("minecraft.net", StringComparison.OrdinalIgnoreCase) &&
            !skinUri.Host.EndsWith(".minecraft.net", StringComparison.OrdinalIgnoreCase))
            return null;

        // textures.minecraft.net still answers over plain http; ask for https.
        return new UriBuilder(skinUri) { Scheme = "https", Port = -1 }.Uri;
    }

    internal static SkinFace? DecodeAndCropFace(byte[] bytes)
    {
        if (bytes.Length == 0)
            return null;

        using var stream = new MemoryStream(bytes);
        var skin = new BitmapImage();
        skin.BeginInit();
        skin.CacheOption = BitmapCacheOption.OnLoad;
        skin.StreamSource = stream;
        skin.EndInit();
        skin.Freeze();

        // Face at (8,8) and the hat overlay at (40,8), 8×8 each, in skin pixels.
        var scale = skin.PixelWidth / 64.0;
        var size = (int)(8 * scale);
        if (size <= 0)
            return null;

        BitmapSource? Crop(int x, int y)
        {
            var px = (int)(x * scale);
            var py = (int)(y * scale);
            if (px < 0 || py < 0 || px + size > skin.PixelWidth || py + size > skin.PixelHeight)
                return null;
            var crop = new CroppedBitmap(skin, new Int32Rect(px, py, size, size));
            crop.Freeze();
            return crop;
        }

        var face = Crop(8, 8);
        var hat = Crop(40, 8);
        return face is null || hat is null ? null : new SkinFace(face, hat);
    }
}
