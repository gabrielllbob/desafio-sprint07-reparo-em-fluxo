using System.Globalization;
using System.Text.Json;
using Microsoft.Data.Sqlite;
using Reparo.Api.Contracts;

namespace Reparo.Api.Data;

public enum ClaimOutcome { Created, Resumed, Replay, Conflict, InProgress }

public enum TicketKind { Maintenance, Review }

public sealed record EventEntry(string Type, DateTimeOffset At);

/// <summary>Final result decided by the gateway policy. <see cref="Ticket"/> asks the store to open/reuse an internal record.</summary>
public sealed record Outcome(string Status, string? Answer, IReadOnlyList<SourceDto> Sources, string? Provider,
    TicketKind? Ticket, IReadOnlyList<EventEntry> Events);

public sealed record ClaimResult(ClaimOutcome Outcome, string RequestId, string? LeaseToken, RequestDto? Record);

/// <summary>
/// SQLite persistence for interactions, events and internal tickets. Every state change runs inside a
/// <c>BEGIN IMMEDIATE</c> transaction, so idempotency claims, ticket creation and finalization are atomic
/// and serialized across concurrent requests and process restarts (WAL + synchronous=FULL).
/// </summary>
public sealed class RequestStore(string dbPath, TimeProvider time)
{
    private const int SchemaVersion = 1;
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    private readonly string _connectionString = new SqliteConnectionStringBuilder
    {
        DataSource = dbPath,
        Mode = SqliteOpenMode.ReadWriteCreate,
        Pooling = true,
        DefaultTimeout = 30,
    }.ToString();

    public string DbPath => dbPath;

    public void Initialize()
    {
        var dir = Path.GetDirectoryName(dbPath);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        using var c = Open();
        Exec(c, "PRAGMA journal_mode=WAL;");
        Exec(c, """
            CREATE TABLE IF NOT EXISTS requests (
                id              TEXT PRIMARY KEY,
                idempotency_key TEXT NOT NULL UNIQUE,
                body_hash       TEXT NOT NULL,
                question        TEXT NOT NULL,
                asset           TEXT NOT NULL,
                status          TEXT NOT NULL CHECK (status IN ('pending','answered','escalated','failed')),
                answer          TEXT,
                sources_json    TEXT NOT NULL DEFAULT '[]',
                ticket_id       TEXT,
                provider        TEXT,
                lease_token     TEXT,
                lease_until     TEXT,
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_requests_created ON requests (created_at);
            CREATE TABLE IF NOT EXISTS request_events (
                seq        INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL REFERENCES requests (id),
                type       TEXT NOT NULL,
                at         TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS ix_events_request ON request_events (request_id, seq);
            CREATE TABLE IF NOT EXISTS tickets (
                seq               INTEGER PRIMARY KEY AUTOINCREMENT,
                id                TEXT UNIQUE,
                kind              TEXT NOT NULL CHECK (kind IN ('maintenance','review')),
                asset             TEXT NOT NULL,
                status            TEXT NOT NULL DEFAULT 'open',
                origin_request_id TEXT NOT NULL REFERENCES requests (id),
                created_at        TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS ux_tickets_open_maintenance
                ON tickets (asset) WHERE status = 'open' AND kind = 'maintenance';
            """);
        Exec(c, $"PRAGMA user_version={SchemaVersion};");
    }

