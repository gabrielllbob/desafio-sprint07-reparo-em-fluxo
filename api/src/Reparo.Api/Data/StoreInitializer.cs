namespace Reparo.Api.Data;

/// <summary>Creates/migrates the SQLite schema at startup (after options validation).</summary>
public sealed class StoreInitializer(RequestStore store, ILogger<StoreInitializer> log) : IHostedService
{
    public Task StartAsync(CancellationToken cancellationToken)
    {
        store.Initialize();
        log.LogInformation("Gateway database ready at {DbFile}.", Path.GetFileName(store.DbPath));
        return Task.CompletedTask;
    }

    public Task StopAsync(CancellationToken cancellationToken) => Task.CompletedTask;
}
