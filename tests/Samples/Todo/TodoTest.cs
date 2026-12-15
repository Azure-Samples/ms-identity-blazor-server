using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using Microsoft.Extensions.DependencyInjection;
using Xunit;

namespace SampleTests;

public class TodoTest
{
    [Fact]
    public async Task TodoPageReadsOwnedItemThroughDelegatedApi()
    {
        using var api = await SampleHost.Start<TodoListService.Startup>("WebApp-your-API/MyOrg/Service");
        using var http = new HttpClient { BaseAddress = api.Address };
        Assert.Equal(HttpStatusCode.Unauthorized, (await http.GetAsync("api/todolist")).StatusCode);
        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", "unscoped-fixture");
        Assert.Equal(HttpStatusCode.Forbidden, (await http.GetAsync("api/todolist")).StatusCode);
        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", "read-only-fixture");
        (await http.GetAsync("api/todolist")).EnsureSuccessStatusCode();
        Assert.Equal(HttpStatusCode.Forbidden,
            (await http.PostAsJsonAsync("api/todolist", new { title = "read-only" })).StatusCode);
        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", "delegated-fixture");
        var item = "Offline user task " + Guid.NewGuid().ToString("N");
        (await http.PostAsJsonAsync("api/todolist", new { title = item })).EnsureSuccessStatusCode();

        const string prefix = "api://[Enter_client_ID_service]/";
        var auth = DelegatedHeader.For(prefix + "ToDoList.Read", prefix + "ToDoList.ReadWrite");
        using var client = await SampleHost.Start<blazorserver_client.Startup>("WebApp-your-API/MyOrg/Client",
            services => services.AddSingleton(auth.Object), new() { ["TodoList:BaseUrl"] = api.Address.ToString() });
        http.DefaultRequestHeaders.Authorization = new AuthenticationHeaderValue("Bearer", "browser-fixture");
        var page = await http.GetStringAsync(new Uri(client.Address, "/todolist"));
        Assert.Contains(item, page);
        Assert.Contains("<td>Sample Reader</td>", page);
        auth.Verify();
    }
}
