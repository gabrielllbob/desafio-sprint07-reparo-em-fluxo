using System.Collections.Concurrent;
using System.Net;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Hosting.Server;
using Microsoft.AspNetCore.Hosting.Server.Features;
using Microsoft.AspNetCore.Http;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Logging;

namespace Reparo.Api.Tests.Infrastructure;

/// <summary>
/// Real loopback HTTP double of the FastAPI contract (GET /health, GET /catalog, POST /answer),
/// protected by X-Internal-Token. Behaviour is scripted per test; it validates contracts and injected
/// scenarios only, never generation quality.
/// </summary>
public sealed class FakeAiServer : IAsyncDisposable
{
    public const string InternalToken = "test-internal-token-0123456789";

    private readonly WebApplication _app;
    private readonly ConcurrentQueue<Func<JsonObject, Task<IResult>>> _scripted = new();

    public ConcurrentQueue<RecordedCall> Calls { get; } = new();

    public Func<JsonObject, Task<IResult>> DefaultAnswer { get; set; } = _ => Task.FromResult(Answered());

    public Func<IResult> CatalogResponse { get; set; } = () => Results.Json(Catalog, statusCode: 200);

    public string BaseUrl { get; private set; } = "";

    public int AnswerCalls => Calls.Count(c => c.Path == "/answer");

    public static readonly object[] Catalog =
    [
        new { id = "PROC-CX-001", title = "Reinício do leitor do caixa", version = "2026.2", text = "Desligue o leitor, aguarde 10 segundos e religue.", team = "Suporte de Loja" },
        new { id = "PROC-CX-002", title = "Falha persistente no leitor", version = "2026.1", text = "Se a falha persistir após o reinício, abrir registro para Manutenção.", team = "Manutenção" },
    ];

    private FakeAiServer(WebApplication app) => _app = app;

    public static async Task<FakeAiServer> StartAsync()
    {
        var builder = WebApplication.CreateSlimBuilder();
        builder.WebHost.UseUrls("http://127.0.0.1:0");
        builder.Logging.ClearProviders();
        var app = builder.Build();
        var server = new FakeAiServer(app);

        app.Use(async (ctx, next) =>
        {
            string body = "";
            if (ctx.Request.ContentLength is > 0 || ctx.Request.Method == "POST")
            {
                using var reader = new StreamReader(ctx.Request.Body);
                body = await reader.ReadToEndAsync();
            }
            server.Calls.Enqueue(new RecordedCall(ctx.Request.Method, ctx.Request.Path.Value ?? "",
                ctx.Request.Headers["X-Internal-Token"].ToString(), body));
            ctx.Items["body"] = body;
            if (ctx.Request.Path != "/health" && ctx.Request.Headers["X-Internal-Token"] != InternalToken)
            {
                ctx.Response.StatusCode = 401;
                return;
            }
            await next();
        });

        app.MapGet("/health", () => Results.Json(new { status = "ok" }));
        app.MapGet("/catalog", () => server.CatalogResponse());
        app.MapPost("/answer", async (HttpContext ctx) =>
        {
            var json = JsonNode.Parse((string)ctx.Items["body"]!)!.AsObject();
            var handler = server._scripted.TryDequeue(out var next) ? next : server.DefaultAnswer;
            return await handler(json);
        });

        await app.StartAsync();
        var addresses = app.Services.GetRequiredService<IServer>().Features.Get<IServerAddressesFeature>()!;
        server.BaseUrl = addresses.Addresses.First();
        return server;
    }

    /// <summary>Scripts the next /answer responses in order; afterwards <see cref="DefaultAnswer"/> applies.</summary>
    public void Enqueue(params Func<JsonObject, Task<IResult>>[] handlers)
    {
        foreach (var h in handlers) _scripted.Enqueue(h);
    }

    public static IResult Answered(bool needsReview = false, string provider = "fake-local", string toolUsed = "none", bool withSources = true, string answer = "Desligue o leitor, aguarde 10 segundos e religue [PROC-CX-001].")
        => Results.Json(new
        {
            answer,
            sources = withSources ? new[] { Catalog[0] } : Array.Empty<object>(),
            provider,
            needs_review = needsReview,
            tool_used = toolUsed,
        });

    public static Func<JsonObject, Task<IResult>> Status(int code) => _ => Task.FromResult(Results.StatusCode(code));

    public static Func<JsonObject, Task<IResult>> Respond(IResult result) => _ => Task.FromResult(result);

    public static Func<JsonObject, Task<IResult>> Delay(TimeSpan delay) => async _ =>
    {
        await Task.Delay(delay);
        return Answered();
    };

    public async ValueTask DisposeAsync()
    {
        await _app.StopAsync();
        await _app.DisposeAsync();
    }
}

public sealed record RecordedCall(string Method, string Path, string Token, string Body)
{
    public JsonObject Json => JsonNode.Parse(Body)!.AsObject();
}
