using System.Net.Http.Headers;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Hosting.Server;
using Microsoft.AspNetCore.Hosting.Server.Features;
using Microsoft.Extensions.DependencyInjection;
using Xunit;

namespace SampleTests;

public class GraphTest
{
    [Fact]
    public async Task ProfileReadsMeUsingDelegatedUserRead()
    {
        var builder = WebApplication.CreateBuilder(new WebApplicationOptions { EnvironmentName = "Production" });
        builder.WebHost.UseUrls("http://127.0.0.1:0");
        await using var graph = builder.Build();
        graph.MapGet("/v1.0/me", (HttpContext http) =>
            http.Request.Headers.Authorization == "Bearer delegated-fixture"
                ? Results.Json(new { displayName = "Graph Fixture Person", userPrincipalName = "reader@offline.invalid" })
                : Results.Unauthorized());
        await graph.StartAsync();
        var baseUrl = graph.Services.GetRequiredService<IServer>().Features.Get<IServerAddressesFeature>()!.Addresses.Single();
        var auth = DelegatedHeader.For("user.read");
        using var sample = await SampleHost.Start<blazorserver_calls_MS_graph.Startup>(
            "WebApp-graph-user/Call-MSGraph/blazorserver-calls-MS-graph",
            services => services.AddSingleton(auth.Object), new() { ["DownstreamApi:BaseUrl"] = baseUrl + "/v1.0" });
        using var browser = new HttpClient { BaseAddress = sample.Address };
        browser.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", "browser-fixture");
        var profile = await browser.GetStringAsync("profile");
        Assert.Contains("Graph Fixture Person", profile);
        Assert.Contains("reader@offline.invalid", profile);
        auth.Verify();
    }
}
