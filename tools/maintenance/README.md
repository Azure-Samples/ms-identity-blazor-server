# Dependency maintenance CLI

Run from the root of a clean checkout of the trusted default branch (Python 3.9+
and Git). Supply a path **outside the checkout** for the plan.

```
python tools/maintenance/harness.py plan --repo OWNER/REPO --base BRANCH --out PLAN.json
python tools/maintenance/harness.py apply --plan PLAN.json
python tools/maintenance/harness.py validate --plan PLAN.json
python tools/maintenance/harness.py recheck --repo OWNER/REPO --base BRANCH --plan PLAN.json
```

`plan` writes JSON (`status`, `reason`, and for successful discovery `base_sha`,
`changes[].path` and `evidence`). Stdout is `ready`, `skip` or `blocked`. Skip
and ready return 0; blocked returns 1. Only a **ready** result may advance.
`apply` needs a clean base; `validate` needs the exact **unstaged** candidate
on that same HEAD. Keep artifacts outside the checkout. `recheck` compares a
fresh remote-base, package, release and open-PR plan to the ready plan; run it
at the trusted base immediately before publication. Failures are nonzero.
These commands never push, run builds, or read authentication tokens.

The policy groups the directly referenced Microsoft.Identity.Web family across
the inventoried projects. It uses nuget.org's version index and listed registration
leaves; the nuspec must identify AzureAD/microsoft-identity-web and the exact commit
of a published, stable GitHub release. An explicit dependency group for each
changed project's TFM is required; netstandard fallback alone cannot establish
continued support. New packages, restore/lock inputs and runtime migrations need
manual review, not automatic changes. Rate-limited or unavailable APIs block.

Run offline checks with `python -m unittest discover -s tools/maintenance`.
