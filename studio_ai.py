"""AI engines for Design Studio: the project chat with Claude.

A project has chats. Every message the owner sends is written to
<project>/.studio/requests/<id>.json and <id>.md first, so there is always a record of what
was asked. A message can carry context: the open page, the selected element, comments and
attached files (uploaded into the project). One of five engines then acts on it:

  claude-code  Claude Code headless (`claude -p`) in the project folder, briefed as the
               project's design assistant (prompts/assistant.md), continuing the chat's own
               Claude Code conversation. It may answer, change files or make new ones. It is
               shown the page before and after, and the brand check after. Needs the Claude Code
               program on this PC, signed in once (`claude auth login`).
  api          The Claude API through the official `anthropic` SDK (`pip install anthropic`;
               `ant auth login` or ANTHROPIC_API_KEY). Answers and returns file edits.
  queue        The message waits. Claude in the desktop app ("Apply the Design Studio requests")
               reads the .md, does the work and writes its reply into the .json.
  codex        OpenAI's Codex CLI, driven like Claude Code (studio_engines.py).
  own-llm      The owner's own model over HTTP or a local command; answers and returns file edits like
               the API engine (studio_engines.py).

"auto" (the default) uses the first of Claude Code, the API and the queue that is ready; Codex and the owner's
own LLM are used only when chosen in the home page's Settings tab. Files the AI changes keep the version before
in the studio's History, so they can be undone.
"""
import base64
import errno
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path

import studio_brand
import studio_engines
import studio_system
import studio_text

JOBS = {}
ENGINES = ("claude-code", "api", "queue", "codex", "own-llm")
RUN_ENGINES = ("claude-code", "api", "codex", "own-llm")   # those the studio runs itself (not the queue)
STOPPED = "Stopped by the owner. Files Claude had already changed are kept, each with its earlier version in History."
_jobs_lock = threading.Lock()
_status_cache = {"time": 0, "value": None}
_chats_lock = threading.Lock()
BRIEF = Path(__file__).resolve().parent / "prompts" / "assistant.md"
TEXT_EXT = {".html", ".htm", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".css", ".scss", ".sass", ".less",
            ".json", ".md", ".txt", ".svg", ".xml", ".csv", ".yml", ".yaml", ".py"}
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".gif": "image/gif"}


# ---------------------------------------------------------------- engine discovery

MODEL = "claude-opus-5-6"   # where none is chosen
# The first Claude Code that knows a model, and which model does the work for an older one. (Those before NEEDED are too old in any case.)
MODEL_NEEDS = {"claude-opus-5-6": ((2, 1, 354), "claude-opus-5-5"), "claude-sonnet-5-6": ((2, 1, 354), "claude-sonnet-5-5"),
               "claude-fable-5-2": ((2, 1, 321), "")}


def _model_needs(exe, settings):
    """What to say when this Claude Code is too old for the model that is chosen, else "". By itself it says only that there is an issue with it."""
    needs, before = MODEL_NEEDS.get(settings.get("model")) or (None, "")
    version = _claude_version(exe, Path(exe).stat().st_mtime) if needs else None
    if not version or version >= needs:
        return ""
    return "%s needs Claude Code %d.%d.%d or newer, and yours is %d.%d.%d. " % ((model_label(settings["model"]),) + needs + version) + (
        "Until you update it (claude update), %s does the work." % model_label(before) if before else "Update it (claude update), or choose another model.")


def _with_model(exe, settings):
    """(the settings for a turn with this Claude Code, what to tell the person about it). A new model is no reason that nothing works any more
    where Claude Code wasn't updated yet: the one before it does the work."""
    said = _model_needs(exe, settings) if exe else ""
    before = MODEL_NEEDS[settings["model"]][1] if said else ""
    return (dict(settings, model=before), said) if before else (settings, "")


def _version_key(p):
    return [int(n) for n in re.findall(r"\d+", str(p))]


def find_claude(settings):
    """The person's Claude Code: the one named in Settings, else the first in the usual places. If that one is too old for the model that is
    chosen, and another one isn't (often the copy inside the Claude desktop app, which updates itself), then that, if it runs and is signed in."""
    cand, old = [], None
    named = Path(settings["claude_path"]) if settings.get("claude_path") else None
    if named:
        cand.append(named)
    for name in ("claude", "claude.exe"):
        w = shutil.which(name)
        if w:
            cand.append(Path(w))
    home = Path.home()
    cand += [home / ".local" / "bin" / "claude.exe", home / ".local" / "bin" / "claude"]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        bundled = sorted(Path(local).glob("Claude-Data/*/claude-code/*/*/claude.exe"), key=_version_key)
        cand.extend(reversed(bundled))
    if not studio_system.WINDOWS:   # a studio that wasn't started in a terminal may not have these on its PATH
        cand += [Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude")]
    if studio_system.MAC:   # the copy inside the Claude desktop app
        cand += sorted((home / "Library" / "Application Support" / "Claude" / "claude-code").glob("*/claude.app/Contents/MacOS/claude"), key=_version_key, reverse=True)
    for c in cand:
        exe = _behind_cmd(c) if c and c.is_file() else None
        if not exe:
            continue
        if old is None:
            if c is named or not _model_needs(exe, settings):
                return exe
            old = exe
        elif (_claude_version(exe, exe.stat().st_mtime) or ()) >= MODEL_NEEDS[settings["model"]][0] and _claude_signed_in(exe, lately=600):
            return exe
    return old


def _behind_cmd(p):
    """The program behind npm's start file (claude.cmd), or None. Windows hands the arguments of a .cmd to its command shell,
    which cuts them at a line break and runs what follows an &, so the .cmd itself is never started."""
    if p.suffix.lower() not in (".cmd", ".bat"):
        return p
    named = re.findall(r'"([^"]*claude\.exe)"', p.read_text(encoding="utf-8", errors="replace"), re.I)
    exe = Path(re.sub(r"%(?:~dp0|dp0%)\\?", lambda _: str(p.parent) + "\\", named[-1])) if named else p
    return exe if exe != p and exe.is_file() else None


def _claude_signed_in(exe, lately=0):
    """Whether this Claude Code is signed in. lately: if it was so many seconds ago, that will do."""
    if lately and time.time() - _signed_in.get(str(exe), 0) < lately:
        return True
    _signed_in.pop(str(exe), None)
    try:
        out = subprocess.run([str(exe), "auth", "status"], capture_output=True, text=True, timeout=20,
                             encoding="utf-8", errors="replace",
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        data = json.loads(out[out.find("{"):]) if "{" in out else {}
        if data.get("loggedIn"):
            _signed_in[str(exe)] = time.time()
        return bool(data.get("loggedIn"))
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


_signed_in = {}   # the program: when it said so last


def _api_ready():
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False, "the anthropic package is not installed (pip install anthropic)"
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True, "credentials found in the environment"
    cfg = Path.home() / ".config" / "anthropic"
    if cfg.exists() and any(cfg.iterdir()):
        return True, "an `ant auth login` profile was found"
    return False, "no credentials: run `ant auth login`, or set ANTHROPIC_API_KEY"


def engine_status(settings, fresh=False):
    now = time.time()
    if not fresh and _status_cache["value"] and now - _status_cache["time"] < 60:
        st = dict(_status_cache["value"])
    else:
        exe = find_claude(settings)
        signed = _claude_signed_in(exe) if exe else False
        version = _claude_version(exe, exe.stat().st_mtime) if exe else None
        about = " (version %d.%d.%d)" % version if version else ""
        needs = _model_needs(exe, settings) if exe else ""
        if needs:
            about += ". " + needs[:-1]
        if version and version < NEEDED:
            about = ", but version %d.%d.%d is too old: update it to %d.%d.%d or newer" % (version + NEEDED)
        missing = "Claude Code was not found on this PC"
        if not exe and shutil.which("claude"):   # npm's start file, with no claude.exe behind it
            missing = "found only an old Claude Code from npm: update it with npm install -g @anthropic-ai/claude-code@latest"
        api_ok, api_note = _api_ready()
        st = {
            "claude-code": {"available": bool(exe and signed), "old": bool(version and version < NEEDED), "needs": needs, "path": str(exe) if exe else "",
                            "note": ("ready" if signed else "found, not signed in: sign in once") + about if exe else missing,
                            "signIn": ('"%s" auth login' % exe) if exe and not signed else ""},
            "api": {"available": api_ok, "note": api_note},
            "queue": {"available": True, "note": "messages wait for Claude in the desktop app"},
            "codex": studio_engines.codex_status(settings),
            "own-llm": studio_engines.own_llm_status(settings),
        }
        _status_cache.update(time=now, value=dict(st))
    want = settings.get("engine") or "auto"
    if want != "auto" and st.get(want, {}).get("available"):
        chosen = want
    else:
        chosen = next(e for e in ("claude-code", "api", "queue") if st[e]["available"])
    st["chosen"] = chosen
    st["setting"] = want
    st["fallback"] = want != "auto" and want != chosen   # the chosen engine is not ready: another answers meanwhile
    st["model"] = settings.get("model")
    st["names"] = studio_engines.NAMES
    return st


# ---------------------------------------------------------------- chats

def _chats_file(root):
    return Path(root) / ".studio" / "chats.json"


def _load_chats(root):
    f = _chats_file(root)
    for i in range(20):   # a read can fail for a moment while another thread replaces the file
        try:
            text = f.read_text(encoding="utf-8")
            break
        except FileNotFoundError:
            return []
        except PermissionError:
            if i == 19:
                raise
            time.sleep(0.05)
    try:
        return json.loads(text).get("chats", [])
    except (ValueError, AttributeError):
        # Damaged: keep a copy before the next save starts the list afresh, so no chat is lost for good.
        try:
            shutil.copy2(f, f.with_name("chats.damaged-%s.json" % time.strftime("%Y%m%d-%H%M%S")))
        except OSError:
            pass
        return []


def _save_chats(root, chats):
    f = _chats_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + "." + uuid.uuid4().hex[:6] + ".studio-tmp")
    tmp.write_text(json.dumps({"chats": chats}, indent=1, ensure_ascii=False), encoding="utf-8")
    _replace(tmp, f)


def list_chats(root):
    return sorted(_load_chats(root), key=lambda c: c.get("updated", 0), reverse=True)


def new_chat(root, title=""):
    with _chats_lock:
        chats = _load_chats(root)
        c = {"id": time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4], "title": title or "New chat",
             "created": time.time(), "updated": time.time(), "session": "", "turns": 0}
        chats.append(c)
        _save_chats(root, chats)
        return c


def update_chat(root, cid, **fields):
    with _chats_lock:
        chats = _load_chats(root)
        for c in chats:
            if c["id"] == cid:
                c.update(fields)
                c["updated"] = time.time()
                _save_chats(root, chats)
                return c
    return None


def get_chat(root, cid):
    return next((c for c in _load_chats(root) if c["id"] == cid), None)


# ---------------------------------------------------------------- requests

def _house_system(d):
    """A design system folder (or a project's copy of one) is the house brand's (studio_brand.py) when it carries the
    brand's marker file or its manifest's namespace starts with the brand's prefix. A folder whose manifest cannot be
    read counts as the house brand's when studio_brand says so."""
    if not studio_brand.NAMESPACE_PREFIX:
        return False
    if studio_brand.MARKER_FILE and (d / studio_brand.MARKER_FILE).exists():
        return True
    try:
        ns = json.loads((d / "_ds_manifest.json").read_text(encoding="utf-8")).get("namespace") or ""
    except (OSError, ValueError, AttributeError):
        return studio_brand.UNKNOWN_IS_HOUSE
    return str(ns).lower().startswith(studio_brand.NAMESPACE_PREFIX)


