"""What differs between Windows, a Mac and Linux, in one place: where Edge or Chrome is, how the studio shows a page to the person, how a
program gets a terminal window of its own, and what the system is called in a message. On Windows each of these does what it always did.
Standard library only; launch.pyw uses it too."""
import contextlib
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"
LINUX = not WINDOWS and not MAC
NAME = "Windows" if WINDOWS else "macOS" if MAC else "Linux"


# ---------------------------------------------------------------- Edge or Chrome

def _places():
    """Where Edge and Chrome are installed, the one to take first at the front. On Linux they are on the PATH."""
    if WINDOWS:
        return [
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        ]
    if MAC:
        return ["%s/%s.app/Contents/MacOS/%s" % (apps, name, name) for name in ("Google Chrome", "Microsoft Edge", "Chromium")
                for apps in ("/Applications", os.path.expanduser("~/Applications"))]
    return []


def _in_a_snap(program):
    """Whether this is the Chromium that Ubuntu installs as a "snap". That one is shut in: it has a temp folder of its own, so the pictures
    and PDFs it makes for the studio would never be found. Ubuntu's chromium-browser is a short script that starts it."""
    try:
        real = os.path.realpath(program)
        with open(real, "rb") as f:
            return os.path.basename(real) == "snap" or b"/snap/bin/" in f.read(4000)
    except OSError:
        return False


def find_browser(chosen=""):
    """The person's Edge or Chrome: the one they name themselves, else in the usual places, else on the PATH. None if there is none."""
    if chosen and Path(chosen).is_file():
        return chosen
    for p in _places():
        if os.path.isfile(p):
            return p
    for name in (("msedge", "chrome") if WINDOWS else
                 ("google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable", "chromium", "chromium-browser")):
        p = shutil.which(name)
        if p and (WINDOWS or not _in_a_snap(p)):
            return p
    return None


def show(browser, url, window=False):
    """Show a page of the studio to the person: in a window of its own, without tabs, or in a tab. The editor is made for Edge and Chrome, so
    on a Mac and on Linux a tab opens in one of them, though links may open in Safari or Firefox there. STUDIO_NO_WINDOWS (the tests): nothing
    is opened."""
    if os.environ.get("STUDIO_NO_WINDOWS"):
        return
    own = ["--app=" + url, "--window-size=1500,950"]
    if browser and MAC and ".app/" in browser:
        # The Mac starts it, not this program: else the person's browser would ask for the camera or the Downloads folder in Terminal's name
        app = browser[:browser.index(".app/") + 4]
        args = ["open", "-na", app, "--args"] + own if window else ["open", "-a", app, url]
    elif browser and (window or not WINDOWS):
        args = [browser] + (own if window else [url])
    else:
        webbrowser.open(url)
        return
    # A session of its own (Windows takes no notice of that): the browser stays when the terminal is closed that the studio runs in
    subprocess.Popen(args, close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


# ---------------------------------------------------------------- other programs

def in_a_terminal(args):
    """Run a program in a terminal window of its own, where the person can answer it: a sign-in. False if no terminal is found (Linux)."""
    if WINDOWS:
        subprocess.Popen(["cmd.exe", "/k"] + args, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return True
    line = shlex.join(args)
    if MAC:   # Terminal runs a .command file that is opened. To tell it by AppleScript what to run, a program first needs the person's leave
        handle, name = tempfile.mkstemp(prefix="design-studio-", suffix=".command")
        with open(handle, "w", encoding="utf-8") as f:
            f.write('#!/bin/sh\nrm -f "$0"\n%s\n' % line)
        os.chmod(name, 0o700)
        subprocess.Popen(["open", name])
        return True
    for terminal, runs in (("x-terminal-emulator", "-e"), ("gnome-terminal", "--"), ("konsole", "-e"), ("xfce4-terminal", "-x"), ("xterm", "-e")):
        if shutil.which(terminal):
            subprocess.Popen([terminal, runs, "sh", "-c", line + "; echo; echo 'You can close this window.'; read -r _"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return True
    return False


def words(command):
    """The program and its options in a command line that the person typed. On Windows a \\ is part of a path. Elsewhere it takes the meaning off
    the letter after it, and a ~ stands for the person's own folder."""
    if WINDOWS:
        return [w.strip('"') for w in shlex.split(command, posix=False)]
    return [os.path.expanduser(w) for w in shlex.split(command)]


# ---------------------------------------------------------------- files

def typed_path(text):
    """The path of a file as a person typed or pasted it. A Mac's Finder copies one with a space in it in quotes, Terminal shows it with a \\
    before the space, and a ~ stands for the person's own folder."""
    if WINDOWS or os.path.exists(text):
        return text
    try:
        one = words(text)
    except ValueError:   # half a pair of quotes: it belongs to the name
        one = []
    return one[0] if len(one) == 1 else os.path.expanduser(text)


def patiently(do):
    """What do() gives, tried again for a second: Windows refuses a file while somebody else is at it for a moment, such as a virus scanner, or
    another thread that puts a new one in its place. (Elsewhere a refusal doesn't pass by itself.)"""
    for i in range(20):
        try:
            return do()
        except PermissionError:
            if i == 19 or not WINDOWS:
                raise
            time.sleep(0.05)


def replace_file(tmp, dst):
    patiently(lambda: os.replace(tmp, dst))


@contextlib.contextmanager
def for_a_moment(prefix):
    """A folder to work in, gone afterwards. Windows refuses to delete it while somebody else has a file of it open, such as a virus scanner.
    That is tried again for a second, and never costs what was made in it: a finished export was an error before."""
    folder = tempfile.mkdtemp(prefix=prefix)
    try:
        yield folder
    finally:
        try:
            patiently(lambda: shutil.rmtree(folder))
        except OSError:
            pass


def own_folder():
    """A folder for what the studio's own browser keeps. The temp folder is the person's own on Windows and on a Mac. On Linux everybody on the
    computer shares it, so there it is the person's cache folder."""
    if WINDOWS or MAC:
        return Path(tempfile.gettempdir())
    return Path(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")) / "design-studio"


def as_compared(name):
    """A name as the system compares it with others: to Windows and to a Mac "Logo.svg" is "logo.svg", to Linux it isn't."""
    return name.lower() if WINDOWS or MAC else name


def passing(name):
    """Whether a file only passes through a project's folder: the studio's own while it writes one, and the note that a Mac's Finder leaves in
    each folder it has shown."""
    return name.endswith(".studio-tmp") or (MAC and name == ".DS_Store")
