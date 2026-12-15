# Blazor sample maintenance

Inventory baseline: upstream `main` at `8eb96afb6fed690073b01a3c5e13f16381816155`.
Inspected the [reference harness, publisher and pipeline](https://github.com/Azure-Samples/active-directory-aspnetcore-webapp-openidconnect-v2/tree/6d7240ee0aebf52c260a26e65c6d212d643468f1)
at `6d7240ee0aebf52c260a26e65c6d212d643468f1`. The original repository has six solutions,
ten projects, no committed package lockfiles, tests or agent definitions. Its `main`
push/PR .NET Core build and Actions-only Dependabot configuration remain in place.

## What is exercised

Run `dotnet build <solution> -c Release` for each solution below. All direct identity
packages are from nuget.org; `Web` below means `Microsoft.Identity.Web` and suffixes
specify additional members of that family. The six apps use ASP.NET Core; the two
shared Todo model libraries target netstandard2.0 and aren't independently runnable.
Build and mock checks require no tenant. .NET 6/7 are **end of support**, not current
supported production runtimes. Preserve the actual TFMs until an owner reviews migration.

| Sample (solution directory) | Direct identity dependencies at baseline | Runtime / platform | Behavior, resource and intended coverage |
|---|---|---|---|
| `WebApp-OIDC/MyOrg` | Web, .UI 2.6.1 | net7.0 / Windows | Build, synthetic circuit; live authenticated home and server-side menu click, single-tenant web app + user |
| `WebApp-graph-user/Call-MSGraph` | Web, .UI, .MicrosoftGraph 2.6.1 | net7.0 / Windows | Build, mocked delegated profile; live `/profile` must render Graph `/me` for the expected user, same web app + Graph User.Read |
| `WebApp-your-API/MyOrg` | Client Web, .UI, .DownstreamApi; API Web 2.7.0 | net7.0 / Windows | Build, mock delegated Todo; live `/todolist` creates, reads and deletes a unique test task, same web app/user + separate resource API |
| `WebApp-OIDC/B2C` | Web, .UI 2.6.1 | net7.0 / Windows | Build, synthetic authenticated circuit; live policy sign-in deferred pending separate B2C tenant, user flow and owner |
| `WebApp-your-API/B2C` | Client Web, .UI; API Web 2.6.1 | net7.0 / Windows | Build, anonymous API denial and synthetic client identity; live policy and API scopes require separate approved B2C resources |
| `WebApp-Connect-To-Azure-Sql-Database` | Web, .UI 2.6.1 | net6.0 / Windows | Build, offline delegated token binding on a closed SQL connection; actual query deferred unless owner supplies isolated database, Entra DB user and least-privilege access. SqlClient 4.0.0 is a data driver, not an update target |

Build all: `dotnet build buildAllSlns.proj`. [Sample CI](../.github/workflows/sample-ci.yml)
defines runner OS, per-scenario commands and result handling. Run the
[planner tests](../tools/maintenance/README.md) independently. Live tests run on
an ephemeral Windows agent. A green build, mocked identity or prerendered page
does **not** count as live sign-in.

## Update and publication

1. A maintainer manually dispatches [maintenance-update](../.github/workflows/maintenance-update.yml)
   on the protected default `main`. There are no candidate-controlled inputs,
   AI review, approval, auto-merge or repair loops. The [CLI](../tools/maintenance/README.md)
   collects public NuGet/release evidence; an unsupported TFM, unknown lock policy or missing
   evidence blocks. A runtime migration requires a separately reviewed policy, source
   evidence, sample/test/CI migration and retained coverage. Never lower the evidence
   bar or silently retarget to generate a test PR.
2. No changes or overlapping open PR files: skip. On a ready plan, the candidate job
   validates version-only edits and builds all solutions. The trusted publisher
   reconstructs the tree from the plan and compares its git tree ID to the built one.
   The publisher never installs, builds or runs candidate code. Base and open PR files
   are checked again after token creation, before push. A non-fast-forward push fails;
   investigate a leftover branch after a partial publication rather than forcing it.
3. Repository owner: independently verify the **selected repository** installation of
   `id4s-sample-maintenance-automation` in GitHub App settings. Configure protected
   `maintenance-publisher` environment with `MAINTENANCE_APP_CLIENT_ID` (variable)
   and `MAINTENANCE_APP_PRIVATE_KEY` (secret) from approved storage; restrict to
   `main` and require publisher-owner review. Limit installation permissions to
   contents and PR write, metadata read. No PAT fallback. The short-lived installation
   token is used only for the current-repo push/PR and action-managed revocation.
   App-authored PRs trigger normal PR Actions without explicit dispatch.

## Idempotent live-lab checklist (owner-operated)

Do not run the legacy sample creation/cleanup scripts against a shared tenant: they
create credentials, modify local configuration and do not implement this reuse policy.
Record tenant, resource IDs, owner, approval, expiry and whether **created or reused**
in the lab owner's inventory (not secrets in Git). On every rerun, resolve by the
recorded ID and compare desired settings; stop on ambiguous name, mismatched tenant,
ownership or unexpected grants. Request owner approval before creating or modifying
anything. No tenant-policy changes, admin consent or paid resources are part of CI.

| Owner | Required state (reuse first; create only if separately approved) |
|---|---|
| Entra lab owner | Isolated single-tenant confidential web registration. Web redirect `https://localhost:5001/signin-oidc`, sign-out callback `https://localhost:5001/signout-oidc` as applicable. No wildcard redirects, implicit access tokens or public-client flows. Use the same ID only for the three sequential MyOrg cases in this boundary. |
| API owner | Separate single-tenant resource registration, v2 tokens, URI `api://<api-id>`, delegated `ToDoList.Read` and `ToDoList.ReadWrite`. Assign these delegated permissions and Microsoft Graph delegated `User.Read` to the web client. No app-only roles or application grants. Legacy provisioning's `access_as_user` is not a substitute. Have the lab user consent only where policy permits; otherwise stop for the owner. |
| User/credential custodian | Dedicated non-admin test user with a known UPN and no production data. The browser starts without cookies and uses the normal interactive sign-in form at `login.microsoftonline.com`. If MFA, federation, consent, or CA requires additional interaction, the unattended leg is blocked. Do not copy browser sessions, relax policies or automate approval prompts. |
| Vault owner | Use an existing isolated Key Vault. Supply `lab-tenant`, `lab-web`, `lab-api`, `lab-web-secret`, `lab-upn`, and `lab-password`. Restrict get/list to the exact lab vault for a workload-federated Azure Pipelines service connection `blazor-maintenance-lab`. Never authorize all pipelines. Set expirations, rotate the test user's password and web credential, revoke sessions and update the vault in place. |
| DevOps owner | Connect this repository via Azure Pipelines GitHub App read access. Create a manual pipeline from [azure-pipelines-live.yml](../build/azure-pipelines-live.yml) at protected `main`; set non-secret `labVaultName`. Restrict edits, queue permissions, service connection and environment `blazor-maintenance-live` to the intended pipeline. Set branch-control checks on **both** resources, require protected `refs/heads/main`, deny unknown protection, require independent approval, disallow self-approval. Inspect PR diff, exact SHA, dependencies and run source revision **before** approval: code running after approval can access lab credentials. Never approve arbitrary fork PRs. |
| GitHub/DevOps owners | Create protected GitHub environment `blazor-live-dispatch` (`main` only, human approval). Configure `LIVE_DISPATCH_CLIENT_ID`, `LIVE_DISPATCH_TENANT_ID`, `LIVE_ADO_ORG` (slug), `LIVE_ADO_PROJECT_ID` (GUID), `LIVE_ADO_PIPELINE_ID`. Trust only the OIDC subject for **this repo/environment**. Add this principal to the DevOps project with queue/view rights only for this pipeline; no vault, subscription or repo write. |

Dispatch [reviewed-live](../.github/workflows/reviewed-live.yml) from trusted `main`
with the generated same-repo PR number and its full SHA. It sets
`blazor/protected-live` pending on that SHA, queues the trusted YAML revision (not
PR YAML), awaits Azure's terminal result, then posts success or failure to the **same**
SHA, including on timeout or refusal. The pipeline independently verifies the live
PR head and author, builds the candidate, runs three browser scenarios and publishes
sanitized results. Never publish traces, stdout from sample processes, cookies,
screenshots or claims. Restrict results access/retention. A new head requires new
approval and a new run. On infrastructure interruption, treat missing/pending status
as incomplete, not success. Require the exact context in branch protection after
the integration owner demonstrates a success **and** a controlled terminal failure.

## Fork acceptance and evidence

Keep the implementation PR a **draft upstream**. Do not merge to test it. Fork owner
must separately review its exact head and install that reviewed revision on protected
fork `main`; record both SHAs (and any fork-only baseline changes). Only the explicit
`hossnrabbit/ms-identity-blazor-server` allowlist plus `MAINTENANCE_FORK_TEST=true`
enables fork dispatch. Target repo for push, PR and status is always the workflow's
own repository. Configure a separate fork-only App `hossnrabbit-blazor-maintenance-test`
and selected-repo installation, publisher secret, OIDC identities, lab and approvals;
**another key for the upstream App is not a fork-only credential**. Do not enable secrets
for fork PRs. Do not use personal credentials to impersonate an updater run.

1. Run the harness at a reviewed current-version baseline: record run URL, SHA and skip.
2. On fork `main` only, approve a compatible outdated baseline, then dispatch; verify
   source evidence, changed files, second PR entirely in fork, head SHA and App author.
   Re-dispatch before closing it: expect overlap/skip. If current releases no longer
   explicitly support these TFMs, record BLOCKED pending an approved migration.
3. On the generated PR, verify required nonzero functional results, expected live
   cases, and terminal commit status using `gh api repos/OWNER/REPO/commits/SHA/status`
   and `gh pr checks PR -R OWNER/REPO`. Record links and actual results in the upstream
   draft, including FAIL/BLOCKED/NOT RUN. Do not report the implementation PR as
   updater-generated evidence. Keep draft history for review; close only disposable
   test PRs and remove only branches/resources recorded as created for the test.
   Revoke test sessions, expire dedicated credentials, remove disposable grants and
   installations with owner approval; never delete shared resources.
