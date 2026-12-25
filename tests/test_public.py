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
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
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
        post("settings", {"engine": "queue", "claude_path": "", "codex_path": "", "codex_model": "", "own_llm": {"url": ""}})

    def test_queue(self):
        r = post("ai", {"project": PROJECT, "path": PAGE, "instruction": "Make the title bigger", "engine": "queue"})
        self.assertEqual((r["request"]["engine"], r["request"]["status"]), ("queue", "pending"))

    def test_claude_code(self):
        post("settings", {"claude_path": str(S["fake_claude"]), "engine": "claude-code"})
        self.assertEqual(get("engine", fresh="1")["chosen"], "claude-code")
        j, req = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page"})
        self.assertEqual(j["state"], "done", j)
        text = disk(PROJECT, PAGE)
        self.assertIn("<!-- fake edit -->", text)
        self.assertIn('<!-- made-by: engine="claude-code"', text)
        post("undo", {"project": PROJECT, "path": PAGE})

    def test_codex(self):
        post("settings", {"codex_path": str(S["fake_codex"]), "codex_model": "test-model", "engine": "codex"})
        self.assertEqual(get("engine", fresh="1")["chosen"], "codex")
        j, req = run_job({"project": PROJECT, "path": PAGE, "instruction": "Mark the page for Codex"})
        self.assertEqual(j["state"], "done", j)
        self.assertIn("<!-- fake codex edit -->", disk(PROJECT, PAGE))
        self.assertIn("Codex", get("authors", project=PROJECT, path=PAGE)["label"])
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
