"""The studio's own screens, looked at in a real browser: the home page, a project, and a page in the editor.

It starts a second studio in sandbox mode (port 8797, or the next free one: the studio picks it) on a temporary folder
that holds a small made-up project, opens each screen in the PC's Edge or Chrome without a window, and fails when the
page has a script error or one of its main controls (listed by id below) is missing. It also reads app/studio.css,
app/index.html, app/presenter.html, app/studio.js, studio.py's two served pages, studio_kinds.py and
prompts/assistant.md (no server or browser needed for that): the look's colours (the same names in light and dark, every
pair of text and ground at 4.5 to 1 and every border and focus ring at 3 to 1, no colour written outside the two lists,
no type under 11 px, the error never taken for the mark), the 17 formats and their groups, and that the old wording is gone.
A last group drives the editor in the browser through its debugging port, with real key presses, and checks what people
do: a dialog takes the keyboard and gives it back, a menu stays inside the window, a form of questions keeps its picks, a
page's own colors are all the Edit tab offers, a link to a project that is not there goes home. Your projects, settings and
running studio are never touched.

Run it from PowerShell (Edge's headless mode does not start from Git Bash), or in any terminal on a Mac or on Linux:
    py -3 -B tests\\test_look.py
    python3 -B tests/test_look.py

To try it on a changed or broken copy of the program: LOOK_TEST_ROOT=<folder>. To use another port: LOOK_TEST_PORT=<port>.
"""
import base64
import json
import math
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from html.parser import HTMLParser
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import quote

ROOT = Path(os.environ.get("LOOK_TEST_ROOT") or Path(__file__).resolve().parent.parent)
PORT = int(os.environ.get("LOOK_TEST_PORT") or 8797)
DS = "Sample Design System"
PROJECT = "Sample Project"
PAGE = "New page.dc.html"
OTHER_PAGE = "Menu card"
S = {}
sys.path.insert(0, str(ROOT))
try:
    import studio_render   # the studio's own ways to find a browser, to run it and to stop it, on each system
finally:
    sys.path.remove(str(ROOT))
KEPT_APART = studio_render.kept_apart("http://127.0.0.1:1/")
# What the editor must have on each screen, by id. A change to the looks may move or restyle these, not remove them.
ALWAYS = ["top", "homeBtn", "newDesignBtn", "fileActions", "phoneBtn", "themeBtn", "engineBadge", "quitBtn", "home", "workspace",
          "phoneBar", "modal", "modalTitle", "modalBody", "modalClose", "toasts"]
HOME = ["homePage", "homeTitle", "homeSub", "homeComposer", "homePrompt", "homeAttach", "homeSketch", "homeDs", "homeWhere", "homeModel", "homeCreate",
        "homeQuick", "homeAll", "homeChosen", "homeTpl", "homeTplLabel", "homeCollapse", "homeGrid",
        "homeTabs", "projectFilter", "homeFilter", "homeList", "projectGrid", "importBox", "importPath", "importBtn", "importFold", "homeNewDesignBtn",
        "newProjectBtn", "projectsDir"]
WORKSPACE = ["left", "leftTabs", "pane-pages", "pageFilter", "pageList", "pane-system", "pane-files", "fileFilter", "uploadBtn", "thumbsBtn",
             "fileTree", "canvas", "tools", "canvasCol", "canvasBar", "modes", "zoomBar", "zoomLabel", "deviceSel", "reloadBtn", "stage", "overview", "frameWrap",
             "frame", "kindBar", "commentPop", "right", "rightTabs", "moreTabBtn", "moreTabMenu", "pane-ask", "pane-edit", "pane-tweaks",
             "pane-inspect", "pane-comments", "pane-history", "pane-code", "codeArea", "codeSave", "codeRevert", "pane-check"]
PAGE_OPEN = ["undoBtn", "redoBtn", "reviewSel", "openWinBtn", "presentBtn", "exportBtn", "exportMenu"]
CHAT = ["chatSel", "chatLog", "askText", "askSend", "modelSel"]   # built by the editor's script once a project is open
SCRIPT_ERROR = re.compile(r"Uncaught|SyntaxError|ReferenceError|TypeError|RangeError|is not defined|is not a function|"
                          r"Cannot read propert|Unexpected token|Unexpected end of input|Failed to execute|Invalid or unexpected")


class Node:
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.parent, self.kids = tag, dict(attrs), parent, []

    def text(self):
        return "".join(k if isinstance(k, str) else k.text() for k in self.kids)

    def hidden(self):
        n = self
        while n is not None:
            if "hidden" in n.attrs:
                return True
            n = n.parent
        return False

    def walk(self):
        yield self
        for k in self.kids:
            if not isinstance(k, str):
                yield from k.walk()


class Dom(HTMLParser):
    """The page as the browser dumped it, just enough of a tree to ask for an id, a class and some text."""
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.root = self.cur = Node("#root", {}, None)
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        n = Node(tag, attrs, self.cur)
        self.cur.kids.append(n)
        if tag not in self.VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        self.cur.kids.append(Node(tag, attrs, self.cur))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.kids.append(data)

    def all(self):
        return list(self.root.walk())

    def by_id(self, ident):
        return next((n for n in self.all() if n.attrs.get("id") == ident), None)

    def with_class(self, cls):
        return [n for n in self.all() if cls in (n.attrs.get("class") or "").split()]


# ---------------------------------------------------------------- the sandbox studio and the browser

def call(method, path, body=None, timeout=60):
    c = HTTPConnection("127.0.0.1", S["port"], timeout=timeout)
    headers = {"X-Studio": "1"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    c.request(method, path, data, headers)
    r = c.getresponse()
    raw = r.read()
    c.close()
    if r.status != 200:
        raise RuntimeError("%s %s -> %s %s" % (method, path, r.status, raw[:300]))
    return json.loads(raw.decode("utf-8"))


def make_design_system(folder):
    folder.mkdir(parents=True)
    (folder / "_ds_manifest.json").write_text(json.dumps({"namespace": "SampleSystem", "cards": [], "templates": []}), encoding="utf-8")
    (folder / "colors_and_type.css").write_text(
        ":root { --paper: #ffffff; --gray-dark: #2b2b2b; --gray-medium: #6b6b6b; --accent: #c8963e; --brand: #1f6fb2;"
        " --font-display: Georgia, serif; --font-sans: Arial, sans-serif; }\n", encoding="utf-8")
    (folder / "styles.css").write_text(".page { margin: 0 auto; }\n", encoding="utf-8")
    (folder / "README.md").write_text("# Sample Design System\n\nMade up, for trying the studio.\n", encoding="utf-8")
    (folder / "CLAUDE.md").write_text("Follow README.md.\n", encoding="utf-8")


def start_studio():
    """The sandbox studio and its made-up project: only the tests that open a browser need them."""
    S["browser"] = studio_render.find_browser({})
    tmp = Path(tempfile.mkdtemp(prefix="design-studio-look-test-")).resolve()
    S["tmp"], S["proc"] = tmp, None
    make_design_system(tmp / "projects" / DS)
    env = dict(os.environ, STUDIO_NO_WINDOWS="1", STUDIO_SKILLS=str(tmp / "skills"))
    S["log"] = open(tmp / "server.log", "w", encoding="utf-8")
    S["proc"] = subprocess.Popen([sys.executable, "-B", "-u", "studio.py", "--port", str(PORT), "--projects", str(tmp / "projects"),
                                  "--quiet", "--engine", "queue"], cwd=str(ROOT), env=env, stdout=S["log"], stderr=subprocess.STDOUT)
    m = None
    for _ in range(100):
        m = re.search(r"127\.0\.0\.1:(\d+)", (tmp / "server.log").read_text(encoding="utf-8"))
        if m or S["proc"].poll() is not None:
            break
        time.sleep(0.1)
    if not m:
        raise RuntimeError("the sandbox studio did not start: " + (tmp / "server.log").read_text(encoding="utf-8")[-2000:])
    S["port"] = int(m.group(1))
    for _ in range(50):
        try:
            call("GET", "/api/ping")
            break
        except OSError:
            time.sleep(0.1)
    call("POST", "/api/projects/new", {"name": PROJECT, "designSystem": DS})
    call("POST", "/api/designs/new", {"project": PROJECT, "name": OTHER_PAGE})


def stop_studio():
    try:
        call("POST", "/api/shutdown", {}, timeout=10)
    except Exception:  # noqa: BLE001
        pass
    if S.get("proc"):
        try:
            S["proc"].wait(timeout=10)
        except subprocess.TimeoutExpired:
            S["proc"].kill()
    if S.get("log"):
        S["log"].close()
        log = (S["tmp"] / "server.log").read_text(encoding="utf-8", errors="replace")
        if "Traceback" in log:
            print("\nServer errors during the run:\n" + log[-4000:])
    for profile in studio_render.studio_system.own_folder().glob("design-studio-render-profile-%d-*" % S.get("port", 0)):   # where the studio pictures its pages
        shutil.rmtree(profile, ignore_errors=True)
    shutil.rmtree(S["tmp"], ignore_errors=True)


def look_at(route):
    """Open the studio at a route (a # address) in the browser without a window. Returns the page as it became
    (a Dom) and the browser's own log, where the script errors are."""
    if not S["browser"]:
        raise unittest.SkipTest("No Edge or Chrome found.")
    profile = S["tmp"] / ("browser-profile-%d" % int(time.time() * 1000))
    url = "http://127.0.0.1:%d/%s" % (S["port"], route)
    args = [S["browser"], "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
            *KEPT_APART, "--user-data-dir=" + str(profile),
            "--window-size=1500,950", "--virtual-time-budget=9000", "--enable-logging=stderr", "--v=0", "--dump-dom", url]
    try:
        if os.name == "nt":
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            try:
                dump, log = (x.decode("utf-8", "replace") for x in proc.communicate(timeout=90))
            except subprocess.TimeoutExpired:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True)   # the browser and what it started
                raise
        else:
            dump, log = studio_render._browse(args, profile, 90)   # as the studio runs it there
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    if not dump.strip():
        raise AssertionError("The browser printed no page. Run this test from PowerShell, not Git Bash. Its log:\n" + log[-1500:])
    return Dom(dump), log


