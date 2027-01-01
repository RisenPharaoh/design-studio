"""Render pages to PNG with the computer's own Edge (or Chrome) in headless mode.

Used for thumbnails (640 x 432) and for the pictures Claude is
shown before and after an AI edit. The page is loaded from the running studio, so it
renders as in the canvas (fonts, the page runtime, React from unpkg), without what a page
gets only there (PAGE_MAY in studio.py).
"""
import html
import json
import os
import queue
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time
import zlib
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

import studio_system
import studio_text

THUMB_W, THUMB_H = 640, 432
# Two renders may run at once; each needs its own browser profile, or the second one fails.
_slots = queue.Queue()
for _i in range(2):
    _slots.put(studio_system.own_folder() / ("design-studio-render-profile-%d" % _i))


def use_profiles(tag):
    """Render profiles named for one studio (its port), so two studios running at once never share one."""
    global _slots
    q = queue.Queue()
    for i in range(2):
        q.put(studio_system.own_folder() / ("design-studio-render-profile-%s-%d" % (tag, i)))
    _slots = q


_pending = {}
_pending_lock = threading.Lock()


def find_browser(settings):
    return studio_system.find_browser(settings.get("browser_path"))


class NoBrowser(RuntimeError):
    plain = True   # its words are for the person: studio.py shows them as they are

    def __init__(self):
        super().__init__("No Edge or Chrome was found on this computer. Install Google Chrome%s, then try again."
                         % (" or Chromium (but not as a snap or a Flatpak)" if studio_system.LINUX else ""))


def _browser(settings):
    browser = find_browser(settings)
    if not browser:
        raise NoBrowser()
    return browser


PAGES_AT = {}   # a studio's port -> what gives a project the listener its pages are pictured from (page_server in studio.py)


def page_url(port, project, rel, highlight=None, extra=""):
    """Where the headless browser finds a page: every picture, PDF and measurement gets its address here."""
    at = PAGES_AT[port](project).server_address[1] if port in PAGES_AT else port
    url = "http://127.0.0.1:%d/p/%s/%s?studio=1" % (at, quote(project), "/".join(quote(p) for p in rel.split("/")))
    if highlight:
        url += "&hl=" + quote(highlight)
    return url + extra


def kept_apart(url):
    """Start options for the headless browser. Edge signs a new profile in with the PC's Microsoft account by itself; sync
    would then copy the owner's history and saved passwords into the profile and add the pictured pages to that history.
    So no sync, and signed out. And the editor's own address, whatever name a page uses for it, leads to the listener the
    page itself comes from (see PAGE_MAY in studio.py): a picture named with the studio's full address shows, and nothing
    more can be had there. Edge shows a notice about that option, which takes 47 px from every page, so no notices either.
    A Mac's keychain and the keyring of a Linux desktop aren't asked for anything: that could open a window for a password. And on a Mac
    Chrome makes a copy of itself at each start, which stays on the disk when it is stopped: not here."""
    at = urlparse(url).port
    rules = ",".join("MAP *:%d 127.0.0.1:%d" % (port, at) for port in PAGES_AT if at)
    return ["--disable-sync", "--allow-browser-signin=false", "--disable-features=msImplicitSignin" + (",MacAppCodeSignClone" if studio_system.MAC else ""), "--disable-infobars"] + (
        [] if studio_system.WINDOWS else ["--use-mock-keychain"] if studio_system.MAC else ["--password-store=basic"]) + (
        ["--host-resolver-rules=" + rules] if rules else [])


def _unseen(strange=False):
    """Start options for a browser without a window. It does without the graphics card, too, but not on a Mac: there it would draw nothing in 3D then.
    On Linux a part of Chrome draws 3D then, SwiftShader, which Google calls unsafe for pages of strangers, because it makes machine code while it runs.
    A new Chrome uses it only if it is told to, older ones (156 still) do it unasked. So for the pictures that may be of a page nobody has opened yet
    (strange: those of Thumbs and of templates) it is turned off, and they show no 3D. The README says so under "What to trust"."""
    return ["--headless=new"] + ([] if studio_system.MAC else ["--disable-gpu"]) + (
        ["--disable-software-rasterizer" if strange else "--enable-unsafe-swiftshader"] if studio_system.LINUX else [])


_running, _ending = set(), threading.Event()   # the profiles that a browser is at work with; and whether the studio stops


