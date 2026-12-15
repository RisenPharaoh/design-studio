"""Desktop launcher for Design Studio (run with pythonw, so no console window shows).

Starts the studio in the background if it is not running yet, then opens it in its own
app window (Microsoft Edge or Chrome in app mode; the default browser if neither is found).
Quit from the studio's Quit button.
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime.json"
LOG = ROOT / "studio.log"
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]


def settings_port():
    try:
        return int(json.loads((ROOT / "studio-settings.json").read_text(encoding="utf-8")).get("port") or 8765)
    except (OSError, ValueError):
        return 8765


def ping(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=1.5) as r:
            return json.loads(r.read().decode("utf-8")).get("app") == "design-studio"
    except Exception:  # noqa: BLE001
        return False


def running_port():
    ports = []
    try:
        ports.append(int(json.loads(RUNTIME.read_text(encoding="utf-8"))["port"]))
    except (OSError, ValueError, KeyError):
        pass
    ports.append(settings_port())
    for p in ports:
        if ping(p):
            return p
    return None


def start_server():
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    python = str(pyw if pyw.exists() else exe)
    log = open(LOG, "a", encoding="utf-8")
    log.write("\n--- started %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
    log.flush()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen([python, str(ROOT / "studio.py"), "--quiet"], cwd=str(ROOT), stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
    for _ in range(60):
        time.sleep(0.25)
        p = running_port()
        if p:
            return p
    return None


def open_window(url):
    for b in BROWSERS:
        if os.path.isfile(b):
            subprocess.Popen([b, "--app=" + url, "--window-size=1500,950"], close_fds=True)
            return
    webbrowser.open(url)


def main():
    port = running_port() or start_server()
    if not port:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "Design Studio did not start. See studio.log in\n" + str(ROOT),
                                         "Design Studio", 0x10)
        return
    if "--no-window" not in sys.argv:
        open_window("http://127.0.0.1:%d/" % port)


if __name__ == "__main__":
    main()
