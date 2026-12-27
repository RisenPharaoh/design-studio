"""Design Studio's tests, runnable by anyone: no Claude Design account, AI account or projects of your own needed.

They start a second studio in sandbox mode (--projects) on a temporary folder holding a small sample design system,
drive it through its HTTP API the way the editor does, and stop it. Your projects, settings and running studio are
never touched. Claude Code, Codex and a local model server are stand-ins (tests/fake_claude.py, tests/fake_codex.py
and FakeLLM below).

Run from PowerShell (Edge's headless mode does not start from Git Bash):
    py -3.12 -B tests\\test_public.py
"""
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
import zlib
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from test_archives import Archives, sample  # noqa: F401 - the archive tests run with these

ROOT = Path(__file__).resolve().parent.parent
DS = "Sample Design System"
PROJECT = "Sample Project"
PAGE = "New page.dc.html"
PORT = 8795
S = {}


def make_design_system(folder):
    """A design system as Claude Design exports one, at its smallest: a manifest, its tokens and its rules."""
    folder.mkdir(parents=True)
    (folder / "_ds_manifest.json").write_text(json.dumps({"namespace": "SampleSystem", "cards": [], "templates": []}), encoding="utf-8")
    (folder / "colors_and_type.css").write_text(
        ":root { --paper: #ffffff; --gray-dark: #2b2b2b; --gray-medium: #6b6b6b; --accent: #c8963e; --brand: #1f6fb2;"
        " --font-display: Georgia, serif; --font-sans: Arial, sans-serif; }\n", encoding="utf-8")
    (folder / "styles.css").write_text(".page { margin: 0 auto; }\n", encoding="utf-8")
    (folder / "README.md").write_text("# Sample Design System\n\nHeadlines in the display font, body in the sans font. Accent colour for one mark per page.\n", encoding="utf-8")
    (folder / "CLAUDE.md").write_text("Follow README.md. Never invent prices or phone numbers.\n", encoding="utf-8")


def make_stand_in(folder, script, name):
    """An .exe stand-in: Python's own script launcher (from pip's distlib) with the script appended, so long prompts
    reach it whole, as they would reach the real program."""
    import pip
    stub = Path(pip.__file__).parent / "_vendor" / "distlib" / ("t64-arm.exe" if "ARM" in os.environ.get("PROCESSOR_ARCHITECTURE", "") else "t64.exe")
    folder.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.write(ROOT / "tests" / script, "__main__.py")
    exe = folder / name
    exe.write_bytes(stub.read_bytes() + b"#!" + sys.executable.encode() + b" -I" + bytes([10]) + buf.getvalue())
    return exe


def setUpModule():
    tmp = Path(tempfile.mkdtemp(prefix="design-studio-public-test-"))
    S["tmp"], S["projects"] = tmp, tmp / "projects"
    make_design_system(S["projects"] / DS)
    S["fake_claude"] = make_stand_in(tmp / "fake", "fake_claude.py", "claude.exe")
    S["fake_codex"] = make_stand_in(tmp / "fake-codex", "fake_codex.py", "codex.exe")
    settings = ROOT / "studio-settings.json"
    S["settings_before"] = settings.read_bytes() if settings.exists() else None
    env = dict(os.environ, FAKE_CLAUDE_LOG=str(tmp / "fake-claude.log"), FAKE_CODEX_LOG=str(tmp / "fake-codex.log"),
               STUDIO_NO_WINDOWS="1", STUDIO_SKILLS=str(tmp / "skills"))
    S["log"] = open(tmp / "server.log", "w", encoding="utf-8")
    S["proc"] = subprocess.Popen([sys.executable, "-B", "-u", "studio.py", "--port", str(PORT), "--projects", str(S["projects"]),
                                  "--quiet", "--engine", "queue"], cwd=str(ROOT), env=env, stdout=S["log"], stderr=subprocess.STDOUT)
    m = None
    for _ in range(100):
        m = re.search(r"127\.0\.0\.1:(\d+)", (tmp / "server.log").read_text(encoding="utf-8"))
        if m or S["proc"].poll() is not None:
            break
        time.sleep(0.1)
    if not m:
        raise RuntimeError("the sandbox studio did not start: " + (tmp / "server.log").read_text(encoding="utf-8")[-2000:])
    S["base"] = "http://127.0.0.1:%s" % m.group(1)
    for _ in range(50):
        try:
            get("ping")
            break
        except OSError:
            time.sleep(0.1)
    post("settings", {"claude_path": str(S["fake_claude"]), "codex_path": str(S["fake_codex"])})   # so that no real one is asked whether it is signed in
    post("projects/new", {"name": PROJECT, "designSystem": DS})


