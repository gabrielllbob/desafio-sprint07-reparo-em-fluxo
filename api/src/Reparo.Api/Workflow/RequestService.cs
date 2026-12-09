using System.Security.Cryptography;
using System.Text;
using Microsoft.Extensions.Options;
using Reparo.Api.Ai;
using Reparo.Api.Configuration;
using Reparo.Api.Contracts;
using Reparo.Api.Data;

namespace Reparo.Api.Workflow;

public enum SubmitKind { Created, Replayed, Conflict, InProgress }

public sealed record SubmitResult(SubmitKind Kind, RequestDto? Request);

public sealed class RequestService(RequestStore store, AiClient ai, IOptions<GatewayOptions> options,
    TimeProvider time, ILogger<RequestService> log, IHostApplicationLifetime lifetime)
{
    public static string BodyHash(string question, string asset)
        => Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(asset + "\n" + question)));

    public async Task<SubmitResult> SubmitAsync(string idempotencyKey, string question, string asset)
    {
        var lease = TimeSpan.FromSeconds(options.Value.PendingLeaseSeconds);
        var claim = await store.ClaimAsync(idempotencyKey, BodyHash(question, asset), question, asset, lease);
        switch (claim.Outcome)
        {
            case ClaimOutcome.Replay:
                log.LogInformation("Request {RequestId} replayed for an existing idempotency key.", claim.RequestId);
                return new(SubmitKind.Replayed, claim.Record);
            case ClaimOutcome.Conflict:
                log.LogWarning("Idempotency conflict: key reused with a different body (request {RequestId}).", claim.RequestId);
                return new(SubmitKind.Conflict, null);
            case ClaimOutcome.InProgress:
                log.LogInformation("Request {RequestId} is still being processed.", claim.RequestId);
                return new(SubmitKind.InProgress, null);
        }

        log.LogInformation("Request {RequestId} {Claim} for asset {Asset}.", claim.RequestId, claim.Outcome, asset);
        var existing = await store.FindOpenTicketAsync(asset, TicketKind.Maintenance);
        var events = new List<EventEntry>();
        // Not tied to the HTTP request: a client disconnect must not abandon a claimed interaction.
        var result = await ai.AnswerAsync(question, asset, existing, events, lifetime.ApplicationStopping);
        var outcome = EscalationPolicy.Decide(result, events, time.GetUtcNow());
        var saved = await store.FinalizeAsync(claim.RequestId, claim.LeaseToken!, outcome);
        if (saved is null)
        {
            log.LogWarning("Request {RequestId} lease lost before finalization; result discarded.", claim.RequestId);
            return new(SubmitKind.InProgress, null);
        }
        log.LogInformation("Request {RequestId} finished as {Status} after {Attempts} AI attempt(s); provider {Provider}; ticket {TicketId}.",
            saved.Id, saved.Status, result.Attempts, saved.Provider, saved.TicketId ?? "-");
        return new(SubmitKind.Created, saved);
    }
}
