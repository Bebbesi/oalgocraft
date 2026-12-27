using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using OalgoCraft.Launcher.Models;

namespace OalgoCraft.Launcher.Services;

public sealed class MicrosoftAuthService
{
    // Minecraft Java title client on the Microsoft Live (consumer) endpoints. Title clients use the
    // MBI_SSL scope and send their ticket to Xbox Live with a "t=" prefix, not the "d=" used by Azure apps.
    private const string ClientId = "00000000402b5328";
    private const string DeviceCodeEndpoint = "https://login.live.com/oauth20_connect.srf";
    private const string TokenEndpoint = "https://login.live.com/oauth20_token.srf";
    private const string LoginScope = "service::user.auth.xboxlive.com::MBI_SSL";

    private static readonly HttpClient Http = new() { Timeout = TimeSpan.FromSeconds(30) };

    public async Task<DeviceCodeInfo> BeginDeviceCodeAsync(CancellationToken cancellationToken)
    {
        using var response = await Http.PostAsync(DeviceCodeEndpoint,
            new FormUrlEncodedContent(new Dictionary<string, string>
            {
                ["client_id"] = ClientId,
                ["scope"] = LoginScope,
                ["response_type"] = "device_code"
            }), cancellationToken);

        using var document = await ReadJsonAsync(response, cancellationToken);
        var root = document.RootElement;
        return new DeviceCodeInfo(
            root.GetProperty("device_code").GetString() ?? throw new InvalidOperationException("Microsoft did not return a device code."),
            root.GetProperty("user_code").GetString() ?? throw new InvalidOperationException("Microsoft did not return a sign-in code."),
            GetString(root, "verification_uri") ?? GetString(root, "verification_url") ?? "https://microsoft.com/link",
            root.GetProperty("expires_in").GetInt32(),
            root.TryGetProperty("interval", out var interval) ? Math.Max(1, interval.GetInt32()) : 5);
    }

    public async Task<OAuthToken> WaitForMicrosoftTokenAsync(DeviceCodeInfo deviceCode, CancellationToken cancellationToken)
    {
        var expiresAt = DateTimeOffset.UtcNow.AddSeconds(deviceCode.ExpiresIn);
        var intervalSeconds = deviceCode.Interval;

        while (DateTimeOffset.UtcNow < expiresAt)
        {
            await Task.Delay(TimeSpan.FromSeconds(intervalSeconds), cancellationToken);
            using var response = await Http.PostAsync(TokenEndpoint,
                new FormUrlEncodedContent(new Dictionary<string, string>
                {
                    ["client_id"] = ClientId,
                    ["grant_type"] = "urn:ietf:params:oauth:grant-type:device_code",
                    ["device_code"] = deviceCode.Code
                }), cancellationToken);

            JsonDocument document;
            try
            {
                document = await JsonDocument.ParseAsync(await response.Content.ReadAsStreamAsync(cancellationToken),
                    cancellationToken: cancellationToken);
            }
            catch (JsonException exception)
            {
                throw new InvalidOperationException(
                    $"Microsoft sign-in returned an unreadable response (HTTP {(int)response.StatusCode}).", exception);
            }
            using var _ = document;
            var root = document.RootElement;
            if (response.IsSuccessStatusCode)
            {
                var accessToken = GetString(root, "access_token");
                var refreshToken = GetString(root, "refresh_token");
                if (string.IsNullOrWhiteSpace(accessToken) || string.IsNullOrWhiteSpace(refreshToken))
                    throw new InvalidOperationException("Microsoft did not return the sign-in tokens needed for Minecraft.");
                return new OAuthToken(accessToken, refreshToken);
            }

            var error = GetString(root, "error") ?? "unknown_error";
            switch (error)
            {
                case "authorization_pending":
                    continue;
                case "slow_down":
                    intervalSeconds += 5;
                    continue;
                case "authorization_declined":
                    throw new InvalidOperationException("Microsoft sign-in was declined.");
                case "expired_token":
                    throw new InvalidOperationException("The sign-in code expired. Start again to get a new code.");
                case "bad_verification_code":
                    throw new InvalidOperationException("Microsoft rejected the sign-in code. Start again to get a new code.");
                default:
                    throw new InvalidOperationException(GetString(root, "error_description") ?? $"Microsoft sign-in failed ({error}).");
            }
        }

        throw new InvalidOperationException("The sign-in code expired. Start again to get a new code.");
    }

