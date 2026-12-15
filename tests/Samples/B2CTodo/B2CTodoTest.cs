using System.Net;
using Xunit;

namespace SampleTests;

public class B2CTodoTest
{
    [Fact]
    public async Task ApiRequiresSignInAndClientCanRenderAUser()
    {
        using var api = await SampleHost.Start<TodoListService.Startup>("WebApp-your-API/B2C/Service");
        using var browser = new HttpClient();
        Assert.Equal(HttpStatusCode.Unauthorized, (await browser.GetAsync(new Uri(api.Address, "api/todolist"))).StatusCode);
        using var client = await SampleHost.Start<blazorserver_client.Startup>("WebApp-your-API/B2C/Client");
        browser.DefaultRequestHeaders.Authorization = new("Bearer", "browser-fixture");
        Assert.Contains("Sample Reader", await browser.GetStringAsync(client.Address));
    }
}
