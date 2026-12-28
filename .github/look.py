"""For a moment only: why does Chrome bring no page when it is opened as a person opens it on GitHub's Mac? Tried in several ways, each with what is
on the screen and where the browser stands, as notes on the run's page."""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from in_short import note  # noqa: E402

APP = "/Applications/Google Chrome.app"
EXE = APP + "/Contents/MacOS/Google Chrome"
asked = []


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        asked.append(self.path)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


def say(args, secs=60, data=None):
    try:
        r = subprocess.run(args, input=data, capture_output=True, text=True, errors="replace", timeout=secs)
        return (r.stdout + r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return "%s: %s" % (type(e).__name__, e)


def chromes():
    """The person's Chrome: the programs without a type, and not the ones that take pictures."""
    lines = [x.strip() for x in say(["ps", "-axo", "pid,etime,command"]).splitlines()]
    return [x[:260] for x in lines if len(x.split(None, 2)) == 3 and x.split(None, 2)[2].startswith((EXE, "open ")) and "--type=" not in x and "--headless" not in x]


WINDOWS = """import CoreGraphics
let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly], kCGNullWindowID) as? [[String: Any]] ?? []
for w in list { print(w["kCGWindowOwnerName"] ?? "", "|", w["kCGWindowName"] ?? "", "| layer", w["kCGWindowLayer"] ?? "", "|", (w["kCGWindowBounds"] as? [String: Any]).map { "\\($0["Width"] ?? 0) x \\($0["Height"] ?? 0)" } ?? "") }
"""


def screen():
    f = Path(tempfile.gettempdir()) / "look-windows"
    if not f.exists():
        f.with_suffix(".swift").write_text(WINDOWS, encoding="utf-8")
        said = say(["swiftc", str(f.with_suffix(".swift")), "-o", str(f)], 240)
        if not f.exists():
            return "swiftc: " + said[-500:]
    return say([str(f)], 30)


def stands(pid):
    """The first thread of a program: the names of the system's own functions it waits in."""
    text = say(["sudo", "-n", "sample", str(pid), "1", "-mayDie"], 60)
    first = text.split("Thread_")[1] if "Thread_" in text else text
    names = [re.sub(r"\s+", " ", x.strip(" +!:|")) for x in first.splitlines()]
    return "\n".join(x[:150] for x in names if x and "???" not in x)[-2600:]


def end():
    for line in chromes():
        subprocess.run(["kill", "-9", line.split()[0]], capture_output=True)
    time.sleep(2)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    home = Path.home() / "Library/Application Support/Google/Chrome"
    version = say(["defaults", "read", APP + "/Contents/Info", "CFBundleShortVersionString"])
    note("notice", "Before", "\n".join([say(["sw_vers"]), "Chrome " + str(version), "marks on the app: " + (say(["xattr", APP]) or "none"), "its folder: " + ", ".join(sorted(os.listdir(home)) if home.is_dir() else ["none"]),
                                         "keychains: " + say(["security", "list-keychains"]).replace("\n", " "), "login keychain: " + say(["security", "show-keychain-info"], 15), "windows:", screen()]))
    fresh = lambda: "--user-data-dir=" + tempfile.mkdtemp(prefix="look-")
    for n, (what, args) in enumerate((
            ("as the studio does it", lambda url: ["open", "-na", APP, "--args", "--app=" + url, "--window-size=1500,950"]),
            ("a tab, as the studio does it", lambda url: ["open", "-a", APP, url]),
            ("without the first start", lambda url: ["open", "-na", APP, "--args", "--no-first-run", "--app=" + url]),
            ("without the keychain", lambda url: ["open", "-na", APP, "--args", "--use-mock-keychain", "--app=" + url]),
            ("with a profile of its own", lambda url: ["open", "-na", APP, "--args", fresh(), "--no-first-run", "--app=" + url]),
            ("with a profile of its own, without the keychain", lambda url: ["open", "-na", APP, "--args", fresh(), "--no-first-run", "--use-mock-keychain", "--app=" + url]),
            ("the program itself", lambda url: [EXE, "--app=" + url]),
            ("the program itself, without the keychain", lambda url: [EXE, "--no-first-run", "--use-mock-keychain", "--app=" + url]))):
        url, began = "http://127.0.0.1:%d/way-%d" % (server.server_port, n), time.monotonic()
        subprocess.Popen(args(url), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        while "/way-%d" % n not in asked and time.monotonic() - began < 30:
            time.sleep(0.2)
        came = "/way-%d" % n in asked
        runs = chromes()
        said = "%s after %.1f s\nwhat runs:\n%s\nwindows:\n%s" % ("THE PAGE CAME" if came else "no page", time.monotonic() - began, "\n".join(runs), screen())
        main_one = [x.split()[0] for x in runs if x.split(None, 2)[2].startswith(EXE)]
        if not came and main_one:
            said += "\nwhere it stands:\n" + stands(main_one[-1])
        note("warning", "Way %d, %s" % (n, what), said)
        end()
    # a file for Terminal, and how long a picture takes
    f, began = Path(tempfile.mkdtemp(prefix="look-")) / "say.command", time.monotonic()
    f.write_text("#!/bin/sh\ncurl -s http://127.0.0.1:%d/terminal\n" % server.server_port, encoding="utf-8")
    f.chmod(0o755)
    subprocess.Popen(["open", str(f)])
    while "/terminal" not in asked and time.monotonic() - began < 120:
        time.sleep(0.2)
    note("notice", "Terminal", "%s after %.1f s\n%s" % ("it ran the file" if "/terminal" in asked else "nothing", time.monotonic() - began, screen()))
    lines = []
    for n in range(4):
        to, began = Path(tempfile.mkdtemp(prefix="look-")), time.monotonic()
        with open(to / "said", "w") as err:
            p = subprocess.Popen([EXE, "--headless=new", "--no-first-run", "--use-mock-keychain", "--disable-features=MacAppCodeSignClone", "--user-data-dir=" + str(to / "profile"), "--virtual-time-budget=2000",
                                  "--screenshot=" + str(to / "a.png"), "http://127.0.0.1:%d/picture" % server.server_port], stdin=subprocess.DEVNULL, stdout=err, stderr=err)
        there = 0
        while p.poll() is None and time.monotonic() - began < 40:
            there = there or ((to / "a.png").exists() and time.monotonic() - began)
            time.sleep(0.05)
        lines.append("picture %d: the file after %.1f s, the end %s" % (n, there or -1, "after %.1f s" % (time.monotonic() - began) if p.poll() is not None else "never: it was stopped"))
        p.kill()
        p.wait()
    note("notice", "Pictures", "\n".join(lines) + "\n" + (to / "said").read_text(errors="replace")[-1500:])
    server.shutdown()


if __name__ == "__main__":
    main()
