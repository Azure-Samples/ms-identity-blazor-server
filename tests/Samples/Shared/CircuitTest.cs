using Microsoft.Playwright;
using Xunit;
#if B2C
using Startup = blazorserver_B2C.Startup;
#else
using Startup = blazorserver_singleOrg.Startup;
#endif

namespace SampleTests;

public class CircuitTest
{
    [Fact]
    public async Task ConnectedCircuitDisplaysAuthenticatedClaims()
    {
#if B2C
        const string project = "WebApp-OIDC/B2C/blazorserver-B2C";
#else
        const string project = "WebApp-OIDC/MyOrg/blazorserver-singleOrg";
#endif
        using var sample = await SampleHost.Start<Startup>(project);
        using var playwright = await Playwright.CreateAsync();
        await using var browser = await playwright.Chromium.LaunchAsync(new()
        {
            Channel = Environment.GetEnvironmentVariable("SAMPLE_BROWSER_CHANNEL")
        });
        var page = await browser.NewPageAsync(new()
        {
            ViewportSize = new() { Width = 400, Height = 800 }
        });
        await page.Context.AddCookiesAsync(new[] { new Cookie
            { Name = "offline-browser", Value = "reader", Url = sample.Address.ToString() } });
        await page.GotoAsync(sample.Address.ToString());
        await Assertions.Expect(page.GetByRole(AriaRole.Row).Filter(new() { HasText = "circuit-object-id" }))
            .ToContainTextAsync("oid", new() { Timeout = 15000 });
        await page.Locator(".navbar-toggler").ClickAsync();
        await Assertions.Expect(page.GetByRole(AriaRole.Link, new() { Name = "Home" })).ToBeVisibleAsync();
        await Assertions.Expect(page.Locator("h4")).ToHaveTextAsync("Sample Reader has successfully signed-in");
    }
}
