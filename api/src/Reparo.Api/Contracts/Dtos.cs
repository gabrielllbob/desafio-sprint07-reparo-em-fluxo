namespace Reparo.Api.Contracts;

// Public DTOs are serialized with ASP.NET Core web defaults (camelCase).

public sealed record SessionRequest(string? Passcode);

public sealed record SessionResponse(string Token, DateTimeOffset ExpiresAt);

public sealed record HealthResponse(string Status);

public sealed record SourceDto(string Id, string Title, string Version, string Text, string Team);

public sealed record EventDto(string Type, DateTimeOffset At);

/// <summary>Atendimento. Status: pending (in flight), answered, escalated, failed.</summary>
public sealed record RequestDto(string Id, string Question, string Asset, string Status, string? Answer,
    IReadOnlyList<SourceDto> Sources, string? TicketId, IReadOnlyList<EventDto> Events, string? Provider);

public sealed record CreateRequestBody(string? Question, string? Asset);