def house_project(root):
    """True when a project is on the house brand's design system (see _house_system). Only then do the brand
    audit, the brief's standing choices for the brand and the rule files in the settings apply; a project on another
    design system follows that system's own CLAUDE.md, SKILL.md and README.md. A project with no copy of a system
    counts as the house brand's when studio_brand says so."""
    if not studio_brand.NAMESPACE_PREFIX:
        return False
    root = Path(root)
    if (root / "_ds_manifest.json").exists():
        return _house_system(root)
    copies = [d for d in root.glob("_ds/*") if d.is_dir()]
    return (not copies and studio_brand.UNKNOWN_IS_HOUSE) or any(_house_system(d) for d in copies)


def _rules_paths(root, settings):
    paths = []
    for name in ("CLAUDE.md", "SKILL.md", "README.md"):
        if (root / name).is_file():
            paths.append(root / name)
    for ds in sorted(root.glob("_ds/*")):
        for name in ("CLAUDE.md", "SKILL.md", "README.md"):
            if (ds / name).is_file():
                paths.append(ds / name)
    if house_project(root):   # the settings' rule files are the house brand's own
        for f in settings.get("rules_files") or []:
            if Path(f).is_file():
                paths.append(Path(f))
    return paths + _agents_md(root)


def _agents_md(root):
    """[AGENTS.md] where a project has no CLAUDE.md. Claude Code then reads it by itself, but not the way the studio starts it
    (see _claude_turn), so it is named like the project's other rules."""
    root = Path(root)
    alone = not any((root / name).is_file() for name in ("CLAUDE.md", ".claude/CLAUDE.md"))
    return [root / "AGENTS.md"] if alone and (root / "AGENTS.md").is_file() else []


def instructions_file(root):
    return Path(root) / ".studio" / "instructions.md"


def read_instructions(root):
    try:
        return instructions_file(root).read_text(encoding="utf-8").strip()[:8000]
    except OSError:
        return ""


def write_instructions(root, text):
    f = instructions_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text((text or "").strip() + "\n", encoding="utf-8")
    return read_instructions(root)


FEEDBACK_REASONS = {
    "good": {"brand": "it followed the brand and the design system", "asked": "it did what was asked", "design": "the design looked good",
             "time": "it saved time"},
    "bad": {"brand": "it ignored the brand or the design system", "asked": "it was not what was asked", "layout": "the layout broke",
            "design": "the design looked poor", "writing": "the writing was weak", "facts": "it got facts wrong or invented them"},
}


def feedback_file(root):
    return Path(root) / ".studio" / "feedback.json"


def add_feedback(root, rid, rating, reasons=(), note=""):
    """The owner rates a reply (good or bad, with reasons and a note). The latest ratings become lessons that go with
    every later message in the project, so the next replies learn from them."""
    if rating not in ("good", "bad"):
        raise ValueError("rating must be good or bad")
    f = feedback_file(root)
    try:
        data = studio_text.read_json(f)
        if not isinstance(data, list):
            data = []
    except (OSError, ValueError):
        data = []
    data = [d for d in data if d.get("id") != rid]
    data.append({"id": rid, "rating": rating, "reasons": [r for r in reasons if r in FEEDBACK_REASONS[rating]],
                 "note": (note or "").strip()[:500], "time": time.time()})
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data[-200:], indent=1), encoding="utf-8")
    return data[-1]


def feedback_of(root):
    try:
        data = studio_text.read_json(feedback_file(root))
        return {d["id"]: d for d in data if isinstance(d, dict) and d.get("id")}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def feedback_lessons(root, limit=8):
    out = []
    for d in sorted(feedback_of(root).values(), key=lambda d: d.get("time", 0), reverse=True)[:limit]:
        why = [FEEDBACK_REASONS.get(d.get("rating"), {}).get(r) for r in d.get("reasons") or []]
        why = [w for w in why if w]
        verdict = "liked a reply" if d.get("rating") == "good" else "was not happy with a reply"
        line = "The owner %s%s." % (verdict, (": " + "; ".join(why)) if why else "")
        if d.get("note"):
            line += " They said: \"%s\"" % d["note"]
        out.append(line)
    return out


def _request_markdown(req, root, rules, chat):
    sel = req.get("selection") or {}
    lines = [
        "# Message from the owner",
        "",
        "- Project folder: `%s`" % root,
        "- Chat: %s" % (chat.get("title") if chat else "(none)"),
        "- Open page: `%s`" % req["path"] if req.get("path") else "- Open page: none",
        "- Sent: " + time.strftime("%Y-%m-%d %H:%M", time.localtime(req["created"])),
        "",
        "## The owner says",
        "",
        req.get("instruction", "").strip() or "(no text)",
        "",
    ]
    if req.get("kind"):
        import studio_kinds
        kind = studio_kinds.get(req["kind"]) or {}
        lines[5:5] = ["- Kind: **%s** (`%s`): build it as that kind's section of your brief (\"Kinds\") says; the open page is its starting file" % (kind.get("label", req["kind"]), req["kind"])]
    if req.get("skill"):
        import studio_skills
        folder = "skills/" + req["skill"].split("/")[-1]
        if not (Path(root) / folder / "SKILL.md").is_file():   # a skill chosen for a page in a project that lacks its copy
            try:
                folder = studio_skills.copy_into(req["skill"], root)
            except studio_skills.SkillError:
                folder = ""
        if folder:
            lines.insert(6 if req.get("kind") else 5, studio_skills.request_line(req["skill"], folder))
    # the owner's standing rules for this project ("Project rules"), and what the
    # owner's feedback on earlier replies taught (thumbs up or down with a reason)
    standing = read_instructions(root)
    if standing:
        lines += ["## The owner's standing instructions for this project", "", standing, ""]
    lessons = feedback_lessons(root)
    if lessons:
        lines += ["## What the owner's feedback on earlier replies says", ""] + ["- " + x for x in lessons] + [""]
    if sel:
        lines += ["## The selected element (on the open page)", ""]
        lines.append("- Element: `<%s>`%s%s" % (sel.get("tag", "?"),
                     (" class `%s`" % sel["classes"]) if sel.get("classes") else "",
                     (", template node %s" % sel["tpl"]) if sel.get("tpl") not in (None, "") else ""))
        if sel.get("text"):
            lines.append("- Its text: \"%s\"" % sel["text"][:600])
        if sel.get("path"):
            lines.append("- Where: " + sel["path"])
        def fenced(code):   # a fence longer than any run of backticks inside, so the code cannot close it
            ticks = "`" * max(3, max((len(m) for m in re.findall(r"`+", code)), default=0) + 1)
            return [ticks + "html", code, ticks]
        if sel.get("source"):
            lines += ["- Its source in the page%s:" % (" (line %s)" % sel["line"] if sel.get("line") else ""), ""]
            lines += fenced(sel["source"][:6000])
        elif sel.get("html"):
            lines += ["- As rendered:", ""] + fenced(sel["html"][:4000])
        lines.append("")
    comments = req.get("comments") or []
    if comments:
        lines += ["## Comments on the page to address", ""]
        for c in comments:
            on = (" (on `<%s>` \"%s\")" % (c.get("tag", ""), c.get("elText", "")[:120])) if c.get("tag") else ""
            lines.append("- \"%s\"%s" % (c.get("text", ""), on))
        lines.append("")
    files = req.get("attachments") or []
    if files:
        lines += ["## Files the owner attached (now in the project)", ""]
        lines += ["- `%s`" % f for f in files]
        lines += ["", "Look at each one (images and PDFs can be read directly).", ""]
    lines += [
        "## How to do it",
        "",
        "- Do what the message asks. If it is a question, answer it in your reply.",
        "- You may change files or make new ones in the project folder. Change only what is asked;"
        " keep each page's format. A new template goes in its own folder, copied from the closest existing one.",
        "- Follow the project's rules: " + (", ".join("`%s`" % p for p in rules) if rules else "none found") + ".",
    ]
    if not house_project(root) and studio_brand.NOT_HOUSE_LINE:
        lines.append(studio_brand.NOT_HOUSE_LINE)
    if req.get("engine") == "queue":   # answered later by Claude in the desktop app, through the request file
        lines.append("- When done, set `\"status\": \"done\"` in `.studio/requests/%s.json` and put your reply to the owner in"
                     " `\"result\"`: plain words, short, naming the files you changed or made." % req["id"])
    else:   # the studio takes the reply from the conversation and marks the request done itself
        lines.append("- When done, give your reply to the owner as your final message: plain words, short, naming the"
                     " files you changed or made. Do not edit the request's .json file; the studio keeps it.")
    lines.append("")
    return "\n".join(lines)


_replace = studio_system.replace_file


def _save_request(root, req):
    d = root / ".studio" / "requests"
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / (req["id"] + ".json." + uuid.uuid4().hex[:6] + ".studio-tmp")
    tmp.write_text(json.dumps(req, indent=1, ensure_ascii=False), encoding="utf-8")
    _replace(tmp, d / (req["id"] + ".json"))


def start(settings, project, root, body, hooks=None):
    """A new chat message. hooks: snapshot(rel, label), snapshot_content(rel, the bytes a file had, label), after_change(rel)."""
    root = Path(root)
    hooks = hooks or {}
    st = engine_status(settings)
    want = settings.get("engine") or "auto"
    if (st["chosen"] == "queue" and want != "queue") or (want in ("codex", "own-llm") and st["chosen"] != want):
        st = engine_status(settings, fresh=True)   # Claude Code (or the chosen engine) may be ready since the last look
    engine = body.get("engine") or st["chosen"]
    if engine not in ENGINES or not st.get(engine, {}).get("available"):
        engine = st["chosen"]
    text = body.get("instruction", "").strip()
    chat = get_chat(root, body.get("chat") or "") or new_chat(root, _title(text))
    if chat.get("title") in ("", "New chat") and text:
        chat = update_chat(root, chat["id"], title=_title(text)) or chat
    rid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    req = {
        "id": rid, "created": time.time(), "status": "pending", "engine": engine, "chat": chat["id"],
        "path": body.get("path") or "", "instruction": text,
        "selection": body.get("selection") or None, "comments": body.get("comments") or [],
        "attachments": [a for a in (body.get("attachments") or []) if isinstance(a, str)],
        "result": "", "changed": [],
    }
    req["model"], req["model_label"] = model_of(settings, engine)   # who will answer: kept with the files it makes
    import studio_kinds
    if studio_kinds.get(body.get("kind")):   # made from a kind on the home page (Slides, Animation, 3D object...)
        req["kind"] = body["kind"]
    import studio_skills
    if studio_skills.get(body.get("skill")):   # made from a skill on the home page: Claude builds in its style
        req["skill"] = body["skill"]
    rules = _rules_paths(root, settings)
    (root / ".studio" / "requests").mkdir(parents=True, exist_ok=True)
    (root / ".studio" / "requests" / (rid + ".md")).write_text(_request_markdown(req, root, rules, chat),
                                                               encoding="utf-8")
    _save_request(root, req)
    update_chat(root, chat["id"])
    if engine == "queue":
        # The open page keeps its version now; Claude in the desktop app answers later. Remember the project's
        # files too, so the studio can list what Claude changed once it answers.
        if req["path"] and hooks.get("snapshot"):
            try:
                hooks["snapshot"](req["path"], "Before Claude: " + text[:80])
            except Exception:  # noqa: BLE001 - history is best effort
                pass
        (root / ".studio" / "requests" / (rid + ".files.json")).write_text(json.dumps(_files_now(root)), encoding="utf-8")
        return {"request": req, "job": None, "chat": chat}
    # Claude Code and the API keep earlier versions of every file they change (open page included) when they
    # finish, so a question changes nothing in History and Undo steps back exactly one message.
    job = {"id": rid, "engine": engine, "state": "running", "log": [], "started": time.time(),
           "project": project, "path": req["path"]}
    with _jobs_lock:
        JOBS[rid] = job
    target = {"claude-code": _run_claude_code, "codex": _run_codex, "own-llm": _run_own_llm}.get(engine, _run_api)
    threading.Thread(target=_one_at_a_time, args=(target, settings, root, req, job, rules, hooks), daemon=True).start()
    return {"request": req, "job": job_status(rid), "chat": chat}


