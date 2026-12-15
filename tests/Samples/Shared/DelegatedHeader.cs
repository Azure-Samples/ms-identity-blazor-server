using System.Security.Claims;
using Microsoft.Identity.Abstractions;
using Moq;

namespace SampleTests;

internal static class DelegatedHeader
{
    // Mock only the token boundary. Production Graph/DownstreamApi clients
    // still choose the auth flow, scopes, URL, HTTP method and serialization.
    internal static Mock<IAuthorizationHeaderProvider> For(params string[] expectedScopes)
    {
        var mock = new Mock<IAuthorizationHeaderProvider>(MockBehavior.Strict);
        mock.Setup(x => x.CreateAuthorizationHeaderForUserAsync(
            It.Is<IEnumerable<string>>(s => s.SequenceEqual(expectedScopes, StringComparer.OrdinalIgnoreCase)),
            It.IsAny<AuthorizationHeaderProviderOptions>(), It.IsAny<ClaimsPrincipal>(), It.IsAny<CancellationToken>()))
            .ReturnsAsync("Bearer delegated-fixture").Verifiable();
        return mock;
    }
}
