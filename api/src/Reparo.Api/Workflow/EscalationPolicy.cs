using Reparo.Api.Ai;
using Reparo.Api.Data;

namespace Reparo.Api.Workflow;

/// <summary>
/// Fixed, gateway-owned routing rules. The model only supplies data (answer, sources, needs_review);
/// every write (state, internal ticket) is decided here and executed by the store.
/// <list type="number">
/// <item>AI unavailable / rejected / invalid / error → <c>failed</c>, no ticket, no generated guidance.</item>
/// <item>No catalog source → <c>escalated</c> to human review (REV ticket); the model text is discarded.</item>
/// <item><c>needs_review</c> (or flag missing) → <c>escalated</c> to maintenance (MNT ticket, reused per asset).</item>
/// <item>Otherwise → <c>answered</c> with cited sources.</item>
/// </list>
/// </summary>
public static class EscalationPolicy
{
    public const string NoSourceAnswer =
        "Não há procedimento aprovado no catálogo para esta pergunta. O atendimento foi encaminhado para revisão humana; nenhuma orientação foi gerada.";

    public const string FailedAnswer =
        "Não foi possível obter resposta do serviço de IA. Nenhuma orientação foi gerada; tente novamente mais tarde.";

    public static Outcome Decide(AiCallResult<AiAnswer> ai, List<EventEntry> events, DateTimeOffset now)
    {
        if (ai.Kind != AiCallKind.Ok || ai.Value is null)
        {
            events.Add(new EventEntry(ai.Kind switch
            {
                AiCallKind.Unavailable => "ai_unavailable",
                AiCallKind.Rejected => "ai_rejected",
                AiCallKind.Invalid => "ai_invalid_response",
                _ => "ai_error",
            }, now));
            events.Add(new EventEntry("failed", now));
            return new Outcome("failed", FailedAnswer, [], "none", null, events);
        }

        var a = ai.Value;
        events.Add(new EventEntry("ai_answered", now));

        if (a.Sources.Count == 0)
        {
            events.Add(new EventEntry("escalated", now));
            return new Outcome("escalated", NoSourceAnswer, [], a.Provider, TicketKind.Review, events);
        }

        if (a.NeedsReview)
        {
            events.Add(new EventEntry("escalated", now));
            return new Outcome("escalated", a.Answer, a.Sources, a.Provider, TicketKind.Maintenance, events);
        }

        events.Add(new EventEntry("answered", now));
        return new Outcome("answered", a.Answer, a.Sources, a.Provider, null, events);
    }
}