_project_locks = {}
_project_locks_guard = threading.Lock()


def _one_at_a_time(target, settings, root, req, job, rules, hooks):
    """One message at a time per project: a second one waits, so each sees the first one's result and
    keeps its own earlier versions (and continues the same conversation)."""
    with _project_locks_guard:
        lock = _project_locks.setdefault(_key(root), threading.Lock())
    if not lock.acquire(blocking=False):
        _log(job, "Waiting for Claude to finish the previous message in this project…")
        lock.acquire()
    try:
        _catch_up(root, req)
        target(settings, root, req, job, rules, hooks)
    except Exception as e:  # noqa: BLE001 - never leave a message "running"
        _finish(root, req, job, False, "Error: %s" % e)
    finally:
        lock.release()


def view_request(root, r):
    """A request as the editor should see it. While its job runs it shows as pending, whatever the file says;
    one left pending by a studio that has since stopped (no job here, older than a minute) is marked stopped."""
    if r.get("engine") not in RUN_ENGINES:
        return r
    with _jobs_lock:
        j = JOBS.get(r.get("id"))
        running = bool(j) and j.get("state") == "running"
    if running:
        return dict(r, status="pending")
    if not j and r.get("status") == "pending" and time.time() - (r.get("created") or 0) > 60:
        r = dict(r, status="error", updated=time.time(),
                 result="Stopped: Design Studio was closed or restarted while Claude was working on this. "
                        "Files Claude had already changed are on disk; History may not list them. Send the message again to continue.")
        try:
            _save_request(Path(root), r)
        except OSError:
            pass
    return r


def _title(text):
    t = re.sub(r"\s+", " ", text or "").strip()
    return (t[:57] + "…") if len(t) > 58 else (t or "New chat")


def job_status(jid):
    with _jobs_lock:
        j = JOBS.get(jid)
        if not j:
            return {"id": jid, "state": "unknown"}
        return {k: (list(v) if isinstance(v, list) else v) for k, v in j.items() if not k.startswith("_")}


def stop(jid):
    """Stop a running Claude job (the owner pressed Stop): the turn running now is ended and no further turn starts.
    Files Claude already changed stay; they keep their earlier versions in History."""
    with _jobs_lock:
        j = JOBS.get(jid)
        if not j or j.get("state") != "running":
            return False
        j["stopping"] = True
        proc = j.get("_proc")
    if proc is not None and proc.poll() is None:
        _kill_tree(proc)
    _log(j, "Stopped by the owner.")
    return True


def _kill_tree(proc):
    """End a process and everything it started (a launcher's children outlive a plain kill). Outside Windows they are one group, because
    the process was started with start_new_session. What an AI engine runs is in a group of its own again, and only the engine can end it:
    so it is asked first, as by Ctrl+C, and has five seconds."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            try:
                os.killpg(proc.pid, signal.SIGINT)
                end = time.monotonic() + 5
                while proc.poll() is None and time.monotonic() < end:
                    time.sleep(0.05)
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):   # it has no group of its own, or nobody is left in it (a Mac refuses then)
                pass
        if proc.poll() is None:
            proc.kill()
    except (OSError, subprocess.SubprocessError):
        pass


def _log(job, text):
    with _jobs_lock:
        job["log"].append(text)
        if len(job["log"]) > 400:
            del job["log"][:100]


def _keep_blocks(first, second):
    """The check turn's reply replaces the first one. Claude is asked to give its reply again in plain words, and may
    drop the questions or next-step block the first reply carried; keep those, so their buttons still show."""
    if not second:
        return first
    for name in ("questions", "next"):
        m = re.search(r"```%s\s*[\s\S]*?```" % name, first or "", re.I)
        if m and not re.search(r"```%s\b" % name, second, re.I):
            second = second.rstrip() + "\n\n" + m.group(0)
    return second


STEP_WORDS = (("Read", "Reading"), ("Edit", "Editing"), ("MultiEdit", "Editing"), ("Write", "Writing"), ("Bash", "Running"),
              ("PowerShell", "Running"), ("Glob", "Listing files"), ("LS", "Listing files"), ("Grep", "Searching files"),
              ("WebSearch", "Searching the web"), ("WebFetch", "Reading the web"), ("TodoWrite", "Planning"),
              ("RenderPage", "Checking the picture"), ("BrandCheck", "Checking the brand"), ("AskOwner", "Asking you"))


def steps_of(log):
    """What Claude did, in a line shown above a reply: "Reading ×4, Editing, Checking the picture".
    From the job's log: tool calls ("→ Read path") and the studio's own check step."""
    words = dict(STEP_WORDS)
    out = []
    for line in log or []:
        if line.startswith("→ "):
            w = words.get(line[2:].split(" ", 1)[0])
        elif line.startswith(("Showing Claude the result", "Showing Codex the result")):
            w = "Checking the picture"
        else:
            w = None
        if not w:
            continue
        if out and out[-1][0] == w:
            out[-1][1] += 1
        else:
            out.append([w, 1])
    return [{"what": w, "n": n} for w, n in out[:12]]


_moves = []   # (the project's folder, when, the old name, the new one) of what was renamed since the studio started, for _catch_up


def _key(root):
    return studio_system.as_compared(str(Path(root).resolve()))


def _moved(path, old_rel, new_rel):
    """A path in the project after the file, or a folder around it, was renamed."""
    return new_rel + path[len(old_rel):] if isinstance(path, str) and (path == old_rel or path.startswith(old_rel + "/")) else path


def name_now(root, rel):
    """The name a file has now, when somebody asks for it by one it had before it (or a folder around it) was renamed."""
    for folder, _, old_rel, new_rel in list(_moves):
        if folder == _key(root) and _moved(rel, old_rel, new_rel) != rel and not (Path(root) / rel).exists():
            rel = _moved(rel, old_rel, new_rel)
    return rel


def _move_request(root, req, old_rel, new_rel):
    """A message takes the new name of its page and of the files attached to it, also in the text an AI has yet to read."""
    names = [req.get("path")] + (req.get("attachments") or [])
    now = [_moved(n, old_rel, new_rel) for n in names]
    if now == names:
        return False
    req["path"], req["attachments"] = now[0], now[1:]
    f = Path(root) / ".studio" / "requests" / (req["id"] + ".md")
    if req.get("status") == "pending" and f.is_file():
        text = f.read_text(encoding="utf-8")
        for a, b in zip(names, now):
            if a != b:
                text = text.replace("`%s`" % a, "`%s`" % b)
        f.write_text(text, encoding="utf-8")
    return True


def _catch_up(root, req, *before):
    """What the owner renamed since this message was sent, or since the last look, is not the AI's doing: the message and the lists of the
    files as they were before it (path: anything) take the new names."""
    since, req["looked"] = req.get("looked") or req.get("created") or 0, time.time()
    for folder, when, old_rel, new_rel in list(_moves):
        if folder == _key(root) and since < when:
            _move_request(root, req, old_rel, new_rel)
            for files in before:
                for p in [p for p in files if _moved(p, old_rel, new_rel) != p]:
                    files[_moved(p, old_rel, new_rel)] = files.pop(p)


def _tell(req, text):
    """Something about a file that the owner is to be told, in the reply (see _finish)."""
    req.setdefault("notes", []).append(text)


def _finish(root, req, job, ok, result):
    notes = req.pop("notes", None)
    if notes:
        result = ((result or "").rstrip() + "\n\n" + "\n".join("- " + n for n in notes)).strip()
    with _jobs_lock:
        log = list(job.get("log") or [])
    req["status"] = "done" if ok else "error"
    req["result"] = result
    req["updated"] = time.time()
    req["steps"] = steps_of(log)   # the reply's step line, and its details when opened
    notes = [x for x in log[:-60] if x in (job.get("notes") or ())]   # what the owner should know stays, however long the log
    req["log"] = notes + log[len(notes) - 60:]
    try:
        _catch_up(root, req)
        req.pop("looked", None)
        _save_request(root, req)
    finally:   # now, and not before: who sees that it is done asks for the answer at once
        with _jobs_lock:
            job["result"] = result
            job["ended"] = time.time()
            job["state"] = "done" if ok else "error"


# ---------------------------------------------------------------- what changed in the project

def _text_state(root):
    """Every text file of the project (not .studio) with its mtime and content, for undo after Claude works."""
    state, closed = {}, 0   # (closed: files that stay refused. There can be many, and each would be waited for)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".studio"]
        for n in filenames:
            p = Path(dirpath) / n
            if p.suffix.lower() not in TEXT_EXT or studio_system.passing(n):
                continue
            try:
                st = p.stat()
                if st.st_size > 20 * 1024 * 1024:   # pages with inlined pictures can pass 3 MB
                    continue
                state[p.relative_to(root).as_posix()] = (st.st_mtime_ns, studio_system.patiently(p.read_bytes) if closed < 3 else p.read_bytes())
            except PermissionError:
                closed += 1
            except OSError:
                continue
    return state


def _files_now(root):
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".studio"]
        for n in filenames:
            if studio_system.passing(n):
                continue
            p = Path(dirpath) / n
            try:
                out[p.relative_to(root).as_posix()] = p.stat().st_mtime_ns
            except OSError:
                pass
    return out


def _tell_encoding(req, rel, before, after):
    """Claude Code and Codex write a file themselves, and what they do with a page that is not UTF-8 is up to them: one may read it
    as UTF-8 and save it so, and every letter it could not read is lost in the new file. The studio cannot stop that. It keeps
    the old file (Undo brings it back) and says so."""
    was, was_how = studio_text.decode(before)
    now, now_how = studio_text.decode(after)
    lost = now.count("\ufffd") - was.count("\ufffd")
    if lost > 0:
        _tell(req, "%s: %d letter%s now show%s as \ufffd. %s could not be read when the file was saved again. The file as it was is kept: "
                   "Undo brings it back." % ((rel, 1, "", "s", "It") if lost == 1 else (rel, lost, "s", "", "They")))
    elif was_how.codec != now_how.codec and not any(n.startswith(rel + " ") for n in req.get("notes") or []):   # the studio's own change has said so
        _tell(req, "%s was saved in %s and is now in %s. If it names its encoding itself (a charset line), check that it still says the right one."
                   % (rel, was_how.label, now_how.label))


def _record_changes(root, req, before_text, before_files, hooks):
    """Compare the project with how it was; keep old versions in History; list what changed."""
    if req.get("engine") != "queue":   # for one of those move_requests has done it, in its files
        _catch_up(root, req, before_text, before_files)
    now = _files_now(root)
    changed = []
    label = {"codex": "Before Codex: ", "own-llm": "Before local LLM: "}.get(req.get("engine"), "Before Claude: ") + req["instruction"][:80]
    queued = req.get("engine") == "queue"   # its open page kept its version when the message was sent
    for rel, mt in sorted(now.items()):
        if rel not in before_files:
            changed.append({"path": rel, "kind": "new", "kept": True})
        elif mt != before_files[rel]:
            old = before_text.get(rel)
            kept = queued and rel == req.get("path")
            if old is not None:
                try:
                    now_bytes = studio_system.patiently((root / rel).read_bytes)
                except OSError:
                    now_bytes = None   # changed all the same: its earlier version is kept
                if now_bytes == old[1]:
                    continue
                if hooks.get("snapshot_content"):
                    try:
                        hooks["snapshot_content"](rel, old[1], label)   # the bytes it had, so Undo gives back every letter
                        kept = True
                    except Exception:  # noqa: BLE001
                        pass
                if now_bytes is not None:
                    _tell_encoding(req, rel, old[1], now_bytes)
            changed.append({"path": rel, "kind": "changed", "kept": kept})
    gone = sorted(set(before_files) - set(now))
    if gone:
        # A file Claude deleted goes to the trash with the text it had, when the studio had it.
        trash = root / ".studio" / "trash" / (time.strftime("%Y%m%d-%H%M%S") + "-claude-" + req["id"][-6:])
        for rel in gone:
            kept = False
            if rel in before_text:
                try:
                    (trash / rel).parent.mkdir(parents=True, exist_ok=True)
                    (trash / rel).write_bytes(before_text[rel][1])
                    kept = True
                except OSError:
                    pass
            changed.append({"path": rel, "kind": "deleted", "kept": kept})
    req["changed"] = changed[:200]
    try:
        stamp_authors(root, req, changed)   # who made each file: a line in the page, and .studio/authors.json
    except Exception:  # noqa: BLE001 - the record of who made a file never stops the reply
        pass
    if hooks.get("after_change"):
        for c in changed:
            if c["kind"] != "deleted" and re.search(r"\.html?$", c["path"], re.I):
                try:
                    hooks["after_change"](c["path"])
                except Exception:  # noqa: BLE001
                    pass
    return changed


# ---------------------------------------------------------------- who made each file

AUTHOR_ENGINE = {"claude-code": "claude-code", "api": "claude-api", "queue": "claude-desktop", "codex": "codex",
                 "own-llm": "local-llm"}
AUTHOR_WHO = {"claude-code": "Claude", "claude-api": "Claude", "claude-desktop": "Claude", "codex": "Codex",
              "local-llm": "local LLM"}
_authors_lock = threading.Lock()


def authors_file(root):
    return Path(root) / ".studio" / "authors.json"


def load_authors(root):
    try:
        data = studio_text.read_json(authors_file(root))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def model_of(settings, engine):
    """(model, label) the request records as its maker: the model's id, and its name as the studio shows it."""
    if engine in ("claude-code", "api"):
        m = settings.get("model") or ""
        return m, model_label(m)
    if engine == "codex":
        m = studio_engines.model_name(settings.get("codex_model"))
        return m, m or "default model"
    if engine == "own-llm":
        s = studio_engines.llm_settings(settings)
        return (s["model"] or s["name"] or "local"), studio_engines.label_of(settings)
    return "", ""