def stop_all():
    """The studio stops, and its browsers with it. One that gets the Ctrl+C from the terminal in the middle of its work can hang for good, and hold
    on to its profile: after the next start every other PDF failed. (On Windows they end by themselves.)"""
    _ending.set()
    end = time.monotonic() + 5
    while _running and time.monotonic() < end:   # (one can be about to start)
        for profile in list(_running):
            _stop_browsers(profile)
        time.sleep(0.1)


def _browse(args, profile, timeout, made=None):
    """Run the picture browser and wait for its end: (what it printed, what it said). `made`: the file it makes, if it doesn't print a page.

    Outside Windows both go into files, and not through a pipe that is read to its end: a program that the browser started may hold that
    open. And on a Mac the browser itself can stay when its work is done, so one whose work has been there for two seconds is stopped."""
    if studio_system.WINDOWS:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                              encoding="utf-8", errors="replace")
        return proc.stdout or "", proc.stderr or ""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        def there(f):   # read in place: the browser goes on writing where it is
            return os.pread(f.fileno(), os.fstat(f.fileno()).st_size, 0).decode("utf-8", "replace")

        def let_go():
            before, since = 0, 0
            while not over.wait(1):
                try:
                    size = made.stat().st_size if made else os.fstat(out.fileno()).st_size
                except OSError:
                    size = 0
                if not size or size != before:
                    before, since = size, time.monotonic()
                elif time.monotonic() - since >= 2:
                    return _stop_browsers(profile)
        over = threading.Event()
        watch = threading.Thread(target=let_go, daemon=True)
        watch.start()
        _running.add(profile)
        try:
            if _ending.is_set():
                raise RuntimeError("The studio is stopping.")
            code = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=out, stderr=err, timeout=timeout).returncode
        finally:
            _running.discard(profile)
            over.set()
            watch.join()   # or it could stop the next browser on this profile
        # Chrome's own start script on Linux passes on what the browser prints, and may be a moment behind it
        end = time.monotonic() + 3
        while not made and not code and time.monotonic() < end and not there(out).rstrip().endswith("</html>"):
            time.sleep(0.05)
        return there(out), there(err)


_reports = {}   # token -> what a page sent back (host-shim.js ?report=), or None while a dump waits for it
_reports_cv = threading.Condition()
MAX_REPORT = 8 * 1024 * 1024


def take_report(token, name, content):
    """A page's report for a dump that waits for it (POST /api/report). Only tokens a dump made are taken."""
    if not isinstance(name, str) or not re.match(r"^studio-[a-z]+$", name) or not isinstance(content, str) or len(content) > MAX_REPORT:
        return False
    with _reports_cv:
        if token not in _reports or _reports[token] is not None:
            return False
        _reports[token] = (name, content)
        _reports_cv.notify_all()
    return True


WINDOW = (1600, 1200)   # px: that of dump_dom, its own frame included
FRAME = (24, 92) if studio_system.WINDOWS else (0, 87)   # px of a window that its own frame takes


def dump_dom(settings, url, timeout=60, size=WINDOW):
    """The page's DOM after it has rendered (headless browser). size: that of the window, without scroll bars, as render() has it.

    When the dump comes back empty (Edge's stdout never reaches a studio started from Git Bash), the page is opened
    once more with ?report=<token>, it sends what it reports (its measure, its PowerPoint text) to the studio, and the
    answer is a page holding that report, which is what the callers look for."""
    browser = _browser(settings)
    profile = _slots.get()
    try:
        dom, _ = _browse([browser, *_unseen(), "--no-first-run", "--no-default-browser-check",
                          "--disable-extensions", *kept_apart(url), "--user-data-dir=" + str(profile), *([] if size is WINDOW else ["--hide-scrollbars"]),
                          "--window-size=%d,%d" % size, "--virtual-time-budget=9000", "--dump-dom", url], profile, timeout)
    finally:
        _slots.put(profile)
    if dom.strip() or not re.search(r"[?&](measure|pptx)=1", url):
        return dom
    token = os.urandom(8).hex()
    with _reports_cv:
        _reports[token] = None
    folder = Path(tempfile.mkdtemp(prefix="design-studio-report-"))   # nobody else on this computer may look into it: its picture is one of the page
    shot = folder / "page.png"
    try:
        try:
            render(settings, url + "&report=" + token, shot, *size, budget_ms=9000, timeout=timeout)
        except Exception:  # noqa: BLE001 - the page may have reported though the picture failed
            pass
        with _reports_cv:
            _reports_cv.wait_for(lambda: _reports.get(token) is not None, timeout=5)
            got = _reports.get(token)
    finally:
        with _reports_cv:
            _reports.pop(token, None)
        shutil.rmtree(folder, ignore_errors=True)
    if not got:
        return dom
    return '<html><head><meta name="%s" content="%s"></head></html>' % (got[0], html.escape(got[1], quote=True))