    public async Task<ClaimResult> ClaimAsync(string key, string bodyHash, string question, string asset, TimeSpan lease)
    {
        await using var c = Open();
        await using var tx = c.BeginTransaction(deferred: false); // BEGIN IMMEDIATE
        var now = time.GetUtcNow();

        string? id = null, hash = null, status = null, leaseUntil = null;
        await using (var q = Cmd(c, tx, "SELECT id, body_hash, status, lease_until FROM requests WHERE idempotency_key = $k", ("$k", key)))
        await using (var r = await q.ExecuteReaderAsync())
        {
            if (await r.ReadAsync())
            {
                id = r.GetString(0); hash = r.GetString(1); status = r.GetString(2);
                leaseUntil = r.IsDBNull(3) ? null : r.GetString(3);
            }
        }

        if (id is null)
        {
            id = Guid.NewGuid().ToString();
            var token = Guid.NewGuid().ToString("N");
            await using (var ins = Cmd(c, tx, """
                INSERT INTO requests (id, idempotency_key, body_hash, question, asset, status, lease_token, lease_until, created_at, updated_at)
                VALUES ($id, $k, $h, $q, $a, 'pending', $lt, $lu, $now, $now)
                """, ("$id", id), ("$k", key), ("$h", bodyHash), ("$q", question), ("$a", asset),
                ("$lt", token), ("$lu", Ts(now + lease)), ("$now", Ts(now))))
                await ins.ExecuteNonQueryAsync();
            await AddEventAsync(c, tx, id, "received", now);
            await tx.CommitAsync();
            return new(ClaimOutcome.Created, id, token, null);
        }

        if (!string.Equals(hash, bodyHash, StringComparison.Ordinal))
            return new(ClaimOutcome.Conflict, id, null, null);

        if (status != "pending")
            return new(ClaimOutcome.Replay, id, null, await ReadAsync(c, tx, id));

        if (leaseUntil is not null && ParseTs(leaseUntil) > now)
            return new(ClaimOutcome.InProgress, id, null, null);

        // Lease expired: previous worker presumed dead (crash/restart). Take over with a new lease token.
        var newToken = Guid.NewGuid().ToString("N");
        await using (var upd = Cmd(c, tx, "UPDATE requests SET lease_token = $lt, lease_until = $lu, updated_at = $now WHERE id = $id",
            ("$lt", newToken), ("$lu", Ts(now + lease)), ("$now", Ts(now)), ("$id", id)))
            await upd.ExecuteNonQueryAsync();
        await AddEventAsync(c, tx, id, "resumed", now);
        await tx.CommitAsync();
        return new(ClaimOutcome.Resumed, id, newToken, null);
    }

    /// <summary>Atomically writes the outcome, its events and the internal ticket. Returns null if the lease was lost.</summary>
    public async Task<RequestDto?> FinalizeAsync(string requestId, string leaseToken, Outcome outcome)
    {
        await using var c = Open();
        await using var tx = c.BeginTransaction(deferred: false);
        var now = time.GetUtcNow();

        string? asset;
        await using (var check = Cmd(c, tx, "SELECT asset FROM requests WHERE id = $id AND status = 'pending' AND lease_token = $lt",
                         ("$id", requestId), ("$lt", leaseToken)))
            asset = await check.ExecuteScalarAsync() as string;
        if (asset is null) return null;

        foreach (var e in outcome.Events) await AddEventAsync(c, tx, requestId, e.Type, e.At);

        string? ticketId = null;
        if (outcome.Ticket is { } kind)
        {
            if (kind == TicketKind.Maintenance)
                ticketId = await FindOpenTicketAsync(c, tx, asset, kind);
            if (ticketId is null)
            {
                ticketId = await CreateTicketAsync(c, tx, kind, asset, requestId, now);
                await AddEventAsync(c, tx, requestId, "ticket_created", now);
            }
            else
            {
                await AddEventAsync(c, tx, requestId, "ticket_reused", now);
            }
        }

        await using (var upd = Cmd(c, tx, """
            UPDATE requests SET status = $s, answer = $ans, sources_json = $src, ticket_id = $t, provider = $p,
                   lease_token = NULL, lease_until = NULL, updated_at = $now
            WHERE id = $id
            """, ("$s", outcome.Status), ("$ans", outcome.Answer), ("$src", JsonSerializer.Serialize(outcome.Sources, Json)),
            ("$t", ticketId), ("$p", outcome.Provider), ("$now", Ts(now)), ("$id", requestId)))
            await upd.ExecuteNonQueryAsync();

        var dto = await ReadAsync(c, tx, requestId);
        await tx.CommitAsync();
        return dto;
    }

    public async Task<string?> FindOpenTicketAsync(string asset, TicketKind kind)
    {
        await using var c = Open();
        return await FindOpenTicketAsync(c, null, asset, kind);
    }

    public async Task<RequestDto?> GetAsync(string id)
    {
        await using var c = Open();
        return await ReadAsync(c, null, id);
    }

    public async Task<IReadOnlyList<RequestDto>> ListAsync(int limit)
    {
        await using var c = Open();
        var ids = new List<string>();
        await using (var q = Cmd(c, null, "SELECT id FROM requests ORDER BY created_at DESC, rowid DESC LIMIT $n", ("$n", limit)))
        await using (var r = await q.ExecuteReaderAsync())
            while (await r.ReadAsync()) ids.Add(r.GetString(0));
        var list = new List<RequestDto>(ids.Count);
        foreach (var id in ids) list.Add((await ReadAsync(c, null, id))!);
        return list;
    }

