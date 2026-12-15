"""Run only on an ephemeral, approved lab agent. Never export browser diagnostics."""

import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack, contextmanager
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from playwright.sync_api import TimeoutError as BrowserTimeout
from playwright.sync_api import sync_playwright


ROOT = Path(os.environ["CANDIDATE_ROOT"])
WEB = "https://localhost:5001"
PROJECTS = {
    "signin": "WebApp-OIDC/MyOrg/blazorserver-singleOrg/blazorserver-singleOrg.csproj",
    "graph": "WebApp-graph-user/Call-MSGraph/blazorserver-calls-MS-graph/blazorserver-calls-MS-graph.csproj",
    "todo": "WebApp-your-API/MyOrg/Client/blazorserver-client.csproj",
    "service": "WebApp-your-API/MyOrg/Service/ToDoListService.csproj",
}


@contextmanager
def server(name, port):
    project = ROOT / PROJECTS[name]
    env = {k: v for k, v in os.environ.items() if not k.startswith("LAB_")}
    env.update(AzureAd__TenantId=os.environ["LAB_TENANT"],
               AzureAd__ClientId=os.environ["LAB_API" if name == "service" else "LAB_WEB"],
               ASPNETCORE_URLS=f"https://localhost:{port}")
    if name != "service":
        env["AzureAd__ClientSecret"] = os.environ["LAB_WEB_SECRET"]
    if name == "todo":
        for i, scope in enumerate(("ToDoList.Read", "ToDoList.ReadWrite")):
            env[f"TodoList__Scopes__{i}"] = f"api://{os.environ['LAB_API']}/{scope}"
    dll = project.parent / "bin" / "Release" / "net7.0" / (project.stem + ".dll")
    proc = subprocess.Popen(["dotnet", str(dll)], cwd=project.parent, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if proc.poll() is not None:
                raise RuntimeError("application exited during startup")
            try:
                with socket.create_connection(("localhost", port), timeout=.5):
                    break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError("application not ready")
        yield
    finally:
        proc.kill()
        proc.wait(timeout=10)


def scenario(name):
    with ExitStack() as stack:
        if name == "todo":
            stack.enter_context(server("service", 44351))
        stack.enter_context(server(name, 5001))
        browser = stack.enter_context(sync_playwright()).chromium.launch()
        stack.callback(browser.close)
        ctx = browser.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        page.set_default_timeout(30000)
        page.goto(WEB + "/MicrosoftIdentity/Account/SignIn")
        for field, key in (("loginfmt", "LAB_UPN"), ("passwd", "LAB_PASSWORD")):
            control = page.locator(f'input[name="{field}"]')
            control.wait_for(state="visible")
            origin = urlsplit(page.url)
            if (origin.scheme, origin.netloc) != ("https", "login.microsoftonline.com"):
                raise RuntimeError("unexpected sign-in origin")
            control.fill(os.environ[key])
            page.locator('input[type="submit"]').click()
        # Decline persistence if offered. Never click through consent or MFA.
        decline = page.locator("#idBtn_Back")
        try:
            decline.wait_for(state="visible", timeout=2500)
        except BrowserTimeout:
            pass
        else:
            if page.locator("#KmsiCheckboxField, #KmsiDescription").count():
                decline.click()
        page.get_by_text("has successfully signed-in", exact=False).wait_for()
        # A server-side onclick must change the DOM before asserting identity.
        toggle = page.locator("button.navbar-toggler")
        home = page.get_by_role("link", name="Home", exact=True)
        if home.is_visible():
            raise RuntimeError("expected collapsed navigation before circuit interaction")
        for _ in range(10):
            toggle.click()
            try:
                home.wait_for(state="visible", timeout=1000)
                break
            except BrowserTimeout:
                continue
        else:
            raise RuntimeError("circuit did not handle navigation click")
        page.get_by_role("link", name="Log out").wait_for()
        page.get_by_role("cell", name=os.environ["LAB_TENANT"], exact=True).first.wait_for()
        if name == "graph":
            page.get_by_role("link", name="Profile", exact=True).click()
            page.get_by_role("cell", name=os.environ["LAB_UPN"], exact=True).wait_for()
        if name == "todo":
            page.get_by_role("link", name="ToDoList", exact=True).click()
            page.get_by_role("link", name="Create New").click()
            marker = "lab-" + uuid.uuid4().hex
            page.get_by_role("textbox").fill(marker)
            page.get_by_role("button", name="Add Task").click()
            row = page.get_by_role("row").filter(has_text=marker)
            row.get_by_role("button", name="Delete").click()
            row.wait_for(state="detached")


if __name__ == "__main__":
    suite = ET.Element("testsuite", name="approved-live")
    failures = 0
    for name in ("signin", "graph", "todo"):
        case = ET.SubElement(suite, "testcase", classname="live", name=name)
        try:
            scenario(name)
        except Exception as exc:
            # Playwright call logs, URLs, claims and assertion values can contain secrets.
            ET.SubElement(case, "failure", message=f"{name}: {type(exc).__name__}")
            failures += 1
    suite.set("tests", str(len(suite)))
    suite.set("failures", str(failures))
    ET.ElementTree(suite).write(sys.argv[1], encoding="utf-8", xml_declaration=True)
    sys.exit(1 if failures or len(suite) != 3 else 0)