def measure(settings, port, project, rel):
    """Pages (size, overflow) and every headline hook measured in the render, or None. "refused" lists what the page asked
    the studio for and gets only in the editor."""
    since = time.monotonic()
    dom = dump_dom(settings, page_url(port, project, rel, extra="&measure=1"))
    m = re.search(r'<meta name="studio-measure" content="([^"]*)"', dom)
    if not m:
        return None
    try:
        info = json.loads(html.unescape(m.group(1)))
    except ValueError:
        return None
    if port in PAGES_AT:
        mine = ("/p/%s/%s" % (project, rel)).lower()   # not what another page asked, pictured at the same moment
        info["refused"] = sorted({asked for when, page, asked in list(PAGES_AT[port](project).refused)
                                  if when >= since and (page.lower() == mine or not page.lower().endswith((".html", ".htm")))})
    return info


PAPERS = {(612, 792): "Letter, 8.5 × 11 in", (816, 1056): "Letter, 8.5 × 11 in", (360, 504): "5 × 7 in",
          (288, 432): "4 × 6 in", (288, 792): "4 × 11 in", (432, 288): "6 × 4 in", (504, 360): "7 × 5 in",
          (1056, 816): "Letter landscape, 11 × 8.5 in", (180, 288): "2.5 × 4 in", (660, 840): "22 × 28 in poster",
          # the screen kinds (studio_kinds.py)
          (1920, 1080): "slide, 16:9", (1280, 720): "stage, 16:9", (390, 844): "phone screen", (1440, 900): "desktop screen",
          (1440, 1024): "desktop screen", (1600, 1000): "board", (1280, 800): "board",
          (1080, 1080): "square social post", (1080, 1350): "portrait social post", (1080, 1920): "social story",
          (1200, 630): "link-share image", (900, 1200): "watercolor sheet, 3:4"}
LETTER_HEIGHT = {612: 792, 816: 1056}   # page width (72 or 96 px per inch) -> its Letter height


def paper_of(w, h):
    """(name of the paper the page is, or None; px a Letter-width page runs past 11 in, or 0)."""
    w, h = int(round(w)), int(round(h))
    over = h - LETTER_HEIGHT[w] if w in LETTER_HEIGHT and h > LETTER_HEIGHT[w] + 1 else 0
    return PAPERS.get((w, h)), over


def describe_measure(info):
    """Plain-language findings from measure(), for Claude's check step and the Check tab."""
    if not info:
        return ""
    lines = []
    for i, pg in enumerate(info.get("pages") or [], 1):
        over = pg.get("scrollH", 0) - pg.get("h", 0)
        paper, past = paper_of(pg["w"], pg["h"])
        line = "Page %d is %d × %d px%s." % (i, pg["w"], pg["h"], " (%s)" % paper if paper else "")
        if over > 1:
            line += " Its content overflows by %d px." % over
        if past:
            line += (" Problem: it is taller than Letter (8.5 × 11 in) by %d px, so it would print on more than one sheet;"
                     " make it fit, or continue onto another Letter page." % past)
        lines.append(line)
    for hk in info.get("hooks") or []:
        bits = ["Hook for \"%s\" (%s, %spx):" % (hk["headline"], hk["font"], hk["size"]),
                "top %s vs cap line %s," % (hk["hookTop"], hk["capLine"]),
                "bottom %s vs baseline %s," % (hk["hookBottom"], hk["baseline"]),
                "width %s vs target %s (initial's advance %s ÷ 3)," % (hk["hookWidth"], hk["widthTarget"], hk["advance"]),
                "gap to the headline %s vs the brand minimum %s (one initial's advance)." % (hk["gap"], hk["advance"])]
        problems = []
        if abs(hk["hookTop"] - hk["capLine"]) > 0.6:
            problems.append("top is off the cap line")
        if abs(hk["hookBottom"] - hk["baseline"]) > 0.6:
            problems.append("bottom is off the baseline")
        if abs(hk["hookWidth"] - hk["widthTarget"]) > 0.3:
            problems.append("width is off target")
        if hk["gap"] + 0.5 < hk["advance"]:
            problems.append("gap is below the minimum")
        bits.append("Problems: " + ", ".join(problems) + "." if problems else "All within tolerance.")
        lines.append(" ".join(bits))
    lines.extend(str(c) for c in (info.get("checks") or []))   # what the page's kind must get right (host-shim.js)
    # What the page gets only in the editor (PAGE_MAY in studio.py), and the errors that only repeat it
    refused = info.get("refused") or []
    others = [a[3:].partition("/") for a in refused if a.startswith("/p/")]
    asked = [a for a in refused if not a.startswith("/p/")]
    if others:
        lines.append("Problem: the page uses files of another project: %s. They show in the editor, but not in pictures and exports."
                     " Put them in this project and name them relative to the page."
                     % ", ".join("%s (in %s)" % (rel, name) for name, _, rel in others[:8]))
    if asked:
        lines.append("The page asks the studio for %s, which a page gets only in the editor. So it may look different in pictures and"
                     " exports, and an error it reports may come from that. That is no fault of the page." % ", ".join(asked[:8]))
    ends = tuple("could not load " + a for a in [rel for _, _, rel in others] + asked)
    errors = [e for e in map(str, info.get("errors") or []) if "while its picture is taken" not in e and not unquote(e).endswith(ends)]
    if errors:
        lines.append("Problem: the page reported %d error(s) while it loaded: %s. Fix the ones your work caused."
                     % (len(errors), "; ".join(errors[:8])))
    return "\n".join(lines)


