"""What differs between Windows, a Mac and Linux (studio_system.py and the places that ask it). No browser, account or design of your own needed.

    py -3.12 -B tests\\test_systems.py
    python3 -B tests/test_systems.py        (on a Mac or on Linux)

What the system it runs on can do is done for real: the start files start a studio and Quit ends it, a program is stopped with all that it
started, a key is kept. The ways of the other two systems are only looked at: a stand-in writes down what would be run there. The studio
that is started is a copy in a temporary folder with a port of its own. Takes seconds.

STUDIO_TEST_WINDOWS=1 (set where GitHub runs these on a Mac) also opens the browser and Terminal for real: for a computer nobody sits at.
"""
import base64
import contextlib
import json
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "examples")]
import make_sample_zip as sample  # noqa: E402
import studio  # noqa: E402
import studio_ai  # noqa: E402
import studio_engines  # noqa: E402
import studio_render  # noqa: E402
import studio_skills  # noqa: E402
import studio_system  # noqa: E402

NT = os.name == "nt"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def still_patient(do):
    for i in range(20):
        try:
            return do()
        except PermissionError:
            if i == 19:
                raise
            time.sleep(0.05)


@contextlib.contextmanager
def on(name):
    """The studio as on another system: what studio_system says, not what the computer is. (A real Windows goes on refusing a file while somebody
    else is at it, and only as Windows does the studio try again.)"""
    more = {"patiently": still_patient} if NT and name != "Windows" else {}
    with mock.patch.multiple(studio_system, WINDOWS=name == "Windows", MAC=name == "macOS", LINUX=name == "Linux", NAME=name, **more):
        yield


