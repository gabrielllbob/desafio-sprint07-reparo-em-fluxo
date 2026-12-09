using System.Text.Json;
using System.Text.RegularExpressions;
using Reparo.Api.Ai;
using Reparo.Api.Auth;
using Reparo.Api.Contracts;
using Reparo.Api.Data;
using Reparo.Api.Workflow;

namespace Reparo.Api.Endpoints;

public static partial class GatewayEndpoints
{
    public const int MaxQuestionChars = 1000;
    public const int MaxBodyBytes = 16 * 1024;

    [GeneratedRegex("^[A-Z]{2,5}-[0-9]{3}$")]
    private static partial Regex AssetPattern();

    private static readonly JsonSerializerOptions Web = new(JsonSerializerDefaults.Web);

    public static void MapGatewayEndpoints(this WebApplication app)
    {
        var api = app.MapGroup("/api");

        api.MapGet("/health", () => TypedResults.Ok(new HealthResponse("ok")))
            .AllowAnonymous().WithName("Health").WithTags("Sistema");

        api.MapPost("/session", CreateSession)
            .AllowAnonymous().RequireRateLimiting("session")
            .Accepts<SessionRequest>("application/json")
            .Produces<SessionResponse>().ProducesProblem(400).ProducesProblem(401).ProducesProblem(429)
            .WithName("CreateSession").WithTags("Sessão");

        api.MapPost("/requests", CreateRequest)
            .Accepts<CreateRequestBody>("application/json")
            .Produces<RequestDto>(201).Produces<RequestDto>(200)
            .ProducesValidationProblem().ProducesProblem(409)
            .WithName("CreateRequest").WithTags("Atendimentos")
            .WithDescription("Header Idempotency-Key (UUID) obrigatório. 201 = novo; 200 = repetição idempotente (header Idempotent-Replayed); 409 = chave com corpo diferente ou em processamento. O estado (answered/escalated/failed) é independente do status HTTP.");

        api.MapGet("/requests", async (RequestStore store) => Results.Ok(await store.ListAsync(200)))
            .Produces<IReadOnlyList<RequestDto>>().WithName("ListRequests").WithTags("Atendimentos");

        api.MapGet("/requests/{id}", async (string id, RequestStore store) =>
                await store.GetAsync(id) is { } dto ? Results.Ok(dto) : Results.Problem(statusCode: 404, title: "Atendimento não encontrado."))
            .Produces<RequestDto>().ProducesProblem(404).WithName("GetRequest").WithTags("Atendimentos");

        api.MapGet("/catalog", async (AiClient ai, HttpContext ctx) =>
            {
                var r = await ai.CatalogAsync(ctx.RequestAborted);
                return r.Kind switch
                {
                    AiCallKind.Ok => Results.Ok(r.Value),
                    AiCallKind.Unavailable => Results.Problem(statusCode: 503, title: "Serviço de IA indisponível.",
                        detail: $"Catálogo indisponível após {r.Attempts} tentativa(s)."),
                    _ => Results.Problem(statusCode: 502, title: "Resposta inválida do serviço de IA."),
                };
            })
            .Produces<IReadOnlyList<SourceDto>>().ProducesProblem(502).ProducesProblem(503)
            .WithName("ListCatalog").WithTags("Catálogo");
    }

    private static async Task<IResult> CreateSession(HttpRequest http, TokenService tokens, ILoggerFactory lf)
    {
        var log = lf.CreateLogger("Reparo.Session");
        var (body, error) = await ReadJsonAsync<SessionRequest>(http);
        if (error is not null) return error;
        if (string.IsNullOrWhiteSpace(body?.Passcode))
            return Results.ValidationProblem(new Dictionary<string, string[]> { ["passcode"] = ["Informe o passe de demonstração."] });

        if (!tokens.PasscodeMatches(body.Passcode))
        {
            log.LogWarning("Session rejected: passcode mismatch.");
            return Results.Problem(statusCode: 401, title: "Passe inválido.");
        }
        var (token, expires) = tokens.Issue();
        log.LogInformation("Session issued, expires at {ExpiresAt:o}.", expires);
        return Results.Ok(new SessionResponse(token, expires));
    }

    private static async Task<IResult> CreateRequest(HttpContext ctx, RequestService service)
    {
        var errors = new Dictionary<string, string[]>();
        var rawKey = ctx.Request.Headers["Idempotency-Key"].ToString();
        if (!Guid.TryParseExact(rawKey.Trim(), "D", out var key))
            errors["Idempotency-Key"] = ["Header Idempotency-Key obrigatório no formato UUID."];

        var (body, jsonError) = await ReadJsonAsync<CreateRequestBody>(ctx.Request);
        if (jsonError is not null && errors.Count == 0) return jsonError;

        var question = body?.Question?.Trim() ?? "";
        var asset = body?.Asset?.Trim().ToUpperInvariant() ?? "";
        if (jsonError is null)
        {
            if (question.Length < 3) errors["question"] = ["Informe a pergunta (mínimo 3 caracteres)."];
            else if (question.Length > MaxQuestionChars) errors["question"] = [$"Pergunta excede {MaxQuestionChars} caracteres."];
            if (!AssetPattern().IsMatch(asset)) errors["asset"] = ["Equipamento no formato XX-000 (ex.: CX-003)."];
        }
        else errors["body"] = ["Corpo JSON inválido."];

        if (errors.Count > 0) return Results.ValidationProblem(errors);

        var result = await service.SubmitAsync(key.ToString("D"), question, asset);
        switch (result.Kind)
        {
            case SubmitKind.Created:
                return Results.Created($"/api/requests/{result.Request!.Id}", result.Request);
            case SubmitKind.Replayed:
                ctx.Response.Headers["Idempotent-Replayed"] = "true";
                return Results.Ok(result.Request);
            case SubmitKind.InProgress:
                ctx.Response.Headers.RetryAfter = "2";
                return Results.Problem(statusCode: 409, title: "Atendimento com esta chave ainda em processamento.");
            default:
                return Results.Problem(statusCode: 409, title: "Idempotency-Key já usada com outro corpo.");
        }
    }

    private static async Task<(T? Value, IResult? Error)> ReadJsonAsync<T>(HttpRequest http) where T : class
    {
        if (http.ContentLength > MaxBodyBytes)
            return (null, Results.Problem(statusCode: 413, title: "Corpo muito grande."));
        try
        {
            using var limited = new MemoryStream();
            var buffer = new byte[8192];
            int read;
            while ((read = await http.Body.ReadAsync(buffer)) > 0)
            {
                if (limited.Length + read > MaxBodyBytes)
                    return (null, Results.Problem(statusCode: 413, title: "Corpo muito grande."));
                limited.Write(buffer, 0, read);
            }
            limited.Position = 0;
            var value = await JsonSerializer.DeserializeAsync<T>(limited, Web);
            return value is null
                ? (null, Results.ValidationProblem(new Dictionary<string, string[]> { ["body"] = ["Corpo JSON obrigatório."] }))
                : (value, null);
        }
        catch (JsonException)
        {
            return (null, Results.ValidationProblem(new Dictionary<string, string[]> { ["body"] = ["Corpo JSON inválido."] }));
        }
    }
}
