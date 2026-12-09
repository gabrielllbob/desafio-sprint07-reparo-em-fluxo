using System.Collections.Concurrent;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Logging;

namespace Reparo.Api.Tests.Infrastructure;

public sealed class GatewayFactory : WebApplicationFactory<Program>
{
    public const string JwtKey = "test-jwt-key-with-at-least-32-bytes-0123456789";
    public const string Passcode = "demo-passcode-for-tests";

    public Dictionary<string, string?> Settings { get; }
    public ConcurrentQueue<string> LogLines { get; } = new();

    public GatewayFactory(string aiBaseUrl, string? dbPath = null, Dictionary<string, string?>? overrides = null)
    {
        DbPath = dbPath ?? TestPaths.NewDbPath();
        Settings = new()
        {
            ["REPARO_JWT_KEY"] = JwtKey,
            ["REPARO_DEMO_PASSCODE"] = Passcode,
            ["REPARO_INTERNAL_TOKEN"] = FakeAiServer.InternalToken,
            ["REPARO_AI_URL"] = aiBaseUrl,
            ["REPARO_DB_PATH"] = DbPath,
            ["REPARO_AI_TIMEOUT_SECONDS"] = "2",
            ["REPARO_AI_MAX_ATTEMPTS"] = "3",
            ["REPARO_AI_RETRY_DELAY_MS"] = "10",
        };
        if (overrides is not null)
            foreach (var (k, v) in overrides) Settings[k] = v;
    }

    public string DbPath { get; }

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.UseEnvironment("Production");
        foreach (var (k, v) in Settings)
            if (v is not null) builder.UseSetting(k, v);
        builder.ConfigureLogging(l =>
        {
            l.SetMinimumLevel(LogLevel.Trace);
            l.AddProvider(new CapturingLoggerProvider(LogLines));
        });
    }

    public async Task<HttpClient> CreateAuthenticatedClientAsync()
    {
        var client = CreateClient();
        var res = await client.PostAsJsonAsync("/api/session", new { passcode = Passcode });
        res.EnsureSuccessStatusCode();
        var token = (await res.Content.ReadFromJsonAsync<JsonElement>()).GetProperty("token").GetString();
        client.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", token);
        return client;
    }

    protected override void Dispose(bool disposing)
    {
        base.Dispose(disposing);
        SqliteConnection.ClearAllPools();
    }
}

public static class TestPaths
{
    public static string NewDbPath()
    {
        var dir = Path.Combine(AppContext.BaseDirectory, "qa-data");
        Directory.CreateDirectory(dir);
        return Path.Combine(dir, $"gateway-{Guid.NewGuid():N}.db");
    }
}

public sealed class CapturingLoggerProvider(ConcurrentQueue<string> sink) : ILoggerProvider
{
    public ILogger CreateLogger(string categoryName) => new CapturingLogger(categoryName, sink);
    public void Dispose() { }

    private sealed class CapturingLogger(string category, ConcurrentQueue<string> sink) : ILogger
    {
        public IDisposable? BeginScope<TState>(TState state) where TState : notnull => null;
        public bool IsEnabled(LogLevel logLevel) => true;
        public void Log<TState>(LogLevel logLevel, EventId eventId, TState state, Exception? exception, Func<TState, Exception?, string> formatter)
            => sink.Enqueue($"{logLevel} {category}: {formatter(state, exception)} {exception}");
    }
}