def pptx_capture(settings, port, project, rel, out_dir, fonts="brand"):
    """For the editable PowerPoint: each page's text blocks and plain images (host-shim.js, ?pptx=1), and a picture of
    the page without them (?pptxbg=1). fonts "web" lays the page out in Arial and Georgia first. Returns
    [{"png", "w", "h", "texts", "images"}]."""
    extra = "&pptxfont=web" if fonts == "web" else ""

    def read(size=WINDOW):
        dom = dump_dom(settings, page_url(port, project, rel, extra="&pptx=1&picture=1" + extra), size=size)
        m = re.search(r'<meta name="studio-pptx" content="([^"]*)"', dom)
        if not m:
            raise RuntimeError("the page did not report its text for PowerPoint")
        return json.loads(html.unescape(m.group(1)))
    info = read()
    if not info.get("pages"):   # a design without pages: its top is the slide, as in page_images, and its text is read in a window of that size
        extra += "&whole=%d,%d" % NO_PAGES
        frame = WINDOW[0] - info["window"], WINDOW[1] - info["height"]   # not from outerWidth: on a busy PC that is 0 for a while
        info = dict(read((NO_PAGES[0] + frame[0], NO_PAGES[1] + frame[1])), window=0)
    pages = info.get("pages") or []
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for i, pg in enumerate(pages):
        png = out_dir / ("bg-%02d.png" % (i + 1))
        render(settings, page_url(port, project, rel, extra="&only=%d&wide=%d&own=%s&picture=1&pptxbg=1%s" % (i, pg["w"], pg.get("own") or "", extra)),
               png, pg["w"], pg["h"], scale=2.0, window=info.get("window") or 0)
        pg["png"] = png
    return pages


def print_pdf(settings, port, project, rel, out, timeout=90, size=None):
    """The page printed to PDF by the computer's Edge or Chrome, with its own print styles and paper (no header or footer). size: of its
    preview. Its sheets are measured in a window as wide as the one in the editor; without that, Edge took the size of the window it had had last."""
    browser = _browser(settings)
    out, url = Path(out), page_url(port, project, rel, extra="&print=1")
    wide, high = size or (1200, 800)
    made = lambda: out.exists() and out.stat().st_size >= 200
    profile = _slots.get()
    try:
        for _ in range(2):
            _browse([browser, *_unseen(), "--no-first-run", "--no-default-browser-check",
                     "--disable-extensions", *kept_apart(url), "--user-data-dir=" + str(profile), "--virtual-time-budget=9000",
                     "--window-size=%d,%d" % (wide + FRAME[0], high + FRAME[1]), "--no-pdf-header-footer", "--print-to-pdf=" + str(out), url], profile, timeout, made=out)
            if not made():
                _wait_for_picture(out, time.monotonic() + (15 if studio_system.WINDOWS else 1))
            if made():
                break
            _stop_browsers(profile)   # one that hangs there from before takes the work, and does nothing: without it, once more
    finally:
        _slots.put(profile)
    if not made():
        raise RuntimeError("The browser made no PDF.")
    # The page came from a listener that is gone after the next start: its links to the project's files lead to the studio
    # instead. A PDF lists where each of its parts begins, so blanks keep every part in its place.
    old, new = (b"/URI (http://127.0.0.1:%d/" % urlparse(url).port, b"/URI (http://127.0.0.1:%d/" % port)
    if len(new) <= len(old):
        out.write_bytes(out.read_bytes().replace(old, new.replace(b" ", b" " * (1 + len(old) - len(new)))))
    return out