    public async Task<AuthenticatedMinecraft> FinishSignInAsync(OAuthToken microsoftToken, CancellationToken cancellationToken)
    {
        var session = await AuthenticateMinecraftAsync(microsoftToken.AccessToken, cancellationToken);
        return session with { RefreshToken = microsoftToken.RefreshToken };
    }

    public async Task<AuthenticatedMinecraft> RefreshAccountAsync(LauncherAccount account, CancellationToken cancellationToken)
    {
        if (account.Mode != AccountMode.Microsoft || string.IsNullOrWhiteSpace(account.RefreshToken))
            throw new InvalidOperationException("Sign in with Microsoft again before launching the game.");

        using var response = await Http.PostAsync(TokenEndpoint,
            new FormUrlEncodedContent(new Dictionary<string, string>
            {
                ["client_id"] = ClientId,
                ["grant_type"] = "refresh_token",
                ["refresh_token"] = account.RefreshToken,
                ["scope"] = LoginScope
            }), cancellationToken);
        using var document = await ReadJsonAsync(response, cancellationToken);
        var root = document.RootElement;
        var accessToken = GetString(root, "access_token");
        if (string.IsNullOrWhiteSpace(accessToken))
            throw new InvalidOperationException("Microsoft did not return an access token. Sign in again and retry.");

        var refreshToken = GetString(root, "refresh_token") ?? account.RefreshToken;
        var authenticated = await AuthenticateMinecraftAsync(accessToken, cancellationToken);
        return authenticated with { RefreshToken = refreshToken };
    }

    private static async Task<AuthenticatedMinecraft> AuthenticateMinecraftAsync(string microsoftAccessToken,
        CancellationToken cancellationToken)
    {
        using var xboxDocument = await PostJsonAsync("https://user.auth.xboxlive.com/user/authenticate", new
        {
            Properties = new
            {
                AuthMethod = "RPS",
                SiteName = "user.auth.xboxlive.com",
                RpsTicket = "t=" + microsoftAccessToken
            },
            RelyingParty = "http://auth.xboxlive.com",
            TokenType = "JWT"
        }, cancellationToken);
        var xboxRoot = xboxDocument.RootElement;
        var xboxToken = RequiredString(xboxRoot, "Token");

        using var xstsDocument = await PostJsonAsync("https://xsts.auth.xboxlive.com/xsts/authorize", new
        {
            Properties = new
            {
                SandboxId = "RETAIL",
                UserTokens = new[] { xboxToken }
            },
            RelyingParty = "rp://api.minecraftservices.com/",
            TokenType = "JWT"
        }, cancellationToken);
        var xstsRoot = xstsDocument.RootElement;
        var xstsToken = RequiredString(xstsRoot, "Token");
        if (!xstsRoot.TryGetProperty("DisplayClaims", out var displayClaims) ||
            displayClaims.ValueKind != JsonValueKind.Object ||
            !displayClaims.TryGetProperty("xui", out var xui) ||
            xui.ValueKind != JsonValueKind.Array ||
            xui.GetArrayLength() == 0)
            throw new InvalidOperationException("Xbox Live returned an incomplete sign-in response.");
        var claims = xui[0];
        var userHash = RequiredString(claims, "uhs");
        var xuid = GetString(claims, "xid") ?? "";

        using var minecraftDocument = await PostJsonAsync("https://api.minecraftservices.com/authentication/login_with_xbox", new
        {
            identityToken = $"XBL3.0 x={userHash};{xstsToken}"
        }, cancellationToken);
        var minecraftToken = RequiredString(minecraftDocument.RootElement, "access_token");

        // The profile lookup is the ownership check: it returns 404 when the account has no Java Edition
        // profile. The store entitlement list is skipped because it can be empty for Game Pass accounts.
        JsonDocument profileDocument;
        try
        {
            profileDocument = await GetMinecraftJsonAsync(
                "https://api.minecraftservices.com/minecraft/profile", minecraftToken, cancellationToken);
        }
        catch (SignInServiceException exception) when (exception.StatusCode == HttpStatusCode.NotFound)
        {
            throw new InvalidOperationException(
                "This Microsoft account does not own Minecraft Java Edition, or has not picked a player name yet. " +
                "Open minecraft.net, sign in, and set a profile name, then try again.");
        }
        using var _ = profileDocument;
        var profile = profileDocument.RootElement;
        var name = RequiredString(profile, "name");
        var uuid = RequiredString(profile, "id").Replace("-", "", StringComparison.Ordinal).Trim();
        if (uuid.Length != 32 || !uuid.All(char.IsAsciiHexDigit))
            throw new InvalidOperationException("Minecraft returned an invalid player profile.");

        var formattedUuid = $"{uuid[..8]}-{uuid[8..12]}-{uuid[12..16]}-{uuid[16..20]}-{uuid[20..]}".ToLowerInvariant();
        return new AuthenticatedMinecraft(
            new GameSession(name, formattedUuid, minecraftToken, "msa", xuid),
            name,
            formattedUuid,
            "");
    }

