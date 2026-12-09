using Microsoft.Extensions.Configuration;
using System.IdentityModel.Tokens.Jwt;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Security.Claims;
using System.Text;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using Reparo.Api.Tests.Infrastructure;

namespace Reparo.Api.Tests;

public sealed class AuthAndSessionTests : GatewayTestBase
{
    [Fact]
    public async Task Health_is_anonymous_and_returns_status()
    {
        var res = await Gateway.CreateClient().GetAsync("/api/health");

        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        Assert.Equal("ok", (await Json(res)).GetProperty("status").GetString());
    }

    [Fact]
    public async Task Session_with_correct_passcode_returns_token_valid_for_issuer_audience()
    {
        var res = await Gateway.CreateClient().PostAsJsonAsync("/api/session", new { passcode = GatewayFactory.Passcode });

        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        var token = (await Json(res)).GetProperty("token").GetString();
        var jwt = new JwtSecurityTokenHandler().ReadJwtToken(token);
        Assert.Equal("reparo-gateway", jwt.Issuer);
        Assert.Contains("reparo-web", jwt.Audiences);
        Assert.Equal("HS256", jwt.Header.Alg);
        Assert.True(jwt.ValidTo > DateTime.UtcNow.AddMinutes(1));
        Assert.True(jwt.ValidTo <= DateTime.UtcNow.AddMinutes(61));
    }

    [Theory]
    [InlineData("wrong-passcode")]
    [InlineData("")]
    public async Task Session_with_wrong_or_empty_passcode_is_rejected(string passcode)
    {
        var res = await Gateway.CreateClient().PostAsJsonAsync("/api/session", new { passcode });

        Assert.True(res.StatusCode is HttpStatusCode.Unauthorized or HttpStatusCode.BadRequest, res.StatusCode.ToString());
        Assert.DoesNotContain("token", await res.Content.ReadAsStringAsync());
    }

    [Fact]
    public async Task Session_with_malformed_body_is_bad_request()
    {
        var res = await Gateway.CreateClient().PostAsync("/api/session",
            new StringContent("{not json", Encoding.UTF8, "application/json"));

        Assert.Equal(HttpStatusCode.BadRequest, res.StatusCode);
    }

    [Theory]
    [InlineData("/api/requests")]
    [InlineData("/api/catalog")]
    [InlineData("/api/requests/abc")]
    public async Task Protected_routes_require_token(string path)
    {
        var res = await Gateway.CreateClient().GetAsync(path);

        Assert.Equal(HttpStatusCode.Unauthorized, res.StatusCode);
    }

    public static TheoryData<string> BadTokens()
    {
        var now = DateTime.UtcNow;
        return new TheoryData<string>
        {
            Mint(GatewayFactory.JwtKey, "reparo-gateway", "reparo-web", now.AddMinutes(-30), now.AddMinutes(-10)),   // expired
            Mint(GatewayFactory.JwtKey, "evil-issuer", "reparo-web", now, now.AddMinutes(10)),                    // issuer
            Mint(GatewayFactory.JwtKey, "reparo-gateway", "other-aud", now, now.AddMinutes(10)),                   // audience
            Mint("another-key-that-is-also-32-bytes-long-xyz", "reparo-gateway", "reparo-web", now, now.AddMinutes(10)), // key
            Unsigned(),                                                                                            // alg none
        };
    }

    [Theory]
    [MemberData(nameof(BadTokens))]
    public async Task Invalid_tokens_are_rejected(string token)
    {
        var client = Gateway.CreateClient();
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);

        var res = await client.GetAsync("/api/requests");

        Assert.Equal(HttpStatusCode.Unauthorized, res.StatusCode);
    }

    [Fact]
    public async Task Valid_token_grants_access()
    {
        var client = await Gateway.CreateAuthenticatedClientAsync();

        var res = await client.GetAsync("/api/requests");

        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
    }

    [Fact]
    public async Task Swagger_ui_and_openapi_document_are_served()
    {
        var client = Gateway.CreateClient();

        var ui = await client.GetAsync("/swagger/index.html");
        var doc = await client.GetStringAsync("/openapi/v1.json");

        Assert.Equal(HttpStatusCode.OK, ui.StatusCode);
        Assert.Contains("/api/requests", doc);
        Assert.Contains("/api/session", doc);
        Assert.Contains("bearer", doc, StringComparison.OrdinalIgnoreCase);
    }

    private static string Mint(string key, string issuer, string audience, DateTime notBefore, DateTime expires)
    {
        var descriptor = new SecurityTokenDescriptor
        {
            Issuer = issuer,
            Audience = audience,
            NotBefore = notBefore,
            IssuedAt = notBefore,
            Expires = expires,
            Subject = new ClaimsIdentity([new Claim("sub", "demo-operator")]),
            SigningCredentials = new SigningCredentials(new SymmetricSecurityKey(Encoding.UTF8.GetBytes(key)), SecurityAlgorithms.HmacSha256),
        };
        return new JsonWebTokenHandler().CreateToken(descriptor);
    }

    private static string Unsigned()
    {
        static string B64(string s) => Base64UrlEncoder.Encode(s);
        var exp = DateTimeOffset.UtcNow.AddMinutes(10).ToUnixTimeSeconds();
        return $"{B64("{\"alg\":\"none\",\"typ\":\"JWT\"}")}.{B64($"{{\"iss\":\"reparo-gateway\",\"aud\":\"reparo-web\",\"sub\":\"x\",\"exp\":{exp}}}")}.";
    }
}