def element_image(settings, port, project, rel, css, w, h, out, scale=2.0, own="", window=0):
    """One element of the page, alone, at its own size (host-shim.js ?el=). own, window: its exact size and its paddings in the editor,
    and how wide the editor's window is."""
    w, h, window = (max(1, min(8000, int(round(float(n))))) for n in (w, h, window))
    return render(settings, page_url(port, project, rel, extra="&picture=1&el=%s&wide=%d&own=%s" % (quote(css), w, quote(own))), out, w, h, scale=scale, window=window)


NO_PAGES = (1200, 1600)   # px: of a design without pages, the top of this size is its page


def page_images(settings, port, project, rel, out_dir, scale=2.0):
    """One PNG per page of the document, each at its own size. Returns [(path, w, h)]."""
    info = measure(settings, port, project, rel) or {}
    pages, window = info.get("pages") or [], info.get("window") or 0
    out = []
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not pages:
        pages, window = [dict(zip("wh", NO_PAGES))], 0
    for i, pg in enumerate(pages):
        png = out_dir / ("page-%02d.png" % (i + 1))
        render(settings, page_url(port, project, rel, extra="&only=%d&wide=%d&own=%s&picture=1" % (i, pg["w"], pg.get("own") or "")),
               png, pg["w"], pg["h"], scale=scale, window=window)
        out.append((png, pg["w"], pg["h"]))
    return out


def preview_size(text):
    """The page's own preview size: <meta name="studio-preview" content="2000x1160"> in a plain page, or $preview in
    a component's data-props."""
    mm = re.search(r"""<meta\s+name=["']studio-preview["']\s+content=["'](\d{2,5})\s*[x×]\s*(\d{2,5})["']""", text, re.I)
    if mm:
        return int(mm.group(1)), int(mm.group(2))
    m = re.search(r"""data-props=(["'])(.*?)\1""", text, re.S)
    if m:
        try:
            pv = json.loads(html.unescape(m.group(2))).get("$preview") or {}
            if pv.get("width") and pv.get("height"):
                return int(pv["width"]), int(pv["height"])
        except (ValueError, TypeError):
            pass
    return None


LOWEST = 120   # px: the window's own frame takes 92, and Edge hangs when that leaves nothing for the page. So a low picture is cut from a higher one
# px of a whole picture. Edge draws into 512 MB, and a page that changes just before its picture is in there twice. Of a page of 8,000 px at
# three times its size (86 million px) the foot was missing in 8 pictures of 20, so one that is larger than this gets more room
LARGE = 4e7
NARROW = 500   # px: on Windows the browser lays a page out no narrower than 492, whatever window is asked for: the right of a phone screen (390) was cut off
NARROWEST = 50   # px: the studio asks for no window narrower than this, so a narrow picture (an icon's) is cut from a wider one


def _crop(png, cols, rows):
    """Cut a PNG after its first columns and rows. A pixel is stored as itself or as what differs from the ones to its left and in the
    row above, so what stays needs no change."""
    data = png.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or len(data) < 33:   # not a picture that can be cut: leave it as it came
        return
    w, h, bits, colour, _, _, interlaced = struct.unpack(">IIBBBBB", data[16:29])
    cols, rows = min(cols, w) if bits == 8 else w, min(rows, h)
    if (cols, rows) == (w, h) or interlaced or colour not in (0, 2, 4, 6):
        return
    packed, chunks, at = [], [], 8
    while at < len(data):
        n, kind = struct.unpack(">I4s", data[at:at + 8])
        if kind == b"IDAT":
            packed.append((at + 8, at + 8 + n))
        elif kind != b"IEND":
            chunks.append((kind, data[at + 8:at + 8 + n]))
        at += 12 + n
    chunks[0] = (b"IHDR", struct.pack(">II", cols, rows) + chunks[0][1][8:])
    long = lambda n: 1 + (n * bits * {0: 1, 2: 3, 4: 2, 6: 4}[colour] + 7) // 8   # the bytes of a row of n pixels
    # row by row: a page of 8,000 px at three times its size is 450 MB once it is unpacked
    unpack, pack, rest, out, done = zlib.decompressobj(), zlib.compressobj(), b"", [], 0
    for piece in (data[i:min(i + (1 << 14), end)] for start, end in packed for i in range(start, end, 1 << 14)):
        rest += unpack.decompress(piece)
        whole = min(len(rest) // long(w), rows - done)
        out += [pack.compress(rest[y * long(w):y * long(w) + long(cols)]) for y in range(whole)]
        rest, done = rest[whole * long(w):], done + whole
        if done == rows:
            break
    if done < rows:   # it ends too early: leave it as it came
        return
    chunks += [(b"IDAT", b"".join(out) + pack.flush()), (b"IEND", b"")]
    png.write_bytes(data[:8] + b"".join(struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d)) for k, d in chunks))


