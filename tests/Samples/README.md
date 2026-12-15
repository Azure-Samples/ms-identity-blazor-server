# Offline sample tests

Each test project builds the scenario's own sample projects. They are separate to avoid unifying different Microsoft.Identity.Web versions or identically named B2C/MyOrg assemblies. Run on Windows with ASP.NET Core/.NET 7 for the web scenarios, .NET 6 for SQL, and Edge for the circuit tests:

```powershell
$env:SAMPLE_BROWSER_CHANNEL = 'msedge'
$env:DOTNET_ROLL_FORWARD = 'LatestPatch'
foreach ($scenario in 'MyOrg','Graph','Todo','B2C','B2CTodo','Sql') {
    dotnet test "tests/Samples/$scenario/$scenario.csproj" -c Release
    if ($LASTEXITCODE) { throw "$scenario failed" }
}
```

| Project | Expected offline evidence |
|---|---|
| MyOrg, B2C | Edge connects to the actual sample's Blazor hub. The claims table must show a claim issued **only** on the hub connection and the menu must respond to a circuit click. |
| Graph | `/profile` uses the real registered Graph client, requests a delegated `User.Read` header, sends it to the fixture's `/v1.0/me`, and displays the returned profile. |
| Todo | The actual API refuses unauthenticated, unscoped, and read-only writes. An authorized write seeds the ephemeral store; `/todolist` renders the item fetched through the registered delegated downstream client. |
| B2CTodo | The API rejects anonymous access; the B2C client renders the fixture user's landing page. This does not exercise a live user flow. |
| Sql | The sample's SQL connection factory selects the configured database and assigns the delegated access token; the connection is never opened. |

All hosts bind to loopback; identity and token fixtures are test-only. No tenant, consent, SQL provision, real sign-in, or external credentials are involved. The PR workflow pins an SDK per scenario, disallows runtime major roll-forward, and publishes only result names/counts/outcomes/timings and build status, not raw diagnostic logs or browser state.
