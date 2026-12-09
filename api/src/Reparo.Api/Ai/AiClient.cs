using System.Net;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Microsoft.Extensions.Options;
using Reparo.Api.Configuration;
using Reparo.Api.Contracts;
using Reparo.Api.Data;

namespace Reparo.Api.Ai;

public enum AiCallKind { Ok, Unavailable, Rejected, Invalid, Error }

public sealed record AiAnswer(string Answer, IReadOnlyList<SourceDto> Sources, string Provider, bool NeedsReview, string ToolUsed);

public sealed record AiCallResult<T>(AiCallKind Kind, T? Value, int Attempts);

/// <summary>
/// Client for the loopback FastAPI service (the only outbound network target of the gateway).
/// Sends X-Internal-Token, retries only transient failures (HTTP 503, per-attempt timeout, connection error)
/// with a bounded number of attempts and exponential backoff. Only whitelisted response fields are read;
/// anything else the model returns (e.g. "status", "ticket_id") is ignored — the model has no write path.
/// </summary>
public sealed class AiClient(HttpClient http, IOptions<GatewayOptions> options, TimeProvider time, ILogger<AiClient> log)
{
    public const int MaxAnswerChars = 4000;
    public const int MaxSources = 8;
    public const int MaxSourceTextChars = 4000;

    private static readonly JsonSerializerOptions Wire = new() { PropertyNameCaseInsensitive = false };

    public async Task<AiCallResult<AiAnswer>> AnswerAsync(string question, string asset, string? existingTicket,
        ICollection<EventEntry> events, CancellationToken ct)
    {
        var payload = new AnswerRequestWire(question, asset, existingTicket);
        var (kind, body, attempts) = await SendAsync("answer",
            token => http.PostAsync("answer", Json(payload), token), events, ct);
        if (kind != AiCallKind.Ok) return new(kind, null, attempts);

        var parsed = ParseAnswer(body!);
        if (parsed is null)
        {
            log.LogWarning("AI answer response rejected: invalid shape.");
            return new(AiCallKind.Invalid, null, attempts);
        }
        return new(AiCallKind.Ok, parsed, attempts);
    }

    public async Task<AiCallResult<IReadOnlyList<SourceDto>>> CatalogAsync(CancellationToken ct)
    {
        var (kind, body, attempts) = await SendAsync("catalog", token => http.GetAsync("catalog", token), null, ct);
        if (kind != AiCallKind.Ok) return new(kind, null, attempts);
        try
        {
            var items = JsonSerializer.Deserialize<List<SourceWire>>(body!, Wire);
            var mapped = items?.Select(ToSource).ToList();
            if (mapped is null || mapped.Any(s => s is null))
            {
                log.LogWarning("AI catalog response rejected: invalid shape.");
                return new(AiCallKind.Invalid, null, attempts);
            }
            return new(AiCallKind.Ok, mapped!, attempts);
        }
        catch (JsonException)
        {
            log.LogWarning("AI catalog response rejected: invalid JSON.");
            return new(AiCallKind.Invalid, null, attempts);
        }
    }

    private async Task<(AiCallKind Kind, string? Body, int Attempts)> SendAsync(string operation,
        Func<CancellationToken, Task<HttpResponseMessage>> send, ICollection<EventEntry>? events, CancellationToken ct)
    {
        var o = options.Value;
        for (var attempt = 1; ; attempt++)
        {
            string reason;
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            cts.CancelAfter(TimeSpan.FromSeconds(o.AiTimeoutSeconds));
            try
            {
                using var res = await send(cts.Token);
                if (res.IsSuccessStatusCode)
                {
                    var body = await res.Content.ReadAsStringAsync(cts.Token);
                    log.LogInformation("AI {Operation} succeeded on attempt {Attempt}/{MaxAttempts}.", operation, attempt, o.AiMaxAttempts);
                    return (AiCallKind.Ok, body, attempt);
                }
                if (res.StatusCode is HttpStatusCode.Unauthorized or HttpStatusCode.Forbidden)
                {
                    log.LogError("AI {Operation} attempt {Attempt} rejected with HTTP {Status}: internal token mismatch; not retried.",
                        operation, attempt, (int)res.StatusCode);
                    return (AiCallKind.Rejected, null, attempt);
                }
                if (res.StatusCode != HttpStatusCode.ServiceUnavailable)
                {
                    log.LogError("AI {Operation} attempt {Attempt} failed with non-transient HTTP {Status}; not retried.",
                        operation, attempt, (int)res.StatusCode);
                    return (AiCallKind.Error, null, attempt);
                }
                reason = "http_503";
            }
            catch (OperationCanceledException) when (!ct.IsCancellationRequested)
            {
                reason = "timeout";
            }
            catch (HttpRequestException ex)
            {
                reason = "connection_error:" + (ex.HttpRequestError.ToString());
            }

            events?.Add(new EventEntry("ai_attempt_failed", time.GetUtcNow()));
            if (attempt >= o.AiMaxAttempts)
            {
                log.LogError("AI {Operation} attempt {Attempt}/{MaxAttempts} failed ({Reason}); giving up.", operation, attempt, o.AiMaxAttempts, reason);
                return (AiCallKind.Unavailable, null, attempt);
            }
            var delay = TimeSpan.FromMilliseconds(o.AiRetryDelayMs * Math.Pow(2, attempt - 1));
            log.LogWarning("AI {Operation} attempt {Attempt}/{MaxAttempts} failed ({Reason}); retrying in {DelayMs} ms.",
                operation, attempt, o.AiMaxAttempts, reason, (int)delay.TotalMilliseconds);
            await Task.Delay(delay, time, ct);
        }
    }

