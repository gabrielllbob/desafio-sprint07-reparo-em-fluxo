using System.Net.Http.Json;
using System.Text.Json;

namespace Reparo.Api.Tests.Infrastructure;

/// <summary>Per-test harness: fresh loopback AI double + fresh gateway with its own SQLite file.</summary>
public abstract class GatewayTestBase : IAsyncLifetime
{
    protected FakeAiServer Ai = null!;
    protected GatewayFactory Gateway = null!;

    protected virtual Dictionary<string, string?>? Overrides => null;

    public virtual async Task InitializeAsync()
    {
        Ai = await FakeAiServer.StartAsync();
        Gateway = new GatewayFactory(Ai.BaseUrl, overrides: Overrides);
    }

    public virtual async Task DisposeAsync()
    {
        await Gateway.DisposeAsync();
        await Ai.DisposeAsync();
        TryDelete(Gateway.DbPath);
    }

    protected static void TryDelete(string dbPath)
    {
        foreach (var p in new[] { dbPath, dbPath + "-wal", dbPath + "-shm" })
            try { File.Delete(p); } catch (IOException) { }
    }

    protected static HttpRequestMessage NewRequest(object body, string? key)
    {
        var msg = new HttpRequestMessage(HttpMethod.Post, "/api/requests") { Content = JsonContent.Create(body) };
        if (key is not null) msg.Headers.Add("Idempotency-Key", key);
        return msg;
    }

    protected static async Task<JsonElement> Json(HttpResponseMessage res) => await res.Content.ReadFromJsonAsync<JsonElement>();

    protected static string[] EventTypes(JsonElement item)
        => item.GetProperty("events").EnumerateArray().Select(e => e.GetProperty("type").GetString()!).ToArray();
}
