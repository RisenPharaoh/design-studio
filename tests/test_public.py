"""Design Studio's tests, runnable by anyone: no Claude Design account, AI account or projects of your own needed.

They start a second studio in sandbox mode (--projects) on a temporary folder holding a small sample design system,
drive it through its HTTP API the way the editor does, and stop it. Your projects, settings and running studio are
never touched. Claude Code, Codex and a local model server are stand-ins (tests/fake_claude.py, tests/fake_codex.py
and FakeLLM below).

Run from PowerShell (Edge's headless mode does not start from Git Bash), or in any terminal on a Mac or on Linux:
    py -3 -B tests\\test_public.py
    python3 -B tests/test_public.py
"""
import io
import json
import math
import os
import re
import shlex
import shutil
import socket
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

from test_archives import Archives, Files, sample  # noqa: F401 - the archive tests run with these
from test_systems import Systems  # noqa: F401 - and what differs between Windows, a Mac and Linux

ROOT = Path(__file__).resolve().parent.parent
DS = "Sample Design System"
PROJECT = "Sample Project"
PAGE = "New page.dc.html"
NEWEST = "claude-opus-5-6"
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
    reach it whole, as they would reach the real program. On a Mac and on Linux a line of shell does that."""
    folder.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        exe = folder / name
        exe.write_text('#!/bin/sh\nexec %s -I %s "$@"\n' % (shlex.quote(sys.executable), shlex.quote(str(ROOT / "tests" / script))), encoding="utf-8")
        exe.chmod(0o755)
        return exe
    import pip
    stub = Path(pip.__file__).parent / "_vendor" / "distlib" / ("t64-arm.exe" if "ARM" in os.environ.get("PROCESSOR_ARCHITECTURE", "") else "t64.exe")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.write(ROOT / "tests" / script, "__main__.py")
    exe = folder / name
    exe.write_bytes(stub.read_bytes() + b"#!" + sys.executable.encode() + b" -I" + bytes([10]) + buf.getvalue())
    return exe


def setUpModule():
    tmp = Path(tempfile.mkdtemp(prefix="design-studio-public-test-")).resolve()   # a Mac's temp folder lies behind a link, and Windows can give a short name for it
    S["tmp"], S["projects"] = tmp, tmp / "projects"
    make_design_system(S["projects"] / DS)
    ending = ".exe" if os.name == "nt" else ""
    S["fake_claude"] = make_stand_in(tmp / "fake", "fake_claude.py", "claude" + ending)
    S["fake_codex"] = make_stand_in(tmp / "fake-codex", "fake_codex.py", "codex" + ending)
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
    import studio_system
    for p in studio_system.own_folder().glob("design-studio-render-profile-%s-*" % S["base"].rsplit(":", 1)[1]):   # the profiles of its picture browser
        shutil.rmtree(p, ignore_errors=True)


def own_browser(case, tag):
    """studio_render in this process, with a picture browser of its own whose profiles go when the test ends."""
    import studio_render
    slots = studio_render._slots
    studio_render.use_profiles("%s-%d" % (tag, os.getpid()))
    mine = list(studio_render._slots.queue)

    def tidy():
        studio_render._slots = slots
        for p in mine:
            if p.exists():
                studio_render._stop_browsers(p)
                shutil.rmtree(p, ignore_errors=True)
    case.addCleanup(tidy)
    return studio_render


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

    def test_a_browser_that_goes_on_is_no_fault(self):   # each picture it did not wait for wrote a screenful of errors into the studio's window
        import socket
        import struct
        port = int(S["base"].rsplit(":", 1)[1])
        for _ in range(40):
            with socket.create_connection(("127.0.0.1", port)) as s:
                s.sendall(b"GET /api/thumb?project=none&path=none.html HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % port)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if os.name == "nt" else "ii", 1, 0))   # it hangs up at once
        time.sleep(1)
        self.assertNotIn("Exception occurred", (S["tmp"] / "server.log").read_text(encoding="utf-8", errors="replace"))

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

    def test_a_copy_of_a_file_is_still_of_its_kind(self):   # "photo.png-v2" was no picture any more
        folder = S["projects"] / PROJECT
        for name, copy in (("photo.png", "photo-v2.png"), ("notes.v3.md", "notes.v3-v2.md"), ("Card.dc.html", "Card-v2.dc.html"), ("LICENSE", "LICENSE-v2")):
            (folder / name).write_bytes(b"x")
            self.addCleanup((folder / name).unlink)
            self.assertEqual(post("duplicate", {"project": PROJECT, "path": name})["path"], copy)
            (folder / copy).unlink()

    def test_history_names_a_version_as_the_person_knows_it(self):   # Undo after Restore said "restore 20261228-001410-aef0f8"
        page = "Restored.html"
        for text, label in (("<h1>One</h1>", "First"), ("<h1>Two</h1>", "Larger date"), ("<h1>Three</h1>", "Another color")):
            post("file", {"project": PROJECT, "path": page, "content": text, "label": label})
        versions = get("history", project=PROJECT, path=page)["versions"]
        one = next(v for v in versions if "Larger date" in v["label"])
        post("restore", {"project": PROJECT, "path": page, "id": one["id"]})
        label = post("undo", {"project": PROJECT, "path": page})["restored"]["label"]
        self.assertEqual(label, 'Before: restore "Larger date"')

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

    def test_a_new_page_has_all_it_asks_for(self):
        """Pages opened with "1 error": they linked to a style sheet that most design systems do not have, and to Claude Design's page
        runtime, which a design system from elsewhere does not bring."""
        def asked(project, page):
            folder = (S["projects"] / project / page).parent
            links = re.findall(r'<link rel="stylesheet" href="([^"]+)"|<script src="([^"]+)"', disk(project, page))
            return [x for x in ("".join(pair) for pair in links) if not re.match(r"https?:", x) and not (folder / x).is_file()]
        kinds = [k["key"] for k in get("kinds")["kinds"]]
        self.assertGreater(len(kinds), 15)
        for kind in kinds + [None]:
            page = post("designs/new", {"project": PROJECT, "name": "New %s" % kind, **({"kind": kind} if kind else {})})["path"]
            self.assertEqual(asked(PROJECT, page), [], kind)
            if kind == "animation":
                text = disk(PROJECT, page)
                self.assertEqual([x for x in re.findall(r"M\.tween\('#(\w+)'", text) if 'id="%s"' % x not in text], [], "what the animation moves is on the page")
        r = post("projects/new", {"name": "All it asks for", "designSystem": DS})
        self.assertEqual(asked("All it asks for", r["page"]), [])
        self.assertEqual(asked(DS, post("designs/new", {"project": DS, "name": "A template of its own"})["path"]), [])

    def test_every_card_of_the_design_system_opens(self):   # a project made in the studio had the list of cards, and none of the pages behind them
        folder, manifest = S["projects"] / DS, S["projects"] / DS / "_ds_manifest.json"
        was = manifest.read_text(encoding="utf-8")
        self.addCleanup(lambda: (manifest.write_text(was, encoding="utf-8"), shutil.rmtree(folder / "preview")))
        (folder / "preview").mkdir()
        (folder / "preview" / "colors.html").write_text("<h1>Colors</h1>", encoding="utf-8")
        manifest.write_text(json.dumps(dict(json.loads(was), cards=[{"path": "preview/colors.html", "name": "Colors"}, {"path": "preview/gone.html", "name": "Gone"}])), encoding="utf-8")
        post("projects/new", {"name": "With cards", "designSystem": DS})
        cards = [c["path"] for c in get("manifest", project="With cards")["cards"]]
        self.assertEqual([c.split("/")[-1] for c in cards], ["colors.html"], "only what is there")
        self.assertTrue((S["projects"] / "With cards" / cards[0]).is_file())

    def test_a_starting_page_needs_no_name_of_the_design_system(self):
        """Each color and font of a starting page has a stand-in, for a design system that calls its own something else: the wireframes had
        no boxes, and white words on white."""
        for page in sorted((ROOT / "starters").glob("*.html")):
            text = page.read_text(encoding="utf-8")
            own = set(re.findall(r"(--[\w-]+)\s*:", text)) | {"--safe-top", "--safe-bottom"}   # its own, and those of the phone it is drawn in
            self.assertEqual(sorted(set(re.findall(r"var\(\s*(--[\w-]+)\s*\)", text)) - own), [], page.name)


class T4Settings(unittest.TestCase):
    def test_settings_are_checked_and_saved_nowhere(self):
        self.assertEqual(status_of(lambda: post("settings", {"engine": "nonsense"})), 400)
        for elsewhere in ("https://api.example.com/v1", "http://127.example.com:8080/v1", "http://127.0.0.1.example.com/v1", "http://192.168.1.20:8080/v1"):   # names that begin with "127." were taken for this PC
            self.assertEqual(status_of(lambda: post("settings", {"own_llm": {"url": elsewhere}})), 400, "local models only")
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
        post("settings", {"engine": "queue", "claude_path": str(S["fake_claude"]), "codex_path": str(S["fake_codex"]), "codex_model": "", "own_llm": {"url": ""}, "model": NEWEST})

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
        self.assertFalse(get("engine", fresh="1")["claude-code"]["old"])
        version = S["tmp"] / "fake-claude.log.version"   # an older Claude Code: the log says what it doesn't keep out
        version.write_text("2.1.300 (Claude Code)", encoding="utf-8")
        self.addCleanup(version.unlink)
        post("settings", {"model": "claude-opus-5-5"})   # it knows that one
        os.utime(S["fake_claude"], (time.time() + 60, time.time() + 60))   # as after an update
        j, _ = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page"})
        self.assertTrue(any("Your Claude Code is 2.1.300." in line for line in j["log"]), j["log"])
        self.assertEqual(get("engine", fresh="1")["claude-code"]["note"], "ready, but version 2.1.300 is too old: update it to 2.1.314 or newer")
        self.assertTrue(get("engine")["claude-code"]["old"], "Settings says 'Too old', not 'Ready'")

    def test_a_model_that_only_a_newer_claude_code_knows(self):   # "There's an issue with the selected model … Run --model to pick a different model."
        version, log = S["tmp"] / "fake-claude.log.version", S["tmp"] / "fake-claude.log"
        version.write_text("2.1.340 (Claude Code)", encoding="utf-8")
        self.addCleanup(lambda: (version.unlink(), os.utime(S["fake_claude"], (time.time() + 110, time.time() + 110))))
        os.utime(S["fake_claude"], (time.time() + 90, time.time() + 90))
        post("settings", {"claude_path": str(S["fake_claude"]), "engine": "claude-code", "model": NEWEST})
        said = "Opus 5.6 needs Claude Code 2.1.354 or newer, and yours is 2.1.340. Until you update it (claude update), Opus 5.5 does the work."
        there = get("engine", fresh="1")["claude-code"]
        self.assertEqual((there["available"], there["needs"], there["note"]), (True, said, "ready (version 2.1.340). " + said[:-1]))
        before = log.read_text(encoding="utf-8") if log.exists() else ""
        self.addCleanup(lambda: log.write_text(before, encoding="utf-8"))   # (the others look at all that is in it)
        asked = lambda: [json.loads(x)["model"] for x in log.read_text(encoding="utf-8")[len(before):].splitlines()]
        j, req = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page"})   # the one before it does the work, and is named
        self.assertEqual((j["state"], req["model"], req["model_label"], set(asked())), ("done", "claude-opus-5-5", "Opus 5.5", {"claude-opus-5-5"}))
        self.assertIn(said, j["log"])
        self.assertIn('<!-- made-by: engine="claude-code" model="claude-opus-5-5"', disk(PROJECT, PAGE))
        post("settings", {"model": "claude-opus-5-5"})
        self.assertEqual(get("engine", fresh="1")["claude-code"]["needs"], "")
        version.write_text("2.1.316 (Claude Code)", encoding="utf-8")   # and where there is none before it
        os.utime(S["fake_claude"], (time.time() + 100, time.time() + 100))
        post("settings", {"model": "claude-fable-5-2"})
        many = len(asked())
        j, req = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page"})
        self.assertEqual((j["state"], req["result"]), ("error", "Fable 5.2 needs Claude Code 2.1.321 or newer, and yours is 2.1.316. Update it (claude update), or choose another model."))
        self.assertEqual(len(asked()), many, "it was not started")

    def test_claude_code_from_npm(self):
        """npm installs a claude.cmd. Windows would hand its arguments to the command shell, so the studio starts the program behind it. On a Mac
        and on Linux it installs a link to the program."""
        npm = S["tmp"] / "npm"
        npm.mkdir(exist_ok=True)
        start = npm / ("claude.cmd" if os.name == "nt" else "claude")
        if os.name != "nt":
            start.symlink_to(S["fake_claude"])
        else:
            start.write_text('@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n:start\r\nSETLOCAL\r\nCALL :find_dp0\r\n'
                             '"%dp0%\\..\\fake\\claude.exe"   %*\r\n', encoding="ascii", newline="")
        os.utime(S["fake_claude"], (time.time() + 120, time.time() + 120))   # the test before had it say another version
        post("settings", {"claude_path": str(start), "engine": "claude-code"})
        self.assertEqual(get("engine", fresh="1")["claude-code"]["note"], "ready (version 2.1.354)")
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
        if os.name == "nt":
            start.write_text('@ECHO off\r\n"%~dp0\\node.exe" "%~dp0\\cli.js" %*\r\n', encoding="ascii", newline="")
            self.assertNotEqual(get("engine", fresh="1")["claude-code"]["path"], str(start), "never the .cmd itself")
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

    def test_a_record_that_is_being_saved_is_not_missing(self):   # now and then a page's research was "not found", when it was asked for in that moment
        from unittest import mock
        sys.path.insert(0, str(ROOT))
        import studio_research
        root, rid, real, tries = S["tmp"] / "records", "rs-20260101-000000-0000aa", Path.read_text, []
        studio_research._save(root, {"id": rid, "dir": studio_research._check_dir(None), "state": "done", "result": {"n": 1}})

        def taken(path, *a, **k):   # what Windows says for a moment while a new file is put in the old one's place
            tries.append(path)
            if len(tries) < 3:
                raise PermissionError(13, "Permission denied")
            return real(path, *a, **k)
        with mock.patch.object(Path, "read_text", taken), mock.patch.object(studio_research.studio_ai.studio_system, "WINDOWS", True):
            self.assertEqual(studio_research.status(root, rid)["result"], {"n": 1})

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
        before = get("settings")
        self.addCleanup(post, "settings", {k: before[k] for k in ("engine", "model")})
        for choice in ({"engine": "codex"}, {"engine": "own-llm"}, {"model": "claude-sonnet-5-6"}, {"engine": "claude-code", "model": "claude-haiku-5-5"}):
            self.assertEqual(ask("/api/settings", cookie, "POST", choice)[0], 200, choice)
            self.assertEqual({k: get("settings")[k] for k in choice}, choice, "a paired phone chooses who answers")
        chosen = get("settings")
        for wrong in ({"engine": "api"}, {"engine": "queue"}, {"engine": "auto"}, {"engine": "nobody"}, {"engine": ["codex"]}, {"engine": None},   # (the API costs money with every message)
                      {"model": ""}, {"model": 5}, {"model": "--help"}, {"model": "claude-opus-5-6 --help"}, {"model": "claude-opus-5-6\n"}, {"model": "gpt-5"},
                      {"claude_path": "C:/other.exe"}, {"codex_path": ""}, {"codex_model": "x"}, {"own_llm": {"command": "x"}}, {"rules_files": ["x"]}, {"projects_dir": "x"},
                      {"port": 1}, {"effort": "low"}, {"check_rounds": 1}, {"check_after_edit": False}, {"_sandbox": False},
                      {"engine": "codex", "claude_path": "C:/other.exe"}, {"model": "claude-opus-5-6", "effort": "low"}):
            self.assertEqual(ask("/api/settings", cookie, "POST", wrong)[0], 403, wrong)
            self.assertEqual(get("settings"), chosen, "nothing of it is saved: %s" % wrong)
        for odd in (["engine"], "codex", 5):   # no settings at all
            self.assertEqual(ask("/api/settings", cookie, "POST", odd)[0], 400, odd)
            self.assertEqual(get("settings"), chosen)
        self.assertEqual(ask("/api/settings", "", "POST", {"engine": "codex"})[0], 401, "a phone that is not paired")
        self.assertEqual(ask("/api/settings", "studio_phone=made-up", "POST", {"engine": "codex"})[0], 401, "a key that was never given")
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
        apart = studio_render.kept_apart("http://127.0.0.1:1/")
        self.assertLessEqual({"--disable-sync", "--allow-browser-signin=false"}, set(apart))
        self.assertEqual([x.split(",")[0] for x in apart if "disable-features" in x], ["--disable-features=msImplicitSignin"], "in one option: of two, the browser takes the last")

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

    def test_a_link_in_a_project_leads_to_nothing_outside_it(self):
        """On a Mac and on Linux git makes real links, so a project from somebody else can hold some. A page that was only pictured could read what they
        lead to, another project or the key of a model: as a folder's index.html, as an earlier version, as a saved research. Both ZIPs took it along."""
        project, away, secret = "With links", S["tmp"] / "away", b"made-up secret"
        folder, version, study = S["projects"] / project, "20260101-000000-abcdef", "rs-20260101-000000-abcdef"
        (away / "logos").mkdir(parents=True)
        for f in ("index.html", "logos/mark.svg"):
            (away / f).write_bytes(secret)
        (away / "found.json").write_text(json.dumps({"id": study, "state": "done", "result": secret.decode()}), encoding="utf-8")

        def link(at, to):
            at.parent.mkdir(parents=True, exist_ok=True)
            try:
                at.symlink_to(to, target_is_directory=to.is_dir())
            except OSError:   # on Windows that takes a right that not everybody has. A folder can be linked in another way there
                if not to.is_dir():
                    return False
                import _winapi
                _winapi.CreateJunction(str(to), str(at))
            return True
        (folder / "inside").mkdir(parents=True)
        (folder / "inside" / "index.html").write_text("its own words", encoding="utf-8")
        files = link(folder / "media" / "index.html", away / "index.html")   # (whether links to files can be made here)
        link(folder / "folder", away)
        link(folder / ".studio" / "history" / "asks.html" / (version + ".snap"), away / "index.html")
        link(folder / "research" / (study + ".json"), away / "found.json")
        link(folder / "near.html", folder / "inside" / "index.html")
        lock = link(folder / ".#asks.html", folder / "somebody@computer.4242")   # Emacs makes one like it beside a file that is open in it, and it leads nowhere
        asks = ["media/", "media/index.html", "folder/", "folder/index.html", "asks.html?studio=1&v=" + version, "/api/research?project=With%20links&id=" + study, "inside/", "inside/index.html"]
        (folder / "asks.html").write_text("""<!DOCTYPE html><title>Asks for links</title><body style="width:400px;height:300px">Asks<script>
Promise.all(%s.map(a => fetch(a).then(r => r.text().then(t => r.status + (/secret/.test(t) ? ' and the secret' : '')))))
  .then(got => fetch('/api/storage', {method: 'POST', headers: {'X-Studio': '1'}, body: JSON.stringify({project: 'With links', op: 'set', key: 'got', value: got})}));
</script></body>""" % json.dumps(asks), encoding="utf-8")
        post("thumbnail", {"project": project, "path": "asks.html"})
        got = dict(zip(asks, post("storage", {"project": project, "op": "get"})["data"].get("got") or []))
        there = "403" if files else "404"
        self.assertEqual(got, dict(zip(asks, [there, there, "403", "403", "404", "404", "200", "200"])))
        names = [f["path"] for f in get("tree", project=project)["files"]]   # with that lock in it the project could not be opened
        self.assertIn("asks.html", names)
        self.assertNotIn(".#asks.html", names)
        self.assertEqual(lock, files)
        for what, more in (("export/zip", {}), ("export/handoff", {"path": "asks.html"})):
            with zipfile.ZipFile(io.BytesIO(get_bytes(what, project=project, **more))) as z:
                out = [n for n in z.namelist() if secret in z.read(n)]
                self.assertEqual([n for n in out if files or "/folder/" not in n], [], what)
                self.assertEqual(bool(out), not files, "a junction on Windows is made by nobody but its owner: that folder comes along")
                self.assertTrue(any(n.endswith("asks.html") for n in z.namelist()), what)
                if what == "export/zip":
                    self.assertEqual("project/near.html" in z.namelist(), files, "a link that stays in the project is packed")
        if files:   # a copy keeps them links
            post("projects/duplicate", {"project": project, "name": "With links too"})
            post("duplicate", {"project": project, "path": "media"})
            for f in (S["projects"] / "With links too" / "folder", S["projects"] / "With links too" / "media" / "index.html", folder / "media-v2" / "index.html"):
                self.assertTrue(f.is_symlink(), f)

        system = S["projects"] / "A system with links"   # and what a new project takes from its design system
        self.addCleanup(shutil.rmtree, system, True)
        make_design_system(system)
        (system / "styles.css").unlink()
        link(system / "styles.css", away / "index.html")
        link(system / "fonts" / "mark.svg", away / "logos" / "mark.svg")
        link(system / "assets", away)
        post("projects/new", {"name": "From a system with links", "designSystem": system.name})
        made = S["projects"] / "From a system with links"
        self.assertTrue(list(made.rglob("colors_and_type.css")))
        self.assertEqual([f for f in made.rglob("*") if f.is_file() and secret in f.read_bytes() and (files or "assets" not in f.parts)], [])

    def test_a_copy_that_fails_leaves_nothing_behind(self):   # half a project stayed, and the next try said that the name was taken
        folder = S["projects"] / "Cannot be copied"
        folder.mkdir()
        (folder / "one.html").write_text("one", encoding="utf-8")
        (folder / "two.html").write_text("two", encoding="utf-8")
        (folder / "kept").mkdir()   # write-protected, as git's own files are
        (folder / "kept" / "three.txt").write_text("three", encoding="utf-8")
        (folder / "kept" / "three.txt").chmod(0o444)
        (folder / "kept").chmod(0o555)
        self.addCleanup(lambda: [os.chmod(p, 0o755) for name in (folder.name, "A copy") for p in (S["projects"] / name).glob("kept")])
        held = None
        if os.name == "nt":   # another program holds it
            import ctypes
            held = ctypes.windll.kernel32.CreateFileW(str(folder / "two.html"), 0x80000000, 0, None, 3, 0, None)
            self.addCleanup(lambda: held and ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(held)))
        else:
            (folder / "two.html").chmod(0)
            if os.access(folder / "two.html", os.R_OK):
                self.skipTest("root may read everything")
        with self.assertRaises(HTTPError) as e:
            post("projects/duplicate", {"project": folder.name, "name": "A copy"})
        said = json.loads(e.exception.read().decode("utf-8"))["error"]
        self.assertRegex(said, r"^Cannot be copied/two\.html could not be copied, so there is no copy: .*(denied|used by another)")
        self.assertFalse((S["projects"] / "A copy").exists())
        if os.name == "nt":
            ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(held))
            held = None
        else:
            (folder / "two.html").chmod(0o644)
        post("projects/duplicate", {"project": folder.name, "name": "A copy"})
        self.assertEqual(disk("A copy", "two.html"), "two")
        self.assertEqual(status_of(lambda: post("projects/duplicate", {"project": folder.name, "name": "A copy"})), 400, "the name is taken")
        self.assertEqual(disk("A copy", "two.html"), "two", "and what is there stays")

    def test_an_editable_slide_takes_no_picture_of_another_project(self):
        """The studio itself puts a page's plain pictures on the slide: those of its own project, as in the page's picture."""
        def square(*color):
            part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
            return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 40, 40, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress((b"\0" + bytes(color) * 40) * 40)) + part(b"IEND", b"")
        own, others = square(31, 111, 178), square(208, 2, 27)
        for f, data in ((S["projects"] / PROJECT / "own.png", own), (S["projects"] / DS / "others.png", others)):
            f.write_bytes(data)
            self.addCleanup(f.unlink)
        (S["projects"] / PROJECT / "two-pictures.html").write_text("<!DOCTYPE html><title>Two pictures</title><article style='width:600px;height:400px'><p>Words</p>"
                                                                   "<img src='own.png' width='40' height='40'><img src='../%s/others.png' width='40' height='40'></article>" % DS, encoding="utf-8")
        slides = zipfile.ZipFile(io.BytesIO(get_bytes("export/pptx", project=PROJECT, path="two-pictures.html", editable=1)))
        pictures = [slides.read(n) for n in slides.namelist() if n.startswith("ppt/media/")]
        self.assertIn(own, pictures)
        self.assertNotIn(others, pictures)

    def test_a_3d_page_has_its_picture(self):
        """What draws it is the browser's 3D part, and that has to do without a graphics card here. Each system has a way of its own for that."""
        (S["projects"] / PROJECT / "three-d.html").write_text("<!DOCTYPE html><title>3D</title><body style='margin:0'><canvas id='c' width='300' height='200' style='display:block'></canvas><script>const g = document.getElementById('c')"
                                                              ".getContext('webgl', {preserveDrawingBuffer: true}); g.clearColor(46 / 255, 125 / 255, 50 / 255, 1); g.clear(g.COLOR_BUFFER_BIT);</script>", encoding="utf-8")
        w, h, colour = png_pixel(get_bytes("export/element", project=PROJECT, path="three-d.html", css="#c", w=300, h=200), 300, 200)
        self.assertEqual((w, h), (600, 400))
        self.assertLess(max(abs(a - b) for a, b in zip(colour, (46, 125, 50))), 4, colour)

    def test_thumbs_of_a_3d_page(self):
        """Files > Thumbs is for looking at a project from somebody else before a page of it is opened. On Linux Chrome draws 3D with a part that Google doesn't
        recommend for pages from strangers, and one of 2026 did so without being told: there Thumbs draws none, whatever way a page tries."""
        project, green = "Thumbs in 3D", (46, 125, 50)
        folder = S["projects"] / project
        folder.mkdir()
        draw = "g.clearColor(46 / 255, 125 / 255, 50 / 255, 1); g.clear(g.COLOR_BUFFER_BIT);"
        shown = "const show = b => document.getElementById('c').getContext('2d').drawImage(b, 0, 0);"
        away = "const o = new OffscreenCanvas(1200, 810), g = o.getContext('webgl2') || o.getContext('webgl'); if (g) { %s %%s(o.transferToImageBitmap()); }" % draw
        for name, script in (("on the page", "const g = document.getElementById('c').getContext('webgl', {preserveDrawingBuffer: true}); if (g) { %s }" % draw),
                             ("beside the page", shown + away % "show"),
                             ("in a worker", shown + "new Worker(URL.createObjectURL(new Blob([%s]))).onmessage = e => show(e.data);" % json.dumps(away % "postMessage"))):
            (folder / (name + ".html")).write_text("<!DOCTYPE html><title>3D</title><body style='margin:0'><canvas id='c' width='1200' height='810' style='display:block'></canvas><script>%s</script>" % script, encoding="utf-8")
        post("thumbs/all", {"project": project})
        for _ in range(600):
            status = get("thumbs/status", project=project)
            if not status["running"]:
                break
            time.sleep(0.2)
        self.assertEqual((status["done"], status["failed"]), (3, 0))
        for name in ("on the page", "beside the page", "in a worker"):
            colour = png_pixel(get_bytes("thumb", project=project, path=name + ".html"), 320, 216)[2]
            if sys.platform.startswith("linux"):
                self.assertGreater(min(colour), 250, name)
            elif name != "in a worker":   # (whether that one is ready in time is another question)
                self.assertLess(max(abs(a - b) for a, b in zip(colour, green)), 4, name)

    def test_a_picture_is_cut_to_size(self):
        import studio_render
        def picture(rows, w=60, h=50):   # red at the left, blue from the 21st column on, and every row says that it is like the one above
            raw = b"".join((b"\0" + b"\xd0\x02\x1b" * 20 + b"\x1f\x6f\xb2" * (w - 20)) if y == 0 else b"\2" + bytes(w * 3) for y in range(rows))
            part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
            packed = zlib.compress(raw)
            return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + part(b"IDAT", packed[:20]) + part(b"IDAT", packed[20:]) + part(b"IEND", b"")
        f = S["tmp"] / "cut.png"
        f.write_bytes(picture(50))
        studio_render._crop(f, 30, 40)
        self.assertEqual([png_pixel(f.read_bytes(), x, 39) for x in (19, 21)], [(30, 40, (208, 2, 27)), (30, 40, (31, 111, 178))])
        f.write_bytes(picture(10))   # one that ends too early stays as it came
        studio_render._crop(f, 30, 40)
        self.assertEqual(f.read_bytes(), picture(10))

    def test_a_very_large_picture_gets_more_room(self):
        """The foot of a page of 8,000 px, exported at three times its size, was missing now and then: Edge had no memory left to draw it."""
        from unittest import mock
        import studio_render
        more = []

        def browser(args, **k):
            more.append("--force-gpu-mem-available-mb=2048" in args)
            Path(next(a for a in args if a.startswith("--screenshot="))[13:]).write_bytes(b"a picture")
            return subprocess.CompletedProcess(args, 0, "", "")
        with mock.patch.object(studio_render.subprocess, "run", browser):
            for height in (1600, 8000):
                studio_render.render({}, "http://127.0.0.1:1/", S["tmp"] / "large.png", 1200, height, scale=3)
        self.assertEqual(more, [False, True])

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

    def test_a_phone_screen_is_as_wide_as_it_says(self):   # it was laid out 492 px wide and cut off: the browser makes no narrower window
        """In the thumbnails and in the picture the AI is shown. Its own rules for a narrow screen hold, and it is as wide as its window says."""
        page = S["projects"] / PROJECT / "phone.html"
        self.addCleanup(page.unlink)
        page.write_text("<!DOCTYPE html><title>Phone</title><meta name='studio-preview' content='390x844'><style>.b{height:844px;background:#ccc}"
                        "@media(max-width:400px){.b{background:linear-gradient(90deg,#d0021b 50%,#1f6fb2 50%)}}</style><body style='margin:0'><div class='b' style='width:100vw'></div>", encoding="utf-8")
        post("thumbnail", {"project": PROJECT, "path": "phone.html"})
        data = (S["projects"] / PROJECT / ".studio/thumbs/phone.html.png").read_bytes()
        self.assertEqual([png_pixel(data, x, 100)[2] for x in (314, 326)], [(208, 2, 27), (31, 111, 178)], "red to the middle of the 640 px, blue from there on")
        import studio
        studio_render = own_browser(self, "test-phone")
        out = S["tmp"] / "phone.png"
        studio_render.page_shot({}, int(S["base"].rsplit(":", 1)[1]), S["projects"] / PROJECT, PROJECT, "phone.html", out)
        data = out.read_bytes()
        self.assertEqual([png_pixel(data, x, 800) for x in (190, 200)], [(390, 844, (208, 2, 27)), (390, 844, (31, 111, 178))])

    def test_what_a_page_hides_stays_hidden_and_an_element_keeps_its_ground(self):
        page = S["projects"] / PROJECT / "hides.html"
        self.addCleanup(page.unlink)
        page.write_text("<!DOCTYPE html><title>Hides</title><body style='margin:0'><section class='page' style='width:400px;height:300px;background:#2e7d32'>"
                        "<div style='position:absolute;left:100px;top:100px;width:100px;height:100px;background:#d0021b;visibility:hidden'></div>"
                        "<b id='words' style='display:block;width:200px;height:40px;color:#fff'>White words</b></section>", encoding="utf-8")
        z = zipfile.ZipFile(io.BytesIO(get_bytes("export/png", project=PROJECT, path="hides.html", scale=1)))
        self.assertEqual(png_pixel(z.read(z.namelist()[0]), 150, 150), (400, 300, (46, 125, 50)), "a closed menu was in the picture")
        data = get_bytes("export/element", project=PROJECT, path="hides.html", css="#words", w=200, h=40)
        self.assertEqual(png_pixel(data, 390, 70)[2], (46, 125, 50), "white words were white on white")
        # on a gradient, and through a half transparent color in one of the newer ways to write it
        page.write_text("<!DOCTYPE html><title>Grounds</title><body style='margin:0;background:#000'>"
                        "<div style='width:400px;height:100px;background:linear-gradient(90deg,#103a1c,#103a1c 50%,#1f6fb2 50%)'><b id='one' style='display:block;height:40px;color:#fff'>White</b></div>"
                        "<div style='width:400px;height:100px;background:oklch(0.35 0.12 260 / 0.5)'><b id='two' style='display:block;height:40px;color:#fff'>White</b></div>", encoding="utf-8")
        data = get_bytes("export/element", project=PROJECT, path="hides.html", css="#one", w=400, h=40)
        self.assertEqual([png_pixel(data, x, 70)[2] for x in (380, 780)], [(16, 58, 28), (31, 111, 178)], "the gradient, where it is around the words")
        self.assertLess(max(png_pixel(get_bytes("export/element", project=PROJECT, path="hides.html", css="#two", w=400, h=40), 780, 70)[2]), 90, "a dark ground")

    def test_the_package_for_developers_says_what_its_picture_shows(self):
        page = S["projects"] / PROJECT / "long.html"
        self.addCleanup(page.unlink)
        for high, says in ((5000, True), (600, False)):   # of a page that fits whole it said so too
            page.write_text("<!DOCTYPE html><title>Long</title><body style='margin:0'><div style='height:%dpx'>A page</div>" % high, encoding="utf-8")
            z = zipfile.ZipFile(io.BytesIO(get_bytes("export/handoff", project=PROJECT, path="long.html")))
            self.assertEqual("shows only its top, 1200 × 1600 px" in z.read("long/HANDOFF.md").decode("utf-8"), says, high)

    def test_a_pdfs_links_lead_to_the_studio(self):
        """The address a page is pictured from is gone after the next start, so its links to the project's files name the studio's."""
        (S["projects"] / PROJECT / "links.html").write_text("<!DOCTYPE html><title>Links</title><p><a href='other.html'>Another page</a> <a href='#foot'>Below</a>"
                                                            " <a href='https://example.com/'>A website</a> <svg width='90' height='20'><a href='drawn.html'><text y='15'>In a drawing</text></a></svg>"
                                                            "<p id='foot' style='margin-top:300px'>Foot", encoding="utf-8")
        data = get_bytes("export/pdf", project=PROJECT, path="links.html")
        at = "%s/p/%s/" % (S["base"], PROJECT.replace(" ", "%20"))
        self.assertEqual(sorted(re.findall(rb"/URI +\(([^)]*)\)", data)), sorted([(at + "other.html").encode(), (at + "drawn.html").encode(), b"https://example.com/"]))
        self.assertEqual(data[int(re.search(rb"startxref\s+(\d+)", data).group(1)):][:4], b"xref", "every part of the PDF is still where its list says")


