using System.Security.Claims;
using System.Security.Cryptography;
using System.Text;
using Microsoft.Extensions.Options;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;
using Reparo.Api.Configuration;

namespace Reparo.Api.Auth;

public sealed class TokenService(IOptions<GatewayOptions> options, TimeProvider time)
{
    public static SymmetricSecurityKey SigningKey(GatewayOptions o) => new(Encoding.UTF8.GetBytes(o.JwtKey));

    /// <summary>Constant-time comparison of SHA-256 digests (length-independent).</summary>
    public bool PasscodeMatches(string? candidate)
    {
        if (string.IsNullOrEmpty(candidate)) return false;
        var a = SHA256.HashData(Encoding.UTF8.GetBytes(candidate));
        var b = SHA256.HashData(Encoding.UTF8.GetBytes(options.Value.DemoPasscode));
        return CryptographicOperations.FixedTimeEquals(a, b);
    }

    public (string Token, DateTimeOffset ExpiresAt) Issue()
    {
        var o = options.Value;
        var now = time.GetUtcNow();
        var expires = now.AddMinutes(o.JwtMinutes);
        var descriptor = new SecurityTokenDescriptor
        {
            Issuer = o.JwtIssuer,
            Audience = o.JwtAudience,
            IssuedAt = now.UtcDateTime,
            NotBefore = now.UtcDateTime,
            Expires = expires.UtcDateTime,
            Subject = new ClaimsIdentity([
                new Claim(JwtRegisteredClaimNames.Sub, "demo-operator"),
                new Claim(JwtRegisteredClaimNames.Jti, Guid.NewGuid().ToString("N")),
                new Claim("role", "operator"),
            ]),
            SigningCredentials = new SigningCredentials(SigningKey(o), SecurityAlgorithms.HmacSha256),
        };
        return (new JsonWebTokenHandler().CreateToken(descriptor), expires);
    }
}