def _wait_for_picture(tmp, deadline):
    """Edge's launcher can hand the work to another process and return at once (it does while an Edge update waits
    to be applied), so the picture may land a moment after it returns: wait until the file is there and has stopped
    growing, or the time is up, or its folder is gone (its project was renamed or deleted): then no picture will come."""
    last = -1
    while time.monotonic() < deadline and tmp.parent.is_dir():
        size = tmp.stat().st_size if tmp.exists() else -1
        if size > 0 and size == last:
            return
        last = size
        time.sleep(0.25)


def _stop_browsers(profile):
    """Stop any headless browser still running on this render profile. A render that times out ends Edge's launcher
    but not the browser it started, which keeps loading the page (and the next render on the profile would hand its
    page to that stuck browser and make no picture)."""
    try:
        if os.name == "nt":
            ps = ("$p = [regex]::Escape('%s') + '([\"\\s]|$)'; Get-CimInstance Win32_Process | Where-Object {"
                  " $_.Name -in 'msedge.exe','chrome.exe' -and $_.CommandLine -match $p } | ForEach-Object {"
                  " Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }") % str(profile).replace("'", "''")
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                           timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            mine = "user-data-dir=%s( |$)" % re.sub(r"([][\\.*+?^$(){}|])", r"\\\1", str(profile))
            subprocess.run(["pkill", "-9", "-f", mine], capture_output=True, timeout=10)
            # What says that the profile is in use stays behind. A Mac's name can change with its network, and then the next browser would take
            # the profile for one that is in use on another computer
            for left in ("SingletonLock", "SingletonSocket", "SingletonCookie"):
                (Path(profile) / left).unlink(missing_ok=True)
    except Exception:  # noqa: BLE001 - tidying up must never cost the render its answer
        pass