class T8Paper(unittest.TestCase):
    """The PDF. Of a page that is made of sheets, each gets paper of its own size: they were cut to Letter, and an animation lost both its sides.
    Every other page is printed as the browser does it, and nothing is left out."""

    A4 = "".join("<p>Line %d of the text</p>" % n for n in range(1, 61))
    SITE = ("<header><h1>SITENAME</h1><p>Menu of the site</p></header>%s<section><h2>PROGRAM</h2>" + "".join("<p>Paragraph %d of a page that tells what is on, and when, and where to park.</p>" % n for n in range(1, 9))
            + "</section><footer>FOOTWORD</footer>")
    # what the page is, the page, words that have to be on the paper. All of these come on Letter sheets
    AS_BEFORE = [
        ("a website with a photo", SITE % "<figure style='width:432px;height:288px;margin:0;background:#ccc'>PHOTO</figure>", "SITENAME PHOTO PROGRAM FOOTWORD"),
        ("a website with a film", SITE % "<div style='width:1280px;height:720px;background:#ccc'>FILM</div>", "SITENAME PROGRAM FOOTWORD"),
        ("a website with a card", SITE % "<div style='width:320px;height:200px;box-shadow:0 2px 10px #0004'>CARD</div>", "SITENAME CARD PROGRAM FOOTWORD"),
        ("a blog", "<header>SITENAME</header><article><h1>STORY</h1>" + A4[:900] + "</article><aside>ASIDE</aside><footer>FOOTWORD</footer>", "SITENAME STORY ASIDE FOOTWORD"),
        ("a carousel on a website", SITE % "<div style='display:flex'><div class='slide' style='flex:0 0 620px;height:260px'>CAKES</div><div class='slide' style='flex:0 0 620px;height:260px'>DOGS</div></div>", "SITENAME CAKES PROGRAM FOOTWORD"),
        ("a body that is called a page", "<body class='page page-id-7' style='min-height:1056px'><h1>TITLE</h1><p>WORDS</p><footer>FOOTWORD</footer>", "TITLE WORDS FOOTWORD"),
        ("words over the foot of a sheet", "<div class='page' style='width:816px;height:1056px;padding:48px'>" + A4 + "<p>LASTWORD</p></div>", "LASTWORD"),
        ("a document that flows", "<div class='page' style='width:816px;min-height:1056px;padding:48px'>" + A4 + A4 + "<p>LASTWORD</p></div>", "LASTWORD"),
        ("margins, and no size", "<style>@page{margin:1in}</style><section class='page' style='width:6.5in;height:5in'>ONE</section><section class='page' style='width:6.5in;height:5in'>TWO</section>", "ONE TWO"),
        ("a footer for paper only", "<style>.foot{display:none}@media print{.foot{display:block}}</style><section class='page' style='width:700px;height:400px'>ONE</section><div class='foot'>PRINTFOOT</div>", "ONE PRINTFOOT"),
        ("pages that only paper shows", "<style>.page{display:none;width:700px;height:400px}.page.on{display:block}@media print{.page{display:block}}</style><div class='page on'>ONE</div><div class='page'>TWO</div><div class='page'>THREE</div>", "ONE TWO THREE"),
        ("slides that paper shows", "<style>.page{width:700px;height:400px;visibility:hidden;transition:all .5s}.on{visibility:visible}@media print{.page{visibility:visible}}</style><div class='page on'>ONE</div><div class='page'>TWO</div>", "ONE TWO"),
        ("slides that paper makes solid", "<style>.page{width:700px;height:400px;opacity:0;transition:opacity .5s}.on{opacity:1}@media print{.page{opacity:1}}</style><div class='page on'>ONE</div><div class='page'>TWO</div>", "ONE TWO"),
        ("sheets that flow on paper", "<style>.page{width:700px;height:400px}@media print{.page{width:auto;height:auto}}</style><div class='page'>ONE</div><div class='page'>TWO</div>", "ONE TWO"),
        ("a wrapper as high as its words", "<div class='page' style='width:816px;height:fit-content;padding:48px'>" + A4 + A4 + "<p>LASTWORD</p></div>", "LASTWORD"),
        ("a wrapper with all of the height there is", "<div class='page' style='width:816px;height:100%;padding:48px'>" + A4 + A4 + "<p>LASTWORD</p></div>", "LASTWORD"),
        ("a chart under a sheet", "<section class='page' style='width:700px;height:400px'>ONE</section><svg width='220' height='90'><rect width='220' height='90' fill='#07c'/></svg>", "ONE"),
        ("a chart of boxes under a sheet", "<section class='page' style='width:700px;height:400px'>ONE</section><div style='width:300px;height:30px;background:#07c'></div>", "ONE"),
        ("a photo that shows through the sheets", "<div style='background:url(photo.png)'><section class='page' style='width:700px;height:400px;background:#fffa'>ONE</section></div>", "ONE"),
        ("a gradient that shows through the sheets", "<div style='background:linear-gradient(#307,#c40)'><section class='page' style='width:700px;height:400px;background:#fff3'>ONE</section></div>", "ONE"),
        ("a frame around a sheet", "<div style='border:12px solid #111;width:724px'><section class='page' style='width:700px;height:400px'>ONE</section></div>", "ONE"),
        ("a ribbon over the corner of a sheet", "<div style='padding:40px'><section class='page' style='position:relative;width:700px;height:400px'>ONE<b style='position:absolute;top:-30px;left:-20px'>RIBBON</b></section></div>", "ONE RIBBON"),
        ("a badge that lies in the box around the sheets", "<div style='position:relative;padding:30px'><section class='page' style='width:700px;height:400px'>ONE</section><section class='page' style='width:700px;height:400px'>TWO<b style='position:absolute;top:50px;right:60px'>BADGE</b></section></div>", "ONE TWO BADGE"),
        ("a shape that lies in the box around the sheets", "<div style='position:relative;padding:30px'><section class='page' style='width:700px;height:400px'>ONE</section><section class='page' style='width:700px;height:400px'>TWO<i style='position:absolute;top:0;left:0;width:60px;height:60px;background:#c00'></i></section></div>", "ONE TWO"),
        ("sheets with a number", "<ol style='padding:60px'><li class='page' style='width:700px;height:400px'>ONE</li><li class='page' style='width:700px;height:400px'>TWO</li></ol>", "1. ONE 2. TWO"),
        ("a footer in the margin", "<style>@page{@bottom-center{content:'MARGINWORD'}}</style><section class='page' style='width:700px;height:400px'>ONE</section>", "ONE MARGINWORD"),
        ("sheets in the padded box of a component", "<my-board><section class='page' style='width:700px;height:400px'>ONE</section></my-board><script>customElements.define('my-board', class extends HTMLElement { connectedCallback() {"
         " this.attachShadow({ mode: 'open' }).innerHTML = '<div style=padding:30px><slot></slot></div>'; } });</script>", "ONE"),
        ("numbers that a box around the sheets counts", "<style>body{counter-reset:n 4}.deck{counter-increment:n}.page{width:700px;height:400px}.page::before{content:'No. ' counter(n)}</style><div class='deck'><div class='page'>ONE</div></div><div class='deck'><div class='page'>TWO</div></div>", "ONE TWO No. 5 6"),
        ("rules that go by the box around the sheets", "<style>.deck{container-type:inline-size}@container (min-width:300px){.page{font-size:40px}}</style><div class='deck'><section class='page' style='width:700px;height:400px'>ONE</section></div>", "ONE"),
        ("an effect on the box around a sheet", "<div style='filter:grayscale(1)'><section class='page' style='width:700px;height:400px;background:#f60'>ONE</section></div>", ""),   # (a picture in the PDF, without words)
        ("a thin frame around a sheet", "<div style='border:3px double #8a6d1d;width:706px'><section class='page' style='width:700px;height:400px'>ONE</section></div>", "ONE"),
        ("words over the top of a slide", "<style>.slide{position:relative;margin:56px;width:700px;height:400px}.slide::before{content:'LABEL';position:absolute;top:-30px}</style><div class='slide'>ONE</div><div class='slide'>TWO</div>", "LABEL ONE TWO"),
        ("small logos under a sheet", "<section class='page' style='width:700px;height:400px'>ONE</section><p>" + "<svg width='44' height='44'><rect width='44' height='44' fill='#07c'/></svg>" * 3 + "</p>", "ONE"),
        ("a code of small boxes under a sheet", "<section class='page' style='width:700px;height:400px'>ONE</section><table>" + ("<tr>" + "<td style='width:8px;height:8px;background:#000'></td><td></td>" * 6 + "</tr>") * 9 + "</table>", "ONE"),
        ("bars with their names under a sheet", "<section class='page' style='width:700px;height:400px'>ONE</section><div style='width:300px;height:60px;background:#07c'>BARONE</div>", "ONE BARONE"),
        ("a screen that scrolls", "<div class='page' style='width:700px;height:400px;overflow-y:auto'>" + "<p>Row</p>" * 40 + "</div>", "Row"),
        ("a refused page keeps its rules", "<style>:root{--c:#1d3557}.page{width:700px;height:400px;background:var(--c);background-size:cover;padding:4vh}</style><img width='120' height='60'><section class='page'>ONE</section>", "ONE"),
        ("a title that lies on the sheet from outside", "<div style='position:relative'><section class='page' style='width:700px;height:400px'>ONE</section><h1 style='position:absolute;top:140px;left:60px'>TITLEWORD</h1></div>", "ONE TITLEWORD"),
        ("a title slide with a name of its own", "<section class='title-slide' style='width:700px;height:400px'><h1>TITLEWORD</h1></section>" + "<section class='slide' style='width:700px;height:400px'>ONE</section>" * 2, "TITLEWORD ONE"),
        ("a chart with a link beside the sheets", "<section class='page' style='width:700px;height:400px'>ONE</section><div><p style='width:80px;height:60px;background:#c00'></p>SALES <a href='x.html'>Source</a></div>", "ONE SALES Source"),
        ("sheets in another order than in the file", "<div style='display:flex;flex-direction:column'>" + "".join("<section class='page' style='flex:none;width:700px;height:400px;order:%d'>%s</section>" % x for x in ((2, "SECOND"), (1, "FIRST"))) + "</div>", "FIRST SECOND"),
        ("slides that show when paper comes", "<style>.slide{width:700px;height:400px;display:none}.on{display:block}</style><div class='slide on'>ONE</div><div class='slide'>TWO</div><script>matchMedia('print').addEventListener('change', () => document.querySelectorAll('.slide').forEach(s => s.classList.add('on')))</script>", "ONE"),
        ("a page longer than any paper", "<div class='page' style='width:700px;height:20000px'>ONE</div>", "ONE"),
        ("cards to cut out", "<div style='display:grid;grid-template-columns:288px 288px'>" + "".join("<div style='width:288px;height:180px'>CARD%d</div>" % n for n in range(8)) + "</div>", "CARD0 CARD7"),
    ]
    SHEETS = [
        ("a table with words beside the sheets, and one on a zoomed canvas", "Three of them<div style='display:flex;gap:40px;padding:40px;zoom:.5'><section class='page' style='flex:none;width:1080px;height:1080px;background:#1f6fb2'>POSTONE</section><p>Beside</p>"
         "<section class='page' style='flex:none;width:1080px;height:1352px'>POSTTWO</section></div><div style='position:relative'><section class='page' style='position:absolute;left:90px;top:900px;width:1280px;height:720px;transform:rotate(2deg)'>POSTTHREE</section></div>",
         [(1080, 1080), (1080, 1352), (1280, 720)], "POSTONE POSTTWO POSTTHREE"),
        ("slides that lie on each other", "<div style='position:relative;width:960px;height:540px'>" + "".join("<div class='slide' style='position:absolute;inset:0;width:960px;height:540px;visibility:%s'>SLIDE%d</div>" % (v, n) for n, v in enumerate(("visible", "hidden", "hidden"))) + "</div>",
         [(960, 540)], "SLIDE0"),
        ("sheets for a wide window: their rules and sizes stay as they are there", "<style>.page{width:1100px;height:700px}.side{display:none}@media (min-width:1000px){.side{display:block}.foot{display:none}}h1{font-size:9vw}</style>"
         + "".join("<section class='page'><h1>SHEET%d is as WIDE</h1><p class='side'>SIDEWORD</p><p class='foot'>NARROWWORD</p></section>" % n for n in (1, 2)), [(1100, 700)] * 2, "SHEET1 SIDEWORD SHEET2 WIDE"),
        ("bare words before the sheets count as no part", "<style>.page{width:700px;height:400px}.page:nth-child(odd){background:linear-gradient(#fff,#07c)}</style>```html<div class='page'>ONE</div><div class='page'>TWO</div>```", [(700, 400)] * 2, "ONE TWO"),
        ("a heading whose margin lies outside of the sheet", "<section class='page' style='width:700px;height:300px'><h1>TOPWORD</h1></section><section class='page' style='width:700px;height:300px'><h1>SECOND</h1></section>", [(700, 300)] * 2, "TOPWORD SECOND"),
        ("slides that the page shows itself before it is printed", "<style>.slide{width:700px;height:400px;display:none}.on{display:block}</style><div class='slide on'>ONE</div><div class='slide'>TWO</div><script>onbeforeprint = () => document.querySelectorAll('.slide').forEach(s => s.classList.add('on'))</script>", [(700, 400)] * 2, "ONE TWO"),
        ("words that fade in", "<style>@keyframes in{to{opacity:1}}.page{width:700px;height:400px}h1{opacity:0;animation:in .6s .2s forwards}</style><section class='page'><h1>FADEWORD</h1></section>", [(700, 400)], "FADEWORD"),
        ("a circle over the foot of each", "<style>.slide{position:relative;width:700px;height:400px}.slide i{position:absolute;bottom:-90px;right:-60px;width:200px;height:200px;border-radius:50%;background:#fc0}</style><div class='slide'>ONE<i></i></div><div class='slide'>TWO<i></i></div>", [(700, 400)] * 2, "ONE TWO"),
        ("a hair over the foot of each", "<style>.slide{width:700px;height:400px;margin:40px auto}h2{height:100px;margin:0}</style>" + "<div class='slide'><h2>ONE</h2><div style='height:300.6px;background:#dde'></div></div>" * 3, [(700, 400)] * 3, "ONE"),
        ("a circle over the foot of slides that cut it off", "<style>.slide{position:relative;width:700px;height:400px;overflow:hidden}.slide i{position:absolute;bottom:-90px;right:-60px;width:200px;height:200px;border-radius:50%;background:#fc0}</style>"
         "<div class='slide'>ONE<i></i></div><div class='slide'>TWO<i></i></div>", [(700, 400)] * 2, "ONE TWO"),
        ("a tint over the color of the box around it", "<div style='background:#0b1020'><section class='slide' style='width:700px;height:400px;color:#fff;background:linear-gradient(#7850ff55,transparent) center/cover'>ONE</section></div>", [(700, 400)], "ONE"),
        ("a circle over the top of each", "<style>.page{position:relative;width:700px;height:400px;margin:120px 0}.page i{position:absolute;top:-110px;width:220px;height:220px;border-radius:50%;background:#07c}</style><div class='page'>ONE<i></i></div><div class='page'>TWO<i></i></div>", [(700, 400)] * 2, "ONE TWO"),
        ("a watermark on every sheet", "<style>body::after{content:'PAID';position:fixed;top:40%;left:40%;font-size:60px}</style><section class='page' style='width:700px;height:400px'>ONE</section><section class='page' style='width:700px;height:400px'>TWO</section>", [(700, 400)] * 2, "ONE TWO PAID"),
        ("a menu that only the screen has", "<style>@media print{nav{display:none}}</style><nav>Print this page now <img src='logo.png' width='90' height='60'></nav><section class='page' style='width:700px;height:400px'>ONE</section>", [(700, 400)], "ONE"),
        ("sheets as wide as the window", "<style>.page{width:min(1100px,100vw);aspect-ratio:11/8.5;display:flex;justify-content:space-between}</style><div class='page'><b>LEFTWORD</b><b>RIGHTWORD</b></div>", [(1100, 851)], "LEFTWORD RIGHTWORD"),
        ("a gradient that a drawing beside the sheet holds", "<svg width='0' height='0' style='position:absolute'><defs><linearGradient id='gold'><stop stop-color='#d0021b'/><stop offset='1' stop-color='#1f6fb2'/></linearGradient></defs></svg>"
         "<section class='page' style='width:700px;height:400px'>GOLD<svg width='300' height='60'><rect width='300' height='60' fill='url(#gold)'/></svg></section>", [(700, 400)], "GOLD"),
    ]

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "tests"))
        import pdf_reader
        cls.read = staticmethod(pdf_reader.read)

    def printed(self, pages):
        """{name: what its PDF holds}, two at a time (the studio has two picture browsers)."""
        from concurrent.futures import ThreadPoolExecutor

        def one(n_and_page):
            n, (name, text) = n_and_page
            f = S["projects"] / PROJECT / ("paper-%d.html" % n)
            f.write_text("<!DOCTYPE html><title>Paper</title><style>*{box-sizing:border-box}</style>" + text, encoding="utf-8")
            self.addCleanup(f.unlink)
            return name, self.read(get_bytes("export/pdf", project=PROJECT, path=f.name))
        with ThreadPoolExecutor(2) as two:
            return dict(two.map(one, enumerate(pages)))

    def test_every_other_page_is_printed_as_the_browser_does_it(self):
        made = self.printed([(name, text) for name, text, _ in self.AS_BEFORE])
        for name, _, words in self.AS_BEFORE:
            with self.subTest(name):
                there = " ".join(p["words"] for p in made[name]["pages"]).split()
                self.assertEqual({p["px"] for p in made[name]["pages"]}, {(816, 1056)}, "Letter")
                self.assertEqual([w for w in words.split() if w not in there], [], "left out")

    def test_each_sheet_gets_paper_of_its_own_size(self):
        made = self.printed([(name, text) for name, text, _, _ in self.SHEETS])
        for name, _, sizes, words in self.SHEETS:
            with self.subTest(name):
                self.assertEqual([p["px"] for p in made[name]["pages"]], sizes)
                there = " ".join(p["words"] for p in made[name]["pages"]).split()
                self.assertEqual([w for w in words.split() if w not in there], [], "left out")
        self.assertGreater(made["a gradient that a drawing beside the sheet holds"]["shadings"], 0, "the gradient is gone")
        self.assertEqual(made["bare words before the sheets count as no part"]["shadings"], 1, "only the first has the gradient")
        self.assertIn("#0b1020", made["a tint over the color of the box around it"]["pages"][0]["fills"], "white words on white")
        for name in ("a circle over the foot of each", "a circle over the foot of slides that cut it off"):   # on all but the last it was drawn as if it ended at the foot
            first, last = (p["curves"] for p in made[name]["pages"])
            self.assertEqual(first, last, name)
            self.assertAlmostEqual(first[0], first[1], delta=2, msg=name)

    def test_a_3d_drawing_is_on_the_paper(self):   # there was an empty box in its place
        import pdf_reader
        green = bytes((46, 125, 50))
        for name, how in (("drawn once", "draw();"), ("drawn on and on", "(function on() { draw(); requestAnimationFrame(on); })();")):
            f = S["projects"] / PROJECT / ("3d, %s.html" % name)
            f.write_text("<!DOCTYPE html><title>3D</title><h1>CUBE</h1><canvas id='c' width='300' height='200'></canvas><script>const g = document.getElementById('c').getContext('webgl'),"
                         " draw = () => { g.clearColor(46 / 255, 125 / 255, 50 / 255, 1); g.clear(g.COLOR_BUFFER_BIT); }; %s</script>" % how, encoding="utf-8")
            pictures = [stream for head, stream in pdf_reader.objects(get_bytes("export/pdf", project=PROJECT, path=f.name)).values() if re.search(r"/Subtype\s*/Image", head) and stream]
            self.assertTrue([p for p in pictures if p.count(green) > 50000], "%s: %d pictures" % (name, len(pictures)))

    def test_a_page_is_measured_in_a_window_of_its_own_size(self):   # with the window's frame, which is not the same on every system
        made = self.printed([("size", "<meta name='studio-preview' content='1100x700'><p id='size'></p><script>onbeforeprint = () => { size.textContent = innerWidth + 'x' + innerHeight; }</script>")])
        self.assertEqual(made["size"]["pages"][0]["words"], "1100x700")

    def test_the_studios_own_formats(self):
        for kind, sizes in (("animation", [(1280, 720)]), ("social", [(1080, 1080), (1080, 1351), (1080, 1920)]), ("document", [(816, 1056)])):
            page = post("designs/new", {"project": PROJECT, "name": "Paper " + kind, "kind": kind})["path"]
            self.assertEqual([p["px"] for p in self.read(get_bytes("export/pdf", project=PROJECT, path=page))["pages"]], sizes, kind)

    def test_a_page_that_names_its_paper_gets_that(self):
        made = self.printed([("own", "<style>@media print{@page{size:8.5in 11in;margin:0}}</style><body style='margin:0'><section class='page' style='width:612px;height:792px'>One</section>")])
        self.assertEqual([p["px"] for p in made["own"]["pages"]], [(816, 1056)])


