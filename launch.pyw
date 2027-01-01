"""Desktop launcher for Design Studio (run with pythonw, so no console window shows; with python3 on a Mac or on Linux).

Starts the studio in the background if it is not running yet, then opens it in its own
app window (Microsoft Edge or Chrome in app mode; the default browser if neither is found).
Quit from the studio's Quit button.
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import studio_system  # noqa: E402 - what differs between Windows, a Mac and Linux

RUNTIME = ROOT / ".runtime.json"
LOG = ROOT / "studio.log"


def settings_port():
    try:
        return int(json.loads((ROOT / "studio-settings.json").read_text(encoding="utf-8")).get("port") or 8765)
    except (OSError, ValueError):
        return 8765


def ping(port):
    try:
        direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # it is on this computer: a proxy that is set would look elsewhere
        with direct.open("http://127.0.0.1:%d/api/ping" % port, timeout=1.5) as r:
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
    try:
        log = open(LOG, "a", encoding="utf-8")
    except OSError:   # (main says it)
        return None
    log.write("\n--- started %s ---\n" % time.strftime("%Y-%m-%d %H:%M:%S"))
    log.flush()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen([python, str(ROOT / "studio.py"), "--quiet"], cwd=str(ROOT), stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True, start_new_session=True)   # it stays when a terminal is closed
    for _ in range(60):
        time.sleep(0.25)
        p = running_port()
        if p:
            return p
    return None


def main():
    port = running_port() or start_server()
    if not port:
        said = "Design Studio did not start. studio.log may say why. Can this folder be written?\n" + str(ROOT)
        if not studio_system.WINDOWS:
            sys.exit(said)
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, said, "Design Studio", 0x10)
        return
    print("Design Studio is running at http://127.0.0.1:%d/" % port)   # (seen where it is started in a terminal)
    if "--no-window" not in sys.argv:
        studio_system.show(studio_system.find_browser(), "http://127.0.0.1:%d/" % port, window=True)


if __name__ == "__main__":
    main()
