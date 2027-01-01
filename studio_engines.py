"""The other AI engines Design Studio can use for a project's chat, beside Claude Code (studio_ai.py):

  codex    OpenAI's Codex CLI headless (`codex exec`) in the project folder, driven the way Claude Code is: briefed as
           the project's design assistant, continuing the chat's own Codex conversation, shown the page before and after
           and checked. Needs the Codex program on this PC, signed in once (`codex login`).
  own-llm  The owner's own model, reached over HTTP (an OpenAI-compatible server such as LM Studio, vLLM or llama.cpp,
           or Ollama) or through a local command. It cannot use tools: like the Claude API engine it is sent the
           message, the open page and the rules, and answers with its reply and any file edits as JSON.

The engine is chosen in the home page's Settings tab and kept in studio-settings.json ("engine"). An own LLM's key is
typed by the owner in that tab and kept in studio-secrets.json beside the settings (not in git), sealed with Windows'
DPAPI for this Windows user; it is never sent back to the browser. A sandbox studio (--projects) keeps it in memory only.
On a Mac and on Linux it isn't sealed: the key is in that file as it is, and only this user may read the file.
"""
import base64
import ipaddress
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener

import studio_system

ROOT = Path(__file__).resolve().parent
SECRETS_FILE = ROOT / "studio-secrets.json"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
NAMES = {"claude-code": "Claude Code", "codex": "Codex", "own-llm": "My own LLM", "api": "Claude API", "queue": "Request queue"}
LLM_KINDS = ("openai", "ollama", "command")
LLM_DEFAULTS = {"kind": "openai", "url": "", "model": "", "command": "", "context": 32768, "name": "", "start": "",
                "tools": True, "images": True, "max_steps": 40}
# Python asks through the proxy that is set on the computer, also for an address on the computer itself, unless that is named as an exception. The
# proxy got the key and the chat then, and the model nothing
DIRECT = build_opener(ProxyHandler({}))
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")   # the own-LLM engine talks to nothing else
CODEX_INSTALL = ("Codex is OpenAI's coding agent. Install the Codex app from the Microsoft Store (it carries the Codex"
                 " program Design Studio drives), or the Codex CLI: Node.js, then `npm install -g @openai/codex` in"
                 " PowerShell. Then sign in once and press Check again. If it is installed somewhere Design Studio does"
                 " not look, give the path of codex.exe below.") if studio_system.WINDOWS else (
                 "Codex is OpenAI's coding agent. Install the Codex CLI: Node.js, then `npm install -g @openai/codex` in a"
                 " terminal" + (", or the Codex app for the Mac" if studio_system.MAC else "") + ". Then sign in once and press Check"
                 " again. If it is installed somewhere Design Studio does not look, give the path of codex below.")
CODEX_PACKAGES = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages"
_appx_cache = {"time": 0, "value": None}


# ---------------------------------------------------------------- secrets (an own LLM's key)

_mem_secrets = {}
_secrets_lock = threading.Lock()