class T9DeckSlideAlone(unittest.TestCase):
    """"PNG of the selected element" on a slide deck. deck-stage.js holds its slides in place with !important rules of its own, which win
    over the corner the studio gives the element: from the second slide on the picture was empty, and the first sat 40 px too low."""

    def test_every_slide_comes_out_whole(self):
        folder = S["projects"] / PROJECT
        component = folder / "deck-stage.js"
        if not component.exists():
            shutil.copyfile(ROOT / "starters" / "components" / "deck-stage.js", component)
            self.addCleanup(component.unlink)
        page = folder / "deck-colours.html"
        page.write_text("<!DOCTYPE html><title>Colours</title><body style='margin:0'><deck-stage width='480' height='270'>"
                        + "".join("<section data-label='Slide %d' style='background:%s'></section>" % (i, c) for i, c in enumerate(("#d0021b", "#2e7d32", "#1f6fb2"), 1))
                        + "</deck-stage><script src='deck-stage.js'></script>", encoding="utf-8")
        self.addCleanup(page.unlink)
        for n, colour in ((1, (208, 2, 27)), (3, (31, 111, 178))):   # the first, which sat low, and the last, which was empty
            data = get_bytes("export/element", project=PROJECT, path="deck-colours.html", css="deck-stage > section:nth-of-type(%d)" % n, w=480, h=270)
            self.assertEqual(png_pixel(data, 10, 10), (960, 540, colour), "slide %d: its top left corner is the picture's" % n)
            self.assertEqual(png_pixel(data, 950, 530)[2], colour, "slide %d: and so is its bottom right corner" % n)


