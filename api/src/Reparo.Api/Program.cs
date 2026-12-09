using System.Threading.RateLimiting;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.AspNetCore.Authorization;
using Microsoft.Extensions.Options;
using Microsoft.IdentityModel.Tokens;
using Microsoft.OpenApi;
using Reparo.Api.Ai;
using Reparo.Api.Auth;
using Reparo.Api.Data;
using Reparo.Api.Workflow;
using Reparo.Api.Configuration;
using Reparo.Api.Endpoints;

var builder = WebApplication.CreateBuilder(args);
builder.WebHost.UseUrls(GatewayOptions.ListenUrls(builder.Configuration));

builder.Services.AddSingleton(TimeProvider.System);
builder.Services.AddOptions<GatewayOptions>()
    .Configure<IConfiguration, IHostEnvironment>((o, c, env) => GatewayOptions.Bind(o, c, env.ContentRootPath))
    .ValidateOnStart();
builder.Services.AddSingleton<IValidateOptions<GatewayOptions>, GatewayOptionsValidator>();

builder.Services.AddAuthentication(JwtBearerDefaults.AuthenticationScheme).AddJwtBearer();
builder.Services.AddOptions<JwtBearerOptions>(JwtBearerDefaults.AuthenticationScheme)
    .Configure<IOptions<GatewayOptions>>((jwt, gw) =>
    {
        var o = gw.Value;
        jwt.MapInboundClaims = false;
        jwt.RequireHttpsMetadata = false; // loopback-only demo; no metadata endpoint is used
        jwt.TokenValidationParameters = new TokenValidationParameters
        {
            ValidateIssuer = true,
            ValidIssuer = o.JwtIssuer,
            ValidateAudience = true,
            ValidAudience = o.JwtAudience,
            ValidateLifetime = true,
            RequireExpirationTime = true,
            RequireSignedTokens = true,
            ValidateIssuerSigningKey = true,
            IssuerSigningKey = TokenService.SigningKey(o),
            ValidAlgorithms = [SecurityAlgorithms.HmacSha256],
            ClockSkew = TimeSpan.FromSeconds(30),
        };
    });
builder.Services.AddAuthorizationBuilder()
    .SetFallbackPolicy(new AuthorizationPolicyBuilder().RequireAuthenticatedUser().Build());

builder.Services.AddRateLimiter(o =>
{
    o.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
    o.AddPolicy("session", ctx => RateLimitPartition.GetFixedWindowLimiter(
        ctx.Connection.RemoteIpAddress?.ToString() ?? "local",
        _ => new FixedWindowRateLimiterOptions { PermitLimit = 20, Window = TimeSpan.FromMinutes(1), QueueLimit = 0 }));
});

builder.Services.AddProblemDetails();
builder.Services.AddSingleton<TokenService>();
builder.Services.AddSingleton(sp => new RequestStore(
    sp.GetRequiredService<IOptions<GatewayOptions>>().Value.DbPath, sp.GetRequiredService<TimeProvider>()));
builder.Services.AddHostedService<StoreInitializer>();
builder.Services.AddScoped<RequestService>();
builder.Services.AddHttpClient<AiClient>((sp, http) =>
{
    var o = sp.GetRequiredService<IOptions<GatewayOptions>>().Value;
    http.BaseAddress = o.AiBaseUrl;            // validated loopback-only at startup
    http.Timeout = Timeout.InfiniteTimeSpan;   // per-attempt timeout enforced by AiClient
    http.DefaultRequestHeaders.Add("X-Internal-Token", o.InternalToken);
}).ConfigurePrimaryHttpMessageHandler(() => new SocketsHttpHandler { UseProxy = false, AllowAutoRedirect = false })
  .RedactLoggedHeaders(["X-Internal-Token", "Authorization"]);
builder.Services.AddOpenApi(o => o.AddDocumentTransformer((doc, _, _) =>
{
    doc.Info.Title = "Reparo em Fluxo — Gateway";
    doc.Components ??= new OpenApiComponents();
    doc.Components.SecuritySchemes ??= new Dictionary<string, IOpenApiSecurityScheme>();
    doc.Components.SecuritySchemes["Bearer"] = new OpenApiSecurityScheme
    {
        Type = SecuritySchemeType.Http,
        Scheme = "bearer",
        BearerFormat = "JWT",
        Description = "Token de POST /api/session",
    };
    doc.Security ??= [];
    doc.Security.Add(new OpenApiSecurityRequirement { [new OpenApiSecuritySchemeReference("Bearer", doc)] = [] });
    return Task.CompletedTask;
}));

var app = builder.Build();

app.UseExceptionHandler();
app.UseStatusCodePages();
app.UseSwaggerUI(o =>
{
    o.SwaggerEndpoint("/openapi/v1.json", "Reparo Gateway v1");
    o.RoutePrefix = "swagger";
});
app.UseAuthentication();
app.UseAuthorization();
app.UseRateLimiter();

app.MapOpenApi().AllowAnonymous();
app.MapGatewayEndpoints();

app.Run();

public partial class Program;