def render(settings, url, out, width, height, scale=1.0, budget_ms=8000, timeout=60, window=0, strange=False):
    """Screenshot the viewport (width x height CSS px) at the given scale to `out` (PNG).

    window: how wide the browser's window is, if that is more. A page can go by it (a padding in %, type in vw, other rules for a
    narrow window), so a part of a page is pictured in a window as wide as the one it was measured in, and the picture is cut.

    The browser plays the page for budget_ms of virtual time, then takes the picture. Just before that the window loses its frame, and
    what a page or its host-shim.js changes then has to be drawn first: without --run-all-compositor-stages-before-draw a part of a
    picture was missing now and then (3 of 10 pictures of one wide, low card). A page can stall that mode
    (some heavy 3D pages never finish loading in it, though they draw at once in real time): when no picture comes,
    the stuck browser is stopped and the page is pictured once more in real time, as soon as it has loaded, or after 12 seconds if a
    file of it never comes. The browser's start counts too: with 3 seconds, a busy PC pictured its empty window."""
    browser = _browser(settings)
    out = Path(out).resolve()   # the browser saves a relative path against its own folder, not ours
    out.parent.mkdir(parents=True, exist_ok=True)
    width, height = int(width), int(height)
    across, down = max(NARROWEST, width, int(window)), max(LOWEST, height)
    if across < NARROW and re.search(r"[?&](picture=1|still=)", url) and not re.search(r"[?&](only|el)=", url):   # (one page or one element alone keeps the size it is told)
        url += "&narrow=%d,%d" % (across, down)   # (route_get in studio.py puts it in a frame)
    tmp = out.with_name(out.stem + "." + os.urandom(3).hex() + ".render-tmp.png")   # two renders of one page never share it
    profile = _slots.get()
    once = None   # the real-time attempt's own profile: the stopped browser may have left the slot's profile locked
    said = ""
    try:
        for attempt in (1, 2):
            if attempt == 1:
                prof, timing = profile, ["--virtual-time-budget=%d" % budget_ms, "--run-all-compositor-stages-before-draw"]
            else:
                once = Path(tempfile.mkdtemp(prefix="design-studio-render-once-"))
                prof, timing = once, ["--timeout=%d" % max(12000, int(budget_ms))]
            args = [browser, *_unseen(strange), "--hide-scrollbars", "--no-first-run",
                    "--no-default-browser-check", "--disable-extensions", *kept_apart(url), "--mute-audio", "--user-data-dir=" + str(prof),
                    "--window-size=%d,%d" % (across, down), *timing]
            if abs(scale - 1.0) > 0.001 or not studio_system.WINDOWS:   # said in any case where a screen may have two dots to a px, as a Mac's does
                args.append("--force-device-scale-factor=%.4f" % scale)
            if across * down * scale * scale > LARGE:
                args.append("--force-gpu-mem-available-mb=2048")
            started = time.monotonic()
            # the real-time try takes its picture a moment after the page has loaded (or has had its time), so &now=1 has host-shim.js
            # put the page or the element alone at once, instead of after the time it gives a page to settle
            shown = url if attempt == 1 else url + ("&" if "?" in url else "?") + "now=1"
            try:
                printed, said = _browse(args + ["--screenshot=" + str(tmp), shown], prof, timeout, made=tmp)
                said = (said or printed)[-300:]
            except subprocess.TimeoutExpired:
                said = "it did not finish in %d s" % timeout
            _wait_for_picture(tmp, started + timeout if studio_system.WINDOWS else time.monotonic() + 1)   # elsewhere nothing comes once the browser is gone
            if tmp.exists() and tmp.stat().st_size > 0:
                break
            _stop_browsers(prof)
            if not tmp.parent.is_dir():   # the project was renamed or deleted meanwhile: a second try has nowhere to put its picture either
                break
    finally:
        _slots.put(profile)
        if once is not None:
            _stop_browsers(once)
            shutil.rmtree(once, ignore_errors=True)
    if not tmp.exists():
        if not tmp.parent.is_dir():
            raise RuntimeError("The picture's folder is gone: its project was renamed or deleted while the picture was made.")
        raise RuntimeError("The browser made no picture: " + said)
    if (across, down) != (width, height):
        _crop(tmp, max(1, round(width * scale)), max(1, round(height * scale)))
    studio_system.replace_file(tmp, out)
    return out


def page_shot(settings, port, project_root, project, rel, out, highlight=None, scale=1.0):
    """The whole page at its preview size (or 1200 wide), as Claude is shown it. scale < 1 makes a smaller picture
    (the owner's own model is shown pages at half size: a picture costs it reading time)."""
    text = studio_text.read(Path(project_root) / rel)
    size = preview_size(text) or (1200, 1600)
    w, h = size[0], min(max(size[1], 600), 4000)
    deck = re.search(r"<deck-stage\b[^>]*>(.*?)</deck-stage>", text, re.S | re.I)
    if deck:
        # a deck pictures as every slide stacked (the list layout), at half size so that a long deck still fits
        n = max(1, len(re.findall(r"<section\b", deck.group(1), re.I)))
        dw = int((re.search(r'\bwidth="(\d+)"', deck.group(0)) or [0, 1920])[1])
        dh = int((re.search(r'\bheight="(\d+)"', deck.group(0)) or [0, 1080])[1])
        w, h = dw + 80, min(80 + n * (dh + 40), 12000)
        return render(settings, page_url(port, project, rel, highlight, extra="&picture=1"), out, w, h, scale=0.5 * scale)
    return render(settings, page_url(port, project, rel, highlight, extra="&picture=1"), out, w, h, **({"scale": scale} if scale != 1.0 else {}))


