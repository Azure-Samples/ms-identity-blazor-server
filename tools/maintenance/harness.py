"""Read-only public evidence collection and bounded identity dependency updates."""

import argparse
import gzip
import http.client
import io
import json
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zlib
from functools import lru_cache
from pathlib import Path, PurePosixPath


class Blocked(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


SRC = "AzureAD/microsoft-identity-web"
API = "https://api.github.com/repos/"
FEED = "https://api.nuget.org/v3-flatcontainer"
REG = "https://api.nuget.org/v3/registration5-gz-semver2"
MAX_EVIDENCE_BYTES = 12_000_000
PACKAGES = {"Microsoft.Identity.Web" + suffix for suffix in
            ("", ".UI", ".DownstreamApi", ".MicrosoftGraph")}
PROJECTS = {
    "WebApp-Connect-To-Azure-Sql-Database/Client/ms-identity-dotnet-blazor-azure-sql.csproj",
    "WebApp-OIDC/MyOrg/blazorserver-singleOrg/blazorserver-singleOrg.csproj",
    "WebApp-OIDC/B2C/blazorserver-B2C/blazorserver-B2C.csproj",
    "WebApp-graph-user/Call-MSGraph/blazorserver-calls-MS-graph/blazorserver-calls-MS-graph.csproj",
    *(f"WebApp-your-API/{tenant}/{part}/{name}.csproj" for tenant in ("MyOrg", "B2C")
      for part, name in (("Client", "blazorserver-client"), ("Service", "ToDoListService"),
                         ("ToDoListModel", "ToDoListModel"))),
}
SHA = re.compile(r"[0-9a-f]{40}\Z")
VERSION = re.compile(r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2,3}\Z", re.ASCII)
REF = re.compile(r'^([ \t]*<PackageReference Include="([^"]+)" Version=")([^"]+)(" */>[ \t]*\r?)$', re.M)


def ver(s):
    require(isinstance(s, str) and VERSION.fullmatch(s), "Expected literal stable NuGet version")
    values = tuple(map(int, s.split(".")))
    return values + (0,) * (4 - len(values))


def git(*args):
    p = subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    require(p.returncode == 0, "Git operation failed: " + args[0])
    return p.stdout


def paths(data):
    return [s.decode("utf8") for s in data.split(b"\0") if s]


def manifest(text):
    root = ET.fromstring(text)
    require(root.tag == "Project" and root.get("Sdk") in ("Microsoft.NET.Sdk.Web", "Microsoft.NET.Sdk"),
            "Unreviewed project SDK")
    tfms = root.findall("./PropertyGroup/TargetFramework")
    require(len(tfms) == 1 and tfms[0].text in ("net6.0", "net7.0", "netstandard2.0"),
            "Unreviewed target framework")
    require(all("Condition" not in elem.attrib and elem.tag not in
                ("Import", "Target", "TargetFrameworks", "RestoreSources", "RestoreAdditionalProjectSources",
                 "RestorePackagesWithLockFile", "NuGetLockFilePath", "ManagePackageVersionsCentrally")
                for elem in root.iter()), "Conditional or custom restore requires review")
    refs = root.findall("./ItemGroup/PackageReference")
    matches = list(REF.finditer(text))
    require(len(refs) == len(matches) == len(root.findall(".//PackageReference")),
            "Unrecognized direct package syntax")
    result = {}
    seen = set()
    for ref, match in zip(refs, matches):
        pkg, old = match.group(2, 3)
        require(ref.attrib == {"Include": pkg, "Version": old} and not len(ref) and pkg.lower() not in seen,
                "Ambiguous direct reference")
        seen.add(pkg.lower())
        if pkg in PACKAGES:
            ver(old)
            result[pkg] = old
        else:
            require(pkg == "Microsoft.Data.SqlClient", "Unreviewed direct package: " + pkg)
    return tfms[0].text, result


def inventory(base_sha):
    require(SHA.fullmatch(base_sha), "Invalid base commit")
    tree = paths(git("ls-tree", "-r", "--name-only", "-z", base_sha))
    sample_roots = {path.split("/")[0] for path in PROJECTS}
    actual = {p for p in tree if p.startswith("WebApp-") and p.lower().endswith(".csproj")}
    require(actual == PROJECTS, "Sample project inventory changed; review selection policy")
    for p in tree:
        name = PurePosixPath(p).name.lower()
        if "/" not in p or p.split("/")[0] in sample_roots:
            require(name not in ("nuget.config", "packages.lock.json", "packages.config") and
                    not name.endswith((".props", ".targets")), "Unreviewed feed/restore/lock input: " + p)
    return {p: git("show", base_sha + ":" + p).decode("utf-8-sig") for p in sorted(PROJECTS)}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise Blocked("Evidence endpoint redirected; review upstream identity")


class Public:
    def __init__(self):
        self.client = urllib.request.build_opener(NoRedirect())

    def get(self, url):
        req = urllib.request.Request(url, headers={"User-Agent": "blazor-sample-maintenance/1",
                                                   "Accept-Encoding": "gzip"})
        with self.client.open(req, timeout=30) as resp:
            encoding = resp.headers.get("Content-Encoding", "identity").strip().lower()
            require(encoding in ("gzip", "identity"), "Unsupported evidence content encoding")
            data = resp.read(MAX_EVIDENCE_BYTES + 1)
        require(len(data) <= MAX_EVIDENCE_BYTES, "Evidence exceeds size bound")
        if encoding == "gzip":
            try:
                with gzip.GzipFile(fileobj=io.BytesIO(data)) as decoded:
                    data = decoded.read(MAX_EVIDENCE_BYTES + 1)
            except (OSError, EOFError, zlib.error) as ex:
                raise Blocked("Invalid gzip evidence") from ex
            require(len(data) <= MAX_EVIDENCE_BYTES, "Decoded evidence exceeds size bound")
        return data

    def json(self, url):
        return json.loads(self.get(url))

    def latest(self, pkg):
        # Flat-container includes unlisted versions. Confirm listing via registration.
        versions = self.json(f"{FEED}/{pkg.lower()}/index.json")["versions"]
        require(isinstance(versions, list) and all(isinstance(v, str) for v in versions),
                "Invalid NuGet index")
        stable = []
        for v in versions:
            if "-" not in v:
                stable.append((ver(v), v))
        require(stable, "No stable release")
        for _, v in sorted(stable, reverse=True):
            leaf = self.json(f"{REG}/{pkg.lower()}/{v}.json")
            require(leaf["packageContent"].lower() ==
                    f"{FEED}/{pkg.lower()}/{v}/{pkg.lower()}.{v}.nupkg" and type(leaf["listed"]) is bool,
                    "Unverified NuGet registration")
            if leaf["listed"]:
                return v
        raise Blocked("No listed stable release")

    @lru_cache(maxsize=32)
    def release(self, version, commit):
        for tag in (version, "v" + version):
            url = f"{API}{SRC}/releases/tags/{tag}"
            try:
                r = self.json(url)
            except urllib.error.HTTPError as ex:
                if ex.code == 404:
                    continue
                raise
            require(r["tag_name"] == tag and r["draft"] is False and r["prerelease"] is False and
                    r["published_at"] and r["html_url"] == f"https://github.com/{SRC}/releases/tag/{tag}",
                    "Upstream release not published/stable")
            require(self.json(f"{API}{SRC}/commits/{tag}")["sha"] == commit,
                    "Package source commit differs from release tag")
            return r["html_url"]
        raise Blocked("Missing upstream release")

    def evidence(self, pkg, version):
        ident = pkg.lower()
        url = f"{FEED}/{ident}/{version}/{ident}.nuspec"
        root = ET.fromstring(self.get(url))
        for elem in root.iter():
            elem.tag = elem.tag.rsplit("}", 1)[-1]
        meta = root.find("./metadata")
        require(meta is not None and meta.findtext("id") == pkg and meta.findtext("version") == version,
                "Mismatched package identity")
        repo = meta.find("repository")
        source = f"https://github.com/{SRC}".lower()
        require(repo is not None and repo.get("type") == "git" and
                repo.get("url", "").lower().rstrip("/") in (source, source + ".git") and
                SHA.fullmatch(repo.get("commit", "")), "Missing verified package source")
        commit = repo.get("commit")
        groups = [g.get("targetFramework", "").lower() for g in meta.findall("./dependencies/group")]
        # Demand an explicit dependency group for this runtime. A netstandard fallback
        # or a successful restore does not establish upstream support for a dropped TFM.
        tfms = sorted({t for t in groups if re.fullmatch(r"net\d+\.\d+", t)})
        return {"version": version, "nuspec": url, "commit": commit,
                "release": self.release(version, commit), "frameworks": tfms}

    def remote_base(self, repo, base):
        url = API + repo
        r = self.json(url)
        require(r["full_name"].lower() == repo.lower() and r["default_branch"] == base,
                "Not the requested repository's default branch")
        sha = self.json(url + "/branches/" + urllib.parse.quote(base, safe=""))["commit"]["sha"]
        require(SHA.fullmatch(sha), "Invalid remote branch tip")
        return sha

    def pages(self, url, maximum):
        result = []
        for page in range(1, maximum // 100 + 2):
            sep = "&" if "?" in url else "?"
            batch = self.json(f"{url}{sep}per_page=100&page={page}")
            require(isinstance(batch, list) and len(batch) <= 100 and len(result) + len(batch) <= maximum,
                    "PR listing incomplete or exceeds bound")
            result.extend(batch)
            if len(batch) < 100:
                return result
        raise Blocked("Incomplete pagination")

    def overlap(self, repo, base, wanted):
        url = API + repo + "/pulls"
        prs = self.pages(url + "?state=open&base=" + urllib.parse.quote(base, safe=""), 1000)
        seen = set()
        for pr in prs:
            n = pr["number"]
            require(type(n) is int and n > 0 and n not in seen, "Invalid PR list")
            seen.add(n)
            one = url + f"/{n}"
            info = self.json(one)
            require(info["base"]["ref"] == base and info["base"]["repo"]["full_name"].lower() == repo.lower()
                    and info["state"] == "open" and info["head"]["sha"] == pr["head"]["sha"],
                    "PR changed during enumeration")
            require(0 <= info["changed_files"] <= 3000, "PR file count exceeds API limit")
            files = self.pages(one + "/files", 3000)
            require(len({f["filename"] for f in files}) == len(files) == info["changed_files"],
                    "Incomplete PR files")
            after = self.json(one)
            require(after["head"]["sha"] == info["head"]["sha"] and after["base"] == info["base"] and
                    after["state"] == "open", "PR changed while reading files")
            if any(wanted.intersection({f["filename"], f.get("previous_filename")}) for f in files):
                return n
        return None


def changes_for(texts, evidence):
    changes = []
    seen = set()
    for path, text in sorted(texts.items()):
        tfm, refs = manifest(text)
        for pkg, old in sorted(refs.items()):
            seen.add(pkg)
            ev = evidence[pkg]
            latest = ev["version"]
            require(ver(latest) >= ver(old), "Installed version newer than listed stable")
            if latest != old:
                require(ver(latest) > ver(old), "Ambiguous equivalent version")
                changes.append({"path": path, "package": pkg, "old": old, "new": latest, "framework": tfm})
    require(seen == set(evidence) and seen, "Package inventory mismatch")
    return changes


def compatible(changes, evidence):
    for c in changes:
        pkg, new = c["package"], c["new"]
        ev = evidence[pkg]
        require(ev["version"] == new and SHA.fullmatch(ev["commit"]) and ev["nuspec"] ==
                f"{FEED}/{pkg.lower()}/{new}/{pkg.lower()}.nuspec" and ev["release"] in
                (f"https://github.com/{SRC}/releases/tag/{new}", f"https://github.com/{SRC}/releases/tag/v{new}"),
                "Invalid package release evidence")
        require(isinstance(ev["frameworks"], list) and c["framework"] in ev["frameworks"],
                f"{c['package']} {c['new']} lacks explicit {c['framework']} evidence; "
                "manual migration policy/review required")


def make_plan(repo, base, public):
    require(re.fullmatch(r"[\w.-]+/[\w.-]+", repo, re.ASCII) and
            re.fullmatch(r"[\w./-]+", base, re.ASCII) and ".." not in repo + base,
            "Invalid repository or branch")
    sha = public.remote_base(repo, base)
    require(git("rev-parse", "HEAD").decode().strip() == sha, "Checkout differs from remote base")
    texts = inventory(sha)
    pkgs = sorted({pkg for text in texts.values() for pkg in manifest(text)[1]})
    evidence = {pkg: {"version": public.latest(pkg)} for pkg in pkgs}
    changes = changes_for(texts, evidence)
    plan = {"status": "skip", "reason": "up-to-date", "repo": repo, "base": base,
            "base_sha": sha, "changes": changes, "evidence": evidence}
    if changes:
        overlap = public.overlap(repo, base, {c["path"] for c in changes})
        if overlap is not None:
            plan["reason"] = f"overlap with PR {overlap}"
            return plan
        for pkg in sorted({c["package"] for c in changes}):
            evidence[pkg] = public.evidence(pkg, evidence[pkg]["version"])
        compatible(changes, evidence)
        plan.update(status="ready", reason="verified update")
    return plan


def candidate(plan, apply=False):
    sha = plan["base_sha"]
    require(plan["status"] == "ready" and SHA.fullmatch(sha) and
            git("rev-parse", "HEAD").decode().strip() == sha, "Candidate base mismatch")
    texts = inventory(sha)
    evidence = plan["evidence"]
    changes = changes_for(texts, evidence)
    require(changes and changes == plan["changes"], "Plan differs from base inventory")
    compatible(changes, evidence)
    selected = {c["path"] for c in changes}
    require(not git("diff", "--cached", "--raw", "-z") and
            not git("ls-files", "--others", "--exclude-standard", "-z"), "Unexpected staged/untracked files")
    changed = paths(git("diff", "--no-renames", "--name-only", "-z", "HEAD"))
    require(set(changed) == (set() if apply else selected), "Unexpected candidate diff paths")
    if not apply:
        raw = paths(git("diff", "--no-renames", "--raw", "-z", "HEAD"))
        require(all(re.fullmatch(r":100644 100644 [0-9a-f]+ [0-9a-f]+ M", item) for item in raw[::2]),
                "Unexpected file mode or change type")
    updates = {}
    for path in sorted(selected):
        file = Path(path)
        require(not file.is_symlink() and file.resolve() == Path.cwd().resolve() / file,
                "Unexpected linked project")
        baseline = git("cat-file", "--filters", "--path=" + path, sha + ":" + path)
        working = file.read_bytes()
        replacements = {c["package"]: c["new"] for c in changes if c["path"] == path}
        if apply:
            require(working == baseline, "Dirty checkout: " + path)
            updates[file] = REF.sub(lambda m: m[1] + replacements.get(m[2], m[3]) + m[4],
                                    baseline.decode("utf8")).encode("utf8")
        else:
            # Independent of the renderer: check parsed direct versions, then reverse
            # each approved literal change. The original bytes must be recovered exactly.
            refs = manifest(working.decode("utf-8-sig"))[1]
            restored = working
            for c in (c for c in changes if c["path"] == path):
                require(refs[c["package"]] == c["new"], "Missing planned package update")
                def token(version):
                    return f'<PackageReference Include="{c["package"]}" Version="{version}"'.encode()
                new_token = token(c["new"])
                require(restored.count(new_token) == 1, "Ambiguous candidate edit")
                restored = restored.replace(new_token, token(c["old"]))
            require(restored == baseline, "Unexpected content in " + path)
    if apply:
        for file, data in updates.items():
            file.write_bytes(data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    for name in ("plan", "apply", "validate", "recheck"):
        sub = subs.add_parser(name)
        if name in ("plan", "recheck"):
            sub.add_argument("--repo", required=True)
            sub.add_argument("--base", required=True)
        sub.add_argument("--out" if name == "plan" else "--plan", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        require(Path.cwd().resolve() == Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve(),
                "Run from repository root")
        if args.action == "plan":
            require(not args.out.resolve().is_relative_to(Path.cwd().resolve()), "Write plan outside checkout")
            plan = make_plan(args.repo, args.base, Public())
            args.out.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf8")
            print(plan["status"])
        else:
            plan = json.loads(args.plan.read_text(encoding="utf8"))
            if args.action == "recheck":
                public = Public()
                require(plan["status"] == "ready" and plan == make_plan(args.repo, args.base, public),
                        "Candidate is stale, overlapping, or evidence changed")
                wanted = {c["path"] for c in plan["changes"]}
                require(public.overlap(args.repo, args.base, wanted) is None and
                        public.remote_base(args.repo, args.base) == plan["base_sha"],
                        "Overlapping PR or moved base before publication")
            else:
                candidate(plan, apply=args.action == "apply")
        return 0
    except (ValueError, KeyError, TypeError, AttributeError, OSError, http.client.HTTPException, ET.ParseError) as ex:
        msg = str(ex)
        print("blocked: " + msg, file=sys.stderr)
        if args.action == "plan" and not args.out.resolve().is_relative_to(Path.cwd().resolve()):
            args.out.write_text(json.dumps({"status": "blocked", "reason": msg}) + "\n", encoding="utf8")
        print("blocked")
        return 1


if __name__ == "__main__":
    sys.exit(main())
