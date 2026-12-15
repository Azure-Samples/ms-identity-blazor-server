using System.Security.Claims;
using System.Text.Encodings.Web;
using Microsoft.AspNetCore.Authentication;
using Microsoft.AspNetCore.DataProtection;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Hosting.Server;
using Microsoft.AspNetCore.Hosting.Server.Features;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;

namespace SampleTests;

internal sealed class SampleHost : IDisposable
{
    private readonly IHost host;
    internal Uri Address { get; }
    internal IServiceProvider Services => host.Services;
    private SampleHost(IHost host)
    {
        this.host = host;
        Address = new Uri(host.Services.GetRequiredService<IServer>().Features
            .Get<IServerAddressesFeature>()!.Addresses.Single());
    }

    internal static async Task<SampleHost> Start<TStartup>(string project,
        Action<IServiceCollection> services = null, Dictionary<string, string> settings = null)
        where TStartup : class
    {
        var root = new DirectoryInfo(AppContext.BaseDirectory);
        while (root != null && !Directory.Exists(Path.Combine(root.FullName, project)))
            root = root.Parent;
        var contentRoot = Path.Combine(root?.FullName ?? throw new DirectoryNotFoundException(project), project);
        var host = new HostBuilder().ConfigureWebHost(web => web
            .UseKestrel()
            .UseUrls("http://127.0.0.1:0")
            .UseContentRoot(contentRoot)
            .UseStaticWebAssets()
            .ConfigureAppConfiguration(config =>
            {
                config.SetBasePath(contentRoot).AddJsonFile("appsettings.json")
                    .AddInMemoryCollection(new Dictionary<string, string>
                    {
                        ["AzureAd:Instance"] = "https://identity.invalid/",
                        ["AzureAd:TenantId"] = "11111111-1111-1111-1111-111111111111",
                        ["AzureAd:ClientId"] = "22222222-2222-2222-2222-222222222222",
                        ["AzureAd:ClientSecret"] = "offline-placeholder",
                        ["AzureAdB2C:Instance"] = "https://identity.invalid/",
                        ["AzureAdB2C:Domain"] = "sample.invalid",
                        ["AzureAdB2C:ClientId"] = "22222222-2222-2222-2222-222222222222",
                        ["AzureAdB2C:ClientSecret"] = "offline-placeholder",
                    });
                if (settings != null) config.AddInMemoryCollection(settings);
            })
            .UseStartup<TStartup>()
            .ConfigureServices(collection =>
            {
                collection.AddDataProtection().UseEphemeralDataProtectionProvider();
                collection.AddAuthentication(options =>
                {
                    options.DefaultAuthenticateScheme = "Fixture";
                    options.DefaultChallengeScheme = "Fixture";
                    options.DefaultForbidScheme = "Fixture";
                }).AddScheme<AuthenticationSchemeOptions, FixtureIdentity>("Fixture", null);
                services?.Invoke(collection);
            })).Build();
        try { await host.StartAsync(); return new SampleHost(host); }
        catch { host.Dispose(); throw; }
    }

    public void Dispose() => host.Dispose();
}

// Only this test assembly knows the fixture identities. No production auth bypass.
internal sealed class FixtureIdentity : AuthenticationHandler<AuthenticationSchemeOptions>
{
    public FixtureIdentity(IOptionsMonitor<AuthenticationSchemeOptions> options, ILoggerFactory logger,
        UrlEncoder encoder, ISystemClock clock) : base(options, logger, encoder, clock) { }

    protected override Task<AuthenticateResult> HandleAuthenticateAsync()
    {
        var fixture = Request.Headers.Authorization.ToString();
        if (Request.Cookies["offline-browser"] == "reader") fixture = "Bearer browser-fixture";
        if (fixture != "Bearer browser-fixture" && fixture != "Bearer delegated-fixture" &&
            fixture != "Bearer unscoped-fixture" && fixture != "Bearer read-only-fixture")
            return Task.FromResult(AuthenticateResult.NoResult());
        // Distinct hub claim proves that assertions aren't reading prerendered identity.
        var oid = Request.Path.StartsWithSegments("/_blazor") ? "circuit-object-id" : "fixture-object-id";
        var claims = new List<Claim> { new("name", "Sample Reader"), new("oid", oid) };
        if (fixture == "Bearer delegated-fixture") claims.Add(new("scp", "ToDoList.Read ToDoList.ReadWrite"));
        if (fixture == "Bearer read-only-fixture") claims.Add(new("scp", "ToDoList.Read"));
        var principal = new ClaimsPrincipal(new ClaimsIdentity(claims, Scheme.Name, "name", "roles"));
        return Task.FromResult(AuthenticateResult.Success(new AuthenticationTicket(principal, Scheme.Name)));
    }
}