def script_errors(log):
    """The lines of the browser's log that say a script failed: an uncaught error, a syntax error, a missing name."""
    return [line.strip()[:300] for line in log.splitlines() if "CONSOLE" in line and SCRIPT_ERROR.search(line)]


class Screens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        start_studio()

    @classmethod
    def tearDownClass(cls):
        stop_studio()

    def check(self, route, ids, visible, hidden, what):
        dom, log = look_at(route)
        errors = script_errors(log)
        if errors:
            self.fail("Script error on the %s:\n  %s" % (what, "\n  ".join(errors)))
        missing = [i for i in ids if dom.by_id(i) is None]
        if missing:
            self.fail("Missing on the %s (by id): %s" % (what, ", ".join(missing)))
        for i in visible:
            if dom.by_id(i).hidden():
                self.fail("%s should show on the %s, and is hidden" % (i, what))
        for i in hidden:
            if not dom.by_id(i).hidden():
                self.fail("%s should be hidden on the %s, and shows" % (i, what))
        return dom

    def test_home_page(self):
        dom = self.check("#/", ALWAYS + HOME, ["home"], ["workspace"], "home page")
        self.assertGreaterEqual(len(dom.with_class("hm-tile")), 18, "the picker: Blank and the 17 formats")
        headings = [n.text().strip() for n in dom.by_id("homeGrid").walk() if "hm-group" in (n.attrs.get("class") or "").split()]
        self.assertEqual(headings, ["Documents", "Screens", "Pictures", "Moving and 3D"], "the formats come in four groups, a heading over each")
        sections = [next(s for s in b.walk() if s.tag == "span").text().strip() for b in dom.by_id("homeTabs").kids if not isinstance(b, str)]
        self.assertEqual(sections, ["Projects", "Design systems", "Templates", "Settings"], "the rail's sections")
        self.assertIn(PROJECT, dom.by_id("projectGrid").text(), "the made-up project is on the contact sheet")
        self.assertGreaterEqual(len(dom.with_class("proof")), 1)
        self.assertTrue(dom.by_id("engineBadge").text().startswith("AI:"), "the engine badge says which AI answers")
        quick = [b.text().strip() for b in dom.by_id("homeQuick").kids if not isinstance(b, str)]
        self.assertEqual(quick[:2], ["Blank", "Slides"], "the formats most asked for sit in the bar")
        self.assertIn("formats", dom.by_id("homeAll").text(), "the button that opens the picker")
        self.assertTrue(dom.by_id("homeTpl").hidden(), "the picker is put away until it is asked for")
        body = next(n for n in dom.all() if n.tag == "body")
        self.assertNotIn("dark", (body.attrs.get("class") or "").split(), "light unless the theme button was pressed to dark")

    def test_project(self):
        dom = self.check("#/p/" + quote(PROJECT), ALWAYS + WORKSPACE + CHAT, ["workspace", "overview", "pane-ask"], ["home", "fileActions"], "project page")
        cards = dom.with_class("ov-card")
        self.assertGreaterEqual(len(cards), 3, "the project overview: a new-page card and each page")
        self.assertIn("Menu card", dom.by_id("overview").text())
        self.assertGreaterEqual(len(dom.with_class("pl-item")), 2, "the page list on the left")

    def test_page_in_the_editor(self):
        dom = self.check("#/p/%s/%s" % (quote(PROJECT), quote(PAGE)), ALWAYS + WORKSPACE + CHAT + PAGE_OPEN,
                         ["workspace", "fileActions", "canvasBar", "frameWrap", "exportBtn", "modes"], ["home", "overview"], "editor")
        self.assertIn("1 page", dom.by_id("pageSize").text(), "the page is loaded in the frame, and measured")
        modes = [b.attrs.get("data-mode") for b in dom.by_id("modes").kids if not isinstance(b, str)]
        self.assertEqual(modes, ["interact", "select", "text", "comment", "markup"])
        keys = [next(k for k in b.walk() if k.tag == "kbd").text().strip() for b in dom.by_id("modes").kids if not isinstance(b, str)]
        self.assertEqual(keys, ["I", "V", "T", "C", "M"], "each tool shows its key")
        self.assertIsNotNone(dom.by_id("sheetMarks"), "the page lies on the table with crop marks and a line under it")
        tabs = [b.attrs.get("data-tab") for b in dom.by_id("rightTabs").kids if not isinstance(b, str) and b.attrs.get("data-tab")]
        self.assertEqual(tabs, ["ask", "edit", "tweaks", "comments"])
        self.assertGreaterEqual(len([n for n in dom.by_id("exportMenu").walk() if "data-export" in n.attrs]), 8, "the Export menu")
        self.assertIn(PAGE, dom.by_id("crumbs").text(), "the page's name in the bar")


class Colours(unittest.TestCase):
    """The editor's colour names in app/studio.css: one list for the light theme, one for the dark, the same names."""

    def css(self):
        return (ROOT / "app" / "studio.css").read_text(encoding="utf-8")

    def test_every_colour_name_is_defined(self):
        css = self.css()   # (studio.js also writes var(--gray-dark) and the like: those are the design system's names, for its pages)
        defined = set(re.findall(r"(--[A-Za-z0-9_-]+)\s*:", css))
        used = set(re.findall(r"var\(\s*(--[A-Za-z0-9_-]+)", css))
        self.assertEqual(sorted(used - defined), [], "names used with var(...) in app/studio.css but defined nowhere in it")

    def test_light_and_dark_define_the_same_names(self):
        css = self.css()
        start = css.index("/* ---------------------------------------------------------------- the editor's look")
        part = css[start:]
        self.assertEqual(part.count(":root {"), 1, "one :root block after the editor's look comment")
        self.assertEqual(part.count("body.dark {"), 1, "one body.dark block after the editor's look comment")
        light = part[part.index(":root {"):]
        light = light[:light.index("}")]
        dark = part[part.index("body.dark {"):]
        dark = dark[:dark.index("}")]
        names = lambda block: sorted(set(re.findall(r"(--[A-Za-z0-9_-]+)\s*:", block)))   # noqa: E731
        self.assertEqual(names(light), names(dark))
        self.assertGreater(len(names(light)), 20)


