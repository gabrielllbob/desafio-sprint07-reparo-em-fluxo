using Microsoft.Data.Sqlite;
using Reparo.Api.Data;
using Reparo.Api.Tests.Infrastructure;

namespace Reparo.Api.Tests;

public sealed class ManualTime(DateTimeOffset start) : TimeProvider
{
    public DateTimeOffset Now { get; set; } = start;
    public override DateTimeOffset GetUtcNow() => Now;
}

public sealed class RequestStoreTests : IDisposable
{
    private readonly string _db = TestPaths.NewDbPath();
    private readonly ManualTime _time = new(new DateTimeOffset(2026, 12, 7, 12, 0, 0, TimeSpan.Zero));
    private static readonly TimeSpan Lease = TimeSpan.FromMinutes(2);

    private RequestStore NewStore()
    {
        var s = new RequestStore(_db, _time);
        s.Initialize();
        return s;
    }

    [Fact]
    public async Task Database_file_is_created_with_wal_journal()
    {
        NewStore();

        Assert.True(File.Exists(_db));
        await using var c = new SqliteConnection($"Data Source={_db}");
        await c.OpenAsync();
        var cmd = c.CreateCommand();
        cmd.CommandText = "PRAGMA journal_mode;";
        Assert.Equal("wal", (string)(await cmd.ExecuteScalarAsync())!);
    }

    [Fact]
    public async Task Pending_claim_blocks_until_lease_expires_then_can_be_resumed()
    {
        var store = NewStore();
        var first = await store.ClaimAsync("k1", "h1", "q", "CX-003", Lease);
        Assert.Equal(ClaimOutcome.Created, first.Outcome);

        var whilePending = await store.ClaimAsync("k1", "h1", "q", "CX-003", Lease);
        Assert.Equal(ClaimOutcome.InProgress, whilePending.Outcome);

        _time.Now += TimeSpan.FromMinutes(3); // original worker presumed dead (e.g. process crash)
        var resumed = await store.ClaimAsync("k1", "h1", "q", "CX-003", Lease);
        Assert.Equal(ClaimOutcome.Resumed, resumed.Outcome);
        Assert.Equal(first.RequestId, resumed.RequestId);
        Assert.NotEqual(first.LeaseToken, resumed.LeaseToken);

        // the stale worker can no longer write its result
        var stale = await store.FinalizeAsync(first.RequestId, first.LeaseToken!, Answered());
        Assert.Null(stale);

        var done = await store.FinalizeAsync(resumed.RequestId, resumed.LeaseToken!, Answered());
        Assert.Equal("answered", done!.Status);
        Assert.Contains("resumed", done.Events.Select(e => e.Type));

        var replay = await store.ClaimAsync("k1", "h1", "q", "CX-003", Lease);
        Assert.Equal(ClaimOutcome.Replay, replay.Outcome);
        Assert.Equal("answered", replay.Record!.Status);
    }

    [Fact]
    public async Task Conflict_is_reported_even_while_pending()
    {
        var store = NewStore();
        await store.ClaimAsync("k1", "h1", "q", "CX-003", Lease);

        var other = await store.ClaimAsync("k1", "h2", "q2", "CX-003", Lease);

        Assert.Equal(ClaimOutcome.Conflict, other.Outcome);
    }

    [Fact]
    public async Task Ticket_creation_is_atomic_with_request_finalization()
    {
        var store = NewStore();
        var a = await store.ClaimAsync("k1", "h1", "q", "CX-003", Lease);
        var b = await store.ClaimAsync("k2", "h2", "q", "CX-003", Lease);

        var ra = await store.FinalizeAsync(a.RequestId, a.LeaseToken!, Escalated(TicketKind.Maintenance));
        var rb = await store.FinalizeAsync(b.RequestId, b.LeaseToken!, Escalated(TicketKind.Maintenance));

        Assert.Equal("MNT-000001", ra!.TicketId);
        Assert.Equal("MNT-000001", rb!.TicketId);
        Assert.Equal("MNT-000001", await store.FindOpenTicketAsync("CX-003", TicketKind.Maintenance));
        Assert.Null(await store.FindOpenTicketAsync("CX-009", TicketKind.Maintenance));
        Assert.Null(await store.FindOpenTicketAsync("CX-003", TicketKind.Review));
    }

    [Fact]
    public async Task List_returns_newest_first()
    {
        var store = NewStore();
        var a = await store.ClaimAsync("k1", "h1", "q1", "CX-003", Lease);
        _time.Now += TimeSpan.FromSeconds(1);
        var b = await store.ClaimAsync("k2", "h2", "q2", "CX-003", Lease);

        var list = await store.ListAsync(100);

        Assert.Equal([b.RequestId, a.RequestId], list.Select(r => r.Id));
    }

    private Outcome Answered() => new("answered", "ok", [], "fake", null,
        [new EventEntry("ai_answered", _time.GetUtcNow()), new EventEntry("answered", _time.GetUtcNow())]);

    private Outcome Escalated(TicketKind kind) => new("escalated", "enc", [], "fake", kind,
        [new EventEntry("escalated", _time.GetUtcNow())]);

    public void Dispose()
    {
        SqliteConnection.ClearAllPools();
        foreach (var p in new[] { _db, _db + "-wal", _db + "-shm" })
            try { File.Delete(p); } catch (IOException) { }
    }
}
