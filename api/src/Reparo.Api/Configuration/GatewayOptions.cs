using System.Net;
using System.Text;

namespace Reparo.Api.Configuration;

/// <summary>
/// Gateway settings read from flat environment variables (REPARO_*). Secrets are validated at startup
/// and never echoed in error messages or logs.
/// </summary>
public sealed class GatewayOptions
{
    public const int MinJwtKeyBytes = 32;

    public string JwtKey { get; set; } = "";
    public string JwtIssuer { get; set; } = "reparo-gateway";
    public string JwtAudience { get; set; } = "reparo-web";
    public int JwtMinutes { get; set; } = 60;
    public string DemoPasscode { get; set; } = "";
    public string InternalToken { get; set; } = "";
    public Uri? AiBaseUrl { get; set; }
    public string? AiBaseUrlRaw { get; set; }
    public string DbPath { get; set; } = "";
    public int AiTimeoutSeconds { get; set; } = 100; // above ai/ generation (90 s) + queue (5 s) timeouts
    public int AiMaxAttempts { get; set; } = 3;
    public int AiRetryDelayMs { get; set; } = 300;
    public int PendingLeaseSeconds { get; set; } = 120;

    public const string DefaultAiUrl = "http://127.0.0.1:8057";
    public const string DefaultDbPath = ".local/reparo-gateway.db";
    public const string DefaultListenUrl = "http://127.0.0.1:5087";

    /// <summary>ASPNETCORE_URLS / --urls win; otherwise loopback 5087 (never 0.0.0.0 by default).</summary>
    public static string ListenUrls(IConfiguration c) => NonEmpty(c["urls"]) ?? DefaultListenUrl;

    public static void Bind(GatewayOptions o, IConfiguration c, string contentRoot)
    {
        o.JwtKey = c["REPARO_JWT_KEY"] ?? "";
        o.JwtIssuer = NonEmpty(c["REPARO_JWT_ISSUER"]) ?? o.JwtIssuer;
        o.JwtAudience = NonEmpty(c["REPARO_JWT_AUDIENCE"]) ?? o.JwtAudience;
        o.JwtMinutes = Int(c, "REPARO_JWT_MINUTES", o.JwtMinutes);
        o.DemoPasscode = c["REPARO_DEMO_PASSCODE"] ?? "";
        o.InternalToken = c["REPARO_INTERNAL_TOKEN"] ?? "";
        o.AiBaseUrlRaw = NonEmpty(c["REPARO_AI_URL"]) ?? DefaultAiUrl;
        o.AiBaseUrl = Uri.TryCreate(o.AiBaseUrlRaw.TrimEnd('/') + "/", UriKind.Absolute, out var u) ? u : null;
        var db = NonEmpty(c["REPARO_DB_PATH"]) ?? DefaultDbPath;
        o.DbPath = Path.GetFullPath(Path.IsPathRooted(db) ? db : Path.Combine(contentRoot, db));
        o.AiTimeoutSeconds = Int(c, "REPARO_AI_TIMEOUT_SECONDS", o.AiTimeoutSeconds);
        o.AiMaxAttempts = Int(c, "REPARO_AI_MAX_ATTEMPTS", o.AiMaxAttempts);
        o.AiRetryDelayMs = Int(c, "REPARO_AI_RETRY_DELAY_MS", o.AiRetryDelayMs);
        o.PendingLeaseSeconds = Int(c, "REPARO_PENDING_LEASE_SECONDS", o.PendingLeaseSeconds);
    }

    /// <summary>Returns problems naming the offending variable only (never its value).</summary>
    public IEnumerable<string> Validate()
    {
        if (Encoding.UTF8.GetByteCount(JwtKey) < MinJwtKeyBytes)
            yield return $"REPARO_JWT_KEY must be set with at least {MinJwtKeyBytes} bytes.";
        if (string.IsNullOrWhiteSpace(DemoPasscode) || DemoPasscode.Length < 8)
            yield return "REPARO_DEMO_PASSCODE must be set (at least 8 characters).";
        if (string.IsNullOrWhiteSpace(InternalToken))
            yield return "REPARO_INTERNAL_TOKEN must be set.";
        if (AiBaseUrl is null || (AiBaseUrl.Scheme != Uri.UriSchemeHttp && AiBaseUrl.Scheme != Uri.UriSchemeHttps))
            yield return "REPARO_AI_URL must be an absolute http(s) URL.";
        else if (!IsLoopback(AiBaseUrl))
            yield return "REPARO_AI_URL must point to a loopback host (127.0.0.1, ::1 or localhost).";
        if (JwtMinutes is < 1 or > 480) yield return "REPARO_JWT_MINUTES must be between 1 and 480.";
        if (AiTimeoutSeconds is < 1 or > 120) yield return "REPARO_AI_TIMEOUT_SECONDS must be between 1 and 120.";
        if (AiMaxAttempts is < 1 or > 5) yield return "REPARO_AI_MAX_ATTEMPTS must be between 1 and 5.";
        if (AiRetryDelayMs is < 0 or > 10_000) yield return "REPARO_AI_RETRY_DELAY_MS must be between 0 and 10000.";
        if (PendingLeaseSeconds is < 5 or > 3600) yield return "REPARO_PENDING_LEASE_SECONDS must be between 5 and 3600.";
        if (string.IsNullOrWhiteSpace(JwtIssuer) || string.IsNullOrWhiteSpace(JwtAudience))
            yield return "REPARO_JWT_ISSUER and REPARO_JWT_AUDIENCE must not be empty.";
    }

    public static bool IsLoopback(Uri uri)
        => uri.IsLoopback || (IPAddress.TryParse(uri.Host.Trim('[', ']'), out var ip) && IPAddress.IsLoopback(ip));

    private static string? NonEmpty(string? s) => string.IsNullOrWhiteSpace(s) ? null : s.Trim();

    private static int Int(IConfiguration c, string key, int fallback)
    {
        var raw = NonEmpty(c[key]);
        if (raw is null) return fallback;
        return int.TryParse(raw, out var v) ? v : int.MinValue; // invalid → fails range validation
    }
}