def model_label(model):
    m = re.match(r"claude-([a-z]+)-(\d+)-(\d+)$", model or "")
    return "%s %s.%s" % (m.group(1).title(), m.group(2), m.group(3)) if m else (model or "")


def _attr(v):
    return re.sub(r'["<>]|--', "", str(v or ""))[:80]


def _stamp_html(p, rec):
    """A comment near the top of a page saying which engine and model made or changed it; a new line when a different
    one changes it later, so the history stays readable in the file. Never in the visible page or the print."""
    try:
        text, layout = studio_text.sniff(studio_system.patiently(p.read_bytes))   # the page as it is written, in whatever encoding that is
    except OSError:
        return
    lines = re.findall(r'<!-- made-by: engine="([^"]*)" model="([^"]*)"[^>]*-->', text)
    if lines and lines[-1] == (rec["engine"], _attr(rec["model"])):
        return   # the same maker as the last line: nothing new to say
    comment = '<!-- made-by: engine="%s" model="%s" action="%s" date="%s" chat="%s" -->' % (
        _attr(rec["engine"]), _attr(rec["model"]), rec["action"], time.strftime("%Y-%m-%d", time.localtime(rec["time"])),
        _attr(rec.get("chat")))
    nl = "\r\n" if "\r\n" in text else "\n"
    last = None
    for last in re.finditer(r'<!-- made-by: [^>]*-->', text):
        pass
    doctype = re.match(r"﻿?\s*<!doctype[^>]*>", text, re.I)
    if last:
        text = text[:last.end()] + nl + comment + text[last.end():]
    elif doctype:   # after the doctype: a comment before it would put the page in quirks mode
        text = text[:doctype.end()] + nl + comment + text[doctype.end():]
    else:
        text = comment + nl + text
    if layout.strays:
        return   # the whole file would become UTF-8 with this line (studio_text.py, rule 5): that waits for a change of its own
    try:
        data = studio_text.put(text, layout)   # its own encoding and byte order mark; nothing else of it changes
    except UnicodeEncodeError:
        return   # a name in the comment that this encoding has no place for: the page goes without one
    tmp = p.with_name(p.name + ".studio-tmp")
    tmp.write_bytes(data)
    _replace(tmp, p)


def stamp_authors(root, req, changed):
    """Every file an engine made or changed: a record in .studio/authors.json (path → its makers, oldest first) and,
    in an HTML page, a made-by comment."""
    engine = AUTHOR_ENGINE.get(req.get("engine"))
    if not engine or not changed:
        return
    root = Path(root)
    with _authors_lock:
        data = load_authors(root)
        for c in changed:
            if c.get("kind") == "deleted":
                data.pop(c["path"], None)
                continue
            rec = {"engine": engine, "model": req.get("model") or "", "label": req.get("model_label") or "",
                   "action": "created" if c.get("kind") == "new" else "edited", "time": time.time(),
                   "chat": req.get("chat") or "", "request": req.get("id") or ""}
            data[c["path"]] = (data.get(c["path"]) or [])[-49:] + [rec]
            if re.search(r"\.html?$", c["path"], re.I):
                _stamp_html(root / c["path"], rec)
        f = authors_file(root)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + "." + uuid.uuid4().hex[:6] + ".studio-tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        _replace(tmp, f)


