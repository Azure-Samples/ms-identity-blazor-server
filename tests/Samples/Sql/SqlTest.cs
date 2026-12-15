using System.Data;
using Microsoft.Extensions.Configuration;
using ms_identity_dotnet_blazor_azure_sql.Database;
using Xunit;

namespace SampleTests;

public class SqlTest
{
    [Fact]
    public void SqlConnectionUsesDelegatedTokenWithoutConnecting()
    {
        var config = new ConfigurationBuilder().AddInMemoryCollection(new Dictionary<string, string>
        {
            ["ConnectionStrings:SqlDbContext"] = "Server=127.0.0.1;Database=offline"
        }).Build();
        using var connection = new SqlDatabaseService(config).GetSqlConnection("fixture-user-token");
        Assert.Equal("offline", connection.Database);
        Assert.Equal("fixture-user-token", connection.AccessToken);
        Assert.Equal(ConnectionState.Closed, connection.State);
    }
}