    private static async Task<JsonDocument> PostJsonAsync(string url, object payload, CancellationToken cancellationToken)
    {
        var json = JsonSerializer.Serialize(payload);
        using var request = new HttpRequestMessage(HttpMethod.Post, url)
        {
            Content = new StringContent(json, Encoding.UTF8, "application/json")
        };
        request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));
        if (url.Contains("xboxlive.com", StringComparison.Ordinal))
            request.Headers.Add("x-xbl-contract-version", "1");
        using var response = await Http.SendAsync(request, cancellationToken);
        return await ReadJsonAsync(response, cancellationToken);
    }

    private static async Task<JsonDocument> GetMinecraftJsonAsync(string url, string accessToken,
        CancellationToken cancellationToken)
    {
        using var request = new HttpRequestMessage(HttpMethod.Get, url);
        request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", accessToken);
        using var response = await Http.SendAsync(request, cancellationToken);
        return await ReadJsonAsync(response, cancellationToken);
    }

    private static async Task<JsonDocument> ReadJsonAsync(HttpResponseMessage response, CancellationToken cancellationToken)
    {
        var body = await response.Content.ReadAsStringAsync(cancellationToken);
        JsonDocument? document = null;
        try
        {
            if (!string.IsNullOrWhiteSpace(body))
                document = JsonDocument.Parse(body);
        }
        catch (JsonException)
        {
        }

        if (response.IsSuccessStatusCode)
            return document ?? throw new InvalidOperationException("The sign-in service returned an unreadable response.");

        using (document)
        {
            var host = response.RequestMessage?.RequestUri?.Host ?? "the sign-in service";
            string? detail = null;
            if (document is not null && document.RootElement.ValueKind == JsonValueKind.Object)
            {
                var root = document.RootElement;
                if (root.TryGetProperty("XErr", out var xErr) && xErr.TryGetInt64(out var xErrCode))
                    throw new InvalidOperationException(DescribeXboxError(xErrCode));
                detail = GetString(root, "errorMessage") ?? GetString(root, "Message") ??
                         GetString(root, "error_description") ?? GetString(root, "error");
            }

            var message = detail is null
                ? $"{host} returned HTTP {(int)response.StatusCode}."
                : $"{host} returned HTTP {(int)response.StatusCode}: {detail}";
            throw new SignInServiceException(response.StatusCode, message);
        }
    }

    private static string DescribeXboxError(long code) => code switch
    {
        2148916227 => "This Microsoft account is banned from Xbox Live.",
        2148916233 => "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com to create one, then try again.",
        2148916235 => "Xbox Live is not available in this account's country or region.",
        2148916236 or 2148916237 => "This account needs adult verification on xbox.com before it can sign in (South Korea).",
        2148916238 => "This is a child account. An adult must add it to a Microsoft family group before it can play.",
        _ => $"Xbox Live refused the sign-in (error {code}). Check the account at xbox.com, then try again."
    };

    private static string RequiredString(JsonElement element, string propertyName) =>
        GetString(element, propertyName) ?? throw new InvalidOperationException($"The sign-in response is missing {propertyName}.");

    private static string? GetString(JsonElement element, string propertyName) =>
        element.TryGetProperty(propertyName, out var value) && value.ValueKind == JsonValueKind.String
            ? value.GetString()
            : null;
}

public sealed record DeviceCodeInfo(string Code, string UserCode, string VerificationUri, int ExpiresIn, int Interval);
public sealed record OAuthToken(string AccessToken, string RefreshToken);
public sealed record AuthenticatedMinecraft(GameSession Session, string Name, string Uuid, string RefreshToken);
public sealed class SignInServiceException(HttpStatusCode statusCode, string message) : HttpRequestException(message)
{
    public new HttpStatusCode StatusCode { get; } = statusCode;
}