    private static StringContent Json<T>(T value)
        => new(JsonSerializer.Serialize(value, Wire), Encoding.UTF8, "application/json");

    internal static AiAnswer? ParseAnswer(string body)
    {
        try
        {
            var w = JsonSerializer.Deserialize<AnswerResponseWire>(body, Wire);
            if (w is null || string.IsNullOrWhiteSpace(w.Answer) || w.Sources is null) return null;
            var sources = w.Sources.Take(MaxSources).Select(ToSource).ToList();
            if (sources.Any(s => s is null)) return null;
            return new AiAnswer(
                Clean(w.Answer, MaxAnswerChars),
                sources!,
                Clean(string.IsNullOrWhiteSpace(w.Provider) ? "unknown" : w.Provider, 120),
                w.NeedsReview ?? true, // fail-safe: missing flag means human review
                ToolUsedLabel(w.ToolUsed));
        }
        catch (JsonException)
        {
            return null;
        }
    }

    /// <summary>ai/ sends a boolean; other providers may send the tool name. Informational only.</summary>
    private static string ToolUsedLabel(JsonElement? e) => e?.ValueKind switch
    {
        JsonValueKind.String => Clean(e.Value.GetString() ?? "none", 60),
        JsonValueKind.True => "used",
        _ => "none",
    };

    private static SourceDto? ToSource(SourceWire? s)
    {
        if (s is null || string.IsNullOrWhiteSpace(s.Id) || string.IsNullOrWhiteSpace(s.Title) || string.IsNullOrWhiteSpace(s.Version))
            return null;
        return new SourceDto(Clean(s.Id, 120), Clean(s.Title, 300), Clean(s.Version, 60),
            Clean(s.Text ?? "", MaxSourceTextChars), Clean(s.Team ?? "", 120));
    }

    /// <summary>Content is data: strip control characters (keep \n and \t) and bound the length. Never interpreted.</summary>
    internal static string Clean(string s, int max)
    {
        var sb = new StringBuilder(Math.Min(s.Length, max));
        foreach (var ch in s)
        {
            if (sb.Length >= max) break;
            if (!char.IsControl(ch) || ch is '\n' or '\t') sb.Append(ch);
        }
        return sb.ToString().Trim();
    }

    private sealed record AnswerRequestWire(
        [property: JsonPropertyName("question")] string Question,
        [property: JsonPropertyName("asset")] string Asset,
        [property: JsonPropertyName("existing_ticket")] string? ExistingTicket);

    private sealed record AnswerResponseWire(
        [property: JsonPropertyName("answer")] string? Answer,
        [property: JsonPropertyName("sources")] List<SourceWire?>? Sources,
        [property: JsonPropertyName("provider")] string? Provider,
        [property: JsonPropertyName("needs_review")] bool? NeedsReview,
        [property: JsonPropertyName("tool_used")] JsonElement? ToolUsed);

    private sealed record SourceWire(
        [property: JsonPropertyName("id")] string? Id,
        [property: JsonPropertyName("title")] string? Title,
        [property: JsonPropertyName("version")] string? Version,
        [property: JsonPropertyName("text")] string? Text,
        [property: JsonPropertyName("team")] string? Team);
}