public sealed class StartupValidationTests
{
    public static TheoryData<string, string?> InvalidSettings() => new()
    {
        { "REPARO_JWT_KEY", null },
        { "REPARO_JWT_KEY", "too-short" },
        { "REPARO_DEMO_PASSCODE", null },
        { "REPARO_INTERNAL_TOKEN", null },
        { "REPARO_AI_URL", "http://example.com:8057" },
        { "REPARO_AI_URL", "not a url" },
        { "REPARO_AI_MAX_ATTEMPTS", "50" },
        { "REPARO_AI_TIMEOUT_SECONDS", "0" },
        { "REPARO_JWT_MINUTES", "abc" },
    };

    // Host level: the gateway must not start. (WebApplicationFactory may surface the failure as an
    // ObjectDisposedException because the entry point disposes the host first — any exception proves refusal.)
    [Theory]
    [MemberData(nameof(InvalidSettings))]
    public void Gateway_refuses_to_start_with_invalid_configuration(string key, string? value)
    {
        using var factory = new GatewayFactory("http://127.0.0.1:8057", overrides: new() { [key] = value ?? "" });

        Assert.ThrowsAny<Exception>(() => factory.CreateClient());
    }

    // Options level: the error names the variable and never echoes the offending value.
    [Theory]
    [MemberData(nameof(InvalidSettings))]
    public void Validation_error_names_variable_without_echoing_value(string key, string? value)
    {
        var options = Bind(new() { [key] = value });

        var result = new Reparo.Api.Configuration.GatewayOptionsValidator().Validate(null, options);

        Assert.True(result.Failed);
        Assert.Contains(key, result.FailureMessage);
        if (value is { Length: >= 5 }) Assert.DoesNotContain(value, result.FailureMessage); // secrets/URLs are never echoed
    }

    [Fact]
    public void Valid_configuration_passes_and_defaults_are_loopback_and_local()
    {
        var options = Bind(new() { ["REPARO_AI_URL"] = null, ["REPARO_DB_PATH"] = null });

        Assert.True(new Reparo.Api.Configuration.GatewayOptionsValidator().Validate(null, options).Succeeded);
        Assert.Equal(new Uri("http://127.0.0.1:8057/"), options.AiBaseUrl);
        Assert.Equal(Path.GetFullPath(Path.Combine("C:/app", ".local", "reparo-gateway.db")), options.DbPath);
        Assert.Equal(3, options.AiMaxAttempts);
        Assert.Equal(100, options.AiTimeoutSeconds); // > ai/ generation (90 s) + queue (5 s) timeouts
    }

    [Theory]
    [InlineData("http://localhost:8057")]
    [InlineData("http://[::1]:8057")]
    [InlineData("http://127.0.0.1:9000/")]
    public void Loopback_ai_urls_are_accepted(string url)
    {
        var options = Bind(new() { ["REPARO_AI_URL"] = url });

        Assert.True(new Reparo.Api.Configuration.GatewayOptionsValidator().Validate(null, options).Succeeded);
    }

    [Theory]
    [InlineData(null, "http://127.0.0.1:5087")]
    [InlineData("", "http://127.0.0.1:5087")]
    [InlineData("http://127.0.0.1:15087", "http://127.0.0.1:15087")]
    public void Listen_url_defaults_to_loopback_5087_but_honours_override(string? configured, string expected)
    {
        var config = new ConfigurationBuilder().AddInMemoryCollection(new Dictionary<string, string?> { ["urls"] = configured }).Build();

        Assert.Equal(expected, Reparo.Api.Configuration.GatewayOptions.ListenUrls(config));
    }

    private static Reparo.Api.Configuration.GatewayOptions Bind(Dictionary<string, string?> overrides)
    {
        var values = new Dictionary<string, string?>
        {
            ["REPARO_JWT_KEY"] = GatewayFactory.JwtKey,
            ["REPARO_DEMO_PASSCODE"] = GatewayFactory.Passcode,
            ["REPARO_INTERNAL_TOKEN"] = FakeAiServer.InternalToken,
            ["REPARO_AI_URL"] = "http://127.0.0.1:8057",
        };
        foreach (var (k, v) in overrides) values[k] = v;
        var config = new Microsoft.Extensions.Configuration.ConfigurationBuilder().AddInMemoryCollection(values).Build();
        var o = new Reparo.Api.Configuration.GatewayOptions();
        Reparo.Api.Configuration.GatewayOptions.Bind(o, config, "C:/app");
        return o;
    }
}