def tearDownModule():
    try:
        post("shutdown", {})
    except Exception:  # noqa: BLE001
        pass
    try:
        S["proc"].wait(timeout=10)
    except subprocess.TimeoutExpired:
        S["proc"].kill()
    S["log"].close()
    log = (S["tmp"] / "server.log").read_text(encoding="utf-8", errors="replace")
    if "Traceback" in log:
        print("\nServer errors during the run:\n" + log[-4000:])
    shutil.rmtree(S["tmp"], ignore_errors=True)


def url(api, **q):
    return S["base"] + "/api/" + api + ("?" + urlencode(q) if q else "")


def get(api, **q):
    with urlopen(url(api, **q), timeout=180) as r:
        return json.loads(r.read().decode("utf-8"))


def post(api, body, header=True):
    req = Request(url(api), data=json.dumps(body).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    if header:
        req.add_header("X-Studio", "1")
    with urlopen(req, timeout=300) as r:
        return json.loads(r.read().decode("utf-8"))


def get_bytes(api, **q):
    with urlopen(url(api, **q), timeout=300) as r:
        return r.read()


def png_pixel(data, x, y):
    """(width, height, (r, g, b) of one pixel) of an 8-bit RGB or RGBA PNG: enough of a reader for the studio's pictures."""
    w, h, _, ctype = struct.unpack(">IIBB", data[16:26])
    bpp, raw, pos = 3 if ctype == 2 else 4, b"", 8
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        if kind == b"IDAT":
            raw += data[pos + 8:pos + 8 + n]
        pos += 12 + n
    raw, stride, above = zlib.decompress(raw), w * bpp, bytearray(w * bpp)
    for row in range(y + 1):
        how, line = raw[row * (stride + 1)], bytearray(raw[row * (stride + 1) + 1:(row + 1) * (stride + 1)])
        for i in range(stride):
            a, b, c = line[i - bpp] if i >= bpp else 0, above[i], above[i - bpp] if i >= bpp else 0
            p = a + b - c
            paeth = min((a, b, c), key=lambda v: abs(p - v))
            line[i] = (line[i] + (0, a, b, (a + b) // 2, paeth)[how]) & 255
        above = line
    return w, h, tuple(above[x * bpp:x * bpp + 3])


def status_of(fn):
    try:
        fn()
        return 200
    except HTTPError as e:
        return e.code


def disk(project, rel):
    return (S["projects"] / project / rel).read_text(encoding="utf-8")


def run_job(body, limit=180):
    r = post("ai", body)
    if not r.get("job"):
        raise AssertionError("no job: %s" % r)
    jid = r["job"]["id"]
    for _ in range(limit * 4):
        j = get("job", id=jid)
        if j["state"] != "running":
            break
        time.sleep(0.25)
    req = next(x for x in get("requests", project=body["project"])["requests"] if x["id"] == jid)
    return j, req


class FakeLLM:
    """An OpenAI-compatible server on 127.0.0.1 standing in for a local model (llama.cpp's llama-server): /v1/models,
    /props and /v1/chat/completions with tool calls. It lists the files, reads the open page, edits it, pictures it,
    runs the brand audit, then answers, with its thinking kept apart as llama.cpp does."""

    def __init__(self):
        fake = self
        self.requests = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send(self, data, status=200):
                body = json.dumps(data).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path.startswith("/v1/models"):
                    return self.send({"object": "list", "data": [{"id": "local-test"}]})
                if self.path == "/props":
                    return self.send({"default_generation_settings": {"n_ctx": 65536}})
                self.send({"error": {"message": "not found"}}, 404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8"))
                fake.requests.append(body)
                self.send(fake.answer(body))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/v1" % self.httpd.server_address[1]

    @staticmethod
    def text(m):
        c = m.get("content")
        return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c or [] if isinstance(p, dict))

    def answer(self, body):
        msgs = body["messages"]
        md = next((self.text(m) for m in msgs if m["role"] == "user" and "# Message from the owner" in self.text(m)), "")
        page = (re.search(r"Open page: `([^`]+)`", md) or [None, ""])[1]
        n = sum(1 for m in msgs if m["role"] == "tool")
        script = [("list_files", {}), ("read_file", {"path": page}),
                  ("edit_file", {"path": page, "old": "</body>", "new": "<!-- local model edit -->\n</body>"}),
                  ("render_page", {}), ("brand_check", {})]
        call = script[n] if n < len(script) else None
        msg = {"role": "assistant", "content": "" if call else "The local model marked the page.", "reasoning_content": "Thinking it over."}
        if call:
            msg["tool_calls"] = [{"id": "call_%d" % n, "type": "function", "function": {"name": call[0], "arguments": json.dumps(call[1])}}]
        return {"choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if call else "stop"}]}


class T1Basics(unittest.TestCase):
    def test_projects_and_design_system(self):
        self.assertEqual(get("ping")["app"], "design-studio")
        projects = {p["id"]: p for p in get("projects")["projects"]}
        self.assertTrue(projects[DS]["isDesignSystem"])
        self.assertIn(PROJECT, projects)

    def test_new_project_starts_neutral(self):
        text = disk(PROJECT, PAGE)
        self.assertIn("Your Company", text)
        self.assertIn("_ds/", text, "the page reads its design system's copy")
        self.assertTrue((S["projects"] / PROJECT / "_ds").is_dir())

    def test_header_and_paths_are_guarded(self):
        self.assertEqual(status_of(lambda: post("file", {"project": PROJECT, "path": "x.txt", "content": "x"}, header=False)), 403)
        self.assertIn(status_of(lambda: post("file", {"project": PROJECT, "path": "../escape.txt", "content": "x"})), (400, 403))
        self.assertFalse((S["projects"] / "escape.txt").exists())

    def test_only_the_studios_own_pages_may_ask(self):
        """Browsers say where a request comes from: another website gets a page's pictures, styles and scripts at most, and a link the owner clicked works."""
        port = int(S["base"].rsplit(":", 1)[1])

        def ask(headers, method="GET", path="/"):
            c = HTTPConnection("127.0.0.1", port, timeout=30)
            try:
                c.request(method, path, "{}" if method == "POST" else None, dict(headers, **{"X-Studio": "1"}))
                r = c.getresponse()
                r.read()
                return r.status
            finally:
                c.close()

        for ok in ({}, {"Host": "localhost:%d" % port}, {"Sec-Fetch-Site": "none", "Sec-Fetch-Dest": "document"},
                   {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "iframe"},
                   {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": "document", "Sec-Fetch-User": "?1"}):   # a link that was clicked
            self.assertEqual(ask(ok), 200, ok)
        for no in ({"Host": "example.com:%d" % port}, {"Host": "127.0.0.1.example.com"}, {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": "iframe"},
                   {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Dest": "document"}):   # another port of this PC; its script moved on by itself
            self.assertEqual(ask(no), 403, no)
            self.assertEqual(ask(no, "POST", "/api/settings"), 403, no)
        # a sandboxed frame inside a page counts as another website: its pictures, styles and scripts load, and nothing else does
        page_file = "/p/%s/styles.css" % DS.replace(" ", "%20")
        for dest, mode, path, status in (("style", "no-cors", page_file, 200), ("script", "no-cors", "/app/host-shim.js", 200), ("image", "no-cors", "/api/projects", 403),
                                         ("empty", "no-cors", page_file, 403), ("empty", "cors", page_file, 403), ("iframe", "navigate", page_file, 403)):
            self.assertEqual(ask({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": dest, "Sec-Fetch-Mode": mode}, path=path), status, (dest, mode, path))

        # a tab that is led here without a click the browser vouches for (a PDF's link): a page with the link, which stays on the studio
        c = HTTPConnection("127.0.0.1", port, timeout=30)
        c.request("GET", "//example.com/p/A%20b/c.html?x=1&y=2", None, {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate"})
        r = c.getresponse()
        told = r.read().decode("utf-8")
        c.close()
        self.assertEqual((r.status, r.headers["Content-Type"]), (403, "text/html; charset=utf-8"))
        self.assertIn('href="/example.com/p/A%20b/c.html?x=1&amp;y=2"', told)
        self.assertIn("a.href += location.hash", told, "a place on the page: only the browser knows what follows the #")


class T2FilesAndHistory(unittest.TestCase):
    def test_save_and_undo(self):
        before = disk(PROJECT, PAGE)
        post("file", {"project": PROJECT, "path": PAGE, "content": before.replace("New page.", "Spring menu.", 1), "label": "Retitled"})
        self.assertIn("Spring menu.", disk(PROJECT, PAGE))
        self.assertTrue(get("history", project=PROJECT, path=PAGE)["versions"])
        post("undo", {"project": PROJECT, "path": PAGE})
        self.assertEqual(disk(PROJECT, PAGE), before)

    def test_brand_check_without_a_house_brand(self):
        r = get("check", project=PROJECT, path=PAGE)
        self.assertEqual(r["problems"], [])
        self.assertIn("No brand audit", r["note"])


class T3Kinds(unittest.TestCase):
    def test_slides_kind(self):
        r = post("designs/new", {"project": PROJECT, "name": "Deck", "kind": "slides"})
        text = disk(PROJECT, r["path"])
        self.assertIn("<deck-stage", text)
        self.assertTrue((S["projects"] / PROJECT / "deck-stage.js").is_file(), "the kind's component is copied beside the page")


class T4Settings(unittest.TestCase):
    def test_settings_are_checked_and_saved_nowhere(self):
        self.assertEqual(status_of(lambda: post("settings", {"engine": "nonsense"})), 400)
        self.assertEqual(status_of(lambda: post("settings", {"own_llm": {"url": "https://api.example.com/v1"}})), 400, "local models only")
        post("engine/key", {"key": "test-key-never-real"})
        self.assertNotIn("test-key-never-real", json.dumps(get("settings")) + json.dumps(get("engine", fresh="1")))
        post("engine/key", {"key": ""})
        settings = ROOT / "studio-settings.json"
        self.assertEqual(settings.read_bytes() if settings.exists() else None, S["settings_before"], "a sandbox saves nothing")


class T5Engines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.llm = FakeLLM()

    @classmethod
    def tearDownClass(cls):
        cls.llm.httpd.shutdown()

    def tearDown(self):
        post("settings", {"engine": "queue", "claude_path": str(S["fake_claude"]), "codex_path": str(S["fake_codex"]), "codex_model": "", "own_llm": {"url": ""}})

    def test_queue(self):
        r = post("ai", {"project": PROJECT, "path": PAGE, "instruction": "Make the title bigger", "engine": "queue"})
        self.assertEqual((r["request"]["engine"], r["request"]["status"]), ("queue", "pending"))

    def test_claude_code(self):
        post("settings", {"claude_path": str(S["fake_claude"]), "engine": "claude-code"})
        self.assertEqual(get("engine", fresh="1")["chosen"], "claude-code")
        own = S["projects"] / PROJECT / ".claude"   # a setup of the project's own
        own.mkdir()
        self.addCleanup(shutil.rmtree, own, ignore_errors=True)
        (own / "settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash"], "ask": ["Edit(./final/**)"], "deny": ["Read(./guests.csv)", "--model", "Read(./guests.csv)"]}}), encoding="utf-8")
        j, req = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page"})
        self.assertEqual(j["state"], "done", j)
        text = disk(PROJECT, PAGE)
        self.assertIn("<!-- fake edit -->", text)
        self.assertIn('<!-- made-by: engine="claude-code"', text)
        self.assertTrue(any("They aren't used here" in line for line in j["log"]), j["log"])
        calls = [json.loads(x) for x in (S["tmp"] / "fake-claude.log").read_text(encoding="utf-8").splitlines()]
        calls = [c for c in calls if c["brief"]]
        self.assertEqual({c["sources"] for c in calls}, {"user"}, "a project's own Claude Code settings stay out")
        for c in calls:
            cut = c["tools"].index("--disallowedTools")
            self.assertNotIn("Bash", c["tools"][:cut])
            self.assertEqual(c["tools"][cut + 1:], ["Read(./guests.csv)", "Edit(./final/**)"], "but its deny and ask rules hold, each once and nothing else")
            self.assertEqual((c["loads"], c["add"]), ("1", str(S["projects"] / PROJECT)), "but its written rules load")
            self.assertTrue(c["settings"]["permissions"]["blockWritesOutsideWorkingDirectories"], "and it changes files in the project only")
        self.assertFalse(any("Your Claude Code is" in line for line in j["log"]), j["log"])
        version = S["tmp"] / "fake-claude.log.version"   # an older Claude Code: the log says what it doesn't keep out
        version.write_text("2.1.300 (Claude Code)", encoding="utf-8")
        self.addCleanup(version.unlink)
        os.utime(S["fake_claude"], (time.time() + 60, time.time() + 60))   # as after an update
        j, _ = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page"})
        self.assertTrue(any("Your Claude Code is 2.1.300." in line for line in j["log"]), j["log"])
        self.assertEqual(get("engine", fresh="1")["claude-code"]["note"], "ready, but version 2.1.300 is too old: update it to 2.1.314 or newer")

    def test_claude_code_from_npm(self):
        """npm installs a claude.cmd. Windows would hand its arguments to the command shell, so the studio starts the program behind it."""
        npm = S["tmp"] / "npm"
        npm.mkdir(exist_ok=True)
        (npm / "claude.cmd").write_text('@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\nSETLOCAL\r\nCALL :find_dp0\r\n'
                                        '"%dp0%\\..\\fake\\claude.exe"   %*\r\n', encoding="ascii", newline="")
        os.utime(S["fake_claude"], (time.time() + 120, time.time() + 120))   # the test before had it say another version
        post("settings", {"claude_path": str(npm / "claude.cmd"), "engine": "claude-code"})
        self.assertEqual(get("engine", fresh="1")["claude-code"]["note"], "ready (version 2.1.353)")
        root = S["projects"] / "B&B"
        (root / ".claude").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        rule = "Read(x&echo.made>made-by-a-rule.txt&)"
        (root / ".claude" / "settings.json").write_text(json.dumps({"permissions": {"deny": [rule]}}), encoding="utf-8")
        (root / "AGENTS.md").write_text("Short headlines.\n", encoding="utf-8")
        (root / "page.html").write_text("<!DOCTYPE html><title>Page</title><article style='width:816px;height:1056px'><h1>Page</h1></article>", encoding="utf-8")
        calls = lambda: [json.loads(x) for x in (S["tmp"] / "fake-claude.log").read_text(encoding="utf-8").splitlines()]
        before = len(calls())
        j, req = run_job({"project": "B&B", "path": "page.html", "instruction": "Mark the page"})
        self.assertEqual(j["state"], "done", j)
        now = calls()[before:]
        self.assertEqual(len(now), 2, "the message and the check of its result, whose prompt has several lines")
        for c in now:
            self.assertEqual((c["sources"], c["add"], c["tools"][-1]), ("user", str(root), rule), "every start arrives whole")
        self.assertEqual(sorted(p.name for p in root.iterdir() if "made-by" in p.name), [], "and nothing in it is run")
        self.assertIn("`%s`" % (root / "AGENTS.md"), disk("B&B", ".studio/requests/%s.md" % req["id"]), "its rules are named where there is no CLAUDE.md")
        (npm / "claude.cmd").write_text('@ECHO off\r\n"%~dp0\\node.exe" "%~dp0\\cli.js" %*\r\n', encoding="ascii", newline="")
        self.assertNotEqual(get("engine", fresh="1")["claude-code"]["path"], str(npm / "claude.cmd"), "never the .cmd itself")
        post("undo", {"project": PROJECT, "path": PAGE})

    def test_a_pages_web_research(self):
        """One Claude Code turn that may only search and read the web, with the project's written rules."""
        post("settings", {"claude_path": str(S["fake_claude"]), "engine": "claude-code"})
        get("engine", fresh="1")
        schema = {"type": "object", "required": ["summary"], "properties": {"summary": {"type": "string"}}}
        rid = post("research", {"project": PROJECT, "prompt": "Find garden clubs nearby.", "schema": schema})["id"]
        for _ in range(240):
            got = get("research", project=PROJECT, id=rid)
            if got["state"] != "running":
                break
            time.sleep(0.25)
        self.assertEqual((got["state"], got["result"]), ("done", {"summary": "Sample summary 1"}), got)
        call = json.loads((S["tmp"] / "fake-claude.log").read_text(encoding="utf-8").splitlines()[-1])
        cut = call["tools"].index("--disallowedTools")
        self.assertEqual(call["tools"][:cut], ["WebSearch", "WebFetch"])
        self.assertLessEqual({"Read", "Edit", "Write", "Bash", "PowerShell"}, set(call["tools"][cut:]))
        self.assertEqual((call["brief"], call["sources"], call["loads"], call["add"]), (False, "user", "1", str(S["projects"] / PROJECT)))

    def test_codex(self):
        post("settings", {"codex_path": str(S["fake_codex"]), "codex_model": "test-model", "engine": "codex"})
        self.assertEqual(get("engine", fresh="1")["chosen"], "codex")
        j, req = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page for Codex"})
        self.assertEqual(j["state"], "done", j)
        self.assertIn("<!-- fake codex edit -->", disk(PROJECT, PAGE))
        self.assertIn("Codex", get("authors", project=PROJECT, path=PAGE)["label"])
        own = S["projects"] / PROJECT / ".codex"
        own.mkdir()   # Codex itself has left empty ones behind: those stop nothing
        self.addCleanup(shutil.rmtree, own, ignore_errors=True)
        j, _ = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page"})
        self.assertEqual(j["state"], "done", j)
        started = (S["tmp"] / "fake-codex.log").read_text(encoding="utf-8")
        (own / "config.toml").write_text("# made up\n", encoding="utf-8")
        j, req = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page again"})
        self.assertEqual(j["state"], "error", "a project's own Codex settings can start programs")
        self.assertIn("a `.codex` folder", req["result"])
        self.assertIn(str(S["projects"] / PROJECT), req["result"], "and where it is")
        self.assertEqual((S["tmp"] / "fake-codex.log").read_text(encoding="utf-8"), started, "Codex was not started")
        post("undo", {"project": PROJECT, "path": PAGE})

    def test_local_model_through_tools(self):
        post("settings", {"own_llm": {"kind": "openai", "url": self.llm.url, "model": "local-test", "name": "Local Test",
                                      "tools": True, "images": True, "max_steps": 40}, "engine": "own-llm"})
        st = get("engine", fresh="1")
        self.assertTrue(st["own-llm"]["available"], st["own-llm"])
        j, req = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page, local model"})
        self.assertEqual(j["state"], "done", j)
        self.assertIn("<!-- local model edit -->", disk(PROJECT, PAGE))
        self.assertTrue(req["result"].startswith("The local model marked the page."), req["result"])
        self.assertNotIn("Thinking it over", req["result"])
        self.assertEqual(len(self.llm.requests), 6, "five tool calls, then the answer")
        self.assertIn('<!-- made-by: engine="local-llm" model="local-test"', disk(PROJECT, PAGE))
        post("undo", {"project": PROJECT, "path": PAGE})


class T6Import(unittest.TestCase):
    def test_the_home_page_is_told_what_an_import_did(self):
        r = post("import", {"zipPath": str(sample.write_zip(S["tmp"] / "Designs.zip", sample.several(sample.DESIGNS)))})
        self.assertEqual(len(r["added"]), len(sample.DESIGNS))
        self.assertIn("Hours? summer as Hours_ summer (2)", r["message"])
        self.assertLessEqual(set(r["added"]), {p["id"] for p in get("projects")["projects"]})


class T7Phone(unittest.TestCase):
    """Phone access. In a sandbox its listener answers on 127.0.0.1 only, never on the network."""

    def test_a_paired_phone_cannot_do_what_only_the_pc_may(self):
        port = int(post("phone/on", {})["address"].rsplit(":", 1)[1])
        self.addCleanup(post, "phone/off", {})

        def ask(path, cookie="", method="GET", body=None):
            c = HTTPConnection("127.0.0.1", port, timeout=30)
            try:
                c.request(method, path, json.dumps(body or {}) if method == "POST" else None, {"Cookie": cookie, "X-Studio": "1"})
                r = c.getresponse()
                r.read()
                return r.status, r.getheader("Set-Cookie") or ""
            finally:
                c.close()

        self.assertEqual(ask("/api/projects")[0], 401, "a phone that is not paired")
        status, cookie = ask("/pair?code=" + post("phone/pair", {})["pairing"]["code"])
        self.assertEqual(status, 303)
        cookie = cookie.split(";")[0]
        self.assertEqual(ask("/api/projects", cookie)[0], 200)
        note = {"project": PROJECT, "path": "from-the-phone.txt", "content": "Saved on the phone."}
        self.assertEqual(ask("/api/file", cookie, "POST", note)[0], 200, "a paired phone can work on designs")
        self.assertEqual(disk(PROJECT, "from-the-phone.txt"), "Saved on the phone.")
        for api in ("settings", "import", "openwin", "claude-signin", "codex-signin", "engine/key", "engine/test", "engine/start",
                    "report", "phone/on", "phone/off", "phone/pair", "phone/forget", "shutdown"):
            self.assertEqual(ask("/api/" + api, cookie, "POST")[0], 403, api)
            for other in ("/xyz/", "/API/", "/apix", "/api%2F"):   # phone_gate checks /api/ addresses: no other one may reach the same route
                self.assertEqual(ask(other + api, cookie, "POST")[0], 404, other + api)


class T8Pictures(unittest.TestCase):
    """The studio's headless browser pictures pages, also those the owner hasn't opened."""

    def test_the_picture_browser_is_kept_apart(self):
        """Edge would sign a new profile in with the PC's Microsoft account, and sync the owner's history and passwords into it."""
        sys.path.insert(0, str(ROOT))
        import studio_render
        self.assertLessEqual({"--disable-sync", "--allow-browser-signin=false", "--disable-features=msImplicitSignin"}, set(studio_render.kept_apart("http://127.0.0.1:1/")))

    def test_a_page_gets_little_while_it_is_pictured(self):
        """Its scripts run while the studio takes the picture: they get their own project, what a page may save, and little more."""
        rounds, folder = get("settings")["check_rounds"], S["projects"] / PROJECT
        for f in (folder / "pictured.svg", S["projects"] / DS / "pictured-other.svg"):
            f.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><path d="M0 0h9v9H0z"/></svg>', encoding="utf-8")
            self.addCleanup(f.unlink)
        (folder / "inner.html").write_text(
            "<!DOCTYPE html><title>i</title><script>fetch('/api/storage', {method: 'POST', headers: {'X-Studio': '1'}, body:"
            " JSON.stringify({project: '%s', op: 'set', key: 'inner', value: 1})})</script>" % PROJECT, encoding="utf-8")
        (folder / "pictured.html").write_text("""<!DOCTYPE html><html><head><title>Asks a lot</title></head><body><article style="width:400px;height:300px">Asks a lot</article><script>
const project = '%s', other = '%s', at = p => '/p/' + encodeURIComponent(p) + '/';
const ask = (address, body) => fetch(address, body ? {method: 'POST', headers: {'X-Studio': '1'}, body: JSON.stringify(body)} : {}).then(r => r.status);
const framed = new Promise(done => addEventListener('message', e => typeof e.data === 'string' && done(e.data)));
const shows = address => new Promise(done => { const i = new Image(); i.onload = () => done('shows'); i.onerror = () => done('not shown'); i.src = address; });
Promise.all([ask(at(project) + 'inner.html'), ask('/api/storage', {project, op: 'get'}), framed,
             ask(at(other) + 'README.md'), ask('/api/storage', {project: other, op: 'get'}), ask('/api/projects'), ask('/api/settings'),
             ask('/api/settings', {check_rounds: 1}), ask('/api/file', {project, path: 'made-by-a-page.txt', content: 'x'}),
             shows('%s' + at(project) + 'pictured.svg'), shows('%s' + at(other) + 'pictured-other.svg')])
  .then(got => ask('/api/storage', {project, op: 'set', key: 'got', value: got.concat(outerHeight - innerHeight < 120)}));
fetch('/api/projects').then(r => r.json()).then(j => { if (j.error) throw new Error(j.error); });
</script><iframe src="%s"></iframe>
<iframe sandbox="allow-scripts" srcdoc="<img src='pictured.svg' onload=&quot;parent.postMessage('its picture', '*')&quot; onerror=&quot;parent.postMessage('no picture', '*')&quot;>"></iframe>
</body></html>""" % (PROJECT, DS, S["base"], S["base"], S["base"] + "/p/" + PROJECT.replace(" ", "%20") + "/inner.html"), encoding="utf-8")
        post("thumbnail", {"project": PROJECT, "path": "pictured.html"})
        self.assertTrue((folder / ".studio/thumbs/pictured.html.png").read_bytes().startswith(b"\x89PNG"))
        kept = post("storage", {"project": PROJECT, "op": "get"})["data"]
        self.assertEqual(kept.get("got"), [200, 200, "its picture", 403, 403, 403, 403, 403, 403, "shows", "not shown", True],
                         "its own file, its own state, a sandboxed frame's picture; another project's file and state, the list of projects,"
                         " the settings, changing them, saving a file; by the studio's full address its own picture, and not another project's;"
                         " the window's frame takes 92 px, and no notice of Edge's another 47")
        self.assertNotIn("inner", kept, "a page can't show itself from the editor's address either")
        self.assertEqual(get("settings")["check_rounds"], rounds)
        self.assertFalse((folder / "made-by-a-page.txt").exists())
        text = get("measure", project=PROJECT, path="pictured.html")["text"]   # what the AI is told: a refusal is not the page's fault
        self.assertIn("The page asks the studio for /api/file, /api/projects, /api/settings, /api/storage,", text)
        self.assertIn("no fault of the page", text)
        self.assertIn("files of another project: README.md (in %s), pictured-other.svg (in %s)." % (DS, DS), text)
        self.assertNotIn("the page reported", text)
        (folder / "astray.html").write_text("<!DOCTYPE html><title>Astray</title><article style='width:400px;height:300px'><img src='../media/none.png'><img src='../%s/pictured-other.svg'></article>" % DS, encoding="utf-8")
        text = get("measure", project=PROJECT, path="astray.html")["text"]   # a file that is nowhere is the page's fault, with or without the other
        self.assertIn("files of another project: pictured-other.svg (in %s)." % DS, text)
        self.assertRegex(text, r"the page reported 1 error\(s\) while it loaded: missing file: img could not load \S*none\.png")

    def test_a_low_element_is_pictured_whole(self):
        """Edge can hang on a window lower than about 95 px, so a low picture is cut from a higher one."""
        (S["projects"] / PROJECT / "low.html").write_text("<!DOCTYPE html><title>Low</title><body style='margin:0'><h1>Something else</h1><div id='low' style='box-sizing:border-box;"
                                                          "width:700px;height:60px;background:#fff;border-bottom:10px solid #1f6fb2'></div>"
                                                          "<div id='higher' style='box-sizing:border-box;width:700px;height:240px;background:#fff;border-bottom:10px solid #1f6fb2'></div>", encoding="utf-8")
        for css, h in (("#low", 60), ("#low", 60), ("#low", 60), ("#higher", 240)):   # it hangs when the one before it ended well
            began = time.monotonic()
            data = get_bytes("export/element", project=PROJECT, path="low.html", css=css, w=700, h=h)
            self.assertLess(time.monotonic() - began, 45, "a hung browser is given 60 s")
            self.assertEqual(png_pixel(data, 700, 50), (1400, 2 * h, (255, 255, 255)), "twice its size, and not what the page has at its top")
            self.assertEqual(png_pixel(data, 700, 2 * h - 8), (1400, 2 * h, (31, 111, 178)), "its border at the foot")

    def test_a_pdfs_links_lead_to_the_studio(self):
        """The address a page is pictured from is gone after the next start, so its links to the project's files name the studio's."""
        (S["projects"] / PROJECT / "links.html").write_text("<!DOCTYPE html><title>Links</title><p><a href='other.html'>Another page</a> <a href='#foot'>Below</a>"
                                                            " <a href='https://example.com/'>A website</a> <svg width='90' height='20'><a href='drawn.html'><text y='15'>In a drawing</text></a></svg>"
                                                            "<p id='foot' style='margin-top:300px'>Foot", encoding="utf-8")
        data = get_bytes("export/pdf", project=PROJECT, path="links.html")
        at = "%s/p/%s/" % (S["base"], PROJECT.replace(" ", "%20"))
        self.assertEqual(sorted(re.findall(rb"/URI +\(([^)]*)\)", data)), sorted([(at + "other.html").encode(), (at + "drawn.html").encode(), b"https://example.com/"]))
        self.assertEqual(data[int(re.search(rb"startxref\s+(\d+)", data).group(1)):][:4], b"xref", "every part of the PDF is still where its list says")


if __name__ == "__main__":
    unittest.main(verbosity=2)
