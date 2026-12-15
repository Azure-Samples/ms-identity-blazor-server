import contextlib
import gzip
import io
import json
import os
import shutil
import stat
import subprocess
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

import harness as h


PKG = "Microsoft.Identity.Web"
PROJECT = "WebApp-sample/Client/sample.csproj"
SHA = "a" * 40
REPO = "example/sample"
XML = b"""<Project Sdk="Microsoft.NET.Sdk.Web">
  <PropertyGroup><TargetFramework>net7.0</TargetFramework></PropertyGroup>
  <ItemGroup>
    <PackageReference Include="Microsoft.Identity.Web" Version="2.6.1" />
    <PackageReference Include="Microsoft.Data.SqlClient" Version="4.0.0" />
  </ItemGroup>
</Project>
"""


def ev(pkg, version):
    return {"version": version, "nuspec": f"{h.FEED}/{pkg.lower()}/{version}/{pkg.lower()}.nuspec",
            "release": f"https://github.com/{h.SRC}/releases/tag/{version}",
            "commit": SHA, "frameworks": ["net7.0"]}


class PublicTests(unittest.TestCase):
    def test_registration_gzip_is_bounded_and_checked(self):
        source = h.Public()
        def respond(body):
            response = io.BytesIO(body)
            response.headers = {"Content-Encoding": "gzip"}
            source.client.open = Mock(return_value=response)

        with patch.object(h, "MAX_EVIDENCE_BYTES", 128):
            respond(gzip.compress(b'{"listed":true}'))
            self.assertEqual(source.json(h.REG), {"listed": True})
            respond(gzip.compress(b"z" * 129))
            with self.assertRaisesRegex(h.Blocked, "Decoded evidence exceeds"):
                source.get(h.REG)
            respond(gzip.compress(b'{"listed":true}')[:-4])
            with self.assertRaisesRegex(h.Blocked, "Invalid gzip"):
                source.get(h.REG)

    def test_latest_listed_stable_numeric_not_lexical(self):
        source = h.Public()

        def response(url):
            if url.endswith("/index.json"):
                return {"versions": ["3.9.9", "4.0.0-beta.1", "3.10.0", "3.11.0"]}
            version = url.rsplit("/", 1)[1][:-5]
            return {"listed": version != "3.11.0", "packageContent":
                    f"{h.FEED}/{PKG.lower()}/{version}/{PKG.lower()}.{version}.nupkg"}

        source.json = Mock(side_effect=response)
        self.assertEqual(source.latest(PKG), "3.10.0")
        source.json = Mock(side_effect=[{"versions": ["4.0.0"]}, {"listed": True, "packageContent": "other"}])
        with self.assertRaises(h.Blocked):
            source.latest(PKG)

    def test_source_and_release_match_published_package(self):
        source = h.Public()
        nuspec = f"""<package xmlns="urn:nuspec"><metadata><id>{PKG}</id><version>3.0.0</version>
        <repository type="git" url="https://github.com/{h.SRC}.git" commit="{SHA}"/>
        <dependencies><group targetFramework="net7.0"/></dependencies></metadata></package>"""
        source.get = Mock(return_value=nuspec)
        release = {"draft": False, "prerelease": False, "tag_name": "3.0.0", "published_at": "2024-01-01",
                   "html_url": ev(PKG, "3.0.0")["release"]}
        for r, commit, success in ((dict(release, draft=True), SHA, False),
                                   (release, "b" * 40, False), (release, SHA, True)):
            source.json = Mock(side_effect=[r, {"sha": commit}])
            if success:
                self.assertEqual(source.evidence(PKG, "3.0.0"), ev(PKG, "3.0.0"))
            else:
                with self.assertRaises(h.Blocked):
                    source.evidence(PKG, "3.0.0")
        source.get.return_value = nuspec.replace(h.SRC, "other/project")
        with self.assertRaises(h.Blocked):
            source.evidence(PKG, "3.0.0")

    def test_overlap_includes_renames_later_pages_and_checks_completeness(self):
        source = h.Public()
        meta = {"number": 12, "state": "open", "base": {"ref": "main", "repo": {"full_name": REPO}},
                "head": {"sha": SHA}, "changed_files": 101}
        first = [{"filename": f"other/{n}"} for n in range(100)]
        for last, after, should_block in (([{"filename": "new", "previous_filename": PROJECT}], meta, False),
                                         ([], meta, True),
                                         ([{"filename": PROJECT}], dict(meta, head={"sha": "b" * 40}), True)):
            source.json = Mock(side_effect=[[meta], meta, first, last, after])
            if should_block:
                with self.assertRaises(h.Blocked):
                    source.overlap(REPO, "main", {PROJECT})
            else:
                self.assertEqual(source.overlap(REPO, "main", {PROJECT}), 12)
                self.assertIn("base=main", source.json.call_args_list[0].args[0])


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        original = Path.cwd()
        # Keep test assets in an owned directory under the caller's checkout.
        root = original / (".harness-test-" + uuid.uuid4().hex)
        root.mkdir()
        def unlock(func, path, _):
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            func(path)
        self.addCleanup(shutil.rmtree, root, onerror=unlock)
        self.addCleanup(os.chdir, original)
        os.chdir(root)
        self.project = Path(PROJECT)
        self.project.parent.mkdir(parents=True)
        self.project.write_bytes(XML)
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.commit()
        self.sha = self.git("rev-parse", "HEAD").strip()
        p = patch.object(h, "PROJECTS", {PROJECT})
        p.start()
        self.addCleanup(p.stop)
        self.source = Mock()
        self.source.remote_base.return_value = self.sha
        self.source.latest.return_value = "2.7.0"
        self.source.evidence.side_effect = ev
        self.source.overlap.return_value = None

    def git(self, *args):
        return subprocess.check_output(["git", *args], text=True)

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Harness Test", "-c", "user.email=harness@example.invalid",
                 "-c", "commit.gpgSign=false", "-c", "core.hooksPath=.no-hooks", "commit", "-qm", "Fixture")

    def plan(self):
        return h.make_plan(REPO, "main", self.source)

    def test_direct_discovery_noop_and_skip_overlap(self):
        self.source.latest.return_value = "2.6.1"
        self.assertEqual(self.plan()["reason"], "up-to-date")
        self.source.latest.assert_called_once_with(PKG)
        self.source.latest.return_value = "2.7.0"
        self.source.overlap.return_value = 10
        self.assertEqual(self.plan()["reason"], "overlap with PR 10")
        self.source.overlap.assert_called_once_with(REPO, "main", {PROJECT})
        self.source.evidence.assert_not_called()

    def test_block_stale_base_unsupported_runtime_and_downgrade(self):
        self.source.remote_base.return_value = "c" * 40
        with self.assertRaisesRegex(h.Blocked, "remote base"):
            self.plan()
        self.source.remote_base.return_value = self.sha
        self.source.evidence.side_effect = lambda pkg, v: dict(ev(pkg, v), frameworks=["net8.0", "netstandard2.0"])
        with self.assertRaisesRegex(h.Blocked, "manual migration"):
            self.plan()
        self.source.latest.return_value = "2.5.0"
        with self.assertRaisesRegex(h.Blocked, "newer"):
            self.plan()

    def test_feed_and_lock_changes_require_review(self):
        for name in ("NuGet.Config", "packages.lock.json", "Directory.Packages.props"):
            with self.subTest(name=name):
                path = self.project.parent / name
                path.touch()
                self.commit()
                with self.assertRaisesRegex(h.Blocked, "restore/lock"):
                    h.inventory(self.git("rev-parse", "HEAD").strip())
                path.unlink()

    def test_invalid_candidates_and_partial_diff(self):
        plan = self.plan()
        tampered = dict(plan, changes=[dict(plan["changes"][0], path=".github/workflows/ci.yml")])
        with self.assertRaisesRegex(h.Blocked, "base inventory"):
            h.candidate(tampered, True)
        h.candidate(plan, True)
        h.candidate(plan)
        data = self.project.read_bytes()
        self.assertEqual(data, XML.replace(b"2.6.1", b"2.7.0"))
        for wrong in (data + b"\n", data.replace(b"4.0.0", b"4.0.1"), data.replace(b"net7.0", b"net6.0")):
            self.project.write_bytes(wrong)
            with self.assertRaises(h.Blocked):
                h.candidate(plan)
        self.project.write_bytes(data)
        Path("other").touch()
        with self.assertRaisesRegex(h.Blocked, "untracked"):
            h.candidate(plan)
        Path("other").unlink()
        self.git("add", ".")
        with self.assertRaisesRegex(h.Blocked, "staged"):
            h.candidate(plan)

    def test_bad_release_evidence_or_conditional_project(self):
        plan = self.plan()
        plan["evidence"][PKG]["release"] = "https://example.com/false"
        with self.assertRaisesRegex(h.Blocked, "release evidence"):
            h.candidate(plan, True)
        for xml in (XML.replace(b"<ItemGroup>", b'<ItemGroup Condition="true">'),
                    XML.replace(b"2.6.1", b"$(Version)"), XML.replace(PKG.encode(), b"Azure.Identity")):
            with self.assertRaises(h.Blocked):
                h.manifest(xml.decode())

    def test_final_recheck_refuses_racing_pr_and_moved_base(self):
        plan = self.plan()
        plan_file = Path("plan.json")
        plan_file.write_text(json.dumps(plan), encoding="utf8")
        with patch.object(h, "Public", return_value=self.source), \
                contextlib.redirect_stderr(None), contextlib.redirect_stdout(None):
            args = ["recheck", "--repo", REPO, "--base", "main", "--plan", str(plan_file)]
            self.assertEqual(h.main(args), 0)
            self.source.overlap.side_effect = [None, 42]
            self.assertEqual(h.main(args), 1)
            self.source.overlap.side_effect = None
            self.source.remote_base.side_effect = [self.sha, "d" * 40]
            self.assertEqual(h.main(args), 1)


if __name__ == "__main__":
    unittest.main()