def _dpapi(data, protect):
    """Seal or open bytes with Windows' DPAPI: only this Windows user on this PC can open them."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    inp = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inp), None, None, None, None, 0x1, ctypes.byref(out)):   # 0x1: never show a prompt
        raise OSError("Windows could not %s the key" % ("seal" if protect else "open"))
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def _seal(text):
    raw = text.encode("utf-8")
    if studio_system.WINDOWS:
        return {"dpapi": base64.b64encode(_dpapi(raw, True)).decode("ascii")}
    return {"plain": base64.b64encode(raw).decode("ascii")}   # base64 hides nothing: what keeps it is that nobody else may read the file


def _open(entry):
    if entry.get("dpapi"):
        if not studio_system.WINDOWS:
            raise ValueError("sealed on another computer")   # the studio's folder was copied over from a PC: the key is asked for again
        return _dpapi(base64.b64decode(entry["dpapi"]), False).decode("utf-8")
    return base64.b64decode(entry.get("plain") or "").decode("utf-8")


def _load_secrets():
    try:
        data = json.loads(studio_system.patiently(lambda: SECRETS_FILE.read_text(encoding="utf-8")))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def set_secret(settings, name, value):
    """Keep (or, with an empty value, forget) a key. Never returned to the browser."""
    value = (value or "").strip()
    with _secrets_lock:
        if settings.get("_sandbox"):   # a sandbox studio never writes the owner's files
            if value:
                _mem_secrets[name] = value
            else:
                _mem_secrets.pop(name, None)
            return bool(value)
        data = _load_secrets()
        if value:
            data[name] = _seal(value)
        else:
            data.pop(name, None)
        tmp = SECRETS_FILE.with_name(SECRETS_FILE.name + ".studio-tmp")
        tmp.unlink(missing_ok=True)
        with open(tmp, "w", encoding="utf-8", opener=lambda p, how: os.open(p, how, 0o600)) as f:   # this user's alone from the first moment on
            f.write(json.dumps(data, indent=1) + "\n")
        studio_system.replace_file(tmp, SECRETS_FILE)
        return bool(value)


def get_secret(settings, name):
    with _secrets_lock:
        if settings.get("_sandbox"):
            return _mem_secrets.get(name, "")
        entry = _load_secrets().get(name)
    if not isinstance(entry, dict):
        return ""
    try:
        return _open(entry)
    except (OSError, ValueError):
        return ""


def has_secret(settings, name):
    return bool(get_secret(settings, name))


# ---------------------------------------------------------------- settings checks

def clean_llm(value, old=None):
    """The own-LLM settings as the Settings tab sends them, checked. Unknown fields are dropped."""
    if not isinstance(value, dict):
        raise ValueError("own_llm must be an object")
    out = dict(LLM_DEFAULTS)
    out.update({k: v for k, v in (old or {}).items() if k in LLM_DEFAULTS})
    for k, v in value.items():
        if k not in LLM_DEFAULTS:
            continue
        if k == "kind":
            if v not in LLM_KINDS:
                raise ValueError("The kind must be one of: " + ", ".join(LLM_KINDS))
        elif k in ("context", "max_steps"):
            try:
                v = int(v or 0) or LLM_DEFAULTS[k]
            except (TypeError, ValueError):
                raise ValueError("The %s must be a number" % ("context size" if k == "context" else "step limit"))
            v = max(2048, min(v, 1048576)) if k == "context" else max(1, min(v, 200))
        elif k in ("tools", "images"):
            v = bool(v)
        else:
            if not isinstance(v, str):
                raise ValueError("%s must be text" % k)
            v = v.strip()[:2000]
            if k == "url" and v:
                if urlparse(v).scheme not in ("http", "https"):
                    raise ValueError("The address must start with http:// or https://")
                if not is_local(v):
                    raise ValueError("My own LLM must run on this PC: its address must be 127.0.0.1 or localhost"
                                     " (Design Studio sends it nothing over the network).")
        out[k] = v
    return out


def is_local(url):
    host = (urlparse(url or "").hostname or "").lower()
    try:   # 127.0.0.1 to 127.255.255.254 are this PC. A name that begins with "127." can be anybody's
        return host in LOCAL_HOSTS or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def llm_settings(settings):
    out = dict(LLM_DEFAULTS)
    s = settings.get("own_llm")
    if isinstance(s, dict):
        out.update({k: v for k, v in s.items() if k in LLM_DEFAULTS})
    return out


def model_name(value):
    """A model name as given on a command line: letters, digits and . _ : / - only."""
    return re.sub(r"[^A-Za-z0-9._:/-]", "", str(value or ""))[:120]


# ---------------------------------------------------------------- Codex: finding it

def _store_codex():
    """The Codex app from the Microsoft Store (package OpenAI.Codex) carries the Codex CLI at
    <package folder>\\app\\resources\\codex.exe. The folder's name changes with every update of the app and
    C:\\Program Files\\WindowsApps cannot be listed, so the folder is looked up each time: in the registry's list of the
    user's packages (quick), else with Get-AppxPackage (a second or so, so its answer is kept ten minutes). Newest first."""
    found = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CODEX_PACKAGES) as k:
            i = 0
            while True:
                try:
                    name = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                if not name.startswith("OpenAI.Codex_"):   # not OpenAI.CodexPrimaryRuntime...
                    continue
                try:
                    with winreg.OpenKey(k, name) as pk:
                        root = winreg.QueryValueEx(pk, "PackageRootFolder")[0]
                except OSError:
                    continue
                found.append((_version_key(name.split("_")[1] if "_" in name else ""), Path(root) / "app" / "resources" / "codex.exe"))
    except (ImportError, OSError):
        pass
    if not found and os.name == "nt":
        if time.time() - _appx_cache["time"] > 600:
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                      "(Get-AppxPackage -Name OpenAI.Codex | Sort-Object Version -Descending | Select-Object -First 1).InstallLocation"],
                                     capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                out = ""
            _appx_cache.update(time=time.time(), value=out)
        if _appx_cache["value"]:
            found.append(([0], Path(_appx_cache["value"]) / "app" / "resources" / "codex.exe"))
    return [p for _, p in sorted(found, key=lambda x: x[0], reverse=True)]