def move_author(root, old_rel, new_rel, copy=False):
    """A file renamed (or duplicated) in the studio keeps its record, and so do the files of a folder."""
    with _authors_lock:
        data = load_authors(root)
        on = [p for p in data if _moved(p, old_rel, new_rel) != p]
        if not on:
            return
        for p in on:
            data[_moved(p, old_rel, new_rel)] = data[p] if copy else data.pop(p)
        f = authors_file(root)
        tmp = f.with_name(f.name + "." + uuid.uuid4().hex[:6] + ".studio-tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        _replace(tmp, f)


def move_requests(root, old_rel, new_rel):
    """The chat's messages about a renamed page (or about the pages of a renamed folder) go with it: what they open is the page
    under the name it has now. One that is being answered takes the name when it ends (_catch_up)."""
    root = Path(root)
    _moves.append((_key(root), time.time(), old_rel, new_rel))
    for f in (root / ".studio" / "requests").glob("*.json"):
        waits = f.name.endswith(".files.json")   # the project's files when a message was sent that waits for Claude in the desktop app
        try:
            raw = f.read_text(encoding="utf-8")
            data = json.loads(raw) if waits or old_rel in raw else None
            if not isinstance(data, dict):
                continue
            if waits:
                now = {_moved(p, old_rel, new_rel): m for p, m in data.items()}
                if now != data:
                    f.write_text(json.dumps(now), encoding="utf-8")
                continue
            with _jobs_lock:
                if JOBS.get(data.get("id"), {}).get("state") == "running":
                    continue
            made = [c for c in data.get("changed") or [] if isinstance(c, dict) and c.get("kind") != "deleted" and _moved(c.get("path"), old_rel, new_rel) != c.get("path")]
            for c in made:
                c["path"] = _moved(c["path"], old_rel, new_rel)
            if _move_request(root, data, old_rel, new_rel) or made:
                _save_request(root, data)
        except (OSError, ValueError):
            continue


def _who(rec):
    label = rec.get("label") or model_label(rec.get("model")) or ("default model" if rec.get("engine") == "codex" else "")
    return "%s (%s)" % (AUTHOR_WHO.get(rec.get("engine"), rec.get("engine") or "?"), label) if label else AUTHOR_WHO.get(rec.get("engine"), "?")


def origin_of(root):
    """What a file with no record came from: a project imported from Claude Design, or one made here."""
    try:
        meta = studio_text.read_json(Path(root) / ".studio" / "project.json")
    except (OSError, ValueError):
        meta = {}
    return "Unknown" if isinstance(meta, dict) and meta.get("created") else "From Claude Design"


def author_line(records, origin):
    """ "Made by Claude (Opus 5.5) · Edited by local LLM (Qwen4-35B-A3B)" from a file's records."""
    if not records:
        return origin
    made = records[0] if records[0].get("action") == "created" else None
    maker = _who(made) if made else None
    editors = []
    for r in records[1:] if made else records:
        w = _who(r)
        if w == maker and not editors:
            continue   # the maker's own later edits say nothing new
        if w in editors:
            editors.remove(w)
        editors.append(w)   # the latest editor last
    return ("Made by " + maker if made else origin) + (" · Edited by " + ", ".join(editors[-3:]) if editors else "")


def _comment_records(text):
    out = []
    for m in re.finditer(r'<!-- made-by: engine="([^"]*)" model="([^"]*)" action="([^"]*)" date="([^"]*)"', text or ""):
        out.append({"engine": m.group(1), "model": m.group(2), "action": m.group(3), "date": m.group(4)})
    return out


def authors_view(root, paths=None):
    """For the editor: each file's maker line and a short name for its label. A file with no record in authors.json
    falls back to the made-by comments in it (a page copied with them), then to where the project came from."""
    root = Path(root)
    data = load_authors(root)
    origin = origin_of(root)
    out = {}
    for rel in paths if paths is not None else list(data):
        recs = data.get(rel) or []
        if not recs and re.search(r"\.html?$", rel, re.I):
            try:
                with open(root / rel, "rb") as f:
                    recs = _comment_records(studio_text.sniff(f.read(12000))[0][:6000])   # the made-by lines are near the top, in any encoding
            except OSError:
                recs = []
        if recs:
            last = recs[-1]
            out[rel] = {"label": author_line(recs, origin), "short": AUTHOR_WHO.get(last.get("engine"), "?").replace("local LLM", "Local LLM"),
                        "engine": last.get("engine")}
    return {"authors": out, "origin": origin}


def settle_queue(root, hooks=None):
    """For queued messages Claude has answered: list the files that changed since the message was sent."""
    root = Path(root)
    d = root / ".studio" / "requests"
    for f in d.glob("*.files.json"):
        rid = f.name[:-len(".files.json")]
        rf = d / (rid + ".json")
        try:
            req = studio_text.read_json(rf)
        except (OSError, ValueError):
            continue
        if req.get("status") not in ("done", "error", "cancelled"):
            continue
        if req.get("status") != "cancelled" and not req.get("changed"):
            try:
                before = studio_text.read_json(f)
            except (OSError, ValueError):
                before = {}
            _record_changes(root, req, {}, before, hooks or {})
            try:   # read it again: Claude may have improved its reply while the project was being compared
                fresh = studio_text.read_json(rf)
            except (OSError, ValueError):
                fresh = req
            fresh["changed"] = req["changed"]
            _save_request(root, fresh)
        try:
            f.unlink()
        except OSError:
            pass


# ---------------------------------------------------------------- claude-code engine

def _audit(page):
    """The brand audit's problems for a page, or None when the tool is missing."""
    import importlib.util
    tool = Path(__file__).resolve().parent / studio_brand.AUDIT_TOOL if studio_brand.AUDIT_TOOL else None
    if not tool or not tool.exists() or not page.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location("brand_audit", tool)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return list(mod.audit(page, False))
    except Exception:  # noqa: BLE001
        return None


TURN_LIMIT = 20 * 60   # seconds one Claude Code turn may take


def _no_shell(root, req):
    """A request made with a skill, or in a project that holds one (skills/<name>/SKILL.md), runs with no shell tools,
    whatever the owner's own Claude Code settings allow: a skill is someone else's instructions, and a design never needs
    a shell (Claude reads and writes files; the studio takes the pictures)."""
    return bool(req.get("skill")) or any((Path(root) / "skills").glob("*/SKILL.md"))


def _off_limits(root):
    """What a project's own Claude Code settings keep Claude away from: their `deny` rules, and their `ask` rules, because
    nobody is there to be asked. The settings themselves aren't used (see _claude_turn), but these can only take away."""
    out = []
    for name in ("settings.json", "settings.local.json"):
        try:
            rules = json.loads((Path(root) / ".claude" / name).read_text(encoding="utf-8-sig"))["permissions"]
            out += [r for kind in ("deny", "ask") if isinstance(rules.get(kind), list) for r in rules[kind] if isinstance(r, str)]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue   # no such file, or not one Claude Code could read either
    # Tool or Tool(what), as Claude Code wants a rule: it skips anything else, and here that could pass for a start option
    return [r for r in dict.fromkeys(out) if re.fullmatch(r"[A-Za-z*][\w*.:-]*(\(.+\))?", r, re.S)]


def _claude_version(exe, changed):
    """(2, 1, 353) for this Claude Code, or None. `changed` is when the program last changed, so an update is asked anew."""
    key = (str(exe), changed)
    if key not in _versions:
        try:
            said = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace",
                                  stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (OSError, subprocess.SubprocessError):
            said = ""
        m = re.match(r"\s*(\d+)\.(\d+)\.(\d+)", said)
        _versions[key] = tuple(int(n) for n in m.groups()) if m else None
    return _versions[key]


_versions = {}
NEEDED = (2, 1, 314)   # older ones still take some of a project's settings, and don't know the limit in _write_here


LOAD_RULES = {"CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD": "1"}   # load the written rules of a folder named with --add-dir


def _write_here(root, rules):
    """--settings for Claude Code: its file tools change files only in the project (from 2.1.314 on) and beside the owner's own
    rule files (rules_files in the settings). Commands and helper programs the owner's own settings allow aren't held back."""
    beside = sorted({str(p.parent) for p in rules if root not in p.parents and p.parent != root})
    return json.dumps({"permissions": dict({"blockWritesOutsideWorkingDirectories": True}, **({"additionalDirectories": beside} if beside else {}))})


def _claude_turn(exe, settings, root, rules, prompt, job, resume=None, tools=(), files=True, brief=True, limit=None, deny=()):
    """One headless Claude Code turn in the project folder. Returns (ok, reply, session_id, acted):
    acted says whether Claude got as far as doing anything (a reply or a tool call).
    files=False: no file tools at all (only `tools`), as for a page's web research; brief=False: no designer's brief.
    It isn't started when it is too old for the model. It runs on the settings in the owner's user folder only. What is set up in the project can start programs, and a project
    may come from someone else, so of that only what it puts off limits is kept (_off_limits). Its written rules still load,
    as in any Claude Code: that is what --add-dir with the project's own folder and LOAD_RULES are for (CLAUDE.md with the
    files it names, .claude/CLAUDE.md and .claude/rules). Where its file tools may write: _write_here."""
    if _model_needs(exe, settings):
        return False, _model_needs(exe, settings), resume, False
    cmd = [str(exe), "-p", prompt, "--permission-mode", "acceptEdits" if files else "default", "--permission-prompts", "none",
           "--setting-sources", "user", "--settings", _write_here(root, rules if files else ()), "--add-dir", str(root),
           "--output-format", "stream-json", "--verbose"]
    if brief and BRIEF.is_file():
        cmd += ["--append-system-prompt-file", str(BRIEF)]
    elif not files and _agents_md(root):   # a turn that can't open the file
        cmd += ["--append-system-prompt-file", str(_agents_md(root)[0])]
    if settings.get("model"):
        cmd += ["--model", settings["model"]]
    if resume:
        cmd += ["--resume", resume]
    cmd += ["--allowedTools", *(("Read", "Edit", "Write", "Glob", "Grep") if files else ()), *tools]
    if not files:   # and refuse the rest outright, whatever the owner's own Claude Code settings allow
        deny = ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit", "Glob", "Grep", "Bash", "PowerShell", "Task", "Agent")
    refused = [*deny, *_off_limits(root)]   # deny: tools refused for this turn whatever the owner's settings allow (a skill's turn: no shell)
    if refused:
        cmd += ["--disallowedTools", *refused]
    reply, sid, err, acted = "", resume, None, False
    if job.get("stopping"):
        return False, STOPPED, resume, False
    try:
        proc = subprocess.Popen(cmd, cwd=str(root), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", env=dict(os.environ, **LOAD_RULES),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), start_new_session=True)   # see _kill_tree
    except OSError as e:
        if getattr(e, "winerror", None) != 206 and (os.name == "nt" or e.errno != errno.E2BIG):   # the system takes no longer command line
            raise
        return False, "The project's `deny` and `ask` rules (in `.claude`), or a page's question, are too long to hand to Claude Code.", resume, False
    with _jobs_lock:
        job["_proc"] = proc
    timed_out = threading.Event()

    def watchdog():   # a turn that goes silent is stopped too, not only one that keeps talking
        if proc.poll() is None:
            timed_out.set()
            _kill_tree(proc)
    timer = threading.Timer(limit or TURN_LIMIT, watchdog)
    timer.daemon = True
    timer.start()
    other = []
    try:
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except ValueError:
                ev = None
            if not isinstance(ev, dict):   # stderr text, or JSON that is not an event
                other.append(line)
                _log(job, line[:300])
                continue
            if ev.get("session_id"):
                sid = ev["session_id"]
            t = ev.get("type")
            if t == "assistant":
                for block in (ev.get("message") or {}).get("content") or []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text" and str(block.get("text", "")).strip():
                        acted = True
                        _log(job, str(block["text"]).strip()[:600])
                    elif block.get("type") == "tool_use":
                        acted = True
                        inp = block.get("input") or {}
                        target = inp.get("file_path") or inp.get("pattern") or inp.get("path") or ""
                        _log(job, "→ %s %s" % (block.get("name"), str(target).replace(str(root), "").lstrip("\\/")))
            elif t == "result":
                reply = ev.get("result") or ""
                if ev.get("is_error"):
                    err = reply or "Claude Code reported an error"
        try:
            code = proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            code = proc.wait(timeout=30)
    finally:
        timer.cancel()
        if proc.poll() is None:
            _kill_tree(proc)
    with _jobs_lock:
        job.pop("_proc", None)
    if job.get("stopping"):
        err = STOPPED
    elif timed_out.is_set():
        err = "stopped after %d minutes" % ((limit or TURN_LIMIT) // 60)
    elif err is None and code != 0:
        err = " ".join(other)[-400:] or "Claude Code exited with code %s" % code
    if err and "issue with the selected model" in err:   # its own words go on with an option for the terminal
        err = "Claude Code can't use %s with your account. Choose another model in the menu under the chat's box. (On an Enterprise plan, an admin has to allow a new one first.)" % model_label(settings.get("model"))
    return (err is None), (reply if err is None else err), sid, acted


def _run_claude_code(settings, root, req, job, rules, hooks):
    exe, notes = find_claude(settings), []
    settings, instead = _with_model(exe, settings)
    if instead:
        req["model"], req["model_label"] = model_of(settings, "claude-code")   # the one that answers: named on the files it makes
        notes.append(instead)
    if any((Path(root) / name).exists() for name in (".mcp.json", ".claude/settings.json", ".claude/settings.local.json", ".claude/skills",
                                                     ".claude/agents", ".claude/commands")):
        notes.append("This project has Claude Code settings of its own (.claude or .mcp.json). They aren't used here, except for their deny and ask rules.")
    version = _claude_version(exe, exe.stat().st_mtime) if exe else None
    if version and version < NEEDED:
        notes.append("Your Claude Code is %d.%d.%d. Before 2.1.314 it still takes some of a project's settings, and its file tools can change files"
                     " outside the project. Settings, AI engine, shows which program the studio uses: update that one." % version)
    _run_agent(settings, root, req, job, rules, hooks,
               {"name": "Claude Code", "who": "Claude", "exe": exe, "turn": _claude_turn, "session": "session", "notes": notes})


def _codex_turn(exe, settings, root, rules, prompt, job, **kw):
    """One Codex turn, with the studio's log, Stop and time limit (studio_engines.codex_turn)."""
    return studio_engines.codex_turn(exe, settings, root, rules, prompt, job, log=_log, kill=_kill_tree, stopped=STOPPED,
                                     turn_limit=TURN_LIMIT, brief_file=BRIEF, **kw)


def _run_codex(settings, root, req, job, rules, hooks):
    """Codex works as Claude Code does: the page pictured first, one conversation per chat (kept apart from Claude
    Code's), the result pictured, measured and checked. A research report gets no web here: Codex runs sandboxed."""
    own = Path(root) / ".codex"   # Codex follows it when a folder around the project is trusted, and it can start programs
    if own.is_dir() and any(own.iterdir()):   # Codex itself has left empty ones behind
        _finish(root, req, job, False, "Codex wasn't started: this project has its own Codex settings (a `.codex` folder), and those can start programs"
                " on this PC. To use Codex here, move that folder out of `%s` and send the message again. Codex then uses only your own settings."
                " Or choose another engine in Settings on the PC." % root)
        return
    _run_agent(settings, root, req, job, rules, hooks,
               {"name": "Codex", "who": "Codex", "exe": studio_engines.find_codex(settings), "turn": _codex_turn,
                "session": "codex_session", "model_of": studio_engines.codex_model_used})


def _run_agent(settings, root, req, job, rules, hooks, agent):
    """A message to an agent that works in the project folder itself (Claude Code or Codex)."""
    exe, turn, who = agent["exe"], agent["turn"], agent["who"]
    if not exe:
        _finish(root, req, job, False, "%s was not found on this PC. Choose another engine in Settings." % agent["name"])
        return
    port = settings.get("_port")
    rid, rel = req["id"], req.get("path") or ""
    sel = req.get("selection") or {}
    rq = ".studio/requests/" + rid
    before_text, before_files, recorded = None, None, False
    try:
        before_text, before_files = _text_state(root), _files_now(root)
        page = (root / rel) if rel else None
        house = house_project(root)   # the brand audit runs only on the house brand's projects
        before_audit = _audit(page) if page and house else None
        pictures = False
        if page and port and settings.get("show_claude_pictures", True) and re.search(r"\.html?$", rel, re.I):
            try:
                import studio_render
                studio_render.page_shot(settings, port, root, job["project"], rel, root / (rq + "-before.png"),
                                        highlight=sel.get("css"))
                pictures = True
                _log(job, "Pictured the open page for %s." % who)
            except Exception as e:  # noqa: BLE001
                _log(job, "Could not picture the page: %s" % e)
        # A research report needs the web; every other message works on the project's files only.
        extra = ("WebSearch", "WebFetch") if req.get("kind") == "research" else ()
        prompt = ("New message from the owner in this project's chat. Read %s.md and do what it asks:"
                  " answer, change or make files in this project folder as needed." % rq
                  + (" The open page as the owner sees it is %s-before.png%s; look at it first."
                     % (rq, " (the selected element is outlined in red)" if sel.get("css") else "") if pictures else "")
                  + " When you have finished, reply to the owner in plain words.")
        chat = get_chat(root, req["chat"]) or {}
        session = chat.get(agent["session"]) or None
        job["notes"] = agent.get("notes") or []
        for note in job["notes"]:
            _log(job, note)
        _log(job, ("Continuing the chat with %s…" if session else "Starting %s…") % agent["name"])
        deny = ("Bash", "PowerShell", "Task", "Agent") if _no_shell(root, req) else ()
        ok, reply, sid, acted = turn(exe, settings, root, rules, prompt, job, resume=session, tools=extra, deny=deny)
        untouched = all(before_files.get(p) == m for p, m in _files_now(root).items()) and len(_files_now(root)) == len(before_files)
        if not ok and session and not acted and untouched and not job.get("stopping"):
            # Only when Claude never got started (an old conversation that cannot be continued): a retry after
            # work was done would repeat the request on top of it.
            _log(job, "The earlier conversation could not be continued; starting a new one.")
            ok, reply, sid, acted = turn(exe, settings, root, rules, prompt, job, resume=None, tools=extra, deny=deny)
        if not ok and job.get("stopping"):
            # stopped by the owner: keep what was done, with its History, and say so
            if sid:
                update_chat(root, req["chat"], **{agent["session"]: sid, "turns": (chat.get("turns") or 0) + 1})
            _record_changes(root, req, before_text, before_files, hooks)
            recorded = True
            _finish(root, req, job, False, STOPPED)
            return
        if not ok:
            raise RuntimeError(reply)
        if sid:
            update_chat(root, req["chat"], **{agent["session"]: sid, "turns": (chat.get("turns") or 0) + 1})
            used = agent["model_of"](sid) if agent.get("model_of") else ""
            if used:   # the model Codex chose for the account: named on the files it makes
                req["model"] = req["model_label"] = used
        # Look at the result the way a designer would: the open page if it changed, else a new page.
        changed_now = {p for p, m in _files_now(root).items() if before_files.get(p) != m}
        look = rel if rel in changed_now else next((p for p in sorted(changed_now) if re.search(r"\.html?$", p, re.I)
                                                    and p not in before_files), None)
        # The check repeats while Claude keeps changing files in it: a fix made after the last picture is pictured
        # and checked too, up to check_rounds pictures, so the owner never gets a fix nobody has looked at.
        rounds = max(1, min(4, int(settings.get("check_rounds", 3) or 1)))
        for n in range(1, rounds + 1) if look and port and sid and settings.get("check_after_edit", True) else ():
            suffix = "" if n == 1 else "-%d" % n
            before_check = _files_now(root)
            try:
                import studio_render
                shot = "%s-after%s.png" % (rq, suffix)
                studio_render.page_shot(settings, port, root, job["project"], look, root / shot)
                after_audit = _audit(root / look) if house else None
                new = [p for p in (after_audit or []) if p not in ((before_audit or []) if look == rel else [])]
                if n == 1:
                    msg = ("The page %s is now rendered in %s. Look at it and check that it is right and that"
                           " nothing moved, overflowed or broke." % (look, shot))
                else:
                    msg = ("You changed files after the last picture, so the studio pictured the page again: %s is now"
                           " rendered in %s. Check that your fix worked and that it broke nothing else." % (look, shot))
                if n == rounds:
                    msg += (" This is the last picture the studio shows you for this message: if you change anything now,"
                            " say in your reply what is not yet seen in a picture.")
                # an animation: a filmstrip of stills, so the motion can be judged, not only its last frame
                try:
                    stills = studio_render.anim_stills(settings, port, root, job["project"], look, root / (rq + "-film" + suffix))
                except Exception as e:  # noqa: BLE001
                    stills = []
                    _log(job, "Could not picture the animation's moments: %s" % e)
                if stills:
                    msg += (" It is an animation, so that picture is its last frame; here it is as a filmstrip, one picture"
                            " per moment: " + "; ".join("%s (%.2f s, %s)" % (p.relative_to(root).as_posix(), t, what) for p, t, what in stills)
                            + ". Look at them in order: check the story reads, text stays long enough to read, nothing jumps"
                            " at a scene change, and nothing that should be on screen is missing.")
                if new:
                    msg += " The brand check reports: " + "; ".join(new) + ". Fix the ones your work caused."
                try:
                    measured = studio_render.describe_measure(studio_render.measure(settings, port, job["project"], look))
                except Exception:  # noqa: BLE001
                    measured = ""
                if measured:
                    msg += ("\n\nMeasured in the rendered page by the studio (exact figures; use them, do not estimate):\n"
                            + measured + "\nFix any problem listed that your work caused or touched.")
                msg += " If anything is wrong, fix it. Then give your reply to the owner again, in plain words."
                _log(job, ("Showing %s the result" if n == 1 else "Showing %s its fix") % who
                     + (" and %d brand-check problem(s)…" % len(new) if new else "…"))
                ok2, reply2, sid2, _ = turn(exe, settings, root, rules, msg, job, resume=sid, tools=extra, deny=deny)
                if not ok2:
                    _log(job, "The check turn failed: " + reply2[:300])
                    break
                reply = _keep_blocks(reply, reply2)
                if sid2:
                    sid = sid2
                    update_chat(root, req["chat"], **{agent["session"]: sid2})
            except Exception as e:  # noqa: BLE001
                _log(job, "Could not check the result: %s" % e)
                break
            if job.get("stopping") or _files_now(root) == before_check:
                break   # nothing changed in this check: what Claude last saw is what the owner gets
        try:
            saved = studio_text.read_json(root / (rq + ".json"))
            if saved.get("result") and not reply.strip():
                reply = saved["result"]
        except (OSError, ValueError):
            pass
        _record_changes(root, req, before_text, before_files, hooks)
        recorded = True
        _finish(root, req, job, True, reply.strip() or "Done.")
    except Exception as e:  # noqa: BLE001
        _log(job, "Error: %s" % e)
        if before_text is not None and not recorded:
            # A turn can fail after Claude changed files: keep their earlier versions and list them anyway.
            try:
                _record_changes(root, req, before_text, before_files, hooks)
            except Exception as e2:  # noqa: BLE001
                _log(job, "Could not list the changes: %s" % e2)
        _finish(root, req, job, False, str(e))


# ---------------------------------------------------------------- window.claude.complete for pages

def complete(settings, prompt):
    """What a page's window.claude.complete(prompt) gets: one answer from the Claude API."""
    try:
        import anthropic
    except ImportError:
        raise RuntimeError("window.claude.complete needs the Claude API: pip install anthropic, then ant auth login")
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model=settings.get("model") or MODEL,
        max_tokens=16000,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": str(prompt)}],
    )
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request.")
    return {"text": "".join(b.text for b in msg.content if b.type == "text")}


# ---------------------------------------------------------------- api engine

API_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string", "description": "Your reply to the owner, in plain words."},
        "edits": {
            "type": "array",
            "description": "Exact replacements in existing project files, applied in order. Each `old` must occur exactly once in its file as it stands when the edit is applied.",
            "items": {"type": "object",
                      "properties": {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}},
                      "required": ["path", "old", "new"], "additionalProperties": False},
        },
        "new_files": {
            "type": "array",
            "description": "New text files to create, with paths relative to the project folder.",
            "items": {"type": "object",
                      "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                      "required": ["path", "content"], "additionalProperties": False},
        },
    },
    "required": ["reply", "edits", "new_files"],
    "additionalProperties": False,
}