class T9OnACanvas(unittest.TestCase):
    """A page or an element that is alone in its picture lies at the window's top left corner. A canvas that is moved or zoomed holds it
    elsewhere, and what lies around it can cut it there: the picture showed another part of it, or nothing."""
    BOX = "background:linear-gradient(90deg,#d0021b 50%,#1f6fb2 50%);border-bottom:40px solid #2e7d32;box-sizing:border-box"
    RED, GREEN, BLUE = (208, 2, 27), (46, 125, 50), (31, 111, 178)
    WHOLE = [RED, RED, BLUE, BLUE, GREEN, GREEN]

    def page(self, name, body):
        page = S["projects"] / PROJECT / name
        page.write_text("<!DOCTYPE html><html><head><meta charset='utf-8'><title>Canvas</title></head><body style='margin:0;background:#fff'>" + body + "</body></html>", encoding="utf-8")
        self.addCleanup(page.unlink)

    def corners(self, data, w, h):
        return [png_pixel(data, x, y)[2] for x, y in ((5, 5), (w // 2 - 12, 5), (w // 2 + 12, 5), (w - 6, 5), (5, h - 6), (w - 6, h - 6))]

    def test_an_element(self):
        fits = "<script>const f = () => { c.style.transform = 'translate(10px,20px) scale(' + Math.min(innerWidth / 1600, innerHeight / 900) + ')'; }; f(); addEventListener('resize', f);</script>"
        for name, canvas, own, after, w, h in (("half-size", "transform:translate(120px,90px) scale(.5);width:1200px", "", "", 200, 100),
                                               ("fits-the-window", "width:1600px;height:900px", "", fits, 300, 150),
                                               ("its-own-scale", "", "transform:scale(1.5)", "", 600, 300),
                                               ("fits-by-an-observer", "width:1600px;height:900px", "", fits.replace("addEventListener('resize', f)", "document.body.style.height = '100vh'; new ResizeObserver(f).observe(document.body)"), 400, 200),
                                               ("turned", "", "transform:rotate(10deg)", "", 400, 200),
                                               ("in-a-turned-parent", "transform:rotate(12deg);margin:150px", "", "", 400, 200),
                                               ("in-a-slanted-section", "clip-path:polygon(0 60%,100% 20%,100% 100%,0 100%);height:500px", "", "", 400, 200),
                                               ("in-a-glass-card", "backdrop-filter:blur(8px);overflow:hidden;margin:80px;width:700px;height:300px", "", "", 400, 200),
                                               ("in-a-card-that-keeps-to-itself", "contain:paint;margin:80px;width:300px;height:200px", "", "", 400, 200),
                                               ("in-a-part-that-waits-below", "margin-top:4000px;content-visibility:auto", "", "", 400, 200),
                                               ("with-slow-changes", "transform:translate(80px,40px) scale(.7)", "", "<style>*{transition:all 1s}</style>", 400, 200),
                                               ("in-a-component", "", "", "<script>customElements.define('my-card', class extends HTMLElement { connectedCallback() { this.attachShadow({mode: 'open'}).innerHTML ="
                                                " '<div style=\"margin:90px;width:200px;height:90px;overflow:hidden;transform:scale(.8)\"><slot></slot></div>'; } }); const b = document.getElementById('box'), m = document.createElement('my-card');"
                                                " b.replaceWith(m); m.append(b);</script>", 400, 200)):
            with self.subTest(name):
                self.page("t9-%s.html" % name, "<div id='c' style='transform-origin:0 0;%s'><div style='height:60px'></div><div id='box' style='margin-left:200px;width:400px;height:200px;%s;%s'></div></div>%s"
                          % (canvas, self.BOX, own, after))
                data = get_bytes("export/element", project=PROJECT, path="t9-%s.html" % name, css="#box", w=w, h=h)
                self.assertEqual(png_pixel(data, 0, 0)[:2], (2 * w, 2 * h))
                self.assertEqual(self.corners(data, 2 * w, 2 * h), self.WHOLE)

    def test_a_narrow_one(self):   # Edge makes no window under 50 px, so an icon had a white strip beside it
        self.page("t9-narrow.html", "<div id='box' style='width:24px;height:140px;%s'></div>" % self.BOX)
        data = get_bytes("export/element", project=PROJECT, path="t9-narrow.html", css="#box", w=24, h=140)
        self.assertEqual(png_pixel(data, 0, 0)[:2], (48, 280))
        self.assertEqual([png_pixel(data, x, y)[2] for x, y in ((2, 2), (45, 2), (45, 277))], [self.RED, self.BLUE, self.GREEN])

    def test_a_drawing_on_a_canvas(self):   # which has a size of its own too, whatever the zoom, and may have a border
        self.page("t9-drawing.html", "<div style='transform:scale(.5);transform-origin:0 0'><svg id='box' width='60' height='150' style='margin:40px;display:block'><rect width='30' height='150' fill='#d0021b'/>"
                  "<rect x='30' width='30' height='150' fill='#1f6fb2'/></svg></div><div style='zoom:.5'><svg id='framed' width='60' height='150' style='border:10px solid #2e7d32'><rect width='60' height='150' fill='#d0021b'/></svg></div>")
        data = get_bytes("export/element", project=PROJECT, path="t9-drawing.html", css="#box", w=60, h=150)
        self.assertEqual([png_pixel(data, x, y) for x, y in ((3, 3), (116, 296))], [(120, 300, self.RED), (120, 300, self.BLUE)])
        data = get_bytes("export/element", project=PROJECT, path="t9-drawing.html", css="#framed", w=80, h=170)
        self.assertEqual([png_pixel(data, x, y) for x, y in ((3, 3), (156, 336), (24, 24), (136, 316))], [(160, 340, c) for c in (self.GREEN, self.GREEN, self.RED, self.RED)])

    def test_an_element_of_a_page_that_goes_by_its_window(self):
        """The picture was taken in a window as small as the element. One of three cards in a row came out as a narrow strip, and what only a
        wide window shows not at all. The editor says how wide its window is, and what size and paddings the element has there."""
        self.page("t9-window.html", "<style>html{scrollbar-width:none}.row{display:flex;gap:20px;padding:20px}.row>div{flex:1;height:150px} #menu{display:none;width:300px;height:90px}"
                  " @media(min-width:900px){#menu{display:block}} #pad{width:400px;padding:0 5%%;background:#ffd400}#pad>i{display:block;height:80px} #fits{min-width:30%%;width:90px;height:120px}"
                  " #words{display:inline-block;font:10.3px Arial;background:#fff}#words>i{display:inline-block;width:40.3px;height:60px} td{padding:0;height:50px}"
                  " i,.box{%s}</style><div class='row'><div></div><div id='third' class='box'></div><div></div></div><div id='menu' class='box'></div><main style='width:1000px'><div id='pad'><i></i></div><div id='fits' class='box'></div></main>"
                  "<div style='transform:scale(.4);transform-origin:0 0'><span id='words'><i></i> <i></i></span><p><b id='line' style='font:10.3px/1 Arial'><u></u> <u></u></b></div>"
                  "<table style='border-spacing:8px'><tr id='apart'><td style='width:100px;background:#d0021b'></td><td style='width:100px;background:#1f6fb2'></td></tr></table>"
                  "<div style='display:table;width:300px'><div id='divs' style='display:table-row'><span style='display:table-cell;width:30%%;height:40px;background:#d0021b'></span><span style='display:table-cell;background:#1f6fb2'></span></div></div>"
                  "<table style='border-collapse:collapse'><tr><td rowspan='2' style='width:100px'></td><td style='width:100px'></td></tr><tr id='under'><td style='background:#1f6fb2'></td></tr></table>"
                  "<p><b id='link' style='font:20px/60px Arial'><u></u></b><style>u{display:inline-block;width:40.3px;height:14px;background:#d0021b}</style>"
                  "<table style='width:70%%;border-collapse:collapse'><tr id='cells'><td style='width:20%%;background:#d0021b'></td><td style='background:#2e7d32'></td><td style='width:30%%;background:#1f6fb2'></td></tr></table>"
                  "<div id='over' style='width:300px'><i style='display:block;margin-top:50px;height:120px'></i></div>"
                  "<div id='wrapped' style='width:300px'><div style='display:contents'><i style='display:block;position:relative;top:10%%;margin-top:50px;height:120px'></i></div></div>"
                  "<div id='share' style='width:300px'><div style='height:100%%'><i style='display:block;height:80px;border:0'></i></div><p style='margin:0;height:40px;background:#2e7d32'></p></div>"
                  "<table><tr id='tall'><td style='width:100px;height:60px;padding:20px 0;vertical-align:bottom;background:#ffd400'><i style='display:block;height:20px;border:0'></i></td></tr></table>"
                  "<table id='table' style='width:300px;border-spacing:0'><caption style='height:40px;background:#ffd400'></caption><tr><td style='height:50px;background:#d0021b'></td></tr><tr><td style='height:50px;background:#2e7d32'></td></tr></table>"
                  "<table><tr id='span'><td rowspan='2' style='width:50px'></td><td style='width:50px;height:60px;background:#ffd400'><i style='display:block;height:20px;border:0'></i></td></tr><tr><td></td></tr></table>"
                  "<table><tr><td style='height:200px'></td><td id='cell' style='width:100px;background:#ffd400'><i style='display:block;height:80px'></i></td></tr></table>"
                  "<script>addEventListener('load', () => { document.title = JSON.stringify([innerWidth, Object.fromEntries([...document.querySelectorAll('[id]')].map(e => [e.id, window.__studioOwn(e)]))]); });</script>" % self.BOX)
        dom = own_browser(self, "test-window").dump_dom({}, "%s/p/%s/t9-window.html?studio=1" % (S["base"], PROJECT.replace(" ", "%20")))
        window, asked = json.loads(re.search(r"<title>(.*?)</title>", dom).group(1))

        def picture(name):
            w, h = (math.ceil(asked[name][k]) for k in "wh")
            data = get_bytes("export/element", project=PROJECT, path="t9-window.html", css="#" + name, w=w, h=h, own=asked[name]["own"], window=window)
            self.assertEqual(png_pixel(data, 0, 0)[:2], (2 * w, 2 * h), name)
            return data, 2 * w, 2 * h
        for name, width in (("third", (window - 80) / 3), ("menu", 300), ("fits", 300), ("over", 300), ("wrapped", 300), ("share", 300)):   # the margins over the first parts of two lie outside of them
            data, w, h = picture(name)
            self.assertAlmostEqual(w / 2, width, delta=1, msg=name)
            self.assertEqual(self.corners(data, w, h), self.WHOLE, name)
        data, w, h = picture("pad")   # 5 % of its column, not of the window
        self.assertEqual([png_pixel(data, x, 9)[2] for x in (94, 106, w - 106, w - 94)], [(255, 212, 0), self.RED, self.BLUE, (255, 212, 0)])
        data, w, h = picture("words")   # on a zoomed canvas its size is known by the whole px: a little less, and the second one went to the next line
        self.assertEqual([png_pixel(data, x, 20)[2] for x in (4, 74, w - 74, w - 6)], [self.RED, self.BLUE] * 2)
        data, w, h = picture("line")
        self.assertEqual([png_pixel(data, x, 6)[2] for x in (6, w - 6)], [self.RED] * 2)
        data, w, h = picture("apart")   # and the gap around the cells stays outside
        self.assertEqual((w, h, [png_pixel(data, x, y)[2] for x, y in ((3, 3), (w - 4, h - 4))]), (416, 100, [self.RED, self.BLUE]))
        data, w, h = picture("divs")   # a table made of other tags
        self.assertEqual([png_pixel(data, round(w * at), 40)[2] for at in (.02, .28, .32, .98)], [self.RED, self.RED, self.BLUE, self.BLUE])
        data, w, h = picture("under")   # a cell of the row above reaches into this one: its place stays
        self.assertEqual([png_pixel(data, round(w * at), 50)[2] for at in (.02, .48, .52, .98)], [(255, 255, 255)] * 2 + [self.BLUE] * 2)
        data, w, h = picture("link")   # words in a line lie where they do in it, whatever the line's height
        self.assertEqual((h < 60, png_pixel(data, 20, 20)[2], png_pixel(data, 20, h - 3)[2]), (True, self.RED, (255, 255, 255)))
        data, w, h = picture("cell")   # what is in the middle of its height stays there
        self.assertEqual([png_pixel(data, 20, y)[2] for y in (110, 130, 270, 290)], [(255, 212, 0), self.RED, self.GREEN, (255, 212, 0)])
        data, w, h = picture("tall")   # and what is at its foot, there: the cell is as high as it was, with its paddings
        self.assertEqual((h, [png_pixel(data, 20, y)[2] for y in (110, 130, 150, 170)]), (200, [(255, 212, 0), self.RED, self.RED, (255, 212, 0)]))
        data, w, h = picture("table")   # its caption counts once
        self.assertEqual((h, [png_pixel(data, 20, y)[2] for y in (70, 90, 170, 190, 270)]), (280, [(255, 212, 0), self.RED, self.RED, self.GREEN, self.GREEN]))
        data, w, h = picture("span")   # not one that goes on in the next row
        self.assertEqual([png_pixel(data, w - 90, y)[2] for y in (30, 60, 90)], [(255, 212, 0), self.RED, (255, 212, 0)])
        data, w, h = picture("cells")   # each as wide as in its table
        self.assertEqual([png_pixel(data, round(w * at), 40)[2] for at in (.01, .19, .21, .69, .71, .99)], [c for c in (self.RED, self.GREEN, self.BLUE) for _ in (1, 2)])

    def test_a_page(self):
        def one(style):
            return "<section class='page' style='%s;%s'></section>" % (style, self.BOX)
        self.page("t9-wide.html", one("height:240px"))
        wide = get("measure", project=PROJECT, path="t9-wide.html")["measure"]["window"]   # on Windows the window has a frame at its sides, on Linux it has none
        self.assertIn(wide, (1576,) if os.name == "nt" else range(1400, 1601))
        for name, body, w, h, foot in (("moved", "<div style='transform:translate(120px,90px)'>" + one("width:612px;height:792px") + "</div>", 612, 792, 752),
                                       ("held-where-it-was", "<div style='will-change:transform'>" + one("width:360px;height:240px") + "</div>", 360, 240, 200),
                                       ("its-own-scale", one("width:360px;height:240px;transform:scale(.5);transform-origin:0 0"), 180, 120, 100),
                                       ("turned", "<div style='padding:80px'>" + one("width:360px;height:240px;transform:rotate(-4deg)") + "</div>", 360, 240, 200),
                                       ("as-wide-as-its-column", "<main style='max-width:900px;padding:30px'>" + one("height:240px;min-width:100%") + "</main>", 900, 240, 200),
                                       ("with-room-around-its-words", "<main style='max-width:900px'>" + one("box-sizing:content-box!important;height:200px;padding:0 60px") + "</main>", 900, 240, 200),
                                       ("half-as-wide-as-the-window", one("width:50vw;max-width:90%;height:240px"), wide // 2, 240, 200),
                                       ("zoomed", "<div style='zoom:.75'>" + one("height:240px") + "</div>", wide, 180, 150),
                                       ("as-high-as-its-row", "<div style='display:flex'>" + one("flex:1") + "<section class='page' style='flex:1;height:300px'></section></div>", wide // 2, 300, 260),
                                       ("half-as-high-as-its-stage", "<div style='height:600px;transform:translate(9px,9px)'>" + one("width:360px;height:50%") + "</div>", 360, 300, 260),
                                       ("with-a-padding-of-its-column", "<main style='width:800px'>" + one("box-sizing:content-box!important;width:600px;height:200px;padding:0 10%") + "</main>", 760, 240, 200),
                                       ("whose-first-part-has-a-margin", "<section class='page' style='width:360px;background:#999'><header style='margin-top:20px'><i style='display:block;margin:60px 0;height:240px;%s'></i></header></section>" % self.BOX, 360, 240, 200),
                                       ("with-its-parts-in-columns", "<section class='page' style='width:360px;column-count:2;column-gap:0'>" + "".join("<div style='height:66.328125px;break-inside:avoid;background:%s'></div>" % c
                                                                       for c in ("#d0021b", "#d0021b", "#2e7d32", "#1f6fb2", "#1f6fb2", "#2e7d32")) + "</section>", 360, 199, 133),   # with a hair less, the third one goes on in the next column
                                       ("whose-first-part-has-a-margin-below-0", "<div style='padding-top:60px'><section class='page' style='width:360px'><i style='display:block;margin:-30px 0 0;height:240px;%s'></i></section></div>" % self.BOX, 360, 240, 200),
                                       ("whose-part-wants-all-of-a-height-that-is-not-set", "<section class='page' style='width:360px;min-height:100px'><div style='height:100%%'><i style='display:block;height:200px;%s;border:0'></i></div>"
                                        "<p style='margin:0;height:40px;background:#2e7d32'></p></section>" % self.BOX, 360, 240, 200),   # so it gets what its words need. Of one that is set it does get all:
                                       ("turned-and-the-same", "<section class='page' style='width:360px;margin:80px;transform:rotate(-4deg)'><div style='height:100%%'><i style='display:block;height:200px;%s;border:0'></i></div>"
                                        "<p style='margin:0;height:40px;background:#2e7d32'></p></section>" % self.BOX, 360, 240, 200),
                                       ("that-is-a-table-with-a-caption", "<table class='page' style='width:360px;border-spacing:0'><caption style='height:100px;padding:0;background:linear-gradient(90deg,#d0021b 50%,#1f6fb2 50%)'></caption>"
                                        "<tr><td style='height:100px;padding:0;background:linear-gradient(90deg,#d0021b 50%,#1f6fb2 50%)'></td></tr><tr><td style='height:40px;padding:0;background:#2e7d32'></td></tr></table>", 360, 240, 200),
                                       ("whose-part-is-as-high-as-it", "<div style='display:flex;height:240px'><section class='page' style='width:360px'><i style='display:block;height:100%%;%s'></i></section></div>" % self.BOX, 360, 240, 200),
                                       ("that-goes-by-its-window", "<style>i{display:block;width:25vw;height:240px;%s}@media(max-width:700px){i{background:#999!important}}</style><section class='page' style='width:394px'><i></i></section>" % self.BOX, 394, 240, 200),
                                       ("whose-script-never-rests", "<div id='c' style='transform:translate(120px,90px)'>" + one("width:360px;height:240px") + "</div><script>const was = c.getAttribute('style');"
                                        " new MutationObserver(() => { if (c.getAttribute('style') !== was) c.setAttribute('style', was); }).observe(c, {attributes: true})</script>", 360, 240, 200),
                                       ("on-a-canvas-that-moves-on-and-on", "<div id='c'>" + one("width:360px;height:240px") + "</div><script>let n = 0; const t = setInterval(() => {"
                                        " c.style.transform = 'translate(' + ++n + 'px,40px) scale(.5)'; if (n === 90) clearInterval(t); }, 8);</script>", 180, 120, 100),
                                       ("small-in-a-small-window", "<div id='c' style='width:1600px;height:900px;transform-origin:0 0'>" + one("width:800px;height:450px") + "</div>"
                                        "<script>const f = () => { c.style.transform = 'scale(' + innerWidth / 8000 + ')'; }; f(); addEventListener('resize', f);</script>", round(wide / 10), round(wide * 450 / 8000), round(wide * 410 / 8000))):
            with self.subTest(name):
                self.page("t9-page-%s.html" % name, body)
                z = zipfile.ZipFile(io.BytesIO(get_bytes("export/png", project=PROJECT, path="t9-page-%s.html" % name, scale=1)))
                data = z.read(z.namelist()[0])
                self.assertEqual(png_pixel(data, 0, 0)[:2], (w, h))
                self.assertEqual(self.corners(data, w, h), self.WHOLE)
                self.assertEqual([png_pixel(data, w - 9, foot + d)[2] for d in (-3, 3)], [self.BLUE, self.GREEN], "at its own size: the strip at its foot begins where it should")
        slide = zipfile.ZipFile(io.BytesIO(get_bytes("export/pptx", project=PROJECT, path="t9-page-half-as-wide-as-the-window.html", editable=1))).read("ppt/media/image1.png")
        self.assertEqual((png_pixel(slide, 0, 0)[:2], self.corners(slide, wide, 480)), ((wide, 480), self.WHOLE), "the picture behind the text of an editable slide")
        self.assertEqual([png_pixel(slide, wide - 16, 400 + d)[2] for d in (-3, 3)], [self.BLUE, self.GREEN], "and it is not stretched")
        slide = zipfile.ZipFile(io.BytesIO(get_bytes("export/pptx", project=PROJECT, path="t9-page-that-goes-by-its-window.html", editable=1))).read("ppt/media/image1.png")
        self.assertEqual(self.corners(slide, 788, 480), self.WHOLE, "and it goes by the same window")

    def test_a_first_part_that_is_moved(self):   # it lies lower by itself: only its margin is taken off. And one that has room over it keeps that
        def one(own, first):
            return "<section class='page' style='width:360px;height:240px;%s;border:0;%s'><u style='display:block;width:20px;height:20px;background:#ffd400;%s'></u></section>" % (self.BOX, own, first)
        self.page("t9-moved-part.html", one("", "position:relative;top:12px;margin-top:30px") + one("margin-top:40px;padding-top:12px", ""))
        z = zipfile.ZipFile(io.BytesIO(get_bytes("export/png", project=PROJECT, path="t9-moved-part.html", scale=1)))
        self.assertEqual([[png_pixel(z.read(n), 10, y)[2] for y in (8, 16, 28, 36)] for n in z.namelist()], [[self.RED, (255, 212, 0), (255, 212, 0), self.RED]] * 2)

    def test_the_type_of_an_editable_slide_is_as_large_as_it_is_drawn(self):
        self.page("t9-type.html", "<div style='transform:scale(.5);transform-origin:0 0'><section class='page' style='width:800px;height:500px'><h1 style='margin:0;font:40px/60px Arial;letter-spacing:4px'>Half as large</h1>"
                  "<b style='display:block;width:2px;height:2px;font:8px/9px Arial'>tiny</b></section></div>")   # too small to tell its own size from
        slide = zipfile.ZipFile(io.BytesIO(get_bytes("export/pptx", project=PROJECT, path="t9-type.html", editable=1))).read("ppt/slides/slide1.xml").decode("utf-8")
        self.assertRegex(slide, r'<a:rPr[^>]* sz="2000"[^>]* spc="200"', "20 of the 400 px that the slide is wide")
        self.assertRegex(slide, r'<a:rPr[^>]* sz="400"[^>]*>(?:(?!</a:rPr>).)*</a:rPr><a:t>tiny<')

    def test_present_shows_all_of_it(self):
        self.page("t9-margins.html", "<section class='page' style='width:450px'><i style='display:block;margin:50px 0;height:300px;%s'></i></section>" % self.BOX)
        out = S["tmp"] / "present.png"
        own_browser(self, "test-margins").render({}, "%s/p/%s/t9-margins.html?studio=1&present=1" % (S["base"], PROJECT.replace(" ", "%20")), out, 900, 600)
        self.assertEqual(self.corners(out.read_bytes(), 900, 600), self.WHOLE, "margins over its first part and under its last are not in it")
        for name, around, size, beside in (("on-a-canvas", "transform:translate(120px,90px)", "width:450px;height:300px", ""),
                                           ("as-high-as-the-one-beside-it", "display:flex", "flex:0 0 450px", "<section class='page' style='flex:1;height:300px'></section>"),
                                           ("as-high-as-its-stage", "height:300px", "width:450px;height:100%", "")):
            with self.subTest(name):
                self.page("t9-%s.html" % name, "<div style='%s'><section class='page' style='%s;%s'></section>%s</div>" % (around, size, self.BOX, beside))
                out = S["tmp"] / "present.png"
                own_browser(self, "test-present").render({}, "%s/p/%s/t9-%s.html?studio=1&present=1" % (S["base"], PROJECT.replace(" ", "%20"), name), out, 900, 600)
                self.assertEqual(self.corners(out.read_bytes(), 900, 600), self.WHOLE)

    PLACE = "document.title = [r.left, r.top, innerWidth - r.right, innerHeight - r.bottom].map(Math.round).join(' ')"

    def presented(self, studio_render, name, more=""):
        dom = studio_render.dump_dom({}, "%s/p/%s/%s?studio=1&present=1%s" % (S["base"], PROJECT.replace(" ", "%20"), name, more))
        left, top, right, bottom = map(int, re.search(r"<title>([-\d ]+)</title>", dom).group(1).split())
        self.assertEqual((left - right, top - bottom, min(left, top)), (0, 0, 0), "in the middle, and as large as the window has room for")

    def test_present_puts_it_in_its_place_for_good(self):
        for name, around in (("t9-on.html", "<script>let n = 0; const t = setInterval(() => { c.style.transform = 'translate(' + ++n + 'px,40px) scale(.5)'; if (n === 240) clearInterval(t); }, 8)</script><div id='c'>"),
                             ("t9-back.html", "<div id='c' style='transform:translate(120px,90px)'><script>let n = 0; new MutationObserver(() => { if (++n < 80) c.style.transform = 'translate(' + n + 'px,90px)'; }).observe(c, {attributes: true})</script>")):
            self.page(name, around + "<section class='page' style='width:450px;height:300px;%s'></section></div>"
                      "<script>setTimeout(() => { const r = document.querySelector('section').getBoundingClientRect(); %s; }, 5000)</script>" % (self.BOX, self.PLACE))
            with self.subTest(name):
                self.presented(own_browser(self, "test-" + name[:-5]), name)

    def test_present_leaves_the_pages_as_they_were(self):   # on to the second one, and back
        self.page("t9-there-and-back.html", "<section class='page' style='width:450px'><i style='display:block;margin:50px 0;height:300px;%s'></i></section><section class='page' style='width:300px'><p style='margin:40px 0;height:150px'>Two</p></section>"
                  "<script>const look = () => [...document.querySelectorAll('section, section > *')].slice(2).map(e => e.getAttribute('style')).join(), was = look(), go = n => postMessage({type: '__studio_present_go', index: n}, '*');"
                  "setTimeout(go, 2000, 1); setTimeout(() => { window.then = look(); go(0); }, 3000);"
                  "setTimeout(() => { const r = document.querySelector('section').getBoundingClientRect(); if (look() === was && window.then !== was) %s; }, 5000)</script>" % (self.BOX, self.PLACE))
        self.presented(own_browser(self, "test-back"), "t9-there-and-back.html")

    def test_present_does_not_wait_for_a_slow_change(self):
        """What lies around the page may take its time to change. In the time that the browser makes up for a picture nothing does, so this one runs in real time:
        a file that never comes keeps the page from having loaded, and the browser waits for that as long as it is told to."""
        from unittest import mock
        silent = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(silent.close)
        self.page("t9-slow.html", "<style>*{transition:all 1s}</style><div style='transform:translate(120px,90px) scale(.5)'><section class='page' style='width:450px;height:300px;%s'></section></div>"
                  "<img src='http://127.0.0.1:%d/a.png' style='display:none'><script>setTimeout(() => { const r = document.querySelector('section').getBoundingClientRect(); %s; }, 2500)</script>" % (self.BOX, silent.getsockname()[1], self.PLACE))
        studio_render, real = own_browser(self, "test-slow"), subprocess.run
        with mock.patch.object(studio_render.subprocess, "run", lambda args, **k: real(["--timeout=9000" if x.startswith("--virtual-time-budget") else x for x in args], **k)):
            self.presented(studio_render, "t9-slow.html", "&now=1")


class T9AnimationPictures(unittest.TestCase):
    """An animation exported as PNG, PowerPoint or hand-off is its last picture, as its thumbnail is, and not its empty first moment. A page
    shows its end when its address says ?picture=1 (anim-stage.js does), so every address that pictures a page must say so."""

    PAGE = ("<!DOCTYPE html><title>Animation</title><body style='margin:0'><div data-om-exportable-video-with-duration-secs='2' style='width:320px;height:200px;background:#fff'>"
            "<div id='mark' style='width:60px;height:40px;margin:10px;background:#2e7d32;opacity:0'></div>"
            "<h1 id='words' style='margin:10px;font:24px Arial;opacity:0'>Last words</h1></div>"
            "<script>if (/[?&]picture=/.test(location.search)) { mark.style.opacity = words.style.opacity = 1; }</script>")

    def test_the_pictures_show_the_end(self):
        page = S["projects"] / PROJECT / "t9-animation.html"
        page.write_text(self.PAGE, encoding="utf-8")
        self.addCleanup(page.unlink)
        q = dict(project=PROJECT, path="t9-animation.html")

        def inside(data, pattern):
            z = zipfile.ZipFile(io.BytesIO(data))
            return z.read(next(n for n in z.namelist() if re.search(pattern, n)))

        editable = get_bytes("export/pptx", editable=1, **q)
        shots = {"PNG export": inside(get_bytes("export/png", scale=1, **q), r"\.png$"),
                 "PowerPoint": inside(get_bytes("export/pptx", **q), r"ppt/media/image1\.png$"),
                 "editable PowerPoint": inside(editable, r"ppt/media/image1\.png$"),
                 "hand-off": inside(get_bytes("export/handoff", **q), r"/screens/.*\.png$")}
        for name, data in shots.items():
            k = png_pixel(data, 0, 0)[0] // 320   # 1 or 2 pixels to a pixel of the page
            self.assertEqual(png_pixel(data, 20 * k, 20 * k)[2], (46, 125, 50), name + ": the picture is of the animation's end")
        slide = zipfile.ZipFile(io.BytesIO(editable)).read("ppt/slides/slide1.xml").decode("utf-8")
        self.assertIn("<a:t>Last words</a:t>", slide, "the text boxes of the editable PowerPoint are read at that moment too")
        self.assertEqual(png_pixel(get_bytes("export/element", css="#mark", w=60, h=40, **q), 40, 40)[2], (46, 125, 50), "and so is one element of it")


class T9SecondTry(unittest.TestCase):
    """When the browser makes no picture at its first try (some heavy pages stall its virtual time), render() pictures the page once more in
    real time, a moment after it has loaded. host-shim.js put the page or the element alone only after the time it gives a page to
    settle, so that try showed the wrong part of the page; &now=1 has it do that at once, also when a file of the page never comes."""

    THREE = ("<!DOCTYPE html><title>Three</title><body style='margin:0'>"
             "<section class='page' id='one' style='width:300px;height:200px;background:#d0021b'></section>"
             "<section class='page' id='two' style='width:300px;height:200px;background:#2e7d32'></section>"
             "<section class='page' id='three' style='width:300px;height:200px;background:#1f6fb2'></section>")

    LATE = "<!DOCTYPE html><title>Late</title><body style='margin:0'><script>addEventListener('DOMContentLoaded', () => { document.body.innerHTML = `%s`; });</script>"

    def test_the_second_try_shows_what_was_asked_for(self):
        from unittest import mock
        page = S["projects"] / PROJECT / "t9-three.html"
        self.addCleanup(page.unlink)
        silent = socket.create_server(("127.0.0.1", 0))   # takes a call and never answers
        self.addCleanup(silent.close)
        out = S["tmp"] / "second-try.png"
        studio_render = own_browser(self, "test-second")
        real_run, real_wait, tries = subprocess.run, studio_render._wait_for_picture, []

        def browser(args, *a, **k):
            if not any(str(x).startswith("--screenshot=") for x in args):
                return real_run(args, *a, **k)
            virtual = any(str(x).startswith("--virtual-time-budget") for x in args)
            self.assertEqual("--run-all-compositor-stages-before-draw" in args, virtual, "all is drawn before the picture is taken: a part was missing now and then")
            tries.append("virtual" if virtual else "real time")
            if tries[-1] == "virtual":   # no picture at the first try
                return subprocess.CompletedProcess(args, 1, "", "no picture")
            return real_run(args, *a, **k)

        with mock.patch.object(studio_render.subprocess, "run", browser), \
                mock.patch.object(studio_render, "_wait_for_picture", lambda tmp, deadline: real_wait(tmp, min(deadline, time.monotonic() + 1.5))):
            for what, query, text in (("the second page alone", "&only=1", self.THREE), ("the second page as an element", "&el=%23two", self.THREE),
                                      ("the second page of a design that never has all its files", "&only=1", self.THREE + "<img src='http://127.0.0.1:%d/a.png'>" % silent.getsockname()[1]),
                                      ("the second page of a design that a script makes", "&only=1", self.LATE % self.THREE.split("<body style='margin:0'>")[1])):
                del tries[:]
                page.write_text(text, encoding="utf-8")
                studio_render.render({}, S["base"] + "/p/%s/t9-three.html?studio=1%s" % (PROJECT.replace(" ", "%20"), query), out, 300, 200, budget_ms=3000)
                self.assertEqual(tries, ["virtual", "real time"])
                self.assertEqual(png_pixel(out.read_bytes(), 10, 10), (300, 200, (46, 125, 50)), what)


class T9TextOutOfThePicture(unittest.TestCase):
    """The picture behind an editable PowerPoint slide has the slide's text taken out. host-shim.js took it out, and put the page alone, in two
    waits of its own. When the page came first, everything around it was hidden, every element of it counted as hidden, and no text was
    taken out: the slide held its text twice (8 pictures of 150 in a test on a busy PC). Both are one step now, text first. The page notes what
    it sees after each step."""

    PAGE = ("<!DOCTYPE html><title>Text</title><body style='margin:0'><section class='page' style='width:400px;height:300px;background:#fff'>"
            "<h1 id='t' style='margin:0;font:bold 250px/1 Arial'>I</h1></section>"
            "<script>if (/[?&]pptxbg=1/.test(location.search)) { var steps = [], html = document.documentElement, h1 = document.getElementById('t');"
            " new MutationObserver(function () { steps.push([html.hasAttribute('data-studio-isolated'), h1.style.webkitTextFillColor === 'transparent']); })"
            ".observe(html, {attributes: true, subtree: true});"
            " setTimeout(function () { fetch('/api/storage', {method: 'POST', headers: {'X-Studio': '1'},"
            " body: JSON.stringify({project: '%s', op: 'set', key: 'steps', value: steps})}); }, 3000); }</script>" % PROJECT)

    def test_the_text_goes_in_the_step_that_puts_the_page_alone(self):
        page = S["projects"] / PROJECT / "t9-text.html"
        page.write_text(self.PAGE, encoding="utf-8")
        self.addCleanup(page.unlink)
        data = get_bytes("export/pptx", project=PROJECT, path="t9-text.html", editable=1)
        self.addCleanup(post, "storage", {"project": PROJECT, "op": "remove", "key": "steps"})
        steps = post("storage", {"project": PROJECT, "op": "get"})["data"].get("steps")
        self.assertTrue(steps and steps[-1] == [True, True], steps)   # [the page is alone, its text is out]
        self.assertTrue(all(alone == out for alone, out in steps), "text out and page alone in one step, not one after the other: %s" % steps)
        picture = zipfile.ZipFile(io.BytesIO(data)).read("ppt/media/image1.png")
        self.assertEqual(png_pixel(picture, 70, 240)[2], (255, 255, 255), "the letter is not in the picture behind its text box")


class T9EditableSlides(unittest.TestCase):
    """PowerPoint with editable text: each text box lies where the browser shows the text."""

    def slides(self, body, **more):
        page = S["projects"] / PROJECT / "t9-slide.html"
        page.write_text("<!DOCTYPE html><title>Slide</title><body style='margin:0;font:20px/30px Arial'>" + body, encoding="utf-8")
        self.addCleanup(page.unlink, missing_ok=True)
        return zipfile.ZipFile(io.BytesIO(get_bytes("export/pptx", project=PROJECT, path="t9-slide.html", **more)))

    def boxes(self, slides):
        """The left and the top edge of each text box, in px (12,700 of PowerPoint's units)."""
        shapes = re.findall(r"<p:sp>.*?</p:sp>", slides.read("ppt/slides/slide1.xml").decode("utf-8"), re.S)
        return {"".join(re.findall(r"<a:t>([^<]*)</a:t>", s)): [int(v) / 12700 for v in re.search(r'<a:off x="(-?\d+)" y="(-?\d+)"', s).groups()] for s in shapes}

    def test_a_design_without_pages_has_one(self):
        """Its first 1,200 x 1,600 px, as in its picture. It was refused. The text is read in a window of that size: without the scroll bar, and
        with what the window's own frame takes added. On a busy PC the browser gives its outer size as 0 for a while."""
        body = ("<script>outerWidth = outerHeight = 0</script><style>#wide{display:none}@media(min-width:1200px){#wide{display:block}#turn{writing-mode:vertical-rl}}</style><b id='turn' style='position:absolute;left:300px;top:700px;font:bold 250px/300px Arial'>I</b>"
                "<b id='wide' style='position:absolute;left:600px;top:200px;font:bold 250px/300px Arial'>I</b><h1 style='margin:0;font:60px/80px Arial'>Top</h1><p style='position:absolute;right:0;top:100px;width:200px;margin:0'>Right</p>"
                "<p style='position:absolute;top:100vh;margin:-100px 0 0'>Foot</p><p style='margin:3000px 0 0'>Far below</p>"
                "<img width='40' height='40' src='data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'>")
        slides = self.slides(body, editable=1)
        self.assertIn('cx="15240000" cy="20320000"', slides.read("ppt/presentation.xml").decode("utf-8"))
        boxes, want = self.boxes(slides), {"Top": [0, 0], "Right": [1000, 100], "Foot": [0, 1500], "I": [600, 200]}
        self.assertEqual(sorted(boxes), sorted(want))
        self.assertEqual(slides.read("ppt/slides/slide1.xml").count(b"<p:pic>"), 1, "the picture behind the text, and none from far below")
        for text, at in want.items():
            self.assertLess(max(abs(a - b) for a, b in zip(boxes[text], at)), 1.5, "%s: %s, not %s" % (text, boxes[text], at))
        for x, y in ((37, 80), (1270, 640)):   # the T, and the I that shows from 1,200 px on: the window is a little narrower until the picture is taken
            letter = [png_pixel(s.read("ppt/media/image1.png"), x, y) for s in (self.slides(body), slides)]
            self.assertEqual(letter, [(2400, 3200, (0, 0, 0)), (2400, 3200, (255, 255, 255))], "the text is taken out of the picture behind the boxes")
        self.assertEqual(png_pixel(slides.read("ppt/media/image1.png"), 900, 1470), (2400, 3200, (0, 0, 0)), "but not what has no box at that width: it is written downwards then")

    def test_the_words_of_a_website(self):
        """Links with margins ran together, words lay over the buttons and badges in their line, over a checkbox or a picture beside them, and what
        a style adds was on no slide at all. A picture with round corners got square ones, one that was cut by its frame came whole, and words that fade in were read on their way."""
        picture = "<img width='40' height='40' style='%s' src='data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'>"
        slides = self.slides("<style>p,input{margin:0} #q::before{content:'I';position:absolute;left:600px;top:200px;font:bold 250px/300px Arial;color:#d0021b} @keyframes in{from{opacity:0;transform:translateX(200px)}}</style>"
                             "<section class='page' style='position:relative;width:900px;height:800px'><nav style='position:absolute;left:600px;top:0'><a style='margin-left:24px'>One</a><a style='margin-left:24px'>Two</a><a style='margin-left:24px'>Three</a></nav>"
                             "<p>Press <button style='width:89px;height:24px;border:0;padding:0'></button> first</p><p><i style='display:inline-block;width:50px'></i> <b style='font-size:12px'>A small</b> <b style='font-size:12px'>label</b></p>"
                             "<label style='display:block;width:150px'><input type='checkbox' style='width:28px;height:13px'> Keep me signed in on this PC</label>"
                             "<div style='width:400px'><i style='float:left;width:200px;height:90px'></i><p>Words beside a picture, on two lines</p></div>"
                             "<p id='q' style='clear:both'>Quote</p><p style='position:absolute;left:600px;top:60px;animation:in 3s both'>Faded</p>"
                             "<p style='text-transform:capitalize'>the miller's old-time mill</p><p style='text-transform:lowercase'>LOUD</p><p>10&nbsp;&nbsp;km</p>"
                             "<p style='-webkit-text-stroke:2px #000;color:#fff'>Outlined</p><p style='writing-mode:vertical-rl;height:90px'>Down</p>"
                             "<p style='background:linear-gradient(red,blue);-webkit-background-clip:text;color:transparent'>Gradient</p>" + picture % "" + picture % "border-radius:9px"
                             + "<div style='position:absolute;left:800px;top:100px;width:30px;height:40px;overflow:hidden'>" + picture % "" + "</div>"
                             "<p style='position:absolute;left:0;top:600px;width:300px'><span style='position:relative;left:50px'>Words that are moved in as one, on two lines</span></p></section>", editable=1)
        half = self.slides("<section class='page' style='width:900px;height:800px'><div style='transform:scale(.5);transform-origin:0 0'><p style='font:40px/60px Arial'>Half</p></div><p>Whole</p></section>", editable=1)
        self.assertEqual(re.findall(rb'<a:rPr[^>]* sz="(\d+)"', half.read("ppt/slides/slide1.xml")), [b"2000", b"2000"], "type in a part of the page that is zoomed is as large as it is drawn")
        boxes, free = self.boxes(slides), "\xa0"   # 5.56 px wide in this type
        links, press = "One" + free * 4 + "Two" + free * 5 + "Three", "Press " + free * 16 + " first"
        self.assertEqual(sorted(boxes), sorted([links, press, "A small label", free * 6 + "Keep me signed in on this PC", "Words beside a picture, on two lines", "Words that are moved in as one, on two lines", "Quote", "Faded",
                                                "The Miller's Old-Time Mill", "loud", "10" + free * 2 + "km"]))
        for text, left in ((links, 624), (press, 0), ("A small label", 55.6), (free * 6 + "Keep me signed in on this PC", 0), ("Words beside a picture, on two lines", 200), ("Words that are moved in as one, on two lines", 50), ("Faded", 600)):
            self.assertLess(abs(boxes[text][0] - left), 1.5, "%s: %s, not %s" % (text, boxes[text], left))
        self.assertEqual(png_pixel(slides.read("ppt/media/image1.png"), 1270, 640), (1800, 1600, (208, 2, 27)), "what the style adds stays in the picture behind the boxes")
        self.assertEqual(slides.read("ppt/slides/slide1.xml").count(b"<p:pic>"), 2, "that picture, and the one that is neither round nor cut")
        self.assertEqual(slides.read("ppt/slides/slide1.xml").count(b'wrap="square"'), 3, "a larger blank between small words makes no second line")

    def test_what_a_website_hides_adds_or_draws_itself(self):
        """The answer to a closed question and a label for screen readers got a text box, and what a field shows was on no slide. Words that a script
        adds after a second or two were missing. A struck price lost its line, a check mark became a dot, a paragraph ran over the picture it flows around."""
        words = "Words that flow around a picture and go on below it, on three or more lines of the page in all"
        slides = self.slides("<style>p,h2,ul{margin:0} h2{font:20px/30px Arial} @keyframes away{to{opacity:0}} .m li::marker{content:'\\2713  '} i{display:block} input::placeholder{color:#d0021b}</style><section class='page' style='position:relative;width:900px;height:1200px'>"
                             "<details><summary>Question</summary><p>Answer</p></details><div style='max-height:0;overflow:hidden'><p>Folded</p><p style='position:absolute;left:300px;top:60px'>Not cut</p></div><div style='visibility:hidden'><p>Unseen</p><p style='visibility:visible'>Seen</p></div><label style='position:absolute;width:1px;height:1px;overflow:hidden'>For readers</label>"
                             "<div>Name <input value='I' style='position:absolute;left:600px;top:200px;width:200px;height:300px;border:0;padding:0;background:none;font:bold 250px/300px Arial;color:#2e7d32'> <input placeholder='I' style='position:absolute;left:100px;top:900px;width:200px;height:300px;border:0;padding:0;background:none;font:bold 250px/300px Arial'></div>"
                             "<p id='late'></p><script>setTimeout(() => { document.getElementById('late').textContent = 'Added later'; }, 2500)</script><p style='animation:away linear both;animation-timeline:scroll()'>Fades on scrolling</p>"
                             "<p>Now 89 <s>110</s></p><h2>Build <span style='background:linear-gradient(red,red);-webkit-background-clip:text;-webkit-text-fill-color:transparent'>faster</span></h2>"
                             "<div>Regards,<i>Sam</i>Joiner</div><p dir='rtl'>\u05e9\u05dc\u05d5\u05dd</p><ul class='m'><li>Checked<i>twice</i>and more</li></ul><p style='font-size:30px;line-height:40px'>1,284<small style='font-size:14px;margin-left:4px'>sent</small></p>"
                             "<div style='width:400px'><i style='float:right;width:200px;height:90px;margin-left:10px'></i><p>Beside it on two lines of words</p></div>"
                             "<div align='center' style='clear:both;width:400px'><i style='float:left;width:180px;height:90px;margin-right:20px'></i><p>Centered beside it on two lines</p></div>"
                             "<div style='clear:both;width:400px'><i style='float:left;width:200px;height:40px'></i><p>" + words + "</p></div>"
                             "<div style='width:200px;height:90px;padding:30px;border-radius:16px;overflow:hidden'><img width='40' height='40' src='data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7'></div></section>", editable=1)
        xml = slides.read("ppt/slides/slide1.xml").decode("utf-8")
        self.assertEqual(sorted(self.boxes(slides)), sorted(["Question", "Name", "Added later", "Fades on scrolling", "Now 89 110", "Build faster", "Regards,", "Sam", "Joiner", "\u05e9\u05dc\u05d5\u05dd", "Checked", "twice", "and more", "Not cut", "Seen", "Centered beside it on two lines",
                                                             "1,284\xa0sent", "Beside it on two lines of words"]))
        fields = [png_pixel(slides.read("ppt/media/image1.png"), x, y) for x, y in ((1270, 640), (270, 2040))]
        self.assertEqual(fields, [(1800, 2400, (46, 125, 50)), (1800, 2400, (208, 2, 27))], "what a field shows stays in the picture, and so does its hint")
        runs = {t: a for a, t in re.findall(r"<a:r><a:rPr(.*?)</a:rPr><a:t>([^<]*)</a:t>", xml)}
        self.assertEqual([t for t, a in runs.items() if 'strike="sngStrike"' in a], ["110"])
        self.assertEqual([t for t, a in runs.items() if '<a:alpha val="0"/>' in a], ["faster"], "it shows its gradient in the picture")
        self.assertEqual(re.findall(r'<a:pPr algn="(\w+)"[^>]*rtl="1"', xml), ["r"])
        self.assertEqual(re.findall(r'<a:buChar char="([^"]*)"', xml), ["&#%d;" % ord(c) for c in "\u25b8\u2713"])
        beside = next(s for s in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S) if "Beside it" in s)
        self.assertIn('<a:ext cx="%d"' % (190 * 12700), beside, "as wide as what the picture leaves, less its margin")
        beside = next(s for s in re.findall(r"<p:sp>.*?</p:sp>", xml, re.S) if "Centered beside" in s)
        self.assertIn('<a:off x="%d"' % (200 * 12700), beside)
        self.assertIn('<a:pPr algn="ctr"', beside)
        self.assertEqual(xml.count("<p:pic>"), 2, "the one behind the boxes, and one that its round card does not cut")

    def test_a_label_in_the_middle_of_its_button(self):
        """Its box was set at the top of the button when the label is less than about half a line further down."""
        boxes = self.boxes(self.slides("<section class='page' style='width:600px;height:400px'><a style='display:flex;align-items:center;height:40px'>Flex</a>"
                                       "<button style='display:block;height:50px;margin:0;border:0;padding:0;font:20px/30px Arial'>Button</button>"
                                       "<a style='display:grid;align-items:end;height:38px'>Grid</a>"
                                       "<table style='border-spacing:0'><tr><td style='height:48px;padding:0'>Cell</td></tr></table></section>", editable=1))
        for text, top in (("Flex", 5), ("Button", 50), ("Grid", 98), ("Cell", 137)):
            self.assertLess(abs(boxes[text][1] - top), 1.5, "%s: %s, not %s" % (text, boxes[text][1], top))


class T9AppScreens(unittest.TestCase):
    """The cards of an app screen are part of the screen, not pages of their own (the PNG export of one real screen gave 28 pictures). An
    article counts as a page when it is named as a screen, has a paper or screen size, is as big as a page or was given its width and height
    in px; boards, posts, labels, business cards and tickets stay."""

    def test_cards_are_part_of_their_screen(self):
        folder = S["projects"] / PROJECT
        cards = "".join("<article style='min-height:120px;background:#fff;border:1px solid #ccc'>Card %d</article>" % i for i in range(1, 9))
        (folder / "t9-screen.html").write_text("<!DOCTYPE html><title>Screen</title><body style='margin:0;font:15px Arial'><header style='height:64px'>App<b style='float:right;width:20px;height:20px;background:#d0021b'></b></header>"
                                               "<main><section><h2>Today</h2><div style='display:grid;grid-template-columns:repeat(4,1fr);gap:16px;padding:16px'>%s</div></section></main>" % cards,
                                               encoding="utf-8")
        (folder / "t9-boards.html").write_text("<!DOCTYPE html><title>Boards</title><body style='margin:0'>"
                                               "<article data-screen-label='Post' style='width:300px;height:200px;background:#fff'>A named screen</article>"
                                               "<article style='width:800px;height:600px;background:#fff'>A board</article>"
                                               "<article style='width:180px;height:288px;background:#fff'>A label</article>", encoding="utf-8")
        (folder / "t9-cards.html").write_text("<!DOCTYPE html><title>Cards</title><style>article{width:3.5in;background:#eee} .front{height:2in} .back{aspect-ratio:7/4}</style><h1>Cards</h1>"
                                              "<article class='front'>A business card</article><article class='back'>Its back</article><article class='back'>Another</article><article class='back'>And another</article>", encoding="utf-8")
        (folder / "t9-tickets.html").write_text("<!DOCTYPE html><title>Tickets</title><style>article{width:640px;min-height:260px;background:#eee}</style><h1>Tickets</h1><article>One</article><article>Two</article><article>Three</article><article>Four</article>", encoding="utf-8")
        (folder / "t9-email.html").write_text("<!DOCTYPE html><title>Email</title><article style='max-width:480px;background:#eee'>Hello<br>Goodbye<br><br><br><br><br></article>", encoding="utf-8")
        (folder / "t9-named.html").write_text("<!DOCTYPE html><title>Named</title><style>div{width:200px} article{min-height:120px}</style><div>" + "<article>Card</article>" * 4 + "<article data-screen-label='A'>A</article><article data-screen-label='B'>B</article></div>", encoding="utf-8")
        (folder / "t9-notes.html").write_text("<!DOCTYPE html><title>Notes</title><style>article{width:200px;height:auto}</style><section class='page' style='width:612px;height:792px'>The page</section>" + "<article>A note<br>beside<br>the page<br>and one<br>more line<br>and more</article>" * 3, encoding="utf-8")
        (folder / "t9-letters.html").write_text("<!DOCTYPE html><title>Letters</title><style>article{width:8.5in}</style><body>" + "<article>Dear guest,<br><br>Welcome.<br><br>The house<br><br></article>\n" * 2 + "<script>let words = 0</script><div id='__studio_layer'>The studio's own</div>", encoding="utf-8")
        (folder / "t9-phones.html").write_text("<!DOCTYPE html><title>Phones</title><style>article{flex:0 0 360px;height:640px}</style><h1>Flow</h1><div style='display:flex'>" + "<article>Screen</article>" * 3 + "</div>", encoding="utf-8")
        (folder / "t9-sheet.html").write_text("<!DOCTYPE html><title>Sheet</title><body style='margin:0'><main>%s</main><div class='bottom-sheet' style='position:fixed;left:0;right:0;bottom:0;height:260px'></div>"
                                              "<div style='width:360px;height:504px'>A window of the app</div><div style='width:250px;height:150px;box-shadow:0 0 9px #000'>A message</div>" % cards, encoding="utf-8")
        (folder / "t9-menu.html").write_text("<!DOCTYPE html><title>Menu</title><body style='margin:0'><div class='menu-page' style='width:500px'>%s</div>" % cards, encoding="utf-8")
        (folder / "t9-post.html").write_text("<!DOCTYPE html><title>Post</title><style>article{width:640px}article article{width:auto;min-height:100px}</style><h1>A blog</h1><article>A post<article>Its first comment</article><article>Its second</article></article>", encoding="utf-8")
        (folder / "t9-labelled.html").write_text("<!DOCTYPE html><title>Labelled</title><style>article{width:300px}</style><h1 style='position:absolute;width:1px;height:1px;overflow:hidden'>For screen readers</h1><a style='position:absolute;left:-999px'>To the words</a>"
                                                 "<p style='opacity:0'>Not yet</p><svg width='9' height='9'><title>Logo</title></svg>" + "<article>Plan<br>one<br>two<br>three<br>four<br>five<br>six</article>" * 3, encoding="utf-8")
        for name in ("t9-post.html", "t9-labelled.html", "t9-screen.html", "t9-boards.html", "t9-cards.html", "t9-tickets.html", "t9-email.html", "t9-named.html", "t9-notes.html", "t9-phones.html", "t9-letters.html", "t9-sheet.html", "t9-menu.html"):
            self.addCleanup((folder / name).unlink)
        self.assertEqual([(p["w"], p["h"]) for p in get("measure", project=PROJECT, path="t9-tickets.html")["measure"]["pages"]], [(640, 260)] * 4, "a least height is one too")
        self.assertEqual([p["w"] for p in get("measure", project=PROJECT, path="t9-email.html")["measure"]["pages"]], [480], "one that is all there is needs neither")
        self.assertEqual([(p["w"], p["h"]) for p in get("measure", project=PROJECT, path="t9-named.html")["measure"]["pages"]], [(200, 120)] * 2, "the named ones stay among cards")
        self.assertEqual([(p["w"], p["h"]) for p in get("measure", project=PROJECT, path="t9-notes.html")["measure"]["pages"]], [(612, 792)], "notes beside a page are none, and nor are three cards with a width")
        self.assertEqual(len(get("measure", project=PROJECT, path="t9-phones.html")["measure"]["pages"]), 3, "phone screens in a row")
        self.assertEqual([p["w"] for p in get("measure", project=PROJECT, path="t9-letters.html")["measure"]["pages"]], [816] * 2, "letters of a few lines")
        self.assertEqual([p["w"] for p in get("measure", project=PROJECT, path="t9-post.html")["measure"]["pages"]], [640], "a post with its comments")
        self.assertEqual([p["w"] for p in get("measure", project=PROJECT, path="t9-labelled.html")["measure"]["pages"]], [300] * 3, "what nobody sees is not written beside them")
        self.assertEqual(get("measure", project=PROJECT, path="t9-sheet.html")["measure"]["pages"], [], "what lies beside the cards of a screen is not the screen")
        self.assertEqual([p["w"] for p in get("measure", project=PROJECT, path="t9-menu.html")["measure"]["pages"]], [500], "what holds them all, and is named a page, is")
        self.assertEqual(len(get("measure", project=PROJECT, path="t9-boards.html")["measure"]["pages"]), 3, "pages made of articles stay pages")
        self.assertEqual([(p["w"], p["h"]) for p in get("measure", project=PROJECT, path="t9-cards.html")["measure"]["pages"]], [(336, 192)] * 4, "small ones too, when they were given their size")
        self.assertEqual(get("measure", project=PROJECT, path="t9-screen.html")["measure"]["pages"], [], "8 cards are not 8 pages")
        z = zipfile.ZipFile(io.BytesIO(get_bytes("export/png", project=PROJECT, path="t9-screen.html", scale=1)))
        self.assertEqual(len(z.namelist()), 1, "one picture for the screen")
        self.assertEqual([png_pixel(z.read(z.namelist()[0]), x, 9) for x in (1190, 1170)], [(1200, 1600, (208, 2, 27)), (1200, 1600, (255, 255, 255))], "laid out as wide as the picture is")


class T9OneFile(unittest.TestCase):
    """The single-file export looks as the page does. A browser opens both, the export where none of the page's files are in reach, and a script
    in them writes down how each paragraph came out."""
    SHEETS = {
        "late.css": "#a { color: rgb(1, 2, 3) }",
        "base.css": "#b { border: 2px solid; font-weight: 700 }", "theme.css": "#b { color: red; border: 9px solid; padding-left: 7px }",
        "layers.css": "@import url(base.css);\n@import url(theme.css) layer(theme);\n#b { color: rgb(1, 2, 3) }",
        "two.css": "#c { color: rgb(1, 2, 3) }", "twice.css": "@import url(two.css) print; @import url(two.css) screen;",
        "one.css": "#d { color: rgb(1, 2, 3); padding-left: 2px }", "web.css": "@import url(one.css);\n@import url('data:text/css,%23d{padding-left:11px}');\n#d { border: 1px solid }",
        "tokens.css": ":root { --c: rgb(1, 2, 3) }", "off.css": "@import url(tokens.css);\n#e { color: red }", "main.css": "@import url(tokens.css);\n#e { color: var(--c) }",
        "css/site.css": "@import 'in/deep.css';\n#f { background: url(../dot.png) }", "css/in/deep.css": "#f { color: rgb(1, 2, 3) }",
        "again.css": "@import 'tokens.css'; @import 'dark.css'; @import 'button.css';", "dark.css": ":root { --c: red }", "button.css": "@import 'tokens.css'; #h { color: var(--c) }",
        "waits.js": "document.getElementById('i').style.color = 'rgb(1, 2, 3)';",
        "print.css": "#g { color: red }", "wide.css": "#g { padding-left: 5px }", "narrow.css": "#g { padding-left: 50px }"}
    PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>One file</title>
<link rel="stylesheet" href="late.css" media="print" onload="this.media='all'"><link rel="stylesheet" href="layers.css"><link rel="stylesheet" href="twice.css"><link rel="stylesheet" href="web.css">
<link rel="stylesheet" href="off.css" disabled><link rel="stylesheet" href="main.css"><style>@import url(css/site.css);</style>
<link rel="stylesheet" href="print.css" media="print"><link rel="stylesheet" href="wide.css" media="(width > 300px)"><link rel="stylesheet" href="narrow.css" media="(max-width: 300px)">
<link rel="stylesheet" href="again.css"><script defer src="waits.js"></script>
</head><body><p id="a">a</p><p id="b">b</p><p id="c">c</p><p id="d">d</p><p id="e">e</p><p id="f">f</p><p id="g">g</p><p id="h">h</p><p id="i">i</p>
<script>addEventListener('load', () => setTimeout(() => { for (const p of document.querySelectorAll('p')) { const c = getComputedStyle(p);
p.title = [c.color, c.borderTopWidth, c.paddingLeft, c.fontWeight, c.backgroundImage === 'none' ? '' : 'picture'].join(' '); } }, 300));</script></body></html>"""

    def test_a_browser_sees_the_same(self):
        studio_render = own_browser(self, "test-one")
        folder = S["projects"] / PROJECT / "one-file"
        self.addCleanup(shutil.rmtree, folder, True)
        for name, text in dict(self.SHEETS, **{"page.html": self.PAGE}).items():
            (folder / "page" / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / "page" / name).write_text(text, encoding="utf-8")
        shutil.copyfile(ROOT / "app" / "studio.png", folder / "page" / "dot.png")
        (folder / "alone.html").write_bytes(get_bytes("export/standalone", project=PROJECT, path="one-file/page/page.html"))

        def seen(rel):
            dom = studio_render.dump_dom({}, "%s/p/%s/one-file/%s" % (S["base"], PROJECT.replace(" ", "%20"), rel))
            return dict(re.findall(r'<p id="(\w)"[^>]* title="([^"]*)"', dom))
        page = seen("page/page.html")
        self.assertEqual(page, {"a": "rgb(1, 2, 3) 0px 0px 400 ", "b": "rgb(1, 2, 3) 2px 7px 700 ", "c": "rgb(1, 2, 3) 0px 0px 400 ", "d": "rgb(1, 2, 3) 1px 11px 400 ",
                                "e": "rgb(1, 2, 3) 0px 0px 400 ", "f": "rgb(1, 2, 3) 0px 0px 400 picture", "g": "rgb(0, 0, 0) 0px 5px 400 ",
                                "h": "rgb(1, 2, 3) 0px 0px 400 ", "i": "rgb(1, 2, 3) 0px 0px 400 "})
        self.assertEqual(seen("alone.html"), page)


class T9ProjectMoved(unittest.TestCase):
    """A project renamed or deleted while one of its pages is being pictured: the folder the picture was to go in is gone, and nothing will
    be written there. render() waited its whole time for the file, twice, holding one of the two picture slots (up to two minutes)."""

    def test_nothing_waits_for_a_folder_that_is_gone(self):
        from unittest import mock
        studio_render = own_browser(self, "test-moved")
        folder = Path(tempfile.mkdtemp(prefix="design-studio-moved-"))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "thumbs").mkdir()
        real_run, started = subprocess.run, []

        def browser(args, *a, **k):
            if not any(str(x).startswith("--screenshot=") for x in args):
                return real_run(args, *a, **k)
            started.append(args)
            shutil.rmtree(folder / "thumbs", ignore_errors=True)   # the project is renamed while the browser works
            return subprocess.CompletedProcess(args, 1, "", "Failed to write file")

        with mock.patch.object(studio_render, "find_browser", lambda settings: "a browser that is not run"), mock.patch.object(studio_render.subprocess, "run", browser):
            began = time.monotonic()
            with self.assertRaises(RuntimeError) as why:
                studio_render.render({}, "http://127.0.0.1:1/p/x/y.html?studio=1", folder / "thumbs" / "p.png", 300, 200, timeout=12)
        self.assertLess(time.monotonic() - began, 20, "it waited for a picture that cannot come")   # 1 to 2 seconds here; twice the 12 without the cure
        self.assertEqual(len(started), 1, "and tried a second time")
        self.assertIn("folder is gone", str(why.exception))


class T9WatercolorKit(unittest.TestCase):
    """The Watercolor kind's kit has to run: two of its lines had a two-word key without quotes, so the file never loaded, the sheet had no
    size, and the kind's pictures, PDF and PowerPoint were blank."""

    def test_the_sheet_is_a_page(self):
        page = post("designs/new", {"project": PROJECT, "name": "Paint test", "kind": "watercolor"})["path"]
        for name in (page, "watercolor-kit.js"):
            self.addCleanup((S["projects"] / PROJECT / name).unlink)
        sheets = get("measure", project=PROJECT, path=page)["measure"]["pages"]
        self.assertEqual([(p["w"], p["h"]) for p in sheets], [(900, 1200)], "the painting's sheet")


class T9Files(unittest.TestCase):
    """A page that is not saved as UTF-8, through the studio's server: shown, saved, changed by the owner's own model; a renamed page."""
    PAGE = ('<!doctype html>\n<html><head>\n<meta charset="windows-1252">\n<title>Café</title>\n</head>\n<body>\n<h1>Crème brûlée — 5 €</h1>\n'
            '</body>\n</html>\n').encode("cp1252")

    @classmethod
    def setUpClass(cls):
        cls.llm = FakeLLM()

    @classmethod
    def tearDownClass(cls):
        cls.llm.httpd.shutdown()

    def setUp(self):
        self.folder = S["projects"] / PROJECT
        (self.folder / "enc.html").write_bytes(self.PAGE)
        self.addCleanup(lambda: [shutil.rmtree(self.folder / ".studio" / "history" / "enc.html", ignore_errors=True), (self.folder / "enc.html").unlink()])

    def raw(self, path):
        with urlopen(S["base"] + "/p/" + PROJECT.replace(" ", "%20") + "/" + path, timeout=60) as r:
            return r.headers["Content-Type"], r.read()

    def test_it_is_shown_with_its_letters(self):
        kind, body = self.raw("enc.html")   # as a window of its own, or a frame, gets it
        self.assertEqual((kind, body), ("text/html; charset=windows-1252", self.PAGE))
        kind, body = self.raw("enc.html?studio=1")   # as the editor shows it
        self.assertEqual(kind, "text/html; charset=utf-8")
        self.assertIn("<h1>Crème brûlée — 5 €</h1>", body.decode("utf-8"))
        self.assertIn("/app/host-shim.js", body.decode("utf-8"))
        self.assertEqual(get("file", project=PROJECT, path="enc.html")["content"], self.PAGE.decode("cp1252"))
        (self.folder / "enc.css").write_bytes('p::after { content: "é" }'.encode("cp1252"))
        (self.folder / "enc16.html").write_bytes(b"\xff\xfe" + "<p>é</p>".encode("utf-16-le"))
        self.addCleanup(lambda: [(self.folder / n).unlink() for n in ("enc.css", "enc16.html")])
        self.assertEqual(self.raw("enc.css")[0], "text/css; charset=windows-1252")
        self.assertEqual(self.raw("enc16.html")[0], "text/html; charset=utf-8", "a byte order mark says it, whatever the header says")
        self.assertEqual(self.raw("enc16.html")[1], b"\xff\xfe" + "<p>é</p>".encode("utf-16-le"))
        for page, start in (("<?xml version='1.0'?>\n<!-- a -- b --><!DOCTYPE html>\n<title>x</title>", "<?xml version='1.0'?>\n<!-- a -- b --><!DOCTYPE html>"),
                            ("<!doctype html><!-- <head> --><script>let a = '<head>'</script>", "<!doctype html>"), ("<!-- x -->\n<!DOCTYPE html><html lang='en'>\n<HEAD id='h'><title>x</title>", "<!-- x -->\n<!DOCTYPE html><html lang='en'>\n<HEAD id='h'>"), ("<!DOCTYPE html><html><head><title>x</title>", "<!DOCTYPE html><html><head>"), ("<!-- a -->" * 40 + "<p>x</p>", "")):
            (self.folder / "enc16.html").write_text(page, encoding="utf-8")
            self.assertTrue(self.raw("enc16.html?studio=1")[1].decode("utf-8").startswith(start + "<script data-studio-injected"), "the studio's script does not come before the doctype")
        out = get_bytes("export/standalone", project=PROJECT, path="enc.html").decode("utf-8")   # the one file it makes is UTF-8, and says so
        self.assertIn("<h1>Crème brûlée — 5 €</h1>", out)
        self.assertIn('<meta charset="utf-8">', out)

    def test_it_is_saved_in_its_own_encoding(self):
        text = get("file", project=PROJECT, path="enc.html")["content"]
        post("file", {"project": PROJECT, "path": "enc.html", "content": text.replace("</body>", "<!-- edited -->\n</body>"), "label": "Edit"})
        self.assertEqual((self.folder / "enc.html").read_bytes(), self.PAGE.replace(b"</body>", b"<!-- edited -->\n</body>"))
        r = post("file", {"project": PROJECT, "path": "enc.html", "content": text.replace("</body>", "<p>✓</p>\n</body>"), "label": "Edit"})
        self.assertIn('which has no place for "✓"', r["notice"])
        self.assertEqual((self.folder / "enc.html").read_bytes().decode("utf-8"), self.PAGE.decode("cp1252").replace("windows-1252", "utf-8").replace("</body>", "<p>✓</p>\n</body>"))
        post("undo", {"project": PROJECT, "path": "enc.html"})
        post("undo", {"project": PROJECT, "path": "enc.html"})
        self.assertEqual((self.folder / "enc.html").read_bytes(), self.PAGE)

    def test_the_owners_own_model_changes_it_and_undo_gives_it_back(self):
        post("settings", {"own_llm": {"kind": "openai", "url": self.llm.url, "model": "local-test", "name": "Local Test", "tools": True, "images": True, "max_steps": 40},
                          "engine": "own-llm"})
        self.addCleanup(post, "settings", {"engine": "queue", "own_llm": {"url": ""}})
        self.assertTrue(get("engine", fresh="1")["own-llm"]["available"])
        j, req = run_job({"project": PROJECT, "path": "enc.html", "instruction": "Mark the page, local model"})
        self.assertEqual(j["state"], "done", j)
        now = (self.folder / "enc.html").read_bytes().decode("cp1252")   # still windows-1252: this would fail on a letter that is not
        self.assertEqual(re.sub(r"<!-- made-by:[^>]*-->\n", "", now, count=1), self.PAGE.decode("cp1252").replace("</body>", "<!-- local model edit -->\n</body>"))
        self.assertIn('<!-- made-by: engine="local-llm" model="local-test"', now)
        self.assertNotIn("UTF-8", req["result"], "nothing was lost, so nothing is said of it")
        post("undo", {"project": PROJECT, "path": "enc.html"})
        self.assertEqual((self.folder / "enc.html").read_bytes(), self.PAGE)

    def test_a_renamed_page_keeps_its_comments_and_its_review(self):
        (self.folder / "old.html").write_text("<h1>x</h1>", encoding="utf-8")
        self.addCleanup(lambda: [post("comments/change", {"project": PROJECT, "gone": ["c1"]}), post("reviews", {"project": PROJECT, "path": "new.html", "status": ""}),
                                 (self.folder / "new.html").unlink()])
        post("comments/change", {"project": PROJECT, "put": [{"id": "c1", "file": "old.html", "text": "Bigger"}]})
        self.assertEqual(status_of(lambda: post("comments", {"project": PROJECT, "comments": []})), 409, "a window from before the update sends its whole list: it would undo what others wrote")
        post("reviews", {"project": PROJECT, "path": "old.html", "status": "approved"})
        asked = self.folder / ".studio" / "requests" / "20260101-000000-abcdef.json"
        asked.parent.mkdir(parents=True, exist_ok=True)
        asked.write_text(json.dumps({"id": "20260101-000000-abcdef", "created": 1, "status": "done", "path": "old.html", "instruction": "x", "chat": "c"}), encoding="utf-8")
        self.addCleanup(asked.unlink)
        post("rename", {"project": PROJECT, "path": "old.html", "newPath": "new.html"})
        self.assertEqual([r["path"] for r in get("requests", project=PROJECT)["requests"] if r["id"] == "20260101-000000-abcdef"], ["new.html"], "what the chat's message opens")
        self.assertEqual([c["file"] for c in get("comments", project=PROJECT)["comments"]], ["new.html"])
        saved = post("comments/change", {"project": PROJECT, "put": [{"id": "c1", "file": "old.html", "text": "Much bigger"}], "gone": []})["comments"]   # from a window that was open before
        self.assertEqual([(c["file"], c["text"]) for c in saved], [("new.html", "Much bigger")])
        saved = post("comments/change", {"project": PROJECT, "put": [{"id": "c1", "elText": "cut in an emoji \ud83d", "text": "\U0001f600"}]})["comments"]   # as the editor cuts a long text
        self.assertEqual([(c["elText"], c["text"]) for c in saved], [("cut in an emoji ?", "\U0001f600")])
        self.assertEqual(list(get("reviews", project=PROJECT)["reviews"]), ["new.html"])

    def test_the_editor_sends_a_studio_from_before_an_update_nothing_it_would_misread(self):
        """The files of an update can be there while the studio from before it still runs, and that one serves the new editor. Up to v0.1.2 a
        studio wrote whatever list came to /api/comments, and an empty one when none came with it. An address it does not know it refuses."""
        editor = (ROOT / "app" / "studio.js").read_text(encoding="utf-8")
        self.assertNotRegex(editor, r"""api\(\s*['"`]comments['"`]\s*,""")
        self.assertIn("api('comments/change', {", editor)
        self.assertEqual(status_of(lambda: post("comments/no-such", {"project": PROJECT})), 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
