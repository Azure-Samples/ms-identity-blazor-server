"""Fill the repository PR template; include only verified planning/build evidence."""
import json
import sys
from pathlib import Path

plan = json.loads(Path(sys.argv[1]).read_text())
changes = "\n".join(f"- `{c['path']}`: {c['package']} {c['old']} -> {c['new']}"
                    for c in plan["changes"])
sources = "\n".join(f"- [{p} nuspec]({e['nuspec']}) / [release]({e['release']})"
                    for p, e in plan["evidence"].items() if "release" in e)
body = Path(".github/PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
body = body.replace("* ...", changes, 1)
body = body.replace("[ ] Other... Please describe:", "[x] Other... Dependency maintenance")
body = body.replace("git clone [repo-address]\ncd [repo-name]\ngit checkout [branch-name]\nnpm install",
                    f"gh pr checkout <this-PR-number> --repo {plan['repo']}")
body = body.replace("<!-- Add steps to run the tests suite and/or manually test -->\n```\n```",
                    "<!-- Add steps to run the tests suite and/or manually test -->\n"
                    "```\ndotnet build buildAllSlns.proj  # passed in candidate job\n```")
body = body.replace("* ...", "* Check exact-head functional CI and separately approved live status.", 1)
print(body + f"\nBase: `{plan['base_sha']}`\n\n{sources}\n\nFunctional and live: NOT RUN by publisher.")