class Systems(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="studio-system-", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()

    def program(self, name, text):
        """A small program made of shell (a Mac and Linux)."""
        f = self.tmp / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("#!/bin/sh\n" + text, encoding="utf-8")
        f.chmod(0o755)
        return str(f)

    def runs(self, do):
        """What do() would run, and the addresses it would hand to the system's own browser."""
        started, opened = [], []
        with mock.patch.object(studio_system.subprocess, "Popen", lambda args, **k: started.append(args)), \
                mock.patch.object(studio_system.webbrowser, "open", opened.append), mock.patch.dict(os.environ):
            os.environ.pop("STUDIO_NO_WINDOWS", None)
            do()
        return started, opened

    # ---- Edge and Chrome

    def test_where_a_browser_is_found(self):
        edge, user = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", os.path.expanduser("~/Applications")
        for system, installed, path, found in (
                ("Windows", {edge, r"C:\Program Files\Google\Chrome\Application\chrome.exe"}, {}, edge),
                ("Windows", {CHROME}, {"chrome": r"D:\chrome.exe"}, r"D:\chrome.exe"),
                ("macOS", {CHROME, "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"}, {}, CHROME),
                ("macOS", {user + "/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"}, {}, user + "/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                ("Linux", {edge}, {"google-chrome": "/usr/bin/google-chrome", "chromium": "/usr/bin/chromium"}, "/usr/bin/google-chrome"),
                ("Linux", set(), {"microsoft-edge": "/usr/bin/microsoft-edge"}, "/usr/bin/microsoft-edge"),
                ("Linux", set(), {}, None)):
            with self.subTest(system, found=found), on(system), mock.patch.object(os.path, "isfile", installed.__contains__), mock.patch.object(shutil, "which", path.get):
                self.assertEqual(studio_system.find_browser(), found)
        mine = self.tmp / "my browser"
        mine.write_bytes(b"")
        self.assertEqual(studio_render.find_browser({"browser_path": str(mine)}), str(mine), "the one named in the settings comes first")
        self.assertNotEqual(studio_render.find_browser({"browser_path": str(self.tmp)}), str(self.tmp), "a folder is no browser")

    def test_the_chromium_that_is_shut_in_is_passed_over(self):
        """Ubuntu's comes as a "snap" with a temp folder of its own: the studio would wait in vain for each picture, a minute at a time."""
        script = self.tmp / "chromium-browser"
        script.write_text('#!/bin/sh\nexec /snap/bin/chromium "$@"\n', encoding="utf-8")
        plain = self.tmp / "chromium"
        plain.write_text('#!/bin/sh\nexec /usr/lib/chromium/chromium "$@"\n', encoding="utf-8")
        with on("Linux"):
            with mock.patch.object(shutil, "which", {"chromium-browser": str(script)}.get):
                self.assertIsNone(studio_system.find_browser())
            with mock.patch.object(shutil, "which", {"chromium-browser": str(script), "chromium": str(plain)}.get):
                self.assertEqual(studio_system.find_browser(), str(plain))
            if not NT:   # the real ones are links to the program that starts every snap
                (self.tmp / "snap").write_bytes(b"\x7fELF")
                (self.tmp / "linked").symlink_to(self.tmp / "snap")
                with mock.patch.object(shutil, "which", {"chromium": str(self.tmp / "linked")}.get):
                    self.assertIsNone(studio_system.find_browser())

    def test_how_a_page_is_shown(self):
        url, own = "http://127.0.0.1:8765/", ["--app=http://127.0.0.1:8765/", "--window-size=1500,950"]
        for system, browser, window, started, opened in (
                ("Windows", "msedge.exe", True, [["msedge.exe"] + own], []),
                ("Windows", "msedge.exe", False, [], [url]),   # as ever: the browser that opens the links
                ("macOS", CHROME, True, [["open", "-na", "/Applications/Google Chrome.app", "--args"] + own], []),
                ("macOS", CHROME, False, [["open", "-a", "/Applications/Google Chrome.app", url]], []),
                ("Linux", "/usr/bin/google-chrome", True, [["/usr/bin/google-chrome"] + own], []),
                ("Linux", "/usr/bin/google-chrome", False, [["/usr/bin/google-chrome", url]], []),
                ("Linux", None, True, [], [url])):
            with self.subTest(system, window=window), on(system):
                self.assertEqual(self.runs(lambda: studio_system.show(browser, url, window)), (started, opened))
        with mock.patch.dict(os.environ, STUDIO_NO_WINDOWS="1"), mock.patch.object(studio_system.subprocess, "Popen", self.fail), mock.patch.object(studio_system.webbrowser, "open", self.fail):
            studio_system.show(None, url)

    def test_how_the_picture_browser_starts(self):
        """Its new profile would be given a place in the Mac's keychain or in a desktop's keyring, and a window could ask for a password. On a
        Mac it needs the graphics card for 3D, and it is to leave no copies of itself behind. On Linux it needs a word to draw 3D without the card."""
        for system, kept, unseen in (("Windows", ["--disable-features=msImplicitSignin"], ["--headless=new", "--disable-gpu"]),
                                     ("macOS", ["--disable-features=msImplicitSignin,MacAppCodeSignClone", "--use-mock-keychain"], ["--headless=new"]),
                                     ("Linux", ["--disable-features=msImplicitSignin", "--password-store=basic"], ["--headless=new", "--disable-gpu", "--enable-unsafe-swiftshader"])):
            with on(system):
                self.assertEqual([x for x in studio_render.kept_apart("http://127.0.0.1:1/") if x.startswith(("--disable-features", "--use-mock", "--password"))], kept)
                self.assertEqual(studio_render._unseen(), unseen)
                self.assertEqual(studio_render._unseen(strange=True), [x.replace("--enable-unsafe-swiftshader", "--disable-software-rasterizer") for x in unseen])

    def test_a_page_nobody_has_opened_is_pictured_with_care(self):
        """Thumbs is for looking at a project from somebody else before a page of it is opened, and a template gets its picture by itself. Both do
        without the part of Chrome that Google doesn't recommend for such pages. A page that is saved or exported has its 3D. (Whether the browser
        keeps to it: test_thumbs_of_a_3d_page in test_public.py.)"""
        self.sandbox()
        studio.import_zip(str(sample.write_zip(self.tmp / "Poster.zip", sample.POSTER)))
        root, started, over = studio.project_root("Poster"), [], threading.Event()

        def browse(args, profile, timeout, made=None):
            started.append(("--enable-unsafe-swiftshader" in args, "--disable-software-rasterizer" in args))
            if made:
                made.write_bytes(b"a picture" * 99)
            over.set()
            return "", ""
        with on("Linux"), mock.patch.object(studio_render, "find_browser", lambda settings: "a browser that is not run"), mock.patch.object(studio_render, "_browse", browse), \
                mock.patch.dict(studio.SETTINGS, _port=1):
            for what, do, risky in (("Thumbs", lambda: studio.picture_all("Poster"), False),
                                    ("a template", lambda: studio_render.thumbnail_later({}, 1, root, "Poster", "index.html", 0, strange=True), False),
                                    ("a page that was saved", lambda: studio.after_change("Poster", "index.html"), True),
                                    ("a cover", lambda: studio_render.thumbnail({}, 1, root, "Poster", "index.html"), True),
                                    ("a PDF", lambda: studio_render.print_pdf({}, 1, "Poster", "index.html", self.tmp / "p.pdf"), True)):
                started.clear()
                over.clear()
                do()
                self.assertTrue(over.wait(10), what)
                self.assertEqual(started, [(risky, not risky)], what)

    def test_without_a_browser_it_is_said_what_to_do(self):   # "RuntimeError: No Edge or Chrome found.", also to somebody who has Chromium as a snap; and Thumbs said "7 failed"
        out = self.tmp / "x"
        for system, snap in (("Windows", False), ("macOS", False), ("Linux", True)):
            with on(system), mock.patch.object(studio_render, "find_browser", lambda settings: None):
                for do in (lambda: studio_render.print_pdf({}, 1, "P", "x.html", out), lambda: studio_render.dump_dom({}, "http://127.0.0.1:1/"),
                           lambda: studio_render.render({}, "http://127.0.0.1:1/", out, 9, 9), lambda: studio_render.thumbnails_all({}, 1, self.tmp, "P", ["x.html"])):
                    with self.assertRaises(studio_render.NoBrowser) as e:
                        do()
                    said = studio.Handler.went_wrong(e.exception)
                    self.assertRegex(said, "^No Edge or Chrome was found on this computer. Install Google Chrome")
                    self.assertEqual("snap" in said, snap, system)
        self.assertEqual(studio.Handler.went_wrong(ValueError("odd")), "ValueError: odd", "what nobody foresaw keeps its kind")

    def test_a_browser_that_hangs_from_before(self):   # it held the profile: every other PDF failed at once
        for makes_it in (1, 2, 3):
            tries, stopped = [], []

            def browse(args, profile, timeout, made=None):
                tries.append(profile)
                if len(tries) == makes_it:
                    made.write_bytes(b"%PDF" * 99)
                return "", ""
            out = self.tmp / ("%d.pdf" % makes_it)
            with mock.patch.object(studio_render, "find_browser", lambda settings: "a browser that is not run"), mock.patch.object(studio_render, "_browse", browse), \
                    mock.patch.object(studio_render, "_stop_browsers", stopped.append), mock.patch.object(studio_render, "_wait_for_picture", lambda *a: None):
                with contextlib.nullcontext() if makes_it < 3 else self.assertRaises(RuntimeError):
                    studio_render.print_pdf({}, 1, "P", "x.html", out)
            self.assertEqual((len(tries), len(set(tries)), stopped), (min(2, makes_it), 1, tries[:1] * min(2, makes_it - 1)), makes_it)

    def test_the_picture_that_nobody_asked_for_is_nobodys_to_see(self):   # it lay in /tmp, which everybody on a Linux computer shares
        seen = []

        def render(settings, url, shot, *more, **k):
            seen.append((shot.parent, stat.S_IMODE(shot.parent.stat().st_mode)))
            shot.write_bytes(b"a picture")
        with mock.patch.object(studio_render, "find_browser", lambda settings: "a browser that is not run"), mock.patch.object(studio_render, "_browse", lambda *a, **k: ("", "")), \
                mock.patch.object(studio_render, "render", render), mock.patch.object(studio_render._reports_cv, "wait_for", lambda *a, **k: False):
            studio_render.dump_dom({}, "http://127.0.0.1:1/p/P/x.html?studio=1&measure=1")
        (folder, mode), = seen
        self.assertNotEqual(folder, Path(tempfile.gettempdir()))
        self.assertFalse(folder.exists())
        if not NT:
            self.assertEqual(mode, 0o700)

    def test_a_file_that_somebody_else_looks_at_for_a_moment(self):   # a virus scanner, or the next picture of the same page: Windows refused, and the picture was lost
        new, there, real, tries = self.tmp / "new", self.tmp / "there", os.replace, []
        there.write_text("old", encoding="utf-8")

        def held(src, dst):
            tries.append(dst)
            if len(tries) < 4:
                raise PermissionError(13, "Access is denied")
            return real(src, dst)

        def browse(args, profile, timeout, made=None):
            made.write_text("a picture", encoding="utf-8")
            return "", ""
        with on("Windows"), mock.patch.object(os, "replace", held):
            new.write_text("new", encoding="utf-8")
            studio_system.replace_file(new, there)
            self.assertEqual((there.read_text(encoding="utf-8"), len(tries)), ("new", 4))
            tries.clear()
            with mock.patch.object(studio_render, "find_browser", lambda settings: "a browser that is not run"), mock.patch.object(studio_render, "_browse", browse):
                studio_render.render({}, "http://127.0.0.1:1/", self.tmp / "p.png", 400, 300, scale=1.0)
            self.assertEqual(((self.tmp / "p.png").read_text(encoding="utf-8"), len(tries)), ("a picture", 4))
        with on("Windows"), mock.patch.object(os, "replace", side_effect=PermissionError(13, "Access is denied")), self.assertRaises(PermissionError):
            studio_system.replace_file(new, there)   # but not for ever

    def test_a_finished_export_outlives_its_folder(self):   # a virus scanner still had the picture open when the folder it was made in was to go, and the export was an error
        self.project(**{"index.html": "<!DOCTYPE html><title>Here</title>"})
        server = studio.StudioServer(("127.0.0.1", 0), studio.Handler)
        port = studio.SETTINGS["_port"] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        real, left, folders = shutil.rmtree, [0], []

        def refused(folder, *more, **how):
            folders.append(Path(folder))
            if left[0]:
                left[0] -= 1
                raise PermissionError(13, "The process cannot access the file because it is being used by another process")
            return real(folder, *more, **how)

        def made(settings, *what, **how):
            out = next(w for w in what if isinstance(w, Path) and w.parent.is_dir())
            out.write_bytes(b"what was made")
            return out
        with on("Windows"), mock.patch.object(studio_system.time, "sleep"), mock.patch.object(shutil, "rmtree", refused), \
                mock.patch.multiple(studio_render, print_pdf=made, render=made, element_image=made, page_images=lambda s, port, project, rel, tmp, **how: [(made(s, Path(tmp) / "1.png"), 9, 9)]):
            for what in ("export/pdf", "export/element", "export/png", "pagepic"):
                for times in (3, 99):   # for a moment, and for longer than the studio waits
                    with self.subTest(what, times=times):
                        left[0] = times
                        folders.clear()
                        with urlopen("http://127.0.0.1:%d/api/%s?project=P&path=index.html" % (port, what), timeout=20) as r:
                            data = r.read()
                        if what == "export/png":
                            with studio.zipfile.ZipFile(studio.io.BytesIO(data)) as z:
                                data = z.read(z.namelist()[0])
                        self.assertEqual(data, b"what was made")
                        self.assertEqual(folders[-1].exists(), times > 20)
                        real(folders[-1], ignore_errors=True)

    def test_a_page_that_is_refused_for_a_moment(self):   # the editor showed the refusal in place of the page, and what was selected in it was lost
        self.project(**{"index.html": "<!DOCTYPE html><title>Here</title>", "mark.svg": "<svg/>"})
        server = studio.StudioServer(("127.0.0.1", 0), studio.Handler)
        port = studio.SETTINGS["_port"] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        read, tries = Path.read_bytes, []

        def refused(p):
            tries.append(p.name)
            if tries.count(p.name) < 4:
                raise PermissionError(13, "Permission denied")
            return read(p)
        for asked, there in (("index.html?studio=1", "<title>Here</title>"), ("mark.svg", "<svg/>")):
            tries.clear()
            with on("Windows"), mock.patch.object(Path, "read_bytes", refused), urlopen("http://127.0.0.1:%d/p/P/%s" % (port, asked), timeout=20) as r:
                self.assertIn(there, r.read().decode("utf-8"))
            self.assertEqual(len(tries), 4, asked)

    def test_what_an_ai_has_written_when_the_file_is_refused(self):   # right after it was written: the change was not listed, and the page as it had been was nowhere
        root, read, left = self.project(**{"a.html": "before"}), Path.read_bytes, {}

        def refused(p):
            if left.get(p.name, 0) > 0:
                left[p.name] -= 1
                raise PermissionError(13, "Permission denied")
            return read(p)
        with on("Windows"), mock.patch.object(studio_system.time, "sleep"), mock.patch.object(Path, "read_bytes", refused):
            for times in (3, 999):   # for a moment, and for longer than the studio waits
                (root / "a.html").write_text("before", encoding="utf-8")
                os.utime(root / "a.html", (1, 1))
                left.clear()
                texts, files, kept = studio_ai._text_state(root), studio_ai._files_now(root), []
                (root / "a.html").write_text("after", encoding="utf-8")
                left["a.html"], req = times, {"id": "r1", "created": time.time(), "instruction": "Change it", "engine": "claude-code", "path": "a.html"}
                studio_ai._record_changes(root, req, texts, files, {"snapshot_content": lambda rel, old, label: kept.append((rel, old))})
                self.assertEqual((req["changed"], kept), ([{"path": "a.html", "kind": "changed", "kept": True}], [("a.html", b"before")]), times)
            left.clear()
            (root / "a.html").write_text("before", encoding="utf-8")
            left["a.html"] = 3   # and with the Claude API, whose edits the studio makes itself
            studio_ai._apply_edits(root, {"edits": [{"path": "a.html", "old": "before", "new": "after"}]})
            self.assertEqual((root / "a.html").read_text(encoding="utf-8"), "after")
            for n in range(6):   # many that stay refused are not waited for one by one
                (root / ("closed%d.css" % n)).write_text("x", encoding="utf-8")
                left["closed%d.css" % n] = 999
            self.assertEqual(list(studio_ai._text_state(root)), ["a.html"])
            self.assertEqual(sum(999 - left["closed%d.css" % n] for n in range(6)), 3 * 20 + 3)

    def test_a_message_is_done_when_its_answer_can_be_read(self):   # who saw that it was done asked for the answer, and got an empty one
        root, job, seen, save = self.tmp / "P", {"state": "running", "log": []}, [], studio_ai._save_request
        with mock.patch.object(studio_ai, "_save_request", lambda folder, req: (seen.append(job["state"]), save(folder, req))):
            studio_ai._finish(root, {"id": "r1", "chat": "c1"}, job, True, "Here it is.")
        there = json.loads((root / ".studio" / "requests" / "r1.json").read_text(encoding="utf-8"))
        self.assertEqual((seen, job["state"], job["result"], there["result"], there["status"]), (["running"], "done", "Here it is.", "Here it is.", "done"))
        with mock.patch.object(studio_ai, "_save_request", side_effect=OSError("disk full")), self.assertRaises(OSError):
            studio_ai._finish(root, {"id": "r2", "chat": "c1"}, job := {"state": "running", "log": []}, False, "No.")
        self.assertEqual(job["state"], "error", "it ends in any case")

    def test_a_picture_has_the_size_it_is_asked_for(self):   # a Mac's screen has two dots to a px, and so would the picture
        for system, said in (("Windows", 0), ("macOS", 1), ("Linux", 1)):
            asked = []

            def browse(args, profile, timeout, made=None):
                asked.extend(args)
                made.write_bytes(b"a picture")
                return "", ""
            with on(system), mock.patch.object(studio_render, "find_browser", lambda settings: "a browser that is not run"), mock.patch.object(studio_render, "_browse", browse):
                studio_render.render({}, "http://127.0.0.1:1/", self.tmp / "p.png", 1200, 1600)
            self.assertEqual(asked.count("--force-device-scale-factor=1.0000"), said, system)

    @unittest.skipIf(NT, "on Windows the browser is watched in another way")
    def test_a_browser_that_stays_is_let_go(self):
        """On a Mac the browser can stay when its work is done, with a helper that holds its output open. Each picture took a minute then."""
        profile = self.tmp / "profile (1)"
        stays = self.program("stays", 'sleep 30 &\nfor a in "$@"; do case "$a" in\n--screenshot=*) printf picture > "${a#--screenshot=}";;\n--print-to-pdf=*) head -c 500 /dev/zero > "${a#--print-to-pdf=}";;\n'
                             "--dump-dom) echo '<html><body>It is done</body></html>';;\nesac; done\nsleep 30\n")
        slots = studio_render._slots
        self.addCleanup(setattr, studio_render, "_slots", slots)
        studio_render._slots = studio_render.queue.Queue()
        studio_render._slots.put(profile)
        profile.mkdir()
        (profile / "SingletonLock").symlink_to("another-name-1234")
        for what, do in (("a picture", lambda: studio_render.render({"browser_path": stays}, "http://127.0.0.1:1/", self.tmp / "p.png", 300, 200).read_bytes()),
                         ("a PDF", lambda: studio_render.print_pdf({"browser_path": stays}, 1, "Demo", "page.html", self.tmp / "p.pdf").read_bytes()),
                         ("a page", lambda: studio_render.dump_dom({"browser_path": stays}, "http://127.0.0.1:1/"))):
            with self.subTest(what):
                began = time.monotonic()
                self.assertTrue(do())
                self.assertLess(time.monotonic() - began, 15)
        self.assertFalse(os.path.lexists(profile / "SingletonLock"), "and nothing says any more that its profile is in use")

    @unittest.skipIf(NT, "on Windows nothing is to be told apart: the browser's start program can end before the picture is there")
    def test_a_browser_that_cannot_start_says_so_at_once(self):   # each picture took two minutes to fail
        broken = self.program("broken", 'echo "No usable sandbox!" >&2\nexit 1\n')
        began = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, "made no picture: No usable sandbox"):
            studio_render.render({"browser_path": broken}, "http://127.0.0.1:1/", self.tmp / "p.png", 300, 200)
        self.assertLess(time.monotonic() - began, 15)

    @unittest.skipIf(NT, "on Windows it stops msedge.exe and chrome.exe only")
    def test_only_the_browser_on_this_profile_is_stopped(self):
        waits = self.program("waits", "sleep 30\n")
        started = {name: subprocess.Popen([waits, "--headless=new", "--user-data-dir=" + str(self.tmp / name), "http://127.0.0.1:1/"]) for name in ("a.profile", "a.profile-2", "a-profile")}
        self.addCleanup(lambda: [(p.kill(), p.wait()) for p in started.values()])
        studio_render._stop_browsers(self.tmp / "a.profile")
        self.assertEqual(started["a.profile"].wait(timeout=10), -9)
        self.assertEqual([started[name].poll() for name in ("a.profile-2", "a-profile")], [None, None])

    # ---- other programs

    def test_where_claude_code_and_codex_are_found(self):
        home, apps = self.tmp / "home", "Library/Application Support/Claude/claude-code/%s/claude.app/Contents/MacOS/claude"
        for f in (apps % "2.1.353", apps % "2.1.99", "Applications/Codex.app/Contents/Resources/codex"):
            (home / f).parent.mkdir(parents=True)
            (home / f).write_bytes(b"")
        real = Path.is_file
        with mock.patch.object(Path, "home", lambda: home), mock.patch.object(shutil, "which", lambda name: None), mock.patch.dict(os.environ), \
                mock.patch.object(studio_engines, "_store_codex", lambda: []), mock.patch.object(Path, "is_file", lambda p: self.tmp in p.parents and real(p)):   # not the ones on this computer
            for name in ("LOCALAPPDATA", "APPDATA"):
                os.environ.pop(name, None)
            with on("macOS"):
                self.assertEqual(studio_ai.find_claude({}), home / (apps % "2.1.353"), "the newest one in the Claude desktop app")
                self.assertEqual(studio_engines.find_codex({}), home / "Applications/Codex.app/Contents/Resources/codex")
            for f in (home / ".local/bin/claude", home / ".local/bin/codex"):
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b"")
            for system in ("macOS", "Linux"):
                with on(system):
                    self.assertEqual((studio_ai.find_claude({}), studio_engines.find_codex({})), (home / ".local/bin/claude", home / ".local/bin/codex"), system)

    def test_the_claude_code_that_knows_the_model(self):
        """There can be two: one from a terminal, which nobody has started for a while, and the one inside the desktop app, which updates itself."""
        home, local = self.tmp / "home", self.tmp / "local"
        old, new, named = home / ".local" / "bin" / "claude", local / "Claude-Data/x/claude-code/2.1.358/y/claude.exe", self.tmp / "named"
        for f in (old, new, named):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"")
        real, versions, signed = Path.is_file, {old: (2, 1, 353), new: (2, 1, 358), named: (2, 1, 330)}, {new}
        with mock.patch.object(Path, "home", lambda: home), mock.patch.object(shutil, "which", lambda name: None), mock.patch.dict(os.environ, LOCALAPPDATA=str(local)), \
                mock.patch.object(studio_ai, "_claude_signed_in", lambda exe, lately=0: Path(exe) in signed), \
                mock.patch.object(Path, "is_file", lambda p: self.tmp in p.parents and real(p)), mock.patch.object(studio_ai, "_claude_version", lambda exe, changed: versions.get(Path(exe))):
            for model, exe in (("claude-opus-5-6", new), ("claude-sonnet-5-6", new), ("claude-opus-5-5", old), ("claude-fable-5-2", old), ("", old), ("a-model-of-tomorrow", old)):
                self.assertEqual(studio_ai.find_claude({"model": model}), exe, model)
                self.assertEqual(studio_ai._model_needs(exe, {"model": model}), "", model)
            self.assertEqual(studio_ai.find_claude({"model": "claude-opus-5-6", "claude_path": str(named)}), named, "the one named in Settings is the person's own choice")
            self.assertIn("and yours is 2.1.330.", studio_ai._model_needs(named, {"model": "claude-opus-5-6"}))
            signed.clear()
            self.assertEqual(studio_ai.find_claude({"model": "claude-opus-5-6"}), old, "the newer one isn't signed in")
            signed.add(new)
            versions[new] = None
            self.assertEqual(studio_ai.find_claude({"model": "claude-opus-5-6"}), old, "the newer one doesn't run: half a file")
            new.unlink()
            self.assertEqual(studio_ai.find_claude({"model": "claude-opus-5-6"}), old, "there is no newer one")

    def test_a_sign_in_is_not_asked_about_with_every_message(self):
        asked, says = [], ['{"loggedIn": true}']
        with mock.patch.object(studio_ai.subprocess, "run", lambda args, **k: (asked.append(args), types.SimpleNamespace(stdout=says[0]))[1]), mock.patch.dict(studio_ai._signed_in, clear=True):
            self.assertEqual([studio_ai._claude_signed_in("claude", lately=600) for _ in range(3)], [True] * 3)
            self.assertEqual(len(asked), 1)
            says[0] = '{"loggedIn": false}'
            self.assertFalse(studio_ai._claude_signed_in("claude"), "the Settings page asks anew")
            self.assertFalse(studio_ai._claude_signed_in("claude", lately=600), "and from then on it counts")

    def test_the_models_have_one_list(self):
        listed = re.search(r"const MODELS = \[(.*?)\];", (ROOT / "app" / "studio.js").read_text(encoding="utf-8"), re.S)[1]
        models = re.findall(r"\['([\w-]+)', '([^']+)'\]", listed)
        self.assertGreater(len(models), 4)
        self.assertEqual([label for m, label in models], [studio_ai.model_label(m) for m, label in models])
        self.assertEqual({models[0][0]}, {studio_ai.MODEL, studio.DEFAULT_SETTINGS["model"]}, "the first is where it starts")
        self.assertLessEqual(set(studio_ai.MODEL_NEEDS), {m for m, label in models})

    @staticmethod
    def api(stop, text, asked):
        """A stand-in for the anthropic package, with one answer for everything."""
        def stream(**asks):
            asked.append(asks)
            answer = types.SimpleNamespace(stop_reason=stop, content=[types.SimpleNamespace(type="text", text=text)])
            return contextlib.nullcontext(types.SimpleNamespace(get_final_message=lambda: answer))
        there = types.ModuleType("anthropic")
        for name in ("BadRequestError", "AuthenticationError", "RateLimitError", "APIConnectionError", "APIStatusError"):
            setattr(there, name, type(name, (Exception,), {}))
        there.Anthropic = lambda: types.SimpleNamespace(messages=types.SimpleNamespace(stream=stream), beta=types.SimpleNamespace(messages=types.SimpleNamespace(stream=stream)))
        return there

    def test_an_answer_of_the_api_that_could_be_written_only_in_part(self):   # one page was changed, and how it had been was nowhere
        root, told, kept, real = self.project(**{"a.html": "one", "b.css": "two", ".studio/requests/r1.md": "Change both"}), [], [], os.replace
        os.utime(root / "a.html", (1, 1))
        answer = json.dumps({"reply": "Done.", "edits": [{"path": "a.html", "old": "one", "new": "1"}, {"path": "b.css", "old": "two", "new": "2"}]})
        req = {"id": "r1", "chat": "c1", "created": time.time(), "instruction": "Change both", "engine": "api"}

        def closed(src, dst):
            if Path(dst).name == "b.css":
                raise PermissionError(13, "Access is denied")
            return real(src, dst)
        with mock.patch.dict(sys.modules, anthropic=self.api("end_turn", answer, [])), mock.patch.object(studio_system.time, "sleep"), mock.patch.object(os, "replace", closed), \
                mock.patch.object(studio_ai, "_finish", lambda root, req, job, ok, said: told.append((ok, said))):
            studio_ai._run_api({}, root, req, {"log": []}, [], {"snapshot_content": lambda rel, old, label: kept.append((rel, old))})
        self.assertEqual((told[0][0], kept, [c["path"] for c in req["changed"]]), (False, [("a.html", b"one")], ["a.html"]), told)
        self.assertEqual((root / "b.css").read_text(encoding="utf-8"), "two")

    def test_an_answer_of_the_api_that_is_no_whole_one(self):   # it was read all the same, and said "Done."
        root, asked, told = self.tmp / "P", [], []
        (root / ".studio" / "requests").mkdir(parents=True)
        (root / ".studio" / "requests" / "r1.md").write_text("Make it blue", encoding="utf-8")
        there = self.api("schema_enforcement_failed", '{"reply": "Do', asked)
        with mock.patch.dict(sys.modules, anthropic=there), mock.patch.object(studio_ai, "_finish", lambda root, req, job, ok, said: told.append((ok, said))):
            studio_ai._run_api({}, root, {"id": "r1", "chat": "c1"}, {"log": []}, [], None)
        self.assertEqual([(a["model"], a["output_config"]["effort"]) for a in asked], [("claude-opus-5-6", "high")])
        self.assertEqual(told, [(False, "Claude's answer didn't keep to the form that the studio reads, so nothing was changed. Send the message once more.")])

    def test_a_sign_in_gets_a_terminal(self):
        program = self.program("the bin/it's claude", 'echo "$1 $2" > "$(dirname "$0")/said"\n') if not NT else "/opt/it's claude"
        sign_in = lambda: studio_system.in_a_terminal([program, "auth", "login"])
        with on("Windows"):
            self.assertEqual(self.runs(sign_in)[0], [["cmd.exe", "/k", program, "auth", "login"]])
        with on("macOS"):
            (opened, f), = self.runs(sign_in)[0]
            self.addCleanup(Path(f).unlink, missing_ok=True)
            self.assertEqual((opened, f.endswith(".command"), Path(f).read_text(encoding="utf-8").splitlines()[-1].endswith(" auth login")), ("open", True, True))
            if not NT:   # as Terminal runs it
                self.assertEqual(stat.S_IMODE(os.stat(f).st_mode), 0o700, "nobody else may change what is run")
                subprocess.run([f], check=True, timeout=30)
                self.assertEqual(((self.tmp / "the bin" / "said").read_text(), os.path.exists(f)), ("auth login\n", False))
        with on("Linux"):
            with mock.patch.object(shutil, "which", {"konsole": "/usr/bin/konsole"}.get):
                (args,), _ = self.runs(sign_in)
            self.assertEqual(args[:4], ["konsole", "-e", "sh", "-c"])
            if not NT:
                (self.tmp / "the bin" / "said").unlink()
                subprocess.run(args[2:], check=True, input=b"\n", capture_output=True, timeout=30)   # Return closes the window
                self.assertEqual((self.tmp / "the bin" / "said").read_text(), "auth login\n")
            with mock.patch.object(shutil, "which", lambda name: None):
                self.assertFalse(studio_system.in_a_terminal([program]), "the studio then says what to run")

    def test_a_command_line_that_was_typed(self):   # for the owner's own model
        with on("Windows"):
            self.assertEqual(studio_system.words(r'"C:\Program Files\llama\server.exe" -m C:\models\a.gguf'), [r"C:\Program Files\llama\server.exe", "-m", r"C:\models\a.gguf"])
        with on("macOS"):
            self.assertEqual(studio_system.words(r"""~/llama/server -m "/Volumes/My Disk/a.gguf" --name 'My model' /a\ b"""),
                             [os.path.expanduser("~/llama/server"), "-m", "/Volumes/My Disk/a.gguf", "--name", "My model", "/a b"])

    def test_a_program_is_stopped_with_all_that_it_started(self):   # npm's codex is a script that starts the real one, which went on working after Stop
        said = self.tmp / "said"
        inner = "import time\nwhile True:\n    open(%r, 'a').write('x')\n    time.sleep(0.1)" % str(said)
        outer = "import subprocess, sys\nsubprocess.run([sys.executable, '-c', %r])" % inner
        proc = subprocess.Popen([sys.executable, "-c", outer], start_new_session=True)
        self.addCleanup(studio_ai._kill_tree, proc)
        for _ in range(200):
            if said.exists():
                break
            time.sleep(0.1)
        studio_ai._kill_tree(proc)
        proc.wait(timeout=20)
        time.sleep(0.5)
        size = said.stat().st_size
        time.sleep(1)
        self.assertEqual(said.stat().st_size, size, "what it had started is still at work")

    @unittest.skipIf(NT, "on Windows all of them are ended by force, whatever group they are in")
    def test_an_engine_is_asked_to_end_what_it_runs(self):   # Codex gives each command a group of its own: by force alone, Stop never reached those
        said = self.tmp / "said"
        inner = "import time\nwhile True:\n    open(%r, 'a').write('x')\n    time.sleep(0.1)" % str(said)
        engine = ("import subprocess, sys, time\np = subprocess.Popen([sys.executable, '-c', %r], start_new_session=True)\n"
                  "try:\n    time.sleep(60)\nexcept KeyboardInterrupt:\n    p.kill()\n" % inner)
        deaf = "import signal, time\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\nopen(%r, 'w').close()\ntime.sleep(60)" % str(self.tmp / "deaf")
        for program, there, secs in ((engine, said, 4), (deaf, self.tmp / "deaf", 9)):   # and one that takes no notice is ended all the same
            proc = subprocess.Popen([sys.executable, "-c", program], start_new_session=True)
            self.addCleanup(lambda p=proc: (p.kill(), p.wait()))
            for _ in range(200):
                if there.exists():
                    break
                time.sleep(0.1)
            began = time.monotonic()
            studio_ai._kill_tree(proc)
            proc.wait(timeout=5)
            self.assertLess(time.monotonic() - began, secs)
        size = said.stat().st_size
        time.sleep(0.5)
        self.assertEqual(said.stat().st_size, size, "what the engine ran is still at work")

    @unittest.skipIf(NT, "see _kill_tree")
    def test_stop_never_reaches_the_studio_itself(self):
        proc = subprocess.Popen(["sleep", "30"])   # in the studio's own group
        studio_ai._kill_tree(proc)
        self.assertEqual(proc.wait(timeout=10), -9)

    # ---- the key of the owner's own model

    def test_a_key_is_kept_for_this_person_only(self):
        f = self.tmp / "studio-secrets.json"
        with mock.patch.object(studio_engines, "SECRETS_FILE", f):
            for old in (f, f.with_name(f.name + ".studio-tmp")):   # there before, and open to everybody
                old.write_text("{}", encoding="utf-8")
                old.chmod(0o644)
            studio_engines.set_secret({}, "own_llm_key", "made-up-key")
            self.assertEqual(studio_engines.get_secret({}, "own_llm_key"), "made-up-key")
            if NT:
                self.assertNotIn(b"made-up-key", f.read_bytes())
                self.assertNotIn(base64.b64encode(b"made-up-key"), f.read_bytes(), "sealed, and not only written in another way")
            else:
                self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o600)
            f.write_text(json.dumps({"own_llm_key": {"dpapi": "AAAA"}}), encoding="utf-8")   # a studio's folder that was copied over from a PC
            with on("macOS"):
                self.assertEqual((studio_engines.get_secret({}, "own_llm_key"), studio_engines.has_secret({}, "own_llm_key")), ("", False), "it asks for the key again")

    # ---- names and files

    def sandbox(self):
        before = dict(studio.SETTINGS)
        self.addCleanup(lambda: (studio.SETTINGS.clear(), studio.SETTINGS.update(before)))
        studio.SETTINGS.update(_sandbox=True, _projects_dir=str(self.tmp / "projects"))
        studio.SETTINGS.pop("_port", None)

    def test_names_that_are_one_on_a_mac(self):
        """To a Mac an é is also an e with its accent after it. A project with both failed there: the second file was already there."""
        self.sandbox()
        one, two = "Caf\u00e9.html", "Cafe\u0301.html"
        made = sample.write_zip(self.tmp / "Names.zip", {"project/" + one: b"one", "project/" + two: b"two"})
        with on("macOS"):
            r = studio.import_zip(str(made))
        self.assertEqual((r["added"], r["failed"]), (["Names"], []))
        self.assertEqual({p.read_bytes() for p in studio.project_root("Names").iterdir()}, {b"one", b"two"})
        self.assertEqual([x["to"] for x in r["renamed"]], ["Names/Cafe\u0301 (2).html"])

    @unittest.skipIf(NT, "the limit is another one on Windows")
    def test_a_name_that_is_too_long(self):
        self.sandbox()
        made = sample.write_zip(self.tmp / "Long.zip", {"project/index.html": b"x", "project/%s.html" % ("long " * 60): b"y"})
        why = studio.import_zip(str(made))["failed"][0]["why"]
        self.assertRegex(why, r"^the name of long long .*\.html is too long for %s; a shorter one helps$" % studio_system.NAME)

    @unittest.skipIf(NT, "on Windows a path is pasted with its double quotes, and the home page takes those off")
    def test_a_path_that_was_pasted(self):
        """Finder copies a path with a space in it in quotes, and the names of these ZIPs have spaces. Terminal has a \\ before the space."""
        self.sandbox()
        there = sample.write_zip(self.tmp / "It's my poster.zip", sample.POSTER)
        with mock.patch.dict(os.environ, HOME=str(self.tmp)):
            for typed in (str(there), "'%s/It'\\''s my poster.zip'" % self.tmp, '"%s"' % there, str(there).replace("'", "\\'").replace(" ", "\\ "), "~/It's my poster.zip", "~/It\\'s\\ my\\ poster.zip"):
                with self.subTest(typed):
                    self.assertEqual(studio_system.typed_path(typed), str(there))
            self.assertEqual(studio.import_zip("~/It's my poster.zip")["added"], ["It's my poster"])
            self.assertEqual(studio.clean_setting("claude_path", " '%s' " % (self.tmp / "my programs" / "claude")), str(self.tmp / "my programs" / "claude"))
        self.assertEqual(studio_system.typed_path("no such.zip"), "no such.zip")

    def test_a_zip_that_safari_has_unpacked(self):
        """Safari leaves the folder and puts the ZIP in the Trash. Finder makes a ZIP of the folder again, with the folder in it and its own notes."""
        self.sandbox()
        (self.tmp / "Claude Design projects").mkdir()
        for system, more in (("macOS", "choose Compress"), ("Linux", "brings in ZIPs")):
            with on(system), self.assertRaisesRegex(studio.StudioError, "That is a folder.*" + more):
                studio.import_zip(str(self.tmp / "Claude Design projects"))
        again = {"Claude Design projects/" + k: v for k, v in sample.several({"Menu": sample.POSTER, "Poster": sample.POSTER}).items()}
        again.update({"Claude Design projects/.DS_Store": b"x", "__MACOSX/Claude Design projects/._Menu": b"x"})
        r = studio.import_zip(str(sample.write_zip(self.tmp / "Claude Design projects.zip", again)))
        self.assertEqual((sorted(r["added"]), r["left"], r["failed"]), (["Menu", "Poster"], [], []))
        one = sample.write_zip(self.tmp / "Spring poster.zip", {"Spring poster/" + k: v for k, v in sample.POSTER.items()})
        self.assertEqual(studio.import_zip(str(one))["added"], ["Spring poster"])

    def test_a_mac_that_was_told_not_to_let_terminal_in(self):
        self.sandbox()
        made = sample.write_zip(self.tmp / "Poster.zip", sample.POSTER)
        with mock.patch.object(studio.zipfile, "ZipFile", side_effect=PermissionError(1, "Operation not permitted")):
            for system, says in (("macOS", "Files and Folders"), ("Windows", "This ZIP cannot be opened"), ("Linux", "This ZIP cannot be opened")):
                with on(system), self.assertRaisesRegex(studio.StudioError, says):
                    studio.import_zip(str(made))

    def test_what_a_macs_finder_leaves_is_no_file_of_the_project(self):   # it changes them while an AI works, which then seemed to have done it
        self.sandbox()
        root = self.tmp / "projects" / "Demo"
        for f in ("index.html", ".DS_Store", "media/.DS_Store"):
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            (root / f).write_bytes(b"x")
        for system, there in (("macOS", ["index.html"]), ("Linux", [".DS_Store", "index.html", "media/.DS_Store"])):
            with on(system):
                self.assertEqual((sorted(f["path"] for f in studio.tree("Demo")), sorted(studio_ai._files_now(root))), (there, there), system)
                with studio.zipfile.ZipFile(studio.io.BytesIO(studio.export_zip("Demo"))) as z:
                    self.assertEqual(sorted(z.namelist()), ["project/" + f for f in there], system)

    @unittest.skipIf(NT, "a link needs special rights on Windows")
    def test_the_projects_folder_may_be_a_link(self):   # to another disk. The owner's own model could not list one folder of a project then
        (self.tmp / "disk").mkdir()
        (self.tmp / "projects").symlink_to(self.tmp / "disk")
        self.sandbox()
        studio.import_zip(str(sample.write_zip(self.tmp / "Poster.zip", sample.POSTER)))
        root = studio.project_root("Poster")
        for folder, there in (("", ["index.html (1 KB)", "media/logo.svg (1 KB)", "styles/base.css (1 KB)"]), ("media", ["media/logo.svg (1 KB)"])):
            said = studio_ai._llm_tool({"root": root, "req": {}, "job": {}, "settings": {}}, "list_files", {"folder": folder})[0]
            self.assertEqual(sorted(said.splitlines()), there)
        self.assertEqual(studio.rename("Poster", "index.html", "start.html"), {"path": "start.html"})
        self.assertIn(b"data:image/svg+xml", studio.export_standalone("Poster", "start.html").encode("utf-8"))

    # ---- links in a project (what leads out of one: test_public.py)

    def project(self, name="P", **files):
        self.sandbox()
        root = self.tmp / "projects" / name
        for f, text in files.items():
            (root / f).parent.mkdir(parents=True, exist_ok=True)
            (root / f).write_text(text, encoding="utf-8")
        return root

    def link(self, at, to):
        at.parent.mkdir(parents=True, exist_ok=True)
        try:
            at.symlink_to(Path(to), target_is_directory=(at.parent / to).is_dir())   # (as a Path: Windows follows no link that is written with "/")
        except OSError:
            self.skipTest("a link takes a right on Windows that not everybody has")

    def test_a_link_is_renamed_copied_and_deleted_itself(self):   # it was the file that it leads to, and the link led nowhere from then on
        root = self.project(**{"versions/spring.html": "spring"})
        away, spring = self.tmp / "away.html", root / "versions" / "spring.html"
        away.write_text("away", encoding="utf-8")
        studio.snapshot("P", "versions/spring.html", "One")
        self.link(root / "menu.html", "versions/spring.html")
        self.link(root / "out.html", away)
        self.assertEqual(studio.duplicate("P", "menu.html"), {"path": "menu-v2.html"})
        self.assertEqual(((root / "menu-v2.html").is_symlink(), (root / "menu-v2.html").read_text(encoding="utf-8")), (False, "spring"))
        self.assertEqual(studio.rename("P", "menu.html", "now.html"), {"path": "now.html"})
        self.assertEqual(studio.rename("P", "now.html", "old/now.html"), {"path": "old/now.html"})
        self.assertEqual((root / "old" / "now.html").read_text(encoding="utf-8"), "spring", "it leads there from another folder too")
        if (root / "OLD").exists():   # a disk that takes both names for one, like most Macs'
            self.assertEqual(studio.rename("P", "old/now.html", "old/Now.html"), {"path": "old/Now.html"})
            self.assertEqual(os.listdir(root / "old"), ["Now.html"])
            studio.rename("P", "old/Now.html", "old/now.html")
        for old, new in (("old/now.html", "versions/spring.html"), ("versions/spring.html", "old/now.html")):   # onto each other
            with self.assertRaisesRegex(studio.StudioError, "already exists"):
                studio.rename("P", old, new)
        for name in ("old/now.html", "out.html"):
            gone = root / studio.delete("P", name)["trashed"]
            self.assertTrue(gone.is_symlink(), name)
            self.assertFalse(os.path.lexists(root / name), name)
        self.assertEqual((spring.read_text(encoding="utf-8"), away.read_text(encoding="utf-8")), ("spring", "away"))
        self.assertEqual(len(studio.history_index("P", "versions/spring.html")), 1, "what it leads to keeps its own")

    @unittest.skipUnless(NT and hasattr(os.path, "isjunction"), "a junction is what Windows has, and Python 3.12 is the first that knows it")
    def test_a_junction_is_renamed_and_deleted_itself(self):
        import _winapi
        root = self.project(**{"versions/spring.html": "spring"})
        _winapi.CreateJunction(str(root / "versions"), str(root / "now"))
        self.assertEqual(studio.rename("P", "now", "today"), {"path": "today"})
        self.assertEqual((root / "today" / "spring.html").read_text(encoding="utf-8"), "spring")
        self.assertEqual(studio.rename("P", "today", "Today"), {"path": "Today"})
        self.assertEqual(sorted(n for n in os.listdir(root) if n != ".studio"), ["Today", "versions"])
        studio.delete("P", "Today")
        self.assertFalse((root / "today").exists())
        self.assertEqual((root / "versions" / "spring.html").read_text(encoding="utf-8"), "spring")

    def test_a_copy_has_files_of_its_own(self):   # a link with a full path led into the original: the copy's page got none of it, and its ZIP lacked it
        root = self.project(**{"photos/2025.svg": "2025"})
        self.link(root / "photos" / "now.svg", root / "photos" / "2025.svg")
        self.link(root / "photos" / "this one.svg", "2025.svg")
        self.link(root / "photos" / "round about.svg", "../../P/photos/2025.svg")
        self.link(root / "out.svg", self.tmp / "out.svg")
        studio.duplicate_project("P", "Q")
        copy = root.with_name("Q")
        self.assertEqual([os.readlink(copy / "photos" / f) for f in ("now.svg", "this one.svg", "round about.svg")], ["2025.svg"] * 3)
        self.assertTrue(os.path.samefile(copy / "photos" / "now.svg", copy / "photos" / "2025.svg"))
        self.assertEqual(Path(os.readlink(copy / "out.svg")).name, "out.svg")
        self.assertEqual(studio.duplicate("P", "photos"), {"path": "photos-v2"})
        self.assertEqual(os.readlink(root / "photos-v2" / "now.svg"), "2025.svg")
        (root / "logo.svg").write_text("logo", encoding="utf-8")   # and a link that leads out of a copied folder still leads there
        self.link(root / "photos" / "logo.svg", "../logo.svg")
        self.link(root / "current", "photos")
        for made in (studio.duplicate("P", "photos", "one/two/photos"), studio.duplicate("P", "current")):
            self.assertTrue(os.path.samefile(root / made["path"] / "logo.svg", root / "logo.svg"), made)
        self.assertFalse((root / "current-v2").is_symlink())

    @unittest.skipIf(NT, "a folder on Windows isn't write-protected like this")
    def test_a_copy_of_what_is_write_protected(self):   # it failed, and half of it stayed
        root = self.project(**{"index.html": "one", "kept/2025.svg": "2025"})
        self.link(root / "kept" / "now.svg", root / "kept" / "2025.svg")
        self.addCleanup(lambda: [os.chmod(p, 0o755) for p in [*self.tmp.glob("projects/*"), *self.tmp.glob("projects/*/kept")]])
        for p in (root / "kept", root):
            os.chmod(p, 0o555)
        studio.duplicate_project("P", "Q")
        copy = root.with_name("Q")
        self.assertEqual(os.readlink(copy / "kept" / "now.svg"), "2025.svg")
        self.assertEqual(stat.S_IMODE((copy / "kept").stat().st_mode), 0o555, "what was kept from changes still is")
        self.assertEqual(json.loads((copy / ".studio" / "project.json").read_text(encoding="utf-8"))["title"], "Q")
        with mock.patch.object(studio, "save_json", side_effect=OSError("disk full")), self.assertRaises(OSError):
            studio.duplicate_project("P", "R")
        self.assertFalse(root.with_name("R").exists())

    def test_a_page_and_its_versions_go_together(self):   # another program had one of them open: the page had its new name, and its versions, comments and review didn't
        root, real, left = self.project(**{"a.html": "one"}), os.replace, [0]
        studio.snapshot("P", "a.html", "One")

        def held(src, dst):
            if left[0] and "history" in Path(src).parts:
                left[0] -= 1
                raise PermissionError(13, "Access is denied")
            return real(src, dst)
        there = lambda: {f: len(studio.history_index("P", f)) for f in ("a.html", "b.html", "c.html") if (root / f).exists() or studio.history_index("P", f)}
        with on("Windows"), mock.patch.object(studio_system.time, "sleep"), mock.patch.object(os, "replace", held):
            left[0] = 3   # for a moment
            studio.rename("P", "a.html", "b.html")
            self.assertEqual(there(), {"b.html": 1})
            for do in (lambda: studio.rename("P", "b.html", "c.html"), lambda: studio.delete("P", "b.html")):   # and for longer than the studio waits: all stays as it was
                left[0] = 20
                with self.assertRaises(PermissionError):
                    do()
                self.assertEqual(there(), {"b.html": 1})
            left[0] = 3
            studio.delete("P", "b.html")
            self.assertEqual(there(), {})

    def test_earlier_versions_and_the_key_are_asked_for_again(self):
        root, read, text, left = self.project(**{"a.html": "one"}), Path.read_bytes, Path.read_text, {}
        vid = studio.snapshot("P", "a.html", "One")
        (root / "a.html").write_text("two", encoding="utf-8")

        def refused(real):
            def get(p, *a, **k):
                if left.get(p.suffix, 0) > 0:
                    left[p.suffix] -= 1
                    raise PermissionError(13, "Permission denied")
                return real(p, *a, **k)
            return get
        keys = self.tmp / "studio-secrets.json"
        keys.write_text('{"own_llm_key": {"plain": ""}}', encoding="utf-8")
        with on("Windows"), mock.patch.object(studio_system.time, "sleep"), mock.patch.object(Path, "read_bytes", refused(read)), mock.patch.object(Path, "read_text", refused(text)), \
                mock.patch.object(studio_engines, "SECRETS_FILE", keys):
            left[".snap"] = 3
            self.assertEqual(studio.version_bytes("P", "a.html", vid), b"one")
            left.update({".snap": 3, ".html": 3})
            studio.restore("P", "a.html", vid)
            self.assertEqual(read(root / "a.html"), b"one")
            left[".snap"] = 3
            studio.undo("P", "a.html")
            self.assertEqual(read(root / "a.html"), b"two")
            left[".json"] = 3
            self.assertEqual(list(studio_engines._load_secrets()), ["own_llm_key"])

    def test_what_a_design_system_links_to_in_itself_comes_along(self):
        self.project("Kit", **{"_ds_manifest.json": "{}", "brand/logo.svg": "logo", "brand/wash/blue.svg": "blue", "components/stage-v2.js": "stage"})
        root = self.tmp / "projects" / "Kit"
        (self.tmp / "out.js").write_text("out", encoding="utf-8")
        for at, to in (("assets/logos/logo.svg", "../../brand/logo.svg"), ("assets/logos/this-year", "../../brand/wash"), ("components/stage.js", "stage-v2.js"),
                       ("components/round", "."), ("assets/logos/up", ".."), ("brand/wash/on", "../../assets/logos"), ("components/none.js", "nothing.js"), ("components/out.js", self.tmp / "out.js")):
            self.link(root / at, to)
        studio.new_project("New", "Kit", starter=False)
        made = self.tmp / "projects" / "New" / "_ds" / "kit"
        self.assertEqual(sorted(p.relative_to(made).as_posix() for p in made.rglob("*") if p.is_file()),
                         ["_ds_manifest.json", "assets/logos/logo.svg", "assets/logos/this-year/blue.svg", "components/stage-v2.js", "components/stage.js"],
                         "and nothing goes round in a circle")
        self.assertFalse([p for p in made.rglob("*") if p.is_symlink()])

    # ---- pages and projects

    def test_a_page_from_a_template_works_where_it_is_made(self):   # a deck was an empty page: what draws it stayed beside the template
        self.project("Kit", **{"_ds_manifest.json": "{}", "colors_and_type.css": ":root {}"})
        studio.new_project("P", "Kit", starter=False)
        for kind, part in (("slides", "deck-stage.js"), ("3d", "three-d-stage.js"), ("animation", "anim-stage.js")):
            made = studio.new_design("Kit", "My " + kind, kind=kind)["path"]
            page = studio.new_design("P", "From " + kind, from_ds="Kit", from_path=made)["path"]
            again = studio.new_design("Kit", "More " + kind, from_path=made)["path"]
            for project, rel in (("Kit", made), ("P", page), ("Kit", again)):
                f = self.tmp / "projects" / project / rel
                self.assertIn(part, f.read_text(encoding="utf-8"))
                self.assertTrue((f.parent / part).is_file(), rel)

    def test_a_folder_that_is_named_like_a_page(self):   # it was the project's main page, which never got a picture
        self.project(**{"index.html": "one", "shots.html/note.txt": "no page"})
        (p, ) = studio.list_projects()
        self.assertEqual((p["pages"], p["mainPage"]), (1, "index.html"))

    def test_the_sample_without_a_browser(self):   # the projects were there, and the page said that no Edge or Chrome was found, and showed none
        self.sandbox()
        server = studio.StudioServer(("127.0.0.1", 0), studio.Handler)
        port = studio.SETTINGS["_port"] = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        with mock.patch.object(studio_render, "find_browser", lambda settings=None: None), \
                urlopen(Request("http://127.0.0.1:%d/api/sample" % port, data=b"{}", headers={"X-Studio": "1"}), timeout=60) as r:
            said = json.loads(r.read().decode("utf-8"))
        self.assertGreater(len(said["added"]), 1)
        self.assertEqual({p["id"] for p in studio.list_projects()}, set(said["added"]))

    def test_two_folders_that_differ_in_a_capital_letter(self):   # there are disks for a Mac that take them for two, too
        self.sandbox()
        projects = studio.projects_dir()
        for name in ("Demo", "demo"):
            (projects / name).mkdir(exist_ok=True)
        two = not (projects / "Demo").samefile(projects / "demo")
        asks = types.SimpleNamespace(server=types.SimpleNamespace(project="demo"), not_while_pictured=mock.Mock(side_effect=studio.StudioError("no", 403)))
        for system in ("Windows", "macOS"):
            with on(system):
                studio.Handler.own_project(asks, "demo")
                if two:
                    self.assertRaises(studio.StudioError, studio.Handler.own_project, asks, "Demo")
                else:
                    studio.Handler.own_project(asks, "Demo")

    def test_two_projects_that_differ_in_a_capital_letter(self):   # on Linux they are two, and a page that is pictured reaches its own only
        page = types.SimpleNamespace(server=types.SimpleNamespace(project="Demo", refused=[]), path="/p/demo/x.html", headers={}, not_while_pictured=mock.Mock(side_effect=studio.StudioError("no")))
        for system, same in (("Windows", True), ("macOS", True), ("Linux", False)):
            with self.subTest(system), on(system):
                studio.Handler.own_project(page, "Demo")
                with contextlib.nullcontext() if same else self.assertRaises(studio.StudioError):
                    studio.Handler.own_project(page, "demo")
                self.assertEqual(studio_ai._key(self.tmp / "Demo") == studio_ai._key(self.tmp / "demo"), same)

    def test_a_refusal_names_the_system(self):
        for system in ("Windows", "macOS", "Linux"):
            with on(system):
                self.assertEqual(studio.Handler.refused_by_the_system(OSError(13, "Permission denied", "folder/page.html")), system + " could not do that: Permission denied (page.html)")

    def test_a_mac_whose_python_has_no_certificates(self):
        why = urllib.error.URLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate (_ssl.c:1006)")
        with mock.patch.object(studio_skills.urllib.request, "urlopen", side_effect=why):
            with on("macOS"), self.assertRaisesRegex(studio_skills.SkillError, "double-click Install Certificates.command"):
                studio_skills.github_list("someone/skills")
            with on("Linux"), self.assertRaisesRegex(studio_skills.SkillError, "Could not reach GitHub"):
                studio_skills.github_list("someone/skills")

    def test_an_own_model_is_asked_without_the_proxy(self):   # the proxy got the key and the chat, and the model nothing
        asked = []

        class Answers(BaseHTTPRequestHandler):
            def do_POST(self):
                asked.append((self.server.name, self.headers.get("Authorization")))
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"choices": []}')

            def log_message(self, *args):
                pass
        there = {}
        for name in ("model", "proxy"):
            there[name] = ThreadingHTTPServer(("127.0.0.1", 0), Answers)
            there[name].name = name
            threading.Thread(target=there[name].serve_forever, daemon=True).start()
            self.addCleanup(there[name].server_close)
            self.addCleanup(there[name].shutdown)
        with mock.patch.dict(os.environ, http_proxy="http://127.0.0.1:%d" % there["proxy"].server_port), mock.patch.object(urllib.request, "proxy_bypass", lambda host, *more: False):
            for name in ("no_proxy", "NO_PROXY"):
                os.environ.pop(name, None)
            studio_engines._http("http://127.0.0.1:%d/v1/chat/completions" % there["model"].server_port, {"messages": []}, "made-up-key", 10)
        self.assertEqual(asked, [("model", "Bearer made-up-key")])

    def test_nobody_is_asked_for_the_computers_name(self):   # a Mac can take half a minute to say it, each time the studio starts to listen
        with on("macOS"), mock.patch.object(socket, "getfqdn", self.fail):
            server = studio.StudioServer(("127.0.0.1", 0), studio.Handler)
        self.addCleanup(server.server_close)
        self.assertEqual((server.server_name, server.server_port), server.server_address)

    # ---- the start files, on the system the tests run on

    def studio_of_its_own(self):
        """The program in a folder of its own, with a port of its own: a start file starts the studio itself there, and no sandbox."""
        to = self.tmp / "Design Studio"
        to.mkdir()
        for p in ROOT.iterdir():
            if p.suffix in (".py", ".pyw", ".command"):
                shutil.copy2(p, to / p.name)
        for folder in ("app", "prompts", "starters"):
            shutil.copytree(ROOT / folder, to / folder)
        with socket.create_server(("127.0.0.1", 0)) as s:
            port = s.getsockname()[1]
        (to / "studio-settings.json").write_text(json.dumps({"port": port, "engine": "queue"}), encoding="utf-8")
        self.addCleanup(self.quit, port)
        return to, port, dict(os.environ, STUDIO_NO_WINDOWS="1", PYTHONDONTWRITEBYTECODE="1")

    @staticmethod
    def ping(port, secs=0.0):
        end = time.monotonic() + secs
        while True:
            try:
                with urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=5) as r:
                    return json.loads(r.read().decode("utf-8"))
            except OSError:
                if time.monotonic() >= end:
                    return None
                time.sleep(0.2)

    def quit(self, port):
        """What the Quit button does. Whether the studio is gone after it."""
        try:
            urlopen(Request("http://127.0.0.1:%d/api/shutdown" % port, data=b"{}", headers={"X-Studio": "1"}), timeout=10).close()
        except OSError:
            pass
        for _ in range(100):
            if not self.ping(port):
                return True
            time.sleep(0.1)
        return False

    def test_the_launcher_starts_it_once_and_quit_ends_it(self):
        to, port, env = self.studio_of_its_own()
        env = dict({k: v for k, v in env.items() if k.lower() != "no_proxy"}, http_proxy="http://127.0.0.1:9")   # a proxy that isn't there: the launcher found no studio then, and started another one
        launch = lambda: subprocess.run([sys.executable, "launch.pyw"], cwd=to, env=env, timeout=60, check=True)
        launch()
        first = self.ping(port, 20)
        self.assertEqual((first["app"], first["port"]), ("design-studio", port), (to / "studio.log").read_text(encoding="utf-8"))
        launch()
        self.assertEqual(self.ping(port), first, "the one that runs is opened again, and no second one is started")
        self.assertTrue(self.quit(port))
        for _ in range(50):   # it tidies up at its end
            if not (to / ".runtime.json").exists():
                break
            time.sleep(0.1)
        self.assertFalse((to / ".runtime.json").exists())

    @unittest.skipIf(NT, "on Windows they end by themselves")
    def test_its_browsers_end_with_the_studio(self):
        """Ctrl+C in the terminal reaches the browser that makes a picture, too. In the middle of its work it can hang then, and nothing but a kill ends it."""
        to, port, env = self.studio_of_its_own()
        browser = self.program("browser", "trap '' INT TERM HUP\nwhile :; do sleep 1; done\n")
        (to / "studio-settings.json").write_text(json.dumps({"port": port, "engine": "queue", "browser_path": browser}), encoding="utf-8")
        shutil.copytree(ROOT / "examples", to / "examples")
        there = lambda: subprocess.run(["pgrep", "-f", "%s .*user-data-dir=.*design-studio-render-profile-%d-[01]" % (browser, port)], capture_output=True, text=True).stdout.split()
        for how in ("Ctrl+C", "Quit"):
            with self.subTest(how):
                proc = subprocess.Popen([sys.executable, "studio.py"], cwd=to, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                self.addCleanup(lambda p=proc: (p.kill(), p.wait(), subprocess.run(["pkill", "-9", "-f", browser])))
                self.assertTrue(self.ping(port, 20))
                urlopen(Request("http://127.0.0.1:%d/api/sample" % port, data=b"{}", headers={"X-Studio": "1"}), timeout=30).close()
                urlopen(Request("http://127.0.0.1:%d/api/thumbs/all" % port, data=b'{"project": "Village fair"}', headers={"X-Studio": "1"}), timeout=30).close()
                for _ in range(100):
                    if there():
                        break
                    time.sleep(0.1)
                self.assertTrue(there(), "a browser at work, with a profile named for this studio's port")
                if how == "Quit":
                    self.assertTrue(self.quit(port))
                else:
                    os.killpg(proc.pid, signal.SIGINT)
                self.assertEqual(proc.wait(15), 0)
                self.assertEqual(there(), [])

    @unittest.skipIf(NT, "there it takes more than a file's mode")
    def test_a_folder_that_cannot_be_written(self):   # a screenful of Python
        to, port, env = self.studio_of_its_own()
        to.chmod(0o555)
        self.addCleanup(to.chmod, 0o755)
        if os.access(to, os.W_OK):
            self.skipTest("root may write everywhere")
        for args, said in ((["studio.py"], "Design Studio can't write in its own folder, "), (["launch.pyw"], "Can this folder be written?")):
            r = subprocess.run([sys.executable] + args, cwd=to, env=env, timeout=60, capture_output=True, text=True)
            self.assertEqual((r.returncode, said in r.stderr, str(to) in r.stderr, "Traceback" in r.stderr), (1, True, True, False), r.stderr)

    @unittest.skipIf(NT, "Windows has Start Design Studio.bat")
    def test_the_start_file_for_a_mac_and_linux(self):
        to, port, env = self.studio_of_its_own()
        start = to / "Start Design Studio.command"
        start.chmod(0o755)
        self.program("bin/python3", 'exec "%s" "$@"\n' % sys.executable)
        proc = subprocess.Popen([str(start)], cwd="/", env=dict(env, PATH="%s:%s" % (self.tmp / "bin", env["PATH"])), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(lambda: (proc.kill(), proc.wait(), proc.stdout.close()))
        self.assertEqual((self.ping(port, 20) or {}).get("port"), port)
        self.assertTrue(self.quit(port))
        self.assertEqual(proc.wait(timeout=20), 0)

    # ---- for real, on a computer that nobody sits at

    def comes(self, there, what):
        end = time.monotonic() + 90
        while not there():
            if time.monotonic() > end:
                runs = "" if NT else subprocess.run(["ps", "-axo", "pid,etime,command"], capture_output=True, text=True, timeout=30).stdout
                self.fail("waited in vain for %s. What runs:\n%s" % (what, "\n".join(x[:300] for x in runs.splitlines() if re.search("chrom|edge|terminal", x, re.I) and "--type=" not in x and "crashpad" not in x)))
            time.sleep(0.2)

    @unittest.skipUnless(os.environ.get("STUDIO_TEST_WINDOWS"), "it would open the browser and a terminal on this computer")
    def test_windows_open_for_real(self):
        asked = []

        class Page(BaseHTTPRequestHandler):
            def do_GET(self):
                asked.append(self.path)
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        for page, window in (("/a-window", True), ("/a-tab", False)):
            studio_system.show(studio_system.find_browser(), "http://127.0.0.1:%d%s" % (server.server_port, page), window)
            self.comes(lambda: page in asked, page)
        said = self.tmp / "the bin" / "said"
        self.assertTrue(studio_system.in_a_terminal([self.program("the bin/it's claude", 'echo "$1 $2" > "$(dirname "$0")/said"\n'), "auth", "login"]))
        self.comes(lambda: said.exists() and said.read_text() == "auth login\n", "the sign-in in a terminal")

    @unittest.skipUnless(os.environ.get("STUDIO_TEST_WINDOWS") and sys.platform == "darwin", "it would open Terminal on a Mac")
    def test_a_double_click_on_the_start_file(self):
        to, port, _ = self.studio_of_its_own()
        subprocess.run(["open", str(to / "Start Design Studio.command")], check=True, timeout=30)
        self.comes(lambda: self.ping(port), "the studio")
        self.assertTrue(self.quit(port))

    # ---- the start file's own words

    @unittest.skipIf(NT, "Windows has Start Design Studio.bat")
    def test_the_start_file_says_which_python_it_needs(self):
        to, _, env = self.studio_of_its_own()
        self.program("old/python3", "exit 1\n")   # an older one: it says no when it is asked
        for tool in ("dirname", "uname"):
            (self.tmp / "old" / tool).symlink_to(shutil.which(tool))
        r = subprocess.run(["/bin/sh", str(to / "Start Design Studio.command")], env=dict(env, PATH=str(self.tmp / "old")), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        self.assertEqual((r.returncode, "needs Python 3.10 or newer" in r.stdout), (1, True), r)

    def test_the_start_file_can_be_started(self):   # it is one line of the repository that says so, and a Windows PC doesn't show it
        if not (ROOT / ".git").exists() or not shutil.which("git"):
            self.skipTest("not a Git checkout")
        r = subprocess.run(["git", "-c", "safe.directory=*", "ls-files", "-s", "Start Design Studio.command"], cwd=ROOT, capture_output=True, text=True, timeout=30)
        if r.returncode:
            self.skipTest("Git can't read this checkout")
        self.assertTrue(r.stdout.startswith("100755 "), r)
        self.assertNotIn(b"\r", (ROOT / "Start Design Studio.command").read_bytes(), "with Windows line ends no shell would run it")


if __name__ == "__main__":
    unittest.main(verbosity=2)