def luminance(hex_colour):
    """The WCAG relative luminance of #RRGGBB."""
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4   # noqa: E731
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a, b):
    """The WCAG contrast ratio of two #RRGGBB colours (1 to 21)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def lab(hex_colour):
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = lambda v: v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4   # noqa: E731
    r, g, b = lin(r), lin(g), lin(b)
    x, y, z = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047, 0.2126729 * r + 0.7151522 * g + 0.0721750 * b, (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883
    f = lambda v: v ** (1 / 3) if v > 0.008856 else 7.787 * v + 16 / 116   # noqa: E731
    return 116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))


def de2000(c1, c2):
    """How far apart two #RRGGBB colours look (CIEDE2000: about 1 is just visible, over 20 is another colour)."""
    L1, a1, b1 = lab(c1)
    L2, a2, b2 = lab(c2)
    mean_c = (math.hypot(a1, b1) + math.hypot(a2, b2)) / 2
    g = 0.5 * (1 - math.sqrt(mean_c ** 7 / (mean_c ** 7 + 25 ** 7)))
    a1p, a2p = (1 + g) * a1, (1 + g) * a2
    c1p, c2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p, h2p = math.degrees(math.atan2(b1, a1p)) % 360, math.degrees(math.atan2(b2, a2p)) % 360
    dh = 0 if c1p * c2p == 0 else (h2p - h1p) - 360 if h2p - h1p > 180 else (h2p - h1p) + 360 if h2p - h1p < -180 else h2p - h1p
    dH = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(dh / 2))
    Lp, Cp = (L1 + L2) / 2, (c1p + c2p) / 2
    hp = h1p + h2p if c1p * c2p == 0 else (h1p + h2p) / 2 if abs(h1p - h2p) <= 180 else (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2
    tt = 1 - 0.17 * math.cos(math.radians(hp - 30)) + 0.24 * math.cos(math.radians(2 * hp)) + 0.32 * math.cos(math.radians(3 * hp + 6)) - 0.20 * math.cos(math.radians(4 * hp - 63))
    sl, sc, sh = 1 + 0.015 * (Lp - 50) ** 2 / math.sqrt(20 + (Lp - 50) ** 2), 1 + 0.045 * Cp, 1 + 0.015 * Cp * tt
    rt = -2 * math.sqrt(Cp ** 7 / (Cp ** 7 + 25 ** 7)) * math.sin(math.radians(60 * math.exp(-(((hp - 275) / 25) ** 2))))
    dL, dC = L2 - L1, c2p - c1p
    return math.sqrt((dL / sl) ** 2 + (dC / sc) ** 2 + (dH / sh) ** 2 + rt * (dC / sc) * (dH / sh))


# The pairs of the look's own colours that carry words or controls, with what each must reach: 4.5 for text, 3 for the
# border of a control, a focus ring and a mark that shows what is chosen. The first twelve are the table in the look's
# written direction ("Contrast, measured"); the others are the same colours on the other surfaces they are used on.
TEXT, UI = 4.5, 3.0
PAIRS = [
    ("Main text on the sheet", "ink", "sheet", TEXT), ("Main text on the chrome", "ink", "chrome", TEXT),
    ("Second text on the chrome", "ink-2", "chrome", TEXT), ("Quiet text on the sheet", "ink-3", "sheet", TEXT),
    ("Quiet text on the light table", "ink-3", "table", TEXT), ("Mark colour as text on the chrome", "mark", "chrome", TEXT),
    ("Button text on the mark", "on-mark", "mark", TEXT), ("Tag text on cyan", "on-cyan", "cyan", TEXT),
    ("Good text on the sheet", "ok", "sheet", TEXT), ("Warning text on the sheet", "warn", "sheet", TEXT), ("Error text on the sheet", "err", "sheet", TEXT),
    ("Focus ring (cyan) on the chrome", "cyan", "chrome", UI), ("Control border on the chrome", "edge", "chrome", UI),
    ("Sheet edge against the light table", "edge", "table", UI),
    ("Main text on the light table", "ink", "table", TEXT), ("Second text on the sheet", "ink-2", "sheet", TEXT), ("Second text on the light table", "ink-2", "table", TEXT),
    ("Quiet text on the chrome", "ink-3", "chrome", TEXT), ("Mark colour as text on the sheet", "mark", "sheet", TEXT), ("Mark colour as text on the light table", "mark", "table", TEXT),
    ("Links (cyan) on the sheet", "cyan", "sheet", TEXT), ("Links (cyan) on the chrome", "cyan", "chrome", TEXT), ("Links (cyan) on the light table", "cyan", "table", TEXT),
    ("Good text on the chrome", "ok", "chrome", TEXT), ("Warning text on the chrome", "warn", "chrome", TEXT), ("Error text on the chrome", "err", "chrome", TEXT),
    ("Good text on the light table", "ok", "table", TEXT), ("Warning text on the light table", "warn", "table", TEXT), ("Error text on the light table", "err", "table", TEXT),
    ("Focus ring (cyan) on the sheet", "cyan", "sheet", UI), ("Focus ring (cyan) on the light table", "cyan", "table", UI),
    ("Control border on the sheet", "edge", "sheet", UI), ("The mark's bar on the sheet", "mark", "sheet", UI), ("The mark's bar on the chrome", "mark", "chrome", UI),
    ("Button text on the mark, hovered", "on-mark", "mark-hover", TEXT), ("A chosen button: the sheet's colour on ink", "sheet", "ink", TEXT),
    ("The page's text on its paper", "paper-ink", "paper", TEXT), ("The present window's text", "stage-ink", "stage", TEXT),
]


class Contrast(unittest.TestCase):
    """The colours in app/studio.css (the two lists after the editor's look comment), both themes, measured."""

    @classmethod
    def setUpClass(cls):
        css = (ROOT / "app" / "studio.css").read_text(encoding="utf-8")
        part = css[css.index("/* ---------------------------------------------------------------- the editor's look"):]
        cls.themes = {}
        for name, head in (("light", ":root {"), ("dark", "body.dark {")):
            block = part[part.index(head):]
            block = block[:block.index("}")]
            cls.themes[name] = dict(re.findall(r"--ui-([A-Za-z0-9-]+)\s*:\s*(#[0-9A-Fa-f]{6})\s*;", block))

    def test_every_pair_reaches_its_limit_in_both_themes(self):
        short = []
        for theme, colours in self.themes.items():
            for label, fg, bg, need in PAIRS:
                self.assertIn(fg, colours, "%s: no colour --ui-%s in the %s list" % (label, fg, theme))
                self.assertIn(bg, colours, "%s: no colour --ui-%s in the %s list" % (label, bg, theme))
                got = contrast(colours[fg], colours[bg])
                if got < need:
                    short.append("%s, %s theme: %.2f:1 (needs %.1f:1)" % (label, theme, got, need))
        self.assertEqual(short, [], "colours that are too close")

    def test_the_two_themes_have_the_same_colours(self):
        self.assertEqual(sorted(self.themes["light"]), sorted(self.themes["dark"]))
        self.assertNotEqual(self.themes["light"]["sheet"], self.themes["dark"]["sheet"])

    def test_the_error_is_never_taken_for_the_mark(self):
        # CIEDE2000: under about 20 the eye takes two colours for the same family. Danger text stands beside the mark's buttons.
        for theme, colours in self.themes.items():
            got = de2000(colours["err"], colours["mark"])
            self.assertGreaterEqual(got, 20, "%s theme: the error colour is only %.1f from the mark" % (theme, got))

    def test_nothing_is_drawn_faded_to_say_it_is_off(self):
        css = re.sub(r"/\*.*?\*/", "", (ROOT / "app" / "studio.css").read_text(encoding="utf-8"), flags=re.S)
        faded = [m.group(1).strip() for m in re.finditer(r"([^{}]*:disabled[^{}]*)\{([^{}]*)\}", css) if "opacity" in m.group(2)]
        self.assertEqual(faded, [], "a disabled control is drawn in quiet ink with a dashed edge, not at half strength (it could not be read)")

    def test_a_chip_that_is_pressed_has_a_buttons_edge(self):
        css = re.sub(r"/\*.*?\*/", "", (ROOT / "app" / "studio.css").read_text(encoding="utf-8"), flags=re.S)
        for selector in ("button.chip", "button.fchip", ".msg button.chip"):
            rules = [m.group(2) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css) if selector in [s.strip() for s in m.group(1).split(",")]]
            self.assertTrue(any("border-color: var(--ui-edge)" in r for r in rules), selector + " has the same edge as a button (a --ui-rule edge is 1.5 to 1 against the sheet)")

    def test_no_colour_is_written_anywhere_else(self):
        css = (ROOT / "app" / "studio.css").read_text(encoding="utf-8")
        start = css.index("/* ---------------------------------------------------------------- the editor's look")
        end = css.index("/* ---------------------------------------------------------------- base")
        rest = css[:start] + css[end:]
        rest = re.sub(r"/\*.*?\*/", "", rest, flags=re.S)
        found = re.findall(r"#[0-9A-Fa-f]{3,8}\b|rgba?\([^)]*\)|hsla?\([^)]*\)", rest)
        self.assertEqual(found, [], "colours written in place in app/studio.css: use a name from the list")

    def test_nothing_is_smaller_than_eleven_pixels_except_a_key_letter(self):
        css = (ROOT / "app" / "studio.css").read_text(encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        small = []
        for rule in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
            selector, body = rule.group(1).strip(), rule.group(2)
            for m in re.finditer(r"font(?:-size)?\s*:\s*[^;]*?(?<![\d.])(\d+(?:\.\d+)?)px", body):
                size = float(m.group(1))
                if size < 11 and not selector.endswith(".key"):
                    small.append("%s: %spx" % (selector[:60], size))
            m = re.search(r"font-size\s*:\s*(\d+(?:\.\d+)?)px", body)
        self.assertEqual(small, [], "type below 11 px (a key letter may be 10 px)")
        keys = [float(m.group(1)) for m in re.finditer(r"\.key\s*\{[^}]*font:\s*[^;]*?(\d+(?:\.\d+)?)px", css)]
        self.assertTrue(keys and min(keys) >= 10, "a key letter is at least 10 px")


class OtherPages(unittest.TestCase):
    """The pages that cannot use app/studio.css: the two studio.py writes itself (what a phone sees before it is paired,
    and what a followed link shows) carry their own copy of the colours they need, and the presenter's window links the
    stylesheet."""

    def served(self):
        sys.path.insert(0, str(ROOT))
        try:
            import studio
        finally:
            sys.path.remove(str(ROOT))
        return {"the pairing page": studio.PHONE_LOCK_PAGE % '<p class="err">That code did not work.</p>',
                "the page for a followed link": studio.LINK_PAGE % ("/p/x/y.html", "/p/x/y.html")}

    def test_the_served_pages_fill_in_and_use_the_looks_colours(self):
        css = (ROOT / "app" / "studio.css").read_text(encoding="utf-8")
        part = css[css.index("/* ---------------------------------------------------------------- the editor's look"):]
        light = dict(re.findall(r"--ui-([A-Za-z0-9-]+)\s*:\s*(#[0-9A-Fa-f]{6})", part[part.index(":root {"):part.index("}", part.index(":root {"))]))
        dark = dict(re.findall(r"--ui-([A-Za-z0-9-]+)\s*:\s*(#[0-9A-Fa-f]{6})", part[part.index("body.dark {"):part.index("}", part.index("body.dark {"))]))
        for what, page in self.served().items():
            self.assertIn("Design Studio", page, what)
            lit = re.search(r":root\{([^}]*)\}", page).group(1)
            night = re.search(r"prefers-color-scheme:dark\)\{:root\{([^}]*)\}\}", page).group(1)
            for block, colours, theme in ((lit, light, "light"), (night, dark, "dark")):
                for name, value in re.findall(r"--([a-z0-9-]+):(#[0-9A-Fa-f]{6})", block):
                    self.assertEqual(value.upper(), colours[name].upper(), "%s: --%s in the %s theme is not the look's colour" % (what, name, theme))

    def test_the_presenters_window_uses_the_studios_stylesheet(self):
        page = (ROOT / "app" / "presenter.html").read_text(encoding="utf-8")
        self.assertIn('href="/app/studio.css"', page)
        self.assertIn('class="presenter"', page)
        self.assertNotRegex(re.sub(r"<script.*?</script>", "", page, flags=re.S), r"#[0-9A-Fa-f]{6}\b", "no colour written in the page")


class Formats(unittest.TestCase):
    """The 17 formats the new-page box offers (studio_kinds.py)."""

    def kinds(self):
        sys.path.insert(0, str(ROOT))
        try:
            import studio_kinds
        finally:
            sys.path.remove(str(ROOT))
        return studio_kinds.KINDS

    def test_seventeen_formats_with_their_own_names_and_opening_words(self):
        kinds = self.kinds()
        self.assertEqual(len(kinds), 17)
        for field in ("key", "label", "phrase", "file"):
            values = [k[field] for k in kinds]
            self.assertEqual(len(set(values)), len(values), "each format has its own " + field)
        for k in kinds:
            self.assertTrue(k["phrase"].endswith((" ", ": ")), "the opening words of %s can be finished: %r" % (k["key"], k["phrase"]))
            self.assertFalse(k["phrase"].startswith(" "), k["key"])
        starts = [k["phrase"].strip() for k in kinds]
        for a in starts:
            self.assertEqual([b for b in starts if b != a and b.startswith(a)], [], "no opening words start another's: " + a)

    def test_four_groups_each_together_in_this_order(self):
        groups = []
        for k in self.kinds():
            if k["group"] not in groups:
                groups.append(k["group"])
            elif k["group"] != groups[-1]:
                self.fail("the formats of one group are not together: " + k["group"])
        self.assertEqual(groups, ["Documents", "Screens", "Pictures", "Moving and 3D"])

    def test_the_assistants_brief_has_a_heading_for_every_format(self):
        brief = (ROOT / "prompts" / "assistant.md").read_text(encoding="utf-8")   # a request names its format by its label
        self.assertEqual([k["label"] for k in self.kinds() if "**%s**" % k["label"] not in brief], [], "formats with no heading in prompts/assistant.md")


class Words(unittest.TestCase):
    """What the editor shows no longer says what it said when it followed another tool's wording. Comments are not looked at."""
    OLD = ["New design", "Put it in", "Choose a template", "Choose a skill", "Last viewed", "Handoff to Claude Code", "Describe it to Claude",
           "Find a design", "Instructions for Claude", "Colour", "Licence", "Cancelled", "as in Claude Design", "Claude Design's kinds"]

    def shown(self, name):
        text = (ROOT / "app" / name).read_text(encoding="utf-8")
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        return "\n".join(re.sub(r"(^|\s)//\s.*$", "", line) for line in text.splitlines())

    def test_the_old_wording_is_gone(self):
        for name in ("index.html", "studio.js"):
            shown = self.shown(name)
            found = [w for w in self.OLD if w in shown] + (["Send to Claude"] if re.search(r"Send to Claude", shown) else [])
            self.assertEqual(found, [], "old wording in app/" + name)

    def test_designs_are_pages(self):
        for name in ("index.html", "studio.js"):
            self.assertEqual(re.findall(r">Designs<|'Designs'|\bnew design\b|\bNo designs\b|Other designs", self.shown(name)), [], "app/" + name)


# ---------------------------------------------------------------- the editor, driven through the browser's debugging port

class Socket:
    """A WebSocket client: just enough to talk to the browser's debugging port (standard library only)."""

    def __init__(self, url):
        host, path = url.split("://", 1)[1].split("/", 1)
        name, port = host.split(":")
        self.sock = socket.create_connection((name, int(port)), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(("GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
                           "Sec-WebSocket-Version: 13\r\n\r\n" % (path, host, key)).encode())
        self.stream = self.sock.makefile("rb")
        if b"101" not in self.stream.readline():
            raise RuntimeError("the browser would not open its debugging port")
        while self.stream.readline() not in (b"\r\n", b""):
            pass

    def send(self, text):
        data, mask = text.encode("utf-8"), os.urandom(4)
        n = len(data)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n))
        self.sock.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))

    def recv(self):
        out = b""
        while True:
            first, second = self.stream.read(2)
            n = second & 127
            n = struct.unpack(">H", self.stream.read(2))[0] if n == 126 else struct.unpack(">Q", self.stream.read(8))[0] if n == 127 else n
            data = self.stream.read(n)
            if first & 15 == 8:
                raise ConnectionError("the browser closed the page")
            if first & 15 in (9, 10):
                continue
            out += data
            if first & 0x80:
                return out.decode("utf-8", "replace")