    // ---------- helpers ----------

    private SqliteConnection Open()
    {
        var c = new SqliteConnection(_connectionString);
        c.Open();
        Exec(c, "PRAGMA busy_timeout=10000; PRAGMA foreign_keys=ON; PRAGMA synchronous=FULL;");
        return c;
    }

    private static async Task<string?> FindOpenTicketAsync(SqliteConnection c, SqliteTransaction? tx, string asset, TicketKind kind)
    {
        await using var q = Cmd(c, tx, "SELECT id FROM tickets WHERE asset = $a AND kind = $k AND status = 'open' ORDER BY seq LIMIT 1",
            ("$a", asset), ("$k", KindName(kind)));
        return await q.ExecuteScalarAsync() as string;
    }

    private static async Task<string> CreateTicketAsync(SqliteConnection c, SqliteTransaction tx, TicketKind kind, string asset, string requestId, DateTimeOffset now)
    {
        long seq;
        await using (var ins = Cmd(c, tx, "INSERT INTO tickets (kind, asset, origin_request_id, created_at) VALUES ($k, $a, $r, $now) RETURNING seq",
            ("$k", KindName(kind)), ("$a", asset), ("$r", requestId), ("$now", Ts(now))))
            seq = (long)(await ins.ExecuteScalarAsync())!;
        var id = (kind == TicketKind.Maintenance ? "MNT-" : "REV-") + seq.ToString("D6", CultureInfo.InvariantCulture);
        await using (var upd = Cmd(c, tx, "UPDATE tickets SET id = $id WHERE seq = $seq", ("$id", id), ("$seq", seq)))
            await upd.ExecuteNonQueryAsync();
        return id;
    }

    private static string KindName(TicketKind k) => k == TicketKind.Maintenance ? "maintenance" : "review";

    private static async Task<RequestDto?> ReadAsync(SqliteConnection c, SqliteTransaction? tx, string id)
    {
        RequestDto? dto;
        await using (var q = Cmd(c, tx, "SELECT id, question, asset, status, answer, sources_json, ticket_id, provider FROM requests WHERE id = $id", ("$id", id)))
        await using (var r = await q.ExecuteReaderAsync())
        {
            if (!await r.ReadAsync()) return null;
            dto = new RequestDto(r.GetString(0), r.GetString(1), r.GetString(2), r.GetString(3),
                r.IsDBNull(4) ? null : r.GetString(4),
                JsonSerializer.Deserialize<List<SourceDto>>(r.GetString(5), Json) ?? [],
                r.IsDBNull(6) ? null : r.GetString(6),
                [],
                r.IsDBNull(7) ? null : r.GetString(7));
        }
        var events = new List<EventDto>();
        await using (var q = Cmd(c, tx, "SELECT type, at FROM request_events WHERE request_id = $id ORDER BY seq", ("$id", id)))
        await using (var r = await q.ExecuteReaderAsync())
            while (await r.ReadAsync()) events.Add(new EventDto(r.GetString(0), ParseTs(r.GetString(1))));
        return dto with { Events = events };
    }

    private static async Task AddEventAsync(SqliteConnection c, SqliteTransaction tx, string id, string type, DateTimeOffset at)
    {
        await using var cmd = Cmd(c, tx, "INSERT INTO request_events (request_id, type, at) VALUES ($id, $t, $at)",
            ("$id", id), ("$t", type), ("$at", Ts(at)));
        await cmd.ExecuteNonQueryAsync();
    }

    private static SqliteCommand Cmd(SqliteConnection c, SqliteTransaction? tx, string sql, params (string Name, object? Value)[] ps)
    {
        var cmd = c.CreateCommand();
        cmd.Transaction = tx;
        cmd.CommandText = sql;
        foreach (var (n, v) in ps) cmd.Parameters.AddWithValue(n, v ?? DBNull.Value);
        return cmd;
    }

    private static void Exec(SqliteConnection c, string sql)
    {
        using var cmd = c.CreateCommand();
        cmd.CommandText = sql;
        cmd.ExecuteNonQuery();
    }

    private static string Ts(DateTimeOffset t) => t.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss.fffffff'Z'", CultureInfo.InvariantCulture);

    private static DateTimeOffset ParseTs(string s) => DateTimeOffset.Parse(s, CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal);
}