def _read_rules(rules, limit=60000):
    parts, total = [], 0
    for p in rules:
        try:
            t = studio_text.read(p)
        except OSError:
            continue
        t = t[: max(0, limit - total)]
        if not t:
            break
        parts.append("<rules file=\"%s\">\n%s\n</rules>" % (p.name, t))
        total += len(t)
    return "\n\n".join(parts)


def _inside(root, rel):
    drive = Path(rel).drive.lower()
    if drive.startswith("\\\\") and drive != root.drive.lower():
        return None   # \\computer\share: Windows would call that computer to look
    p = (root / rel).resolve()
    if root.resolve() not in p.parents or ".studio" in [x.casefold() for x in p.relative_to(root.resolve()).parts]:
        return None   # outside the project, or in the studio's own records
    return p


def _run_api(settings, root, req, job, rules, hooks):
    try:
        import anthropic
    except ImportError:
        _finish(root, req, job, False, "The anthropic package is not installed (pip install anthropic).")
        return
    before_text, before_files = _text_state(root), _files_now(root)
    md = (root / ".studio" / "requests" / (req["id"] + ".md")).read_text(encoding="utf-8")
    brief = BRIEF.read_text(encoding="utf-8") if BRIEF.is_file() else ""
    system = brief + "\n\nYou cannot run tools here: return your reply and any file changes in the JSON format asked for.\n\n" + _read_rules(rules)
    content = []
    for a in req.get("attachments") or []:
        p = _inside(root, a)
        if not p or not p.is_file():
            continue
        ext = p.suffix.lower()
        if ext in IMAGE_TYPES and p.stat().st_size < 5 * 1024 * 1024:
            content.append({"type": "image", "source": {"type": "base64", "media_type": IMAGE_TYPES[ext],
                                                         "data": base64.b64encode(p.read_bytes()).decode()}})
        elif ext == ".pdf" and p.stat().st_size < 30 * 1024 * 1024:
            content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                            "data": base64.b64encode(p.read_bytes()).decode()}})
        elif ext in TEXT_EXT:
            content.append({"type": "text", "text": "<file path=\"%s\">\n%s\n</file>" % (a, studio_text.read(p)[:100000])})
    text = md
    if req.get("path"):
        p = _inside(root, req["path"])
        if p and p.is_file():
            text += "\n\n## The open page as it is now (`%s`)\n\n<file>\n%s\n</file>\n" % (req["path"], studio_text.read(p))
    content.append({"type": "text", "text": text})
    history = _chat_history(root, req)
    params = dict(
        model=settings.get("model") or MODEL, max_tokens=64000, system=system,
        messages=history[-20:] + [{"role": "user", "content": content}],
        output_config={"effort": settings.get("effort") or "high", "format": {"type": "json_schema", "schema": API_SCHEMA}},
        cache_control={"type": "ephemeral"},
    )
    client = anthropic.Anthropic()
    _log(job, "Asking %s…" % params["model"])
    try:
        try:
            with client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **params) as stream:
                msg = stream.get_final_message()
        except anthropic.BadRequestError as e:
            _log(job, "Retrying without the fallback option (%s)" % e.message)
            with client.messages.stream(**params) as stream:
                msg = stream.get_final_message()
        if msg.stop_reason == "refusal":
            raise RuntimeError("Claude declined this request.")
        if msg.stop_reason == "max_tokens":
            raise RuntimeError("The answer was cut off (max_tokens). Try a smaller request.")
        if msg.stop_reason == "schema_enforcement_failed":   # from the 5.6 models on: what has come is no whole answer
            raise RuntimeError("Claude's answer didn't keep to the form that the studio reads, so nothing was changed. Send the message once more.")
        data = json.loads(next((b.text for b in msg.content if b.type == "text"), "{}"))
        try:
            _apply_edits(root, data, req)
        except OSError:   # one of several files could not be written, and those before it are: they are listed, and can be undone
            _record_changes(root, req, before_text, before_files, hooks)
            raise
        _record_changes(root, req, before_text, before_files, hooks)
        update_chat(root, req["chat"], turns=(get_chat(root, req["chat"]) or {}).get("turns", 0) + 1)
        _finish(root, req, job, True, data.get("reply") or "Done.")
    except anthropic.AuthenticationError:
        _finish(root, req, job, False, "No valid credentials: run `ant auth login`, or set ANTHROPIC_API_KEY.")
    except anthropic.RateLimitError:
        _finish(root, req, job, False, "Rate limited. Try again in a minute.")
    except anthropic.APIConnectionError:
        _finish(root, req, job, False, "No connection to the Claude API.")
    except anthropic.APIStatusError as e:
        _finish(root, req, job, False, "API error %s: %s" % (e.status_code, e.message))
    except Exception as e:  # noqa: BLE001
        _finish(root, req, job, False, str(e))