class Browser:
    """The PC's Edge or Chrome without a window, one page open on the studio. Script is run in the page, and keys are pressed for
    real (a script cannot press Tab and have the browser move the keyboard's place; this can)."""
    VK = {"Tab": 9, "Escape": 27, "Enter": 13, "ArrowDown": 40, "ArrowUp": 38}

    def __init__(self, width=1440, height=900):
        self.profile = S["tmp"] / ("debug-profile-%d" % int(time.time() * 1000))
        self.proc = subprocess.Popen(
            [S["browser"], "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions", *KEPT_APART,
             "--mute-audio", "--user-data-dir=" + str(self.profile), "--remote-debugging-port=0",
             "--remote-debugging-address=127.0.0.1", "--window-size=%d,%d" % (width, height + 100), "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        port_file = self.profile / "DevToolsActivePort"
        for _ in range(300):
            if port_file.is_file() and port_file.read_text().strip():
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("the browser did not open a debugging port")
        c = HTTPConnection("127.0.0.1", int(port_file.read_text().splitlines()[0]), timeout=30)
        c.request("PUT", "/json/new?about:blank")
        target = json.loads(c.getresponse().read().decode("utf-8"))
        c.close()
        self.socket, self.n = Socket(target["webSocketDebuggerUrl"]), 0
        self.cmd("Runtime.enable")
        self.cmd("Page.enable")
        self.size(width, height)

    def cmd(self, method, **params):
        self.n += 1
        mine = self.n
        self.socket.send(json.dumps({"id": mine, "method": method, "params": params}))
        while True:
            m = json.loads(self.socket.recv())
            if m.get("method") == "Page.javascriptDialogOpening":   # "Leave site?", after a test that ends with something that is not saved
                self.n += 1
                self.socket.send(json.dumps({"id": self.n, "method": "Page.handleJavaScriptDialog", "params": {"accept": True}}))
            if m.get("id") == mine:
                if "error" in m:
                    raise RuntimeError("%s: %s" % (method, m["error"]))
                return m["result"]

    def size(self, width, height):
        self.cmd("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=1, mobile=False)

    def js(self, expr):
        r = self.cmd("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            raise RuntimeError("script: " + ((d.get("exception") or {}).get("description") or d.get("text") or "")[:300])
        return r["result"].get("value")

    def wait(self, expr, what, secs=60):   # (a busy PC can be slow to draw a page)
        end = time.time() + secs
        while time.time() < end:
            try:
                if self.js("!!(" + expr + ")"):
                    return
            except RuntimeError:
                pass
            time.sleep(0.1)
        try:
            there = self.js("[location.href, document.readyState, document.body.className, (document.querySelector('#toasts') || {}).textContent, (document.querySelector('#modal:not([hidden])') || {}).textContent].join(' | ')")
        except RuntimeError as e:
            there = str(e)
        raise AssertionError("waited %d s for: %s. On the screen: %s" % (secs, what, there))

    def number(self, n):   # a Mac's keyboard has numbers of its own (13 is Enter here and W there), and the browser does without
        return dict(windowsVirtualKeyCode=n, **({} if sys.platform == "darwin" else {"nativeVirtualKeyCode": n}))

    def key(self, name, shift=False):
        base = dict(key=name, code=name, modifiers=8 if shift else 0, **self.number(self.VK[name]))
        if name == "Enter":
            self.cmd("Input.dispatchKeyEvent", type="keyDown", text="\r", unmodifiedText="\r", **base)
        else:
            self.cmd("Input.dispatchKeyEvent", type="rawKeyDown", **base)
        self.cmd("Input.dispatchKeyEvent", type="keyUp", **base)
        time.sleep(0.15)

    def load(self, url):
        """A fresh load, not a change of the address inside the page (which would keep what the page holds)."""
        self.cmd("Page.navigate", url="about:blank")
        time.sleep(0.3)   # (a navigation begun at once, while the one before it is still being made, can wait for ever)
        self.cmd("Page.navigate", url=url)
        self.wait("document.readyState === 'complete'", "the page to load")

    def go(self, route, ready="true"):
        """A fresh load of the studio at a route (an address after the first slash), with nothing kept from before."""
        self.load("http://127.0.0.1:%d/#/" % S["port"])
        self.js("localStorage.clear()")
        self.load("http://127.0.0.1:%d/%s" % (S["port"], route))
        self.wait(ready, "the screen " + route)

    def home(self):
        self.go("#/", "document.querySelector('#projectGrid .proof')")

    def editor(self, page=PAGE, project=PROJECT):
        self.go("#/p/%s/%s" % (quote(project), quote(page)),
                "(() => { const f = document.querySelector('#frame'); const d = f && f.contentDocument; return d && d.readyState === 'complete' && d.getElementById('__studio_layer'); })()")
        time.sleep(1.5)   # the studio sizes the page at 0, 0.6 and 1.8 seconds after it loads

    def close(self):
        self.proc.terminate()
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)], capture_output=True)   # the browser and what it started
        else:
            studio_render._stop_browsers(self.profile)
            self.proc.wait(timeout=30)
        shutil.rmtree(self.profile, ignore_errors=True)


# a contrast measure to run in the page: the colour of an edge against what is behind it
CONTRAST_JS = """(() => {
  const parse = c => { const m = String(c).match(/rgba?\\(([^)]+)\\)/); if (!m) return null; const p = m[1].split(/[\\s,\\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const lin = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = c => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const behind = e => { for (let p = e.parentElement; p; p = p.parentElement) { const c = parse(getComputedStyle(p).backgroundColor); if (c && c[3] >= 0.99) return c; } return [255, 255, 255, 1]; };
  return e => { const edge = parse(getComputedStyle(e).borderTopColor), back = behind(e), a = lum(edge), b = lum(back); return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05); };
})()"""
QUESTIONS = ("Two things before I start.\n\n```questions\n" + json.dumps({"intro": "Two quick questions", "questions": [
    {"id": "count", "text": "How many booths?", "options": ["12", "20", "30"], "default": "20"},
    {"id": "map", "text": "A map on this page?", "options": ["Yes, below the list", "No, a separate page"]}]}) + "\n```")


class Behaviour(unittest.TestCase):
    """What a person does with the keyboard and the mouse, and what the editor does about it."""

    @classmethod
    def setUpClass(cls):
        start_studio()
        if not S["browser"]:
            stop_studio()
            raise unittest.SkipTest("No Edge or Chrome found.")
        # a reply that asks questions, as Claude Code leaves it in the chat of the page
        made = call("POST", "/api/ai", {"project": PROJECT, "path": PAGE, "instruction": "Add the list of booths.", "chat": None})
        f = S["tmp"] / "projects" / PROJECT / ".studio" / "requests" / (made["request"]["id"] + ".json")
        d = json.loads(f.read_text(encoding="utf-8"))
        d.update(status="done", engine="claude-code", result=QUESTIONS, steps=[{"what": "Reading", "n": 2}], model_label="Opus 5.5",
                 changed=[{"path": PAGE, "kind": "changed", "kept": True}], log=["-> Read " + PAGE])
        f.write_text(json.dumps(d, indent=1), encoding="utf-8")
        cls.b = Browser()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.b.close()
        finally:
            stop_studio()

    def test_the_edit_tab_offers_only_the_pages_own_colors(self):
        b = self.b
        b.editor()
        b.js("document.querySelector('#modes [data-mode=select]').click()")
        b.js("""(() => { const w = document.querySelector('#frame').contentWindow, d = w.document;
          const e = [...d.body.querySelectorAll('*')].find(x => !x.children.length && x.textContent.trim()) || d.body.firstElementChild;
          e.dispatchEvent(new w.MouseEvent('click', { bubbles: true, cancelable: true, view: w, clientX: 4, clientY: 4 })); })()""")
        b.js("document.querySelector('#rightTabs [data-tab=edit]').click()")
        b.wait("document.querySelector('#pane-edit .ed-swatches .sw')", "the colors of the Edit tab")
        names = b.js("[...document.querySelectorAll('#pane-edit .ed-swatches .sw')].map(s => s.title.split('  ')[0])")
        self.assertIn("brand", names, "the design system's own colors are offered")
        self.assertEqual([n for n in names if n.startswith("studio")], [], "a name that exists only while the page is open in the studio is offered as a color (and would be written into the page)")

    def test_a_dialog_takes_the_keyboard_and_gives_it_back(self):
        b = self.b
        b.home()
        b.js("document.getElementById('quitBtn').focus()")
        b.key("Enter")
        b.wait("!document.getElementById('modal').hidden", "the dialog")
        inside = "document.getElementById('modal').contains(document.activeElement)"
        self.assertTrue(b.js(inside), "the keyboard goes into the dialog when it opens")
        stays = []
        for _ in range(6):
            b.key("Tab")
            stays.append(b.js(inside))
        b.key("Tab", shift=True)
        stays.append(b.js(inside))
        self.assertEqual(stays, [True] * 7, "Tab and Shift+Tab stay inside the dialog")
        b.key("Escape")
        self.assertTrue(b.js("document.getElementById('modal').hidden"), "Esc closes it")
        self.assertEqual(b.js("document.activeElement.id"), "quitBtn", "the keyboard is back on the button that opened the dialog")

    def test_a_menu_that_has_no_room_below_opens_upward(self):
        b = self.b
        b.size(1440, 430)   # a short window: the menu of the lowest card does not fit under its button
        try:
            b.home()
            b.js("document.querySelector('#projectGrid .pmore').scrollIntoView({ block: 'end' })")
            b.js("document.querySelector('#projectGrid .pmore').click()")
            top, bottom, height = b.js("(() => { const r = document.querySelector('.menu.floating').getBoundingClientRect(); return [r.top, r.bottom, innerHeight]; })()")
        finally:
            b.size(1440, 900)
        self.assertGreaterEqual(top, 0, "the menu is cut off at the top of the window")
        self.assertLessEqual(bottom, height, "the menu runs off the bottom of the window (its last entry cannot be reached)")

    def test_the_questions_form_keeps_what_was_picked(self):
        b = self.b
        b.editor()
        b.wait("document.querySelector('#chatLog .q-card .chip')", "the form of questions")
        b.js("[...document.querySelectorAll('#chatLog .q-card .chip')].find(c => c.textContent.startsWith('30')).click()")
        b.js("document.querySelector('#chatLog .q-card input[type=text]').value = 'and a bar'; document.querySelector('#chatLog .q-card input[type=text]').dispatchEvent(new Event('input', { bubbles: true }))")
        b.js("window.__form = document.querySelector('#chatLog .q-card')")
        change = "document.querySelector('#chatSel').dispatchEvent(new Event('change', { bubbles: true }))"
        b.js(change)   # the chat is drawn again, and nothing in it has changed: the form is left as it is
        self.assertTrue(b.js("document.querySelector('#chatLog .q-card') === window.__form"), "a chat that has not changed is rebuilt (a pressed button, a selection and the scroll are lost with it)")
        # another chat and back: the form is made again, from what was picked
        b.js("document.querySelector('#pane-ask .chat-head [aria-label=\"New chat\"]').click()")
        b.wait("!document.querySelector('#chatLog .q-card')", "the new, empty chat")
        b.js("document.querySelector('#chatSel').selectedIndex = 1; " + change)
        b.wait("document.querySelector('#chatLog .q-card')", "the first chat again")
        self.assertFalse(b.js("document.querySelector('#chatLog .q-card') === window.__form"), "the form was not made again")
        self.assertEqual(b.js("[...document.querySelectorAll('#chatLog .q-card .chip.on')].map(c => c.textContent.trim())"), ["30"], "the pick is lost")
        self.assertEqual(b.js("document.querySelector('#chatLog .q-card input[type=text]').value"), "and a bar", "the words typed in the form are lost")

    def test_a_chip_that_is_pressed_has_an_edge_that_can_be_seen(self):
        b = self.b
        b.editor()
        b.wait("document.querySelector('#chatLog .q-card .chip')", "the chat")
        found = b.js("(() => { const ratio = %s; return [...document.querySelectorAll('#chatLog button.chip, #chatLog button.fchip')].map(e => [e.textContent.trim().slice(0, 24), Math.round(ratio(e) * 100) / 100]); })()" % CONTRAST_JS)
        self.assertGreaterEqual(len(found), 4, "answers, file chips and the page's chip are in the chat")
        self.assertEqual([x for x in found if x[1] < 3], [], "the edge of a chip that is pressed is under 3 to 1 against what is behind it")

    # ---- comments, in a project of their own

    def commented(self, *comments):
        """Its name; the comments (text, replies) are on its first page."""
        name = "Commented %d" % len(call("GET", "/api/projects")["projects"])
        call("POST", "/api/projects/new", {"name": name, "designSystem": DS})
        call("POST", "/api/comments/change", {"project": name, "put": [{"id": t, "file": PAGE, "text": t, "resolved": False, "created": time.time(), "tag": "h1", "elText": "", "replies": r} for t, r in comments]})
        return name

    def assertThere(self, project, want, why=None):   # what is pressed in the editor is saved a moment later, and a busy computer takes its time
        end = time.time() + 15
        while time.time() < end and self.there(project) != want:
            time.sleep(0.2)
        self.assertEqual(self.there(project), want, why)

    def there(self, project):
        return {c["id"]: (c["resolved"], [r["text"] for r in c.get("replies") or []]) for c in call("GET", "/api/comments?project=" + quote(project))["comments"]}

    @staticmethod
    def card(b, project, ident):
        b.editor(project=project)
        b.js("document.querySelector('#rightTabs [data-tab=comments]').click()")
        b.wait("document.getElementById('cm-%s')" % ident, "the comment's card")

    def test_two_presses_on_resolve_are_two(self):   # the second one, before the first was saved, was taken for no change
        project, b = self.commented(("Bigger", [])), self.b
        self.card(b, project, "Bigger")
        b.js("(() => { const x = [...document.querySelectorAll('#cm-Bigger button')].find(x => x.textContent === 'Resolve'); x.click(); x.click(); })()")
        time.sleep(1.5)
        self.assertThere(project, {"Bigger": (False, [])})

    def test_two_windows_keep_each_others_replies(self):
        project = self.commented(("Bigger", []))
        other = Browser()
        try:
            for b in (self.b, other):   # both read the comment before either answers it
                self.card(b, project, "Bigger")
            for b, words in ((self.b, "How much?"), (other, "Twice")):
                b.js("(() => { const i = document.querySelector('#cm-Bigger .reply-in'); i.value = '%s'; i.nextElementSibling.click(); })()" % words)
                time.sleep(1)
        finally:
            other.close()
        self.assertThere(project, {"Bigger": (False, ["How much?", "Twice"])})

    def test_the_editor_says_what_to_do_when_the_studio_is_older(self):
        """The files of an update can be there while the studio from before it still runs, and serves them. It does not know every address the
        new editor uses. Here the browser answers as such a studio does."""
        project, b = self.commented(("Bigger", [])), self.b
        self.card(b, project, "Bigger")
        b.js("""(() => {
          const was = window.fetch;
          window.fetch = (u, o) => String(u).endsWith('/api/comments/change')
            ? (window.fetch = was, Promise.resolve(new Response('{"error": "unknown API comments/change"}', { status: 404 }))) : was(u, o);
          [...document.querySelectorAll('#cm-Bigger button')].find(x => x.textContent === 'Resolve').click();
        })()""")
        b.wait("/Nothing was saved.*Press Quit/.test(document.querySelector('#toasts').textContent)", "what to do")
        self.assertEqual(self.there(project), {"Bigger": (False, [])})

    def test_a_phone_chooses_who_answers(self):   # all it got was "Do that on the PC.", on a page full of buttons
        address = call("POST", "/api/phone/on", {})["address"]
        self.addCleanup(call, "POST", "/api/phone/off", {})
        was = call("GET", "/api/settings")
        self.addCleanup(call, "POST", "/api/settings", {k: was[k] for k in ("engine", "model")})
        call("POST", "/api/settings", {"engine": "codex", "model": "claude-opus-5-5"})
        b = Browser(390, 844)
        self.addCleanup(b.close)
        # Claude Code and Codex are ready, and a model of one's own is not set up: what is on this computer doesn't matter
        for x in (b, self.b):
            script = x.cmd("Page.addScriptToEvaluateOnNewDocument", source="""(() => { const was = window.fetch;
          window.fetch = async (u, o) => { if (!/[/]api[/]engine([?]|$)/.test(String(u))) return was(u, o);
            const s = await (await was('/api/settings')).json(), is = (ready, more) => Object.assign({ available: ready, old: false, note: ready ? 'ready' : 'not set up' }, more);
            return new Response(JSON.stringify({ 'claude-code': is(true, { path: 'claude', signIn: '"claude" auth login' }), codex: is(true, { installed: true, version: 'codex 1.0' }), 'own-llm': is(!!window.llmReady),
              api: is(false), queue: is(true), setting: s.engine, chosen: s.engine === 'own-llm' ? 'claude-code' : s.engine, fallback: s.engine === 'own-llm', model: s.model, names: {} })); }; })()""")["identifier"]
        self.addCleanup(self.b.cmd, "Page.removeScriptToEvaluateOnNewDocument", identifier=script)
        b.load(address + "/pair?code=" + call("POST", "/api/phone/pair", {})["pairing"]["code"])
        b.wait("document.body.classList.contains('remote')", "the studio, as a paired phone has it")
        seg = "[...document.querySelectorAll('.st-seg button')]"
        chosen = "(%s.find(x => x.classList.contains('on')) || { textContent: '' }).textContent" % seg
        unseen = "[...document.querySelectorAll(%s)].filter(x => x.offsetParent).map(x => x.outerHTML.slice(0, 90))"

        def press(name, tab="document"):
            b.js("[...%s.querySelectorAll('button')].find(x => x.textContent.trim() === %s).click()" % (tab, json.dumps(name)))

        def saved(key, want):
            end = time.time() + 20
            while time.time() < end and call("GET", "/api/settings")[key] != want:
                time.sleep(0.1)
            self.assertEqual(call("GET", "/api/settings")[key], want)
        press("Settings")
        b.wait(seg + ".length === 3", "the engines")
        self.assertEqual(b.js(chosen), "Codex")
        self.assertEqual(b.js(unseen % "'.st-page input, .st-page select, .st-act, .st-adv, .st-need, .st-more'"), [], "what only the PC may do")
        self.assertIn("are set there", b.js("[...document.querySelectorAll('.phone-only')].filter(x => x.offsetParent).map(x => x.textContent).join()"))
        self.assertLessEqual(b.js("Math.max(...[...document.querySelectorAll('.st-page *')].filter(x => x.offsetParent).map(x => x.getBoundingClientRect().right))"), 390, "all of it is on the screen")
        press("Claude Code", "document.querySelector('.st-seg')")
        b.wait(chosen + " === 'Claude Code'", "Claude Code is chosen")
        saved("engine", "claude-code")
        press("My own LLM", "document.querySelector('.st-seg')")
        b.wait("/not ready yet. Set it up on the PC first/.test(document.querySelector('#toasts').textContent)", "why not")
        saved("engine", "claude-code")
        b.js("window.llmReady = true")   # it is set up on the PC now: no need to load the page again
        press("My own LLM", "document.querySelector('.st-seg')")
        saved("engine", "own-llm")
        b.wait(chosen + " === 'My own LLM'", "it is chosen")
        press("Claude Code", "document.querySelector('.st-seg')")
        saved("engine", "claude-code")
        b.js("window.llmReady = false")
        b.js("[...document.querySelectorAll('#homeTabs button')].find(x => /Design systems/.test(x.textContent)).click()")
        b.wait("document.querySelector('.hm-tabhead')", "the design systems")
        self.assertEqual(b.js(unseen % "'.hm-tabhead button'"), [], "a button that leads to what a phone has not")
        press("Settings")
        b.wait(seg + ".length === 3", "the engines")
        press("Model and checks")
        b.wait("document.querySelector('.st-card select')", "the models")
        self.assertEqual(b.js(unseen % "'.st-page input, .st-check, .pc-only'"), [], "what only the PC may do")
        b.js("(s => { s.value = 'claude-opus-5-6'; s.dispatchEvent(new Event('change')); })(document.querySelector('.st-card select'))")
        saved("model", "claude-opus-5-6")
        b.js("document.querySelector('#homeModel').click()")   # the same choice in the bar below
        press("Haiku 5.5")
        saved("model", "claude-haiku-5-5")
        b.wait("document.querySelector('.st-card select').value === 'claude-haiku-5-5'", "it in Settings too")
        press("AI engine")
        b.wait(chosen + " === 'Claude Code'", "the engines again")
        call("POST", "/api/settings", {"engine": "codex"})   # on the PC, while the phone lies on the table
        b.js("document.dispatchEvent(new Event('visibilitychange'))")
        b.wait(chosen + " === 'Codex'", "what was chosen on the PC meanwhile")
        call("POST", "/api/settings", {"engine": "own-llm"})   # one that is not ready can be chosen on the PC: what to do then is not "below" on a phone
        b.js("document.dispatchEvent(new Event('visibilitychange'))")
        b.wait(chosen + " === 'My own LLM'", "what was chosen on the PC meanwhile")
        self.assertIn("Set it up on the PC, then press Check again.", b.js("document.querySelector('.st-now').innerText"))
        self.assertNotIn("below", b.js("document.querySelector('.st-panel').innerText"))
        self.b.home()   # the PC itself has all of it, and no word about a phone
        self.b.js("[...document.querySelectorAll('button')].find(x => x.textContent.trim() === 'Settings').click()")
        self.b.wait("document.querySelectorAll('.st-card').length === 3", "the engines on the PC")
        self.assertEqual(self.b.js(unseen % "'.phone-only'"), [])
        self.assertTrue(self.b.js("[...document.querySelectorAll('.st-choose > select, .st-grid, .st-act')].every(x => x.offsetParent)"))
        self.b.wait(chosen + " === 'My own LLM'", "what the PC itself had")
        press("Claude Code", "document.querySelector('.st-seg')")   # on the phone, while the PC shows its Settings all the time
        saved("engine", "claude-code")
        self.b.wait(chosen + " === 'Claude Code'", "what the phone chose meanwhile", 25)
        typed = "document.querySelector('.st-panel input[placeholder*=\"Codex\"]')"
        self.b.js("(i => { i.value = 'a model'; i.dispatchEvent(new Event('input', { bubbles: true })); })(%s)" % typed)
        press("Codex", "document.querySelector('.st-seg')")
        saved("engine", "codex")
        self.b.js("document.dispatchEvent(new Event('visibilitychange'))")
        self.b.wait("/Codex/.test(document.querySelector('#engineBadge').textContent)", "it in the bar at the top")
        self.assertEqual(self.b.js(typed + ".value"), "a model", "what is typed and not saved stays")
        self.b.js("[...document.querySelectorAll('.st-seg button')].find(x => x.textContent === 'Claude Code').click()")   # it looks chosen there still, and works
        saved("engine", "claude-code")
        self.b.js("[...document.querySelectorAll('.st-navbtn')].find(x => x.textContent === 'Model and checks').click()")   # the PC saves another setting in the same moment
        self.b.wait("/Claude Code/.test(document.querySelector('#engineBadge').textContent)", "who answers, in the bar at the top")
        call("POST", "/api/settings", {"engine": "codex"})
        self.b.js("(s => { s.value = '2'; s.dispatchEvent(new Event('change')); })(document.querySelector('.st-card .pc-only select'))")
        self.b.wait("/Codex/.test(document.querySelector('#engineBadge').textContent)", "what was chosen elsewhere", 25)
        call("POST", "/api/settings", {"engine": "queue", "check_rounds": was["check_rounds"]})
        b.load("%s/#/p/%s/%s" % (address, quote(PROJECT), quote(PAGE)))
        line = "(e => e && !e.hidden)(document.querySelector('#askEngine'))"
        b.wait(line, "the chat's line about the request queue")
        call("POST", "/api/settings", {"engine": "codex"})
        b.js("document.dispatchEvent(new Event('visibilitychange'))")
        b.wait("!" + line, "no such line any more")

    def test_the_one_who_answered_is_named(self):   # it was always "Claude replied"
        project, b = self.commented(("Bigger", [])), self.b
        made = call("POST", "/api/ai", {"project": project, "path": PAGE, "instruction": "Hello"})["request"]["id"]
        b.editor(project=project)
        b.wait("document.querySelector('#chatLog') && document.querySelector('#chatLog').textContent.includes('Hello')", "the message in the chat")
        f = S["tmp"] / "projects" / project / ".studio" / "requests" / (made + ".json")
        f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), status="done", engine="codex", result="Hi.")), encoding="utf-8")
        b.wait("/Codex replied/.test(document.querySelector('#toasts').textContent)", "who replied", 30)

    def test_settings_says_when_claude_code_is_too_old(self):   # it said "Ready", and only the small print said more
        b = self.b
        b.home()
        b.js("""(() => {
          const was = window.fetch;
          window.fetch = (u, o) => String(u).endsWith('/api/engine?fresh=1') ? (window.fetch = was, was(u, o).then(r => r.json()).then(j => {
            Object.assign(j['claude-code'], { available: true, old: true }); return new Response(JSON.stringify(j)); })) : was(u, o);
          [...document.querySelectorAll('button')].find(x => x.textContent.trim() === 'Settings').click();
        })()""")
        b.wait("[...document.querySelectorAll('.st-page button')].find(x => x.textContent === 'Check again')", "the engines")   # (they are asked about when Settings opens)
        self.assertEqual(b.js("document.querySelector('.st-card .st-state').textContent"), "Too old")

    def test_words_and_keys_fit_the_system(self):
        """The keys are named as on the keyboard in front of the person, and the programs as on the system the studio runs on."""
        b = self.b
        agent = b.js("navigator.userAgent")
        for system, platform, keys, undo, path, codex in (("Windows", "Win32", ["Ctrl+Z / Ctrl+Y", "Ctrl+S"], "Undo the last change to this page (Ctrl+Z)", "C:\\Users\\", "C:\\…\\codex.exe"),
                                                          ("macOS", "MacIntel", ["⌘Z / ⇧⌘Z", "⌘S"], "Undo the last change to this page (⌘Z)", "~/Downloads/", "/…/codex")):
            with self.subTest(system):
                b.cmd("Emulation.setUserAgentOverride", userAgent=agent, platform=platform)
                script = b.cmd("Page.addScriptToEvaluateOnNewDocument", source="""(() => { const was = window.fetch;
                  window.fetch = async (u, o) => { const r = await was(u, o); if (!String(u).endsWith('/api/settings')) return r;
                    return new Response(JSON.stringify(Object.assign(await r.json(), { _system: '%s' }))); }; })()""" % system)["identifier"]
                try:
                    b.home()
                    b.wait("document.getElementById('importPath').placeholder.startsWith(%s)" % json.dumps(path), "the example of a path")
                    self.assertEqual(b.js("document.getElementById('undoBtn').title"), undo)
                    b.js("document.dispatchEvent(new KeyboardEvent('keydown', { key: '?', bubbles: true }))")
                    named = b.js("[...document.querySelectorAll('#modal kbd')].map(k => k.textContent)")
                    self.assertLessEqual(set(keys), set(named))
                    self.assertEqual([k for k in named if ("⌘" if system == "Windows" else "Ctrl") in k], [], "a key with its name from the other keyboard")
                    b.key("Escape")
                    b.js("[...document.querySelectorAll('button')].find(x => x.textContent.trim() === 'Settings').click()")
                    b.wait("document.querySelectorAll('.st-card').length === 3", "the engines")
                    shown = b.js("document.querySelector('.st-page').textContent + [...document.querySelectorAll('.st-page input')].map(i => i.placeholder).join(' ')")
                    self.assertTrue(codex in shown or "Found by itself" in shown, shown[-600:])
                    self.assertIn("Kept sealed on this PC; never shown again." if system == "Windows" else "in a file that only you may read, but not encrypted.", shown)
                    if system != "Windows":
                        self.assertEqual([w for w in ("PowerShell", "Microsoft Store", "sealed") if w in shown], [], shown)
                    b.js("[...document.querySelectorAll('.st-navbtn')].find(x => x.textContent === 'About').click()")
                    about = b.js("document.querySelector('.st-page').textContent")
                    b.js("[...document.querySelectorAll('.st-navbtn')].find(x => x.textContent === 'AI engine').click()")   # (the section is remembered)
                    self.assertIn("kept apart, sealed, in" if system == "Windows" else "kept apart, but not encrypted, in", about)
                finally:
                    b.cmd("Page.removeScriptToEvaluateOnNewDocument", identifier=script)
                    b.cmd("Emulation.setUserAgentOverride", userAgent=agent, platform="")

    def test_the_chat_resolves_every_comment_it_was_sent(self):   # one with a reply goes out with the reply under it, and was passed over
        project, b = self.commented(("Bigger", []), ("Blue", [{"text": "the light one", "created": 1}])), self.b
        made = call("POST", "/api/ai", {"project": project, "path": PAGE, "instruction": "Address the open comments on this page.", "chat": None,
                                        "comments": [{"id": "Bigger", "text": "Bigger", "tag": "h1", "elText": ""}, {"text": "Blue\n  Reply: the light one", "tag": "h1", "elText": ""}]})   # the second as v0.1.2 sent it
        call("POST", "/api/comments/change", {"project": project, "put": [{"id": "later", "file": PAGE, "text": "Bigger", "resolved": False, "created": time.time(), "tag": "p", "elText": ""}]})
        f = S["tmp"] / "projects" / project / ".studio" / "requests" / (made["request"]["id"] + ".json")
        f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), status="done", engine="claude-code", result="Done.")), encoding="utf-8")
        b.editor(project=project)
        button = "[...document.querySelectorAll('#chatLog button')].find(x => /it addressed as resolved/.test(x.textContent))"
        b.wait(button, "the button")
        b.js(button + ".click()")
        time.sleep(1.5)
        self.assertThere(project, {"Bigger": (True, []), "Blue": (True, ["the light one"]), "later": (False, [])}, "one with the same words that was made after the message stays open")

    def test_an_export_is_saved_and_one_that_fails_leaves_the_editor_as_it_is(self):
        """The window itself went to the file's address. When there was no file but an error, that took the editor's place, and what was typed
        in the chat and not sent was gone."""
        project, b, files = self.commented(), self.b, S["tmp"] / "saved"
        files.mkdir()
        b.cmd("Page.setDownloadBehavior", behavior="allow", downloadPath=str(files))
        b.editor(project=project)
        b.js("document.querySelector('#askText').value = 'not sent yet'")
        press = "document.querySelector('#exportMenu [data-export=%s]').click()"
        b.js(press % "standalone")

        def saved():
            try:
                return [(f.suffix, f.stat().st_size > 0) for f in files.iterdir()]
            except FileNotFoundError:   # the browser has just put it in its place
                return []
        end = time.time() + 60
        while time.time() < end and saved() != [(".html", True)]:   # (the browser makes an empty one first, and has the half of it beside it)
            time.sleep(0.1)
        self.assertEqual(saved(), [(".html", True)], "the file is saved")
        (S["tmp"] / "projects" / project / PAGE).unlink()
        b.js(press % "standalone")
        b.wait("/not found/.test(document.querySelector('#toasts').textContent)", "the reason")
        self.assertEqual(b.js("document.querySelector('#askText').value"), "not sent yet")

    def test_the_png_box_says_how_much_of_the_page_is_in_the_picture(self):   # it said "The whole page" of a long website, and the picture is its top
        sys.path.insert(0, str(ROOT))
        try:
            import studio_render
        finally:
            sys.path.remove(str(ROOT))
        project, b = self.commented(), self.b
        (S["tmp"] / "projects" / project / "Long site.html").write_text(
            '<!doctype html><meta charset="utf-8"><title>Long site</title>' + "".join('<section style="height:900px">Part %d</section>' % n for n in range(1, 6)), encoding="utf-8")
        said = []
        for page in ("Long site.html", PAGE):
            b.editor(page, project)
            b.js("document.querySelector('#exportMenu [data-export=png]').click()")
            b.wait("!document.getElementById('modal').hidden", "the box")
            said.append(b.js("document.querySelector('#modal p.small').textContent"))
            b.key("Escape")
        self.assertEqual(said, ["Only the top of this page, %d × %d px, as one PNG in a ZIP. The PDF has the whole page." % studio_render.NO_PAGES, "1 page, one PNG each, in a ZIP."])

    def test_a_link_to_a_project_that_is_not_there_goes_home(self):
        b = self.b
        b.go("#/p/No%20such%20project", "document.querySelector('#toasts .toast')")
        self.assertEqual(b.js("location.hash"), "#/")
        self.assertTrue(b.js("!document.querySelector('#home').hidden && document.querySelector('#workspace').hidden"), "an empty editor is left on the screen")
        self.assertIn("not here", b.js("document.querySelector('#toasts .toast').textContent"))

    def test_a_page_made_from_the_watercolor_format_has_no_error(self):
        made = call("POST", "/api/designs/new", {"project": PROJECT, "name": "Watercolor try", "kind": "watercolor"})
        b = self.b
        b.editor(made["path"])
        time.sleep(1.5)
        self.assertTrue(b.js("document.querySelector('#pageErrors').hidden"), "the page reports errors: " + str(b.js("document.querySelector('#pageErrors').textContent")))

    def test_a_wide_component_is_all_in_view(self):   # its size was only known from Claude Design's page runtime, which the sample system does not have
        made = call("POST", "/api/designs/new", {"project": PROJECT, "name": "Wide try", "kind": "diagram"})
        b = self.b
        b.editor(made["path"])
        self.assertEqual(b.js("(() => { const d = document.querySelector('#frame').contentDocument, r = d.querySelector('.board').getBoundingClientRect(); return [r.left >= 0, r.right <= d.documentElement.clientWidth]; })()"),
                         [True, True], "a part of the page cannot be reached")

    def test_the_start_bar_names_a_template_that_is_chosen(self):   # in a window under 1180 px nothing said that one was, and Create used it
        call("POST", "/api/designs/new", {"project": DS, "name": "Notice"})
        b = self.b
        try:
            b.size(1100, 800)
            b.home()
            b.js("[...document.querySelectorAll('#homeTabs button')].find(x => x.textContent.startsWith('Templates')).click()")
            b.wait("document.querySelector('#homeList .use')", "the templates")
            name = b.js("(() => { const u = document.querySelector('#homeList .use'), n = u.closest('.proof').querySelector('.title').textContent; u.click(); return n; })()")
            b.wait("document.querySelector('#homeAll').textContent === %s" % json.dumps(name), "its name on the button")
            self.assertEqual(b.js("document.querySelector('[data-count=templates]').textContent"), str(b.js("document.querySelectorAll('#homeList .use').length")), "the number beside Templates is the number of them")
            b.js("document.querySelector('#homeQuick button').click()")
            self.assertRegex(b.js("document.querySelector('#homeAll').textContent"), r"^All \d+ formats$")
        finally:
            b.size(1440, 900)

    def test_a_menu_opened_from_the_keyboard_takes_it_and_gives_it_back(self):
        b = self.b
        b.home()
        b.key("Tab")   # (the browser now knows that the keyboard is in use)
        b.js("document.querySelector('#projectGrid .pmore').focus()")
        b.key("Enter")
        b.wait("document.querySelector('.menu.floating')", "the menu")
        self.assertTrue(b.js("!!document.activeElement.closest('.menu.floating')"), "the keyboard did not go into the menu")
        first = b.js("document.activeElement.textContent")
        b.key("ArrowDown")
        self.assertNotEqual(first, b.js("document.activeElement.textContent"), "the arrow keys do not move between the entries")
        b.key("Escape")
        self.assertTrue(b.js("!document.querySelector('.menu.floating')"), "Esc leaves the menu open")
        self.assertTrue(b.js("document.activeElement.classList.contains('pmore')"), "the keyboard is not back on the button that opened the menu")

    def test_the_export_and_the_more_menu_take_the_keyboard_and_give_it_back(self):   # they are always in the page, and only shown
        b = self.b
        b.editor()
        b.key("Tab")
        for button, menu in (("exportBtn", "exportMenu"), ("moreTabBtn", "moreTabMenu")):
            with self.subTest(button):
                b.js("document.getElementById('%s').focus()" % button)
                b.key("Enter")
                self.assertTrue(b.js("document.getElementById('%s').contains(document.activeElement)" % menu), "the keyboard goes into the menu")
                first = b.js("document.activeElement.textContent")
                b.key("ArrowDown")
                self.assertNotEqual(first, b.js("document.activeElement.textContent"))
                b.key("Escape")
                self.assertEqual(b.js("[document.getElementById('%s').hidden, document.activeElement.id]" % menu), [True, button])
                b.js("document.getElementById('%s').click()" % button)   # with the mouse, Esc closes it too
                b.key("Escape")
                self.assertEqual(b.js("[document.getElementById('%s').hidden, document.activeElement.id]" % menu), [True, button])
        b.js("document.getElementById('exportBtn').click(); document.querySelector('#exportMenu [data-export=png]').focus(); document.querySelector('#exportMenu [data-export=png]').click()")
        b.wait("!document.getElementById('modal').hidden", "the dialog of an entry")
        b.key("Escape")
        self.assertEqual(b.js("[document.getElementById('modal').hidden, document.activeElement.id]"), [True, "exportBtn"], "a dialog that an entry opens gives the keyboard back to the button")

    def test_the_format_picker_opened_from_the_keyboard_takes_it(self):   # it lies before its button in the page
        b = self.b
        b.home()
        b.key("Tab")
        b.wait("document.querySelector('#homeGrid .hm-tile')", "the formats")
        b.js("document.getElementById('homeAll').focus()")
        b.key("Enter")
        self.assertTrue(b.js("!!document.activeElement.closest('#homeGrid .hm-tile')"))
        b.key("Escape")
        self.assertEqual(b.js("[document.getElementById('homeTpl').hidden, document.activeElement.id]"), [True, "homeAll"])

    def test_the_first_stop_of_the_keyboard_skips_the_bar_to_the_projects(self):
        b = self.b
        b.home()
        b.js("if (document.activeElement) document.activeElement.blur()")
        b.key("Tab")
        self.assertEqual(b.js("document.activeElement.id"), "skipLink", "the first Tab does not reach the skip link")
        b.key("Enter")
        self.assertTrue(b.js("document.activeElement.matches('#projectGrid .proof a.title')"), "the skip link does not lead to the first project")

    def test_the_rows_of_the_left_column_and_the_rail_take_tab_in_the_order_they_are_seen(self):
        b = self.b
        b.editor()
        self.assertEqual(b.js("[...document.querySelectorAll('#pageList .pl-item')].filter(e => e.tabIndex < 0).length"), 0, "a page row cannot be reached with Tab")
        b.js("document.querySelector('#leftTabs [data-tab=files]').click()")
        self.assertEqual(b.js("[...document.querySelectorAll('#fileTree .node')].filter(e => e.tabIndex < 0).length"), 0, "a file row cannot be reached with Tab")
        b.home()
        order = b.js("(() => { const bs = [...document.querySelectorAll('#topEnd > button')].filter(x => x.offsetWidth); const at = x => { const r = x.getBoundingClientRect(); return r.top * 10000 + r.left; };"
                     " return [bs.map(x => x.id), bs.slice().sort((x, y) => at(x) - at(y)).map(x => x.id)]; })()")
        self.assertEqual(order[0], order[1], "the buttons at the foot of the rail take the keyboard in another order than they stand in")


if __name__ == "__main__":
    unittest.main()