def anim_times(text):
    """For an anim-stage animation: [(playback second, what it is)] to picture: the middle of each scene, just after
    each scene change (where jumps show), and the last frame. None when the page has no scene list.
    A 3D animation (a three.js scene on a timeline) names its own moments instead:
    <meta name="studio-moments" content="0.30 wind-up; 0.90 slash; 1.60 impact"> (seconds and what it is), pictured
    with ?still=<seconds>, which its timeline honours."""
    mm = re.search(r'<meta\s+name="studio-moments"\s+content="([^"]*)"', text)
    if mm:
        out = []
        for part in mm.group(1).split(";"):
            m = re.match(r"\s*(\d+(?:\.\d+)?)\s*(.*)", part)
            if m:
                out.append((round(float(m.group(1)), 2), m.group(2).strip() or "a moment"))
        return out[:9] or None
    sm = re.search(r"window\.OM_SCENES\s*=\s*'([^']*)'", text)
    if not sm:
        return None
    try:
        scenes = [s for s in json.loads(sm.group(1)) if s.get("name") and float(s.get("dur", 0)) > 0]
    except (ValueError, TypeError, AttributeError):
        return None
    durs = {}
    pm = re.search(r"window\.OM_PLAYBACK\s*=\s*'([^']*)'", text)
    if pm:
        try:
            durs = json.loads(pm.group(1)).get("durs") or {}
        except (ValueError, AttributeError):
            durs = {}
    out, t = [], 0.0
    for i, s in enumerate(scenes):
        d = float(durs.get(s["name"]) or s["dur"])
        if i and len(scenes) <= 4:
            out.append((t + 0.15, "just after the cut into %s" % s["name"]))
        out.append((t + d / 2, "middle of %s" % s["name"]))
        t += d
    out.append((max(0.0, t - 0.04), "last frame"))
    return [(round(x, 2), what) for x, what in out[:9]]


def anim_stills(settings, port, project_root, project, rel, prefix):
    """Pictures of an animation at the moments anim_times() picks: [(path, second, what)], or []."""
    text = studio_text.read(Path(project_root) / rel)
    times = anim_times(text)
    if not times:
        return []
    w, h = preview_size(text) or (1344, 784)
    out = []
    for i, (t, what) in enumerate(times, 1):
        png = Path(str(prefix) + "-%02d-%.2fs.png" % (i, t))
        # a still needs little play time; a heavy 3D scene may still miss one: keep the moments that came out
        try:
            render(settings, page_url(port, project, rel, extra="&still=%.2f" % t), png, w, h, budget_ms=5000, timeout=90)
        except Exception:  # noqa: BLE001 - one missed moment must not cost the whole filmstrip
            if len(times) > 1:
                continue
            raise
        out.append((png, t, what))
    if not out and times:
        raise RuntimeError("no moment of the animation could be pictured")
    return out


def thumb_path(project_root, rel):
    return Path(project_root) / ".studio" / "thumbs" / (rel + ".png")


def thumbnail(settings, port, project_root, project, rel, strange=False):
    text = studio_text.read(Path(project_root) / rel)
    w = (preview_size(text) or (1200, 0))[0]
    scale = THUMB_W / float(w)
    out = thumb_path(project_root, rel)
    render(settings, page_url(port, project, rel, extra="&picture=1"), out, w, round(THUMB_H / scale), scale=scale, strange=strange)
    return out


def version_thumb(settings, port, text, project, rel, vid, out, width=320):
    """A small picture of an earlier version of a page (History), from the version's own text served in place
    (/p/...?v=<id>), at the page's preview width scaled to `width` px."""
    w = (preview_size(text) or (1200, 0))[0]
    scale = width / float(w)
    return render(settings, page_url(port, project, rel, extra="&picture=1&v=" + quote(vid)), out, w,
                  round(width * THUMB_H / THUMB_W / scale), scale=scale)


def thumbnail_later(settings, port, project_root, project, rel, delay=2.5, strange=False):
    """Debounced background thumbnail: many saves in a row make one picture."""
    key = (str(project_root), rel)
    stamp = time.time()
    with _pending_lock:
        _pending[key] = stamp

    def run():
        time.sleep(delay)
        with _pending_lock:
            if _pending.get(key) != stamp:
                return
            _pending.pop(key, None)
        try:
            thumbnail(settings, port, project_root, project, rel, strange)
        except Exception:  # noqa: BLE001 - a thumbnail is never worth an error
            pass
    threading.Thread(target=run, daemon=True).start()


_batch = {}


def thumbnails_all(settings, port, project_root, project, pages):
    _browser(settings)   # without one it is said at once, and not that all of them failed
    state = {"total": len(pages), "done": 0, "failed": 0, "running": True}
    _batch[project] = state

    def run():
        for rel in pages:
            try:
                thumbnail(settings, port, project_root, project, rel, strange=True)
                state["done"] += 1
            except Exception:  # noqa: BLE001
                state["failed"] += 1
        state["running"] = False
    threading.Thread(target=run, daemon=True).start()
    return state


def batch_status(project):
    return _batch.get(project) or {"running": False, "total": 0, "done": 0, "failed": 0}