def _chat_history(root, req):
    """The chat's earlier messages and replies, oldest first, as user/assistant turns."""
    history = []
    for f in sorted((Path(root) / ".studio" / "requests").glob("*.json")):
        try:
            r = studio_text.read_json(f)
        except ValueError:
            continue
        if r.get("chat") == req["chat"] and r["id"] != req["id"] and r.get("status") == "done":
            history += [{"role": "user", "content": r.get("instruction") or "(no text)"},
                        {"role": "assistant", "content": r.get("result") or "Done."}]
    return history


def _apply_edits(root, data, req=None):
    """An answer's edits and new files (API_SCHEMA's form), all checked before any file is written. A file keeps its own
    encoding and line ends (studio_text.py); what that means for a letter it has no place for goes into the reply (`req`)."""
    pending, was = {}, {}
    for i, ed in enumerate(data.get("edits") or [], 1):
        p = _inside(root, ed.get("path", ""))
        if not p or not p.is_file():
            raise RuntimeError("Edit %d names a file that does not exist: %s" % (i, ed.get("path")))
        if p not in pending:
            was[p] = studio_system.patiently(p.read_bytes)
            pending[p] = studio_text.decode(was[p])[0]
        old = studio_text.lf(ed.get("old") or "")
        if not old or pending[p].count(old) != 1:
            raise RuntimeError("Edit %d could not be applied; nothing was changed." % i)
        pending[p] = pending[p].replace(old, studio_text.lf(ed.get("new") or ""), 1)
    for nf in data.get("new_files") or []:
        p = _inside(root, nf.get("path", ""))
        if not p or p.exists():
            raise RuntimeError("Cannot create %s (outside the project, or it exists)." % nf.get("path"))
        pending[p] = nf.get("content", "")
    made = {p: studio_text.to_bytes(t, was.get(p), p.relative_to(root.resolve()).as_posix()) for p, t in pending.items()}
    for p, (blob, told) in made.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".studio-tmp")
        tmp.write_bytes(blob)
        _replace(tmp, p)
        if told and req is not None:
            _tell(req, told)


# ---------------------------------------------------------------- own-llm engine: the owner's model on this PC

def _fn(name, description, props, required=()):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": props, "required": list(required)}}}