def _version_key(text):
    return [int(n) for n in re.findall(r"\d+", str(text))]


def find_codex(settings):
    """Codex's program: the path given in Settings, else on PATH, the npm CLI, the Microsoft Store's Codex app, or
    the standalone installer's places; on a Mac also the one in the Codex app."""
    cand = []
    if settings.get("codex_path"):
        cand.append(Path(settings["codex_path"]))
    for name in ("codex.exe", "codex"):
        w = shutil.which(name)
        if w:
            cand.append(Path(w))
    if os.environ.get("APPDATA"):
        cand.append(Path(os.environ["APPDATA"]) / "npm" / "codex.cmd")
    cand += _store_codex()
    home = Path.home()
    cand += [home / ".codex" / "bin" / "codex.exe", home / ".local" / "bin" / "codex.exe"]
    if os.environ.get("LOCALAPPDATA"):
        cand.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "codex" / "codex.exe")
    if not studio_system.WINDOWS:   # a studio that wasn't started in a terminal may not have these on its PATH
        cand += [Path(d) / "codex" for d in (home / ".local" / "bin", "/opt/homebrew/bin", "/usr/local/bin")]
    if studio_system.MAC:   # the Codex app carries the program too
        cand += [apps / app / "Contents" / "Resources" / "codex" for apps in (Path("/Applications"), home / "Applications") for app in ("Codex.app", "ChatGPT.app")]
    for c in cand:
        try:
            if c and c.is_file() and c.suffix.lower() not in (".ps1", ".sh"):
                return c
        except OSError:
            continue
    return None


def _codex_signed_in(exe):
    """`codex login status` says how Codex is signed in; it fails, or says "not logged in", when it is not."""
    try:
        r = subprocess.run([str(exe), "login", "status"], capture_output=True, text=True, timeout=20,
                           encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False, "Codex could not be started"
    said = ((r.stdout or "") + " " + (r.stderr or "")).strip()
    if r.returncode != 0 or re.search(r"not (logged|signed) in|no credentials|logged out", said, re.I):
        return False, said[:200]
    return True, said[:200]


def codex_status(settings):
    exe = find_codex(settings)
    if not exe:
        return {"available": False, "installed": False, "path": "", "note": "Codex was not found on this PC",
                "install": CODEX_INSTALL, "signIn": "", "model": settings.get("codex_model") or ""}
    signed, said = _codex_signed_in(exe)
    try:
        version = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=20, encoding="utf-8",
                                 errors="replace", stdin=subprocess.DEVNULL, creationflags=NO_WINDOW).stdout.strip()[:60]
    except (OSError, subprocess.SubprocessError):
        version = ""
    where = "the Codex app" if ("WindowsApps" in str(exe) and "OpenAI.Codex" in str(exe)) or ".app/Contents/" in str(exe) else ""
    return {"available": signed, "installed": True, "path": str(exe), "version": version, "from": where,
            "note": ("ready" + (" (%s)" % said if said else "")) if signed else "found, not signed in: sign in once",
            "signIn": "" if signed else '"%s" login' % exe, "install": "", "model": settings.get("codex_model") or ""}


def codex_home():
    return Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex"))