LLM_TOOLS = [
    _fn("list_files", "List the project's files with their sizes.",
        {"folder": {"type": "string", "description": "Only this folder of the project; leave empty for all files."}}),
    _fn("read_file", "Read a text file of the project. Long files come in parts: ask for the next part with start_line.",
        {"path": {"type": "string", "description": "Path relative to the project folder."},
         "start_line": {"type": "integer", "description": "First line to read, from 1."}}, ["path"]),
    _fn("edit_file", "Change an existing file: replace the exact text `old` (copied from the file, found once) with `new`.",
        {"path": {"type": "string"}, "old": {"type": "string", "description": "Exact text now in the file, found exactly once."},
         "new": {"type": "string", "description": "The text that replaces it."}}, ["path", "old", "new"]),
    _fn("write_file", "Create a new text file, or replace a whole file, with this content.",
        {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    _fn("render_page", "Render an HTML page of the project and look at the picture, with its measured page sizes and overflow."
        " Use it after changing a page, to check your work.",
        {"path": {"type": "string", "description": "The page; leave empty for the open page."}}),
    _fn("brand_check", studio_brand.BRAND_CHECK_TOOL,
        {"path": {"type": "string", "description": "The page; leave empty for the open page."}}),
    _fn("ask_owner", "Ask the owner questions only they can answer, instead of guessing. Ends your turn: the owner answers"
        " in the next message.",
        {"intro": {"type": "string", "description": "One short line before the questions."},
         "questions": {"type": "array", "items": {"type": "object", "properties": {
             "text": {"type": "string"}, "options": {"type": "array", "items": {"type": "string"}},
             "multi": {"type": "boolean", "description": "More than one option may be chosen."}}, "required": ["text"]}}},
        ["questions"]),
]
LLM_STEP = {"list_files": "Glob", "read_file": "Read", "edit_file": "Edit", "write_file": "Write",
            "render_page": "RenderPage", "brand_check": "BrandCheck", "ask_owner": "AskOwner"}
LLM_HOW = """## How you work in Design Studio

You act through tools. Call a tool, read its result, then decide the next step. When the work is done, give the owner your reply in plain words WITHOUT calling a tool: that reply ends your turn.

- Read a file with read_file before you change it.
- Change an existing file with edit_file. Copy `old` exactly from the file (same spaces and line breaks), short but found only once. Use write_file for a new file, or to replace a whole small file.
- After you change a page, call render_page and look at the picture. Fix anything that is wrong, then call brand_check on it.
- If only the owner can decide something, call ask_owner instead of guessing.
- Paths are relative to the project folder. You can reach nothing outside it, and nothing on the internet.
- Change only what the message asks. Keep each page's format.
- Your final reply: short, plain words, naming the files you changed or made."""
LLM_JSON_HOW = """## How to answer

You cannot use tools here. Answer with one JSON object only, no words around it and no code fence:
{"reply": "your reply to the owner, in plain words", "edits": [{"path": "file in the project", "old": "exact text now in the file, found once", "new": "the text that replaces it"}], "new_files": [{"path": "new file in the project", "content": "its whole text"}]}
Use edits to change existing files: copy each `old` exactly from the file. Leave edits and new_files empty when the message is a question."""
NO_WEB = ("Web search is not available with your own LLM: it runs on this PC only and Design Studio sends it nothing"
          " over the internet. This report uses only what is in the project and what the model already knows.")


def _picture(settings, root, project, rel, out, scale=0.5):
    """A page pictured for the model, at half size (a picture costs it reading time)."""
    import studio_render
    studio_render.page_shot(settings, settings.get("_port"), root, project, rel, out, scale=scale)
    return base64.b64encode(out.read_bytes()).decode("ascii")


def _llm_tool(ctx, name, args):
    """Run one tool call for the owner's model. Returns (text for the model, pictures [(mime, base64)], questions block)."""
    root, req, job, settings = ctx["root"], ctx["req"], ctx["job"], ctx["settings"]
    if not isinstance(args, dict):
        return "The arguments were not a JSON object.", [], None
    rel = str(args.get("path") or "").strip().replace("\\", "/").lstrip("/")
    if name in ("render_page", "brand_check") and not rel:
        rel = req.get("path") or ""
    if name == "list_files":
        folder = str(args.get("folder") or "").strip("/\\ ")
        top = root.resolve()   # as _inside has it: the projects folder can be a link to another disk
        base = _inside(root, folder) if folder else top
        if not base or not base.is_dir():
            return "There is no folder %s in the project." % folder, [], None
        rows = []
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d.lower() != ".studio")
            for n in sorted(filenames):
                if studio_system.passing(n):
                    continue
                p = Path(dirpath) / n
                try:
                    rows.append("%s (%s KB)" % (p.relative_to(top).as_posix(), max(1, round(p.stat().st_size / 1024))))
                except OSError:
                    continue
        more = len(rows) - 400
        return "\n".join(rows[:400]) + ("\n…and %d more" % more if more > 0 else "") or "(no files)", [], None
    if name == "ask_owner":
        qs = []
        for i, q in enumerate(args.get("questions") or [], 1):
            if isinstance(q, dict) and str(q.get("text") or "").strip():
                item = {"id": "q%d" % i, "text": str(q["text"]).strip()[:300]}
                opts = [str(o)[:120] for o in (q.get("options") or []) if str(o).strip()][:8]
                if opts:
                    item["options"] = opts
                if q.get("multi"):
                    item["multi"] = True
                qs.append(item)
        if not qs:
            return "Give at least one question with its text.", [], None
        block = "```questions\n" + json.dumps({"intro": str(args.get("intro") or "A few questions first:")[:300], "questions": qs[:6]},
                                               ensure_ascii=False) + "\n```"
        return "The questions are shown to the owner. End your turn now.", [], block
    p = _inside(root, rel) if rel else None
    if not p:
        return "Give a path inside the project (not .studio, nothing outside it).", [], None
    if name == "read_file":
        if not p.is_file():
            return "There is no file %s. Call list_files to see the files." % rel, [], None
        ext = p.suffix.lower()
        if ext in IMAGE_TYPES:
            if ctx["images"] and p.stat().st_size < 8 * 1024 * 1024:
                return "%s is a picture; it follows." % rel, [(IMAGE_TYPES[ext], base64.b64encode(p.read_bytes()).decode("ascii"))], None
            return "%s is a picture, which cannot be read as text." % rel, [], None
        if ext not in TEXT_EXT:
            return "%s is not a text file." % rel, [], None
        lines = studio_text.read(p).splitlines(keepends=True)
        start = max(1, int(args.get("start_line") or 1))
        out, size, end = [], 0, start - 1
        for line in lines[start - 1:]:
            if size + len(line) > 40000 and out:
                break
            out.append(line)
            size += len(line)
            end += 1
        head = "[%s: lines %d-%d of %d%s]\n" % (rel, start, end, len(lines),
                                                 "; read on with start_line=%d" % (end + 1) if end < len(lines) else "")
        return head + "".join(out), [], None
    if name in ("write_file", "edit_file"):
        if p.suffix.lower() not in TEXT_EXT:
            return "Only text files (pages, styles, scripts, data, notes) can be written.", [], None
        if name == "edit_file":
            if not p.is_file():
                return "There is no file %s to edit; use write_file to make a new one." % rel, [], None
            old, new = studio_text.lf(str(args.get("old") or "")), studio_text.lf(str(args.get("new") if args.get("new") is not None else ""))
            cur = studio_text.read(p)
            n = cur.count(old) if old else 0
            if n != 1:
                return ("`old` was not found in %s: read the file again and copy the text exactly." % rel if n == 0 else
                        "`old` is found %d times in %s: include more of the text around it so it is found once." % (n, rel)), [], None
            text, verb = cur.replace(old, new, 1), "Edited"
        else:
            text = str(args.get("content") or "")
            if len(text) > 3 * 1024 * 1024:
                return "That is too long for one file.", [], None
            verb = "Replaced" if p.exists() else "Created"
        p.parent.mkdir(parents=True, exist_ok=True)
        blob, told = studio_text.to_bytes(text, studio_system.patiently(p.read_bytes) if p.is_file() else None, rel)   # a file keeps its own encoding and line ends
        tmp = p.with_name(p.name + ".studio-tmp")
        tmp.write_bytes(blob)
        _replace(tmp, p)
        ctx["wrote"] = True
        if told:   # the model hears it, and the owner reads it in the reply
            _tell(req, told)
        return "%s %s (%d lines)." % (verb, rel, text.count("\n") + 1) + (" " + told if told else ""), [], None
    if name == "render_page":
        if not re.search(r"\.html?$", rel, re.I) or not p.is_file():
            return "render_page needs an HTML page of the project.", [], None
        if not settings.get("_port"):
            return "Pages cannot be rendered just now.", [], None
        ctx["shots"] += 1
        out = root / (".studio/requests/%s-llm-%d.png" % (req["id"], ctx["shots"]))
        try:
            b64 = _picture(settings, root, ctx["project"], rel, out)
        except Exception as e:  # noqa: BLE001
            return "The page could not be rendered: %s" % e, [], None
        try:
            import studio_render
            measured = studio_render.describe_measure(studio_render.measure(settings, settings.get("_port"), ctx["project"], rel))
        except Exception:  # noqa: BLE001
            measured = ""
        text = "Rendered %s." % rel + ("\nMeasured in the rendered page (exact figures):\n" + measured if measured else "")
        if ctx["images"]:
            return text + "\nThe picture follows (at half size).", [("image/png", b64)], None
        return text + "\n(Pictures are turned off for your LLM in Settings, so only the measures are given.)", [], None
    if name == "brand_check":
        if not ctx["house"]:
            return studio_brand.NOT_HOUSE_TOOL, [], None
        problems = _audit(p)
        if problems is None:
            return "The brand check could not run on %s." % rel, [], None
        return ("Brand check of %s: no problems." % rel) if not problems else ("Brand check of %s:\n- " % rel + "\n- ".join(problems)), [], None
    return "There is no tool called %s." % name, [], None


def _tokens(messages):
    """About how many tokens the conversation takes (a picture counts about a thousand)."""
    chars, pics = 0, 0
    for m in messages:
        chars += len(str(m.get("content") or ""))
        pics += len(m.get("images") or [])
        for c in m.get("tool_calls") or []:
            chars += len(str((c.get("function") or {}).get("arguments") or ""))
    return int(chars / 3.2) + 1000 * pics


def _make_room(messages, budget):
    """Keep the conversation inside the model's context: older pictures go first, then older tool results are cut."""
    if _tokens(messages) <= budget:
        return True
    with_pics = [i for i, m in enumerate(messages) if m.get("images")]
    for i in with_pics[:-1]:
        messages[i] = dict(messages[i], images=[], content=str(messages[i].get("content") or "") + "\n(picture removed to save room)")
    for i in [i for i, m in enumerate(messages) if m.get("role") == "tool"][:-4]:
        if _tokens(messages) <= budget:
            return True
        c = str(messages[i].get("content") or "")
        if len(c) > 400:
            messages[i] = dict(messages[i], content=c[:300] + "\n…(the rest of this earlier result was removed to save room; read the file again if you need it)")
    return _tokens(messages) <= budget


def _run_own_llm(settings, root, req, job, rules, hooks):
    """The owner's own model works through tools the studio runs for it (list, read, edit and write files in the project,
    picture a page, the brand check, ask the owner), call after call, until it answers without a tool or reaches the step
    limit. A server that takes no tools gets the message once and answers with JSON edits instead (as the API engine)."""
    s = studio_engines.llm_settings(settings)
    who = studio_engines.label_of(settings)
    rid, rel = req["id"], req.get("path") or ""
    before_text, before_files = _text_state(root), _files_now(root)
    house = house_project(root)
    page = (root / rel) if rel else None
    before_audit = _audit(page) if page and house else None
    md = (root / ".studio" / "requests" / (rid + ".md")).read_text(encoding="utf-8")
    brief = BRIEF.read_text(encoding="utf-8") if BRIEF.is_file() else ""
    research = req.get("kind") == "research"
    images = bool(s["images"]) and s["kind"] in ("openai", "ollama")
    use_tools = bool(s["tools"]) and s["kind"] == "openai"
    ctx_size = studio_engines.server_context(settings) or int(s["context"] or 32768)
    rules_text = _read_rules(rules, limit=40000)
    text = md
    if research:
        text += "\n\n" + NO_WEB + " Say so in your reply, and do not invent facts, names, prices or addresses.\n"
    pics = []
    if page and page.is_file():
        body = studio_text.read(page)
        if len(body) <= 40000:
            text += "\n\n## The open page as it is now (`%s`)\n\n<file>\n%s\n</file>\n" % (rel, body)
        else:
            text += "\n\n## The open page (`%s`)\n\nIt is long (%d characters): read it with read_file.\n" % (rel, len(body))
        if images and settings.get("_port") and settings.get("show_claude_pictures", True) and re.search(r"\.html?$", rel, re.I):
            try:
                pics.append(("image/png", _picture(settings, root, job["project"], rel, root / (".studio/requests/%s-before.png" % rid))))
                text += "\nThe picture with this message is the open page as the owner sees it (at half size).\n"
                _log(job, "Pictured the open page for %s." % who)
            except Exception as e:  # noqa: BLE001
                _log(job, "Could not picture the page: %s" % e)
    for a in req.get("attachments") or []:
        p = _inside(root, a)
        if images and p and p.is_file() and p.suffix.lower() in IMAGE_TYPES and p.stat().st_size < 8 * 1024 * 1024:
            pics.append((IMAGE_TYPES[p.suffix.lower()], base64.b64encode(p.read_bytes()).decode("ascii")))
    system = brief + "\n\n" + (LLM_HOW if use_tools else LLM_JSON_HOW) + ("\n\n" + rules_text if rules_text else "")
    budget = int(ctx_size * 0.75)   # room left for the model's thinking and its answer
    head, ask, hist = [{"role": "system", "content": system}], [{"role": "user", "content": text, "images": pics}], _chat_history(root, req)[-12:]
    while hist and _tokens(head + hist + ask) > budget:
        hist = hist[2:]   # the chat's oldest turns go first
    messages = head + hist + ask
    if _tokens(messages) > budget:
        _finish(root, req, job, False, "This message, with its page and rules, is about %s tokens: more than your LLM's context"
                " of %s tokens leaves room for. Raise its context, or use a smaller page." % (format(_tokens(messages), ","), format(ctx_size, ",")))
        return
    _log(job, "Asking %s (about %s tokens)…" % (who, format(_tokens(messages), ",")))
    ctx = {"root": root, "req": req, "job": job, "settings": settings, "project": job["project"], "images": images,
           "house": house, "shots": 0, "wrote": False}
    deadline = time.time() + 2 * TURN_LIMIT
    reply, asked, steps, limit = "", None, 0, int(s["max_steps"] or 40)
    try:
        while True:
            if job.get("stopping"):
                raise InterruptedError("stopped")
            if steps >= limit or time.time() > deadline:
                reply = ("I stopped after %d steps, the limit for one message. " % steps if steps >= limit else
                         "I stopped: this message took longer than %d minutes. " % (2 * TURN_LIMIT // 60)) + \
                        "What I changed so far is kept, with its earlier versions in History. Send \"go on\" to continue."
                break
            try:
                msg = studio_engines.own_llm_step(settings, messages, tools=LLM_TOOLS if use_tools else None,
                                                  timeout=TURN_LIMIT, job=job, json_answer=not use_tools)
            except RuntimeError as e:
                if use_tools and steps == 0 and re.search(r"tool|jinja|function", str(e), re.I):
                    _log(job, "Your LLM's server takes no tools (%s); asking for JSON edits instead." % str(e)[:160])
                    use_tools = False
                    messages[0] = dict(messages[0], content=brief + "\n\n" + LLM_JSON_HOW + ("\n\n" + rules_text if rules_text else ""))
                    continue
                raise
            steps += 1
            content = studio_engines.strip_thinking(msg.get("content"))
            calls = [c for c in msg.get("tool_calls") or [] if isinstance(c, dict)] if use_tools else []
            if not use_tools:   # one answer with JSON edits
                data = studio_engines.parse_json_answer(content)
                if data is None:
                    _log(job, "The answer was not JSON, so it is shown as the reply and no file was changed.")
                    data = {"reply": content}
                _apply_edits(root, data, req)
                reply = str(data.get("reply") or "").strip()
                break
            if not calls:
                reply = content
                break
            if content:
                _log(job, content[:600])
            messages.append({"role": "assistant", "content": content, "tool_calls": calls})
            pictures = []
            for i, c in enumerate(calls):
                fn = c.get("function") or {}
                name = str(fn.get("name") or "")
                raw = fn.get("arguments")
                try:
                    args = raw if isinstance(raw, dict) else json.loads(raw or "{}")
                except ValueError:
                    args = None
                target = (args or {}).get("path") or (args or {}).get("folder") or "" if isinstance(args, dict) else ""
                _log(job, "→ %s %s" % (LLM_STEP.get(name, name), target or (rel if name in ("render_page", "brand_check") else "")))
                result, imgs, block = _llm_tool(ctx, name, args) if args is not None else ("The arguments were not valid JSON.", [], None)
                messages.append({"role": "tool", "tool_call_id": c.get("id") or "call_%d_%d" % (steps, i), "content": result})
                pictures += imgs
                if block:
                    asked = block
            if asked:
                reply = (content + "\n\n" if content else "") + asked
                break
            if pictures:
                messages.append({"role": "user", "content": "The picture(s) from the tool, as asked:", "images": pictures})
            if not _make_room(messages, budget):
                reply = ("The work grew past what your LLM's context of %s tokens holds, so I stopped here. What I changed so far"
                         " is kept, with its earlier versions in History." % format(ctx_size, ","))
                break
    except InterruptedError:
        _record_changes(root, req, before_text, before_files, hooks)
        _finish(root, req, job, False, STOPPED)
        return
    except Exception as e:  # noqa: BLE001 - the server failed, or an edit could not be applied
        _log(job, "Error: %s" % e)
        _record_changes(root, req, before_text, before_files, hooks)
        _finish(root, req, job, False, str(e))
        return
    changed_pages = sorted(p for p, m in _files_now(root).items() if before_files.get(p) != m and re.search(r"\.html?$", p, re.I))
    if house and changed_pages:   # the brand check after the model's last edit, in its reply
        found = []
        for cp in changed_pages[:6]:
            problems = _audit(root / cp) or []
            if cp == rel and before_audit:
                problems = [x for x in problems if x not in before_audit]
            found += ["%s: %s" % (cp, x) for x in problems]
        reply = (reply or "Done.") + ("\n\n**Brand check after the last edit:** " + ("no new problems." if not found else
                                                                                     "\n- " + "\n- ".join(found[:12])))
    if research:
        reply = "_" + NO_WEB + "_\n\n" + (reply or "")
    _record_changes(root, req, before_text, before_files, hooks)
    update_chat(root, req["chat"], turns=(get_chat(root, req["chat"]) or {}).get("turns", 0) + 1)
    _finish(root, req, job, True, (reply or "").strip() or "Done.")