def codex_model_used(thread_id):
    """The model a Codex conversation used, from Codex's own record of it (~/.codex/sessions/.../rollout-...-<id>.jsonl):
    with no model set in Settings, Codex picks one for the account, and the record of who made a file names it."""
    tid = re.sub(r"[^0-9A-Za-z-]", "", str(thread_id or ""))
    if not tid:
        return ""
    try:
        files = sorted((codex_home() / "sessions").glob("*/*/*/rollout-*-%s.jsonl" % tid), key=lambda f: f.stat().st_mtime)
        if not files:
            return ""
        with open(files[-1], "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - 400000))
            tail = f.read().decode("utf-8", "replace")
        found = re.findall(r'"model"\s*:\s*"([^"]{1,80})"', tail)
        return model_name(found[-1]) if found else ""
    except OSError:
        return ""


# ---------------------------------------------------------------- Codex: one turn

def _short(text, root, n=200):
    return re.sub(r"\s+", " ", str(text or "").replace(str(root), "")).strip()[:n]


def codex_turn(exe, settings, root, rules, prompt, job, resume=None, tools=(), files=True, brief=True, limit=None,
               deny=(), log=None, kill=None, stopped="", turn_limit=1200, brief_file=None):
    """One headless Codex turn in the project folder, the counterpart of studio_ai._claude_turn. Returns
    (ok, reply, session_id, acted). The prompt goes on stdin, so no text of the owner's is ever on a command line.
    Codex has no "append to the system prompt" switch: a new conversation starts with the designer's brief in its
    first message instead. It always runs in Codex's workspace-write sandbox (it may change files only in the project
    folder, with no network), so a skill's turn, which Claude Code runs with no shell, is kept inside the project too."""
    root = Path(root)
    if job.get("stopping"):
        return False, stopped, resume, False
    if brief and not resume and brief_file and Path(brief_file).is_file():
        prompt = ("You are working as this project's design assistant in Design Studio. Your brief follows between the"
                  " lines; follow it for this whole conversation.\n\n-----\n" + Path(brief_file).read_text(encoding="utf-8")
                  + "\n-----\n\n" + prompt)
    pictures = [p for p in dict.fromkeys(re.findall(r"\.studio/requests/[0-9A-Za-z_-]+\.png", prompt)) if (root / p).is_file()]
    last = ".studio/requests/codex-last-%s.txt" % (job.get("id") or "turn")
    # `codex exec` (checked against codex-cli 0.177): the sandbox, and approval_policy=never (nobody is there to approve
    # a request; the owner's own Codex config may ask for one), go before `resume`; resume takes its own --json, -o, -m,
    # -i and --skip-git-repo-check after it. The prompt is read from stdin ("-").
    cmd = [str(exe), "exec", "--sandbox", "workspace-write" if files else "read-only", "-c", "approval_policy=never"]
    if resume:
        cmd.append("resume")
    cmd += ["--json", "--skip-git-repo-check", "-o", last]
    if model_name(settings.get("codex_model")):
        cmd += ["-m", model_name(settings.get("codex_model"))]
    for p in pictures:   # the page pictures named in the prompt go with it; Codex can also open them itself
        cmd += ["-i", p]
    if resume:
        cmd.append(re.sub(r"[^0-9A-Za-z_.-]", "", resume))
    cmd.append("-")
    (root / ".studio" / "requests").mkdir(parents=True, exist_ok=True)
    try:
        (root / last).unlink()
    except OSError:
        pass
    proc = subprocess.Popen(cmd, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace", creationflags=NO_WINDOW, start_new_session=True)   # see _kill_tree
    job["_proc"] = proc
    timed_out = threading.Event()

    def watchdog():
        if proc.poll() is None:
            timed_out.set()
            kill(proc)
    timer = threading.Timer(limit or turn_limit, watchdog)
    timer.daemon = True
    timer.start()
    reply, sid, err, acted, done, last_error, other, final = "", resume, None, False, False, None, [], False
    try:
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
        except OSError:
            pass
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                ev = None
            if not isinstance(ev, dict):
                if not line.startswith("Reading prompt from stdin"):   # Codex saying where its prompt came from
                    other.append(line)
                    log(job, line[:300])
                continue
            t = ev.get("type") or ""
            if t == "thread.started" and ev.get("thread_id"):
                sid = str(ev["thread_id"])
            elif t in ("item.started", "item.completed"):
                item = ev.get("item") or {}
                kind = item.get("type") or ""
                if kind == "agent_message" and t == "item.completed" and str(item.get("text") or "").strip():
                    acted = True
                    text = str(item["text"]).strip()
                    log(job, text[:600])
                    if item.get("phase") == "final_answer" or not final:   # its commentary on the way is not the reply
                        reply = text
                        final = final or item.get("phase") == "final_answer"
                elif kind == "command_execution" and t == "item.started":
                    acted = True
                    log(job, "→ Bash " + _short(item.get("command"), root))
                elif kind == "file_change" and t == "item.completed":
                    acted = True
                    for ch in item.get("changes") or []:
                        if isinstance(ch, dict):
                            log(job, "→ %s %s" % ("Write" if ch.get("kind") == "add" else "Edit", _short(ch.get("path"), root).lstrip("\\/")))
                elif kind == "web_search" and t == "item.started":
                    acted = True
                    log(job, "→ WebSearch " + _short(item.get("query"), root))
                elif kind in ("todo_list", "plan_update") and t == "item.started":
                    log(job, "→ TodoWrite")
                elif kind == "error":
                    last_error = _short(item.get("message"), root, 400)
            elif t == "turn.completed":
                done = True
            elif t == "turn.failed":
                e = ev.get("error")
                err = _short(e.get("message") if isinstance(e, dict) else e, root, 400) or "Codex reported an error"
            elif t == "error":
                last_error = _short(ev.get("message") or ev.get("error") or line, root, 400)
        try:
            code = proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            kill(proc)
            code = proc.wait(timeout=30)
    finally:
        timer.cancel()
        if proc.poll() is None:
            kill(proc)
    job.pop("_proc", None)
    if not reply:
        try:
            reply = (root / last).read_text(encoding="utf-8").strip()
        except OSError:
            pass
    try:
        (root / last).unlink()
    except OSError:
        pass
    if job.get("stopping"):
        err = stopped
    elif timed_out.is_set():
        err = "stopped after %d minutes" % ((limit or turn_limit) // 60)
    elif err is None and (code != 0 or not done):
        err = last_error or " ".join(other)[-400:] or "Codex exited with code %s" % code
    return (err is None), (reply if err is None else err), sid, acted


# ---------------------------------------------------------------- the owner's own LLM

def _base(url):
    """The base address as typed, without an endpoint at its end."""
    url = (url or "").strip().rstrip("/")
    for tail in ("/chat/completions", "/api/chat", "/models", "/api/tags", "/health", "/props"):
        if url.endswith(tail):
            url = url[: -len(tail)]
    return url


def _openai_base(url):
    """An OpenAI-compatible base: one with no path gets /v1."""
    b = _base(url)
    return b + "/v1" if urlparse(b).path in ("", "/") else b


def _server_root(url):
    """The server itself (http://host:port), where llama.cpp answers /health and /props."""
    u = urlparse(url)
    return "%s://%s" % (u.scheme, u.netloc)


def _http(url, body=None, key="", timeout=10):
    if not is_local(url):   # never anything but this PC, whatever the settings file says
        raise RuntimeError("Design Studio talks only to a model on this PC (127.0.0.1); %s is not." % url)
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = Request(url, data=data, method="POST" if body is not None else "GET")
    req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    with DIRECT.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace") or "{}")


def _http_error(e):
    try:
        said = e.read().decode("utf-8", "replace")[:400]
    except Exception:  # noqa: BLE001
        said = ""
    try:
        said = (json.loads(said).get("error") or {}).get("message") or said
    except (ValueError, AttributeError):
        pass
    return "the server answered %s%s" % (e.code, (": " + said) if said else "")


def label_of(settings):
    """The own model's name as the studio shows it: the Name field, else the model."""
    s = llm_settings(settings)
    return s["name"] or s["model"] or "local model"


def server_context(settings):
    """llama.cpp says its context size at /props; None from other servers."""
    s = llm_settings(settings)
    if s["kind"] != "openai" or not s["url"]:
        return None
    try:
        p = _http(_server_root(s["url"]) + "/props", timeout=3)
        n = (p.get("default_generation_settings") or {}).get("n_ctx") or p.get("n_ctx")
        return int(n) if n else None
    except Exception:  # noqa: BLE001
        return None


def own_llm_status(settings):
    s = llm_settings(settings)
    key = has_secret(settings, "own_llm_key")
    out = {"available": False, "kind": s["kind"], "url": s["url"], "model": s["model"], "command": s["command"],
           "context": s["context"], "name": s["name"], "start": s["start"], "tools": s["tools"], "images": s["images"],
           "max_steps": s["max_steps"], "hasKey": key, "state": "off", "note": "", "label": label_of(settings)}
    if s["kind"] == "command":
        if not s["command"]:
            out["note"] = "not set up: give the command that runs your model"
            return out
        try:
            first = studio_system.words(s["command"])[0]
        except (ValueError, IndexError):
            first = s["command"].split(" ")[0]
        found = shutil.which(first) or (first if Path(first).is_file() else "")
        out["available"] = bool(found)
        out["state"] = "ready" if found else "missing"
        out["note"] = "ready: runs " + first if found else "the program %s was not found" % first
        return out
    if not s["url"]:
        out["note"] = "not set up: give your model's address"
        return out
    if not is_local(s["url"]):
        out["note"] = "its address is not on this PC; only 127.0.0.1 or localhost is used"
        return out
    k = get_secret(settings, "own_llm_key") if key else ""
    try:
        if s["kind"] == "ollama":
            tags = _http(_base(s["url"]) + "/api/tags", timeout=3)
            names = [m.get("name") or m.get("model") for m in tags.get("models") or [] if isinstance(m, dict)]
            if not s["model"]:
                out["note"] = "reached, but no model is named" + (" (it has: %s)" % ", ".join(names[:8]) if names else "")
            elif names and not any(n == s["model"] or n.split(":")[0] == s["model"] for n in names):
                out["note"] = "reached, but it has no model %s (it has: %s)" % (s["model"], ", ".join(names[:8]))
            else:
                out["available"] = True
        else:
            models = _http(_openai_base(s["url"]) + "/models", key=k, timeout=3)
            names = [m.get("id") for m in models.get("data") or [] if isinstance(m, dict)]
            out["models"] = names[:8]
            out["available"] = True   # a server that holds one model (llama.cpp) answers whatever model is named
        if out["available"]:
            ctx = server_context(settings)
            if ctx:
                out["serverContext"] = ctx
            out["state"] = "ready"
            out["note"] = "ready: %s at %s%s" % (label_of(settings), s["url"], (", %s tokens of context" % format(ctx, ",")) if ctx else "")
        else:
            out["state"] = "ready-no-model"
    except HTTPError as e:
        if e.code == 503:   # llama.cpp while it loads its model
            out["state"] = "loading"
            out["note"] = "starting: it is loading its model; try again in a moment"
        elif e.code in (401, 403):
            out["note"] = "reached, but it refused the key" if key else "reached, but it needs a key"
        elif e.code == 404 and s["kind"] == "openai":   # some servers have no model list: a chat may still work
            out["available"] = True
            out["state"] = "ready"
            out["note"] = "ready: %s at %s (it lists no models)" % (label_of(settings), s["url"])
        else:
            out["note"] = "reached, but " + _http_error(e)
    except (URLError, OSError, ValueError, RuntimeError) as e:
        out["state"] = "stopped"
        out["note"] = "not running: nothing answers at %s%s" % (s["url"], " (press Start)" if s["start"] else
                                                                   " (start it with its own launcher)")
    return out


def start_own_llm(settings):
    """Settings' Start button: run the owner's start command, hidden, and leave it running."""
    cmd = llm_settings(settings)["start"]
    if not cmd:
        raise RuntimeError("No start command is set for your LLM.")
    try:
        subprocess.Popen(studio_system.words(cmd), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0), close_fds=True, start_new_session=True)
    except (OSError, ValueError) as e:
        raise RuntimeError("The start command could not be run: %s" % e)
    return {"started": True}


def _wait(job, fn):
    """Run fn in a thread and wait, so the owner's Stop is noticed at once even while the server is still thinking."""
    box = {}

    def run():
        try:
            box["value"] = fn()
        except Exception as e:  # noqa: BLE001
            box["error"] = e
    t = threading.Thread(target=run, daemon=True)
    t.start()
    while t.is_alive():
        t.join(0.3)
        if job is not None and job.get("stopping"):
            raise InterruptedError("stopped")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _for_kind(kind, messages):
    """Messages in the studio's form ({"role", "content", "images": [(mime, base64)]}) as the server wants them."""
    out = []
    for m in messages:
        m = dict(m)
        imgs = m.pop("images", None) or []
        if imgs and kind == "openai":
            m["content"] = [{"type": "text", "text": m.get("content") or ""}] + [
                {"type": "image_url", "image_url": {"url": "data:%s;base64,%s" % (mime, b64)}} for mime, b64 in imgs]
        elif imgs and kind == "ollama":
            m["images"] = [b64 for _, b64 in imgs]
        out.append(m)
    return out


def strip_thinking(text):
    """A reply without a <think> block some servers leave in the text (llama.cpp keeps it apart)."""
    return re.sub(r"<think>[\s\S]*?</think>", "", str(text or "")).strip()


def own_llm_step(settings, messages, tools=None, timeout=1200, job=None, json_answer=False):
    """One request to the owner's model; its message ({"content", "tool_calls"}). Tools need an OpenAI-compatible server."""
    s = llm_settings(settings)
    key = get_secret(settings, "own_llm_key")
    return _wait(job, lambda: _ask(s, key, messages, tools, json_answer, timeout))


def own_llm_chat(settings, system, messages, schema=None, timeout=1200, job=None):
    """One answer, as text, with no tools."""
    msg = own_llm_step(settings, [{"role": "system", "content": system}] + list(messages), timeout=timeout, job=job,
                       json_answer=bool(schema))
    return strip_thinking(msg.get("content"))


def _ask(s, key, messages, tools, json_answer, timeout):
    if s["kind"] == "command":
        return {"content": _ask_command(s, messages, timeout)}
    if not s["url"]:
        raise RuntimeError("My own LLM is not set up: give its address in Settings.")
    try:
        if s["kind"] == "ollama":
            body = {"model": s["model"], "stream": False, "options": {"num_ctx": int(s["context"] or 32768)},
                    "messages": _for_kind("ollama", messages)}
            if json_answer:
                body["format"] = "json"
            r = _http(_base(s["url"]) + "/api/chat", body, key=key, timeout=timeout)
            return {"content": str((r.get("message") or {}).get("content") or "")}
        body = {"messages": _for_kind("openai", messages)}
        if s["model"]:
            body["model"] = s["model"]
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        url = _openai_base(s["url"]) + "/chat/completions"
        if json_answer:
            try:
                r = _http(url, dict(body, response_format={"type": "json_object"}), key=key, timeout=timeout)
            except HTTPError as e:
                if e.code not in (400, 422):
                    raise
                r = _http(url, body, key=key, timeout=timeout)   # a server that cannot promise JSON: asked in words only
        else:
            r = _http(url, body, key=key, timeout=timeout)
        choice = (r.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        return {"content": msg.get("content") or choice.get("text") or "", "tool_calls": msg.get("tool_calls") or [],
                "finish": choice.get("finish_reason") or "", "usage": r.get("usage") or {}}
    except HTTPError as e:
        if e.code in (401, 403):
            raise RuntimeError("Your LLM refused the request (%s): check its key in Settings." % e.code)
        if e.code == 503:
            raise RuntimeError("Your LLM is still loading its model. Try again in a moment.")
        raise RuntimeError("Your LLM: " + _http_error(e))
    except (URLError, OSError) as e:
        raise RuntimeError("Your LLM is not running: nothing answers at %s (%s). Start it, then send the message again."
                           % (s["url"], getattr(e, "reason", e)))


def _ask_command(s, messages, timeout):
    """A local command: the whole conversation goes to it as plain text on stdin; its standard output is the answer."""
    try:
        args = studio_system.words(s["command"])
    except ValueError as e:
        raise RuntimeError("The command could not be read: %s" % e)
    parts = []
    for m in messages:
        who = {"system": "", "user": "Owner:\n", "assistant": "You:\n"}.get(m["role"], "")
        parts.append(who + str(m.get("content") or ""))
    text = "\n\n".join(parts) + "\n\nYou:\n"
    try:
        r = subprocess.run(args, input=text, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise RuntimeError("Your LLM's command took longer than %d minutes." % (timeout // 60))
    except OSError as e:
        raise RuntimeError("Your LLM's command could not be started: %s" % e)
    if r.returncode != 0 and not (r.stdout or "").strip():
        raise RuntimeError("Your LLM's command failed (code %s): %s" % (r.returncode, (r.stderr or "")[-300:]))
    return r.stdout or ""


def parse_json_answer(text):
    """The JSON object in a model's answer, which may be fenced or have words around it; None if there is none."""
    text = strip_thinking(text)
    m = re.search(r"```(?:json)?\s*(\{[\s\S]*\})\s*```", text)
    for cand in ([m.group(1)] if m else []) + [text, text[text.find("{"): text.rfind("}") + 1] if "{" in text else ""]:
        if not cand:
            continue
        try:
            data = json.loads(cand)
        except ValueError:
            continue
        if isinstance(data, dict):
            return data
    return None


def test_own_llm(settings):
    """Settings' Test button: one short question, so the owner sees the model answer and how long it took."""
    t0 = time.time()
    text = own_llm_chat(settings, "You are a helpful assistant. Answer in a few words.",
                        [{"role": "user", "content": "Say hello to Design Studio in five words or fewer."}], timeout=180)
    return {"ok": True, "answer": text[:300], "seconds": round(time.time() - t0, 1)}
