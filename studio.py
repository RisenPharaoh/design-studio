#!/usr/bin/env python3
"""Design Studio: a local editor for Claude Design project files.

It serves the projects exported from Claude Design (claude.ai/design) on this
computer, renders their pages with the page runtime the export already carries
(`support.js`), and adds the editing tools around them: select an element and
change it, edit text in place, comments, the Tweaks panel from each page's
props, version history and undo, code view, brand check, print to PDF and
exports. AI edits go through one of five engines (see studio_ai.py).

Run:   py -3 studio.py            (then open http://127.0.0.1:8765)
       py -3 studio.py --open     (opens the browser too)
Import a Claude Design export:  py -3 studio.py --import "C:\\path\\Claude Design projects.zip"
On a Mac and on Linux it is python3 instead of py -3.

Python 3.10+, standard library only. Listens on 127.0.0.1 only, unless phone access is on.
"""
import argparse
import difflib
import errno
import html
import io
import json
import mimetypes
import os
import re
import shutil
import socketserver
import stat
import sys
import threading
import time
import unicodedata
import uuid
import zipfile
import zlib
from collections import Counter, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_brand  # noqa: E402 - the house brand's own text and starter page
import studio_system  # noqa: E402 - what differs between Windows, a Mac and Linux
import studio_text  # noqa: E402 - how the text files of a project are read and written

ROOT = Path(__file__).resolve().parent
APP_DIR = ROOT / "app"
SETTINGS_FILE = ROOT / "studio-settings.json"
STUDIO_DIR = ".studio"          # per-project folder for history, comments, requests
MAX_VERSIONS = 300

DEFAULT_SETTINGS = {
    "projects_dir": "projects",
    "port": 8765,
    "engine": "auto",            # auto | claude-code | api | queue | codex | own-llm (the home page's Settings tab)
    "claude_path": "",           # optional: full path to claude.exe (claude on a Mac and on Linux; so below for codex)
    "model": "claude-opus-5-6",  # (studio_ai.MODEL)
    "effort": "high",
    "rules_files": [],           # extra rule files sent with every AI edit
    "codex_path": "",            # optional: full path to codex.exe (or its npm codex.cmd)
    "codex_model": "",           # empty: Codex's own default model
    "own_llm": {},               # the owner's own model: kind, url, model, name, start, context... (studio_engines.py)
    "show_claude_pictures": True,   # the AI is shown the open page before it works
    "check_after_edit": True,       # ...and the page after, measured and brand-checked, to fix what it broke
    "check_rounds": 3,              # pictures of the result at most, per message
}
ENGINE_CHOICES = ("auto", "claude-code", "api", "queue", "codex", "own-llm")

MIME = {
    ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
    ".jsx": "text/javascript; charset=utf-8", ".ts": "text/plain; charset=utf-8",
    ".css": "text/css; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".md": "text/markdown; charset=utf-8", ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".gif": "image/gif", ".webp": "image/webp", ".ico": "image/x-icon", ".avif": "image/avif",
    ".woff2": "font/woff2", ".woff": "font/woff", ".otf": "font/otf", ".ttf": "font/ttf",
    ".pdf": "application/pdf", ".mp4": "video/mp4", ".mp3": "audio/mpeg", ".zip": "application/zip",
}
TEXT_EXT = {".html", ".htm", ".js", ".mjs", ".jsx", ".ts", ".tsx", ".css", ".json", ".md", ".txt",
            ".svg", ".xml", ".csv", ".yml", ".yaml", ".py"}

_lock = threading.RLock()


# ---------------------------------------------------------------- settings

def load_settings():
    s = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            s.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
        except (OSError, ValueError) as e:
            print("studio-settings.json could not be read:", e, file=sys.stderr)
    return s


def save_settings(s):
    if s.get("_sandbox"):
        return  # a sandbox studio (--projects) never changes the owner's settings
    keep = {k: v for k, v in s.items() if not k.startswith("_")}   # "_port" etc. are runtime only
    if "_engine_saved" in s:   # --engine chose the engine for this run only: the file keeps the owner's choice
        keep["engine"] = s["_engine_saved"]
    SETTINGS_FILE.write_text(json.dumps(keep, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def clean_setting(key, value):
    """A setting as the Settings tab sends it, checked; a wrong one is refused with a 400 that says why."""
    import studio_engines
    if key == "engine":
        if value not in ENGINE_CHOICES:
            raise StudioError("The engine must be one of: " + ", ".join(ENGINE_CHOICES))
    elif key == "own_llm":
        try:
            return studio_engines.clean_llm(value, SETTINGS.get("own_llm"))
        except ValueError as e:
            raise StudioError(str(e))
    elif key in ("codex_path", "claude_path", "codex_model"):
        if not isinstance(value, str):
            raise StudioError(key + " must be text")
        value = value.strip().strip('"')
        if key == "codex_model":
            value = studio_engines.model_name(value)
        elif value:
            value = studio_system.typed_path(value)
    elif key in ("show_claude_pictures", "check_after_edit"):
        value = bool(value)
    elif key == "check_rounds":
        try:
            value = max(1, min(4, int(value)))
        except (TypeError, ValueError):
            raise StudioError("check_rounds must be a number from 1 to 4")
    return value


def after_change(project, rel):
    """A page changed through the studio: refresh its thumbnail in the background."""
    if rel and re.search(r"\.html?$", rel, re.I) and SETTINGS.get("_port"):
        import studio_render
        studio_render.thumbnail_later(SETTINGS, SETTINGS["_port"], project_root(project), project, rel)


SETTINGS = load_settings()


def projects_dir():
    p = Path(SETTINGS.get("_projects_dir") or SETTINGS.get("projects_dir") or "projects")
    if not p.is_absolute():
        p = ROOT / p
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------- paths

class StudioError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _add_skill(root, skill_id):
    """Copy a library skill's text into a project (skills/<name>/); the skill's folder in the project."""
    import studio_skills
    try:
        return studio_skills.copy_into(skill_id, root)
    except studio_skills.SkillError as e:
        raise StudioError(str(e))


def project_root(project):
    if not project or "/" in project or "\\" in project or project in (".", ".."):
        raise StudioError("unknown project", 404)
    p = projects_dir() / project
    if not p.is_dir():
        raise StudioError("unknown project: " + project, 404)
    return p


def safe_path(project, rel, must_exist=True):
    root = project_root(project).resolve()
    rel = (rel or "").replace("\\", "/").lstrip("/")
    p = (root / rel).resolve()
    if p != root and root not in p.parents:
        raise StudioError("path outside the project", 403)
    if must_exist and not p.exists():
        raise StudioError("not found: " + rel, 404)
    return p


def within(root, p):
    """Whether a file lies in this folder, also after the links on the way to it. On a Mac and on Linux git makes real links, so a project from
    somebody else can hold some, and what they lead to is no part of it. (safe_path sees to that for every path that is asked for by its name.)
    A junction on Windows is the person's own work, since neither git nor an import makes one: what it leads to is copied and packed as ever."""
    if studio_system.WINDOWS and not any(x.is_symlink() for x in (p, *p.parents) if root in x.parents):
        return True
    return root.resolve() in p.resolve().parents


def leads_out(root, f):
    """Whether this file, found while walking through the folder, is a link to something outside it. (The walk doesn't go into linked folders.)"""
    return f.is_symlink() and not within(root, f)


def is_link(p):
    return p.is_symlink() or getattr(os.path, "isjunction", lambda _: False)(p)   # (Python knows a junction from 3.12 on)


def entry(project, rel):
    """What has this name in the project, for a change to the thing itself and not to its content: from safe_path comes what a link leads to,
    and to delete that is not what was asked for."""
    folder, _, name = (rel or "").replace("\\", "/").strip("/").rpartition("/")
    if name not in ("", ".", ".."):
        named = safe_path(project, folder, must_exist=False) / name
        if is_link(named):
            return named
    return safe_path(project, rel)


def in_studio_dir(rel):
    """Whether a project-relative path is inside the studio's own .studio folder (any letter case: Windows and a Mac ignore it)."""
    return any(part.casefold() == STUDIO_DIR for part in Path((rel or "").replace("\\", "/")).parts)


def file_path(project, rel, must_exist=True):
    """safe_path for an API that works on one file: a path must be given, and it must not be a folder."""
    if not (rel or "").strip("/\\ "):
        raise StudioError("No file was given.")
    p = safe_path(project, rel, must_exist=must_exist)
    if p.is_dir():
        raise StudioError("That is a folder, not a file: " + rel)
    return p


def rel_of(project, p):
    return p.resolve().relative_to(project_root(project).resolve()).as_posix()


def studio_path(project, *parts):
    p = project_root(project) / STUDIO_DIR
    for part in parts:
        p = p / part
    return p


def guess_mime(p):
    ext = p.suffix.lower()
    if ext in MIME:
        return MIME[ext]
    if p.name == ".thumbnail" or ext == "":
        try:
            head = p.open("rb").read(12)
        except OSError:
            head = b""
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            return "image/webp"
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return "image/png"
        if head[:2] == b"\xff\xd8":
            return "image/jpeg"
    return mimetypes.guess_type(p.name)[0] or "application/octet-stream"


def read_text(p):
    """A file's text as the editor works on it: whatever encoding the file is in (studio_text.py), "\\n" for every line end."""
    return studio_text.read(p)


replace_file = studio_system.replace_file


def write_bytes(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + "." + uuid.uuid4().hex[:6] + ".studio-tmp")   # unique: two saves at once never share one
    tmp.write_bytes(data)
    replace_file(tmp, p)


def write_text(p, text, name=None):
    """Write text into a file the way the file is: in its encoding, with its byte order mark and line ends. A new file is
    UTF-8, as the text is. Returns what the person is to be told about it (studio_text.to_bytes), or ""."""
    data, told = studio_text.to_bytes(text, studio_system.patiently(p.read_bytes) if p.is_file() else None, name or p.name)
    write_bytes(p, data)
    return told


def mtime_of(p):
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return 0


# ---------------------------------------------------------------- projects and files

def list_projects():
    out = []
    index = _ds_index()
    for d in sorted(projects_dir().iterdir(), key=lambda x: x.name.lower()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        pages = []
        for p in d.rglob("*.html"):
            if STUDIO_DIR in p.parts or p.relative_to(d).parts[0] == "skills" or p.is_dir():   # skills/: a skill's text, not designs
                continue
            pages.append(p)
        meta = {}
        mf = d / STUDIO_DIR / "project.json"
        if mf.exists():
            try:
                meta = studio_text.read_json(mf)
            except ValueError:
                meta = {}
        if not isinstance(meta, dict):
            meta = {}
        thumb = ".thumbnail" if (d / ".thumbnail").exists() else ""
        if not thumb:
            for p in sorted(d.rglob(".thumbnail")):
                if STUDIO_DIR not in p.parts:
                    thumb = p.relative_to(d).as_posix()
                    break
        newest = max((mtime_of(p) for p in pages), default=mtime_of(d))
        # The project's main page: its newest design (not a print copy or the design system's own files),
        # named on the home page for "Untitled" projects and pictured when the project has no cover.
        designs = [p for p in pages if "_ds" not in p.relative_to(d).parts
                   and not re.search(r"-print(-[0-9a-z]{6,7})?\.(dc\.)?html?$", p.name)]
        main = max(designs, key=mtime_of, default=None)
        main_rel = main.relative_to(d).as_posix() if main else ""
        # the design system it uses (imported projects carry a copy in _ds/; projects made here name it in project.json)
        uses = ""
        if not (d / "_ds_manifest.json").exists() and ((d / "_ds").is_dir() or meta.get("designSystem")):
            try:
                uses = design_system_for(d.name, index)[0] or ""
            except Exception:   # a hand-edited file must never empty the home page
                uses = ""
        out.append({
            "mainPage": main_rel,
            "mainThumb": bool(main_rel) and (d / STUDIO_DIR / "thumbs" / (main_rel + ".png")).is_file(),
            "id": d.name,
            "title": str(meta.get("title") or "") or re.sub(r"\s+[0-9a-f]{8}-[0-9a-f]{4}$", "", d.name),
            "pages": sum("_ds" not in p.relative_to(d).parts for p in pages),   # its own: not the cards in its copy of the design system
            "thumbnail": thumb,
            "isDesignSystem": (d / "_ds_manifest.json").exists(),
            # Organizing: a home-page group (a design system is always in "Design system") and an archive flag;
            # read leniently, since project.json may have been edited by hand
            "group": "Design system" if (d / "_ds_manifest.json").exists() else str(meta.get("group") or ""),
            "archived": _flag_lenient(meta.get("archived")),
            "favorite": _flag_lenient(meta.get("favorite")),
            "viewed": meta.get("viewed") if isinstance(meta.get("viewed"), (int, float)) else 0,
            "designSystem": uses,
            "dsCopy": (d / "_ds").is_dir(),   # a copy of its system to build new pages on (the library has none)
            "modified": newest,
        })
    return out


def tree(project):
    root = project_root(project)
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted([n for n in dirnames if n != STUDIO_DIR and not studio_system.passing(n)],
                             key=str.lower)
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        if rel_dir == ".":
            rel_dir = ""
        for n in sorted(filenames, key=str.lower):
            if studio_system.passing(n):
                continue
            p = Path(dirpath) / n
            try:
                st = p.stat()
            except OSError:   # a link that leads nowhere, as some editors make one beside a file that is open in them; or it is gone again
                continue
            out.append({"path": (rel_dir + "/" + n) if rel_dir else n,
                        "size": st.st_size, "mtime": st.st_mtime})
    return out


# ---------------------------------------------------------------- history

def history_dir(project, rel):
    # safe_path keeps the path inside the project, so "../" cannot reach outside .studio/history
    # (a folder's path is allowed: renaming a folder moves the history of everything in it)
    if not (rel or "").strip("/\\ "):
        raise StudioError("No file was given.")
    p = safe_path(project, rel, must_exist=False)
    return studio_path(project, "history", *rel_of(project, p).split("/"))


def history_index(project, rel):
    return load_json(history_dir(project, rel) / "index.json", [])


def snapshot(project, rel, label, kind=None):
    """Copy the file as it is now into its history. Returns the version id, or None.
    kind "redo" marks a version made by Undo (Redo restores it; Undo skips it)."""
    p = file_path(project, rel, must_exist=False)
    if not p.exists():
        return None
    with _lock:
        d = history_dir(project, rel)
        d.mkdir(parents=True, exist_ok=True)
        vid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        studio_system.patiently(lambda: shutil.copy2(p, d / (vid + ".snap")))
        idx = history_index(project, rel)
        if kind not in ("redo", "redone"):
            # A new change after some undos: the old redo points no longer apply to this line of work.
            for v in [v for v in idx if v.get("kind") == "redo"]:
                v["kind"] = "old-redo"
        entry = {"id": vid, "label": label or "Saved", "time": time.time(), "size": p.stat().st_size}
        if kind:
            entry["kind"] = kind
        idx.append(entry)
        while len(idx) > MAX_VERSIONS:
            old = idx.pop(0)
            for ext in (".snap", ".png"):   # the version and its History picture
                try:
                    (d / (old["id"] + ext)).unlink()
                except OSError:
                    pass
        save_json(d / "index.json", idx)   # atomic: a crash mid-write cannot empty the history
        return vid


def snapshot_content(project, rel, content, label):
    """Keep `content` as a version of `rel` (used when Claude has already changed the file): the bytes the file had, so that
    Undo gives back every letter in its own encoding; or text, which is kept as UTF-8."""
    file_path(project, rel, must_exist=False)
    data = content if isinstance(content, bytes) else content.encode("utf-8")
    with _lock:
        d = history_dir(project, rel)
        d.mkdir(parents=True, exist_ok=True)
        vid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        (d / (vid + ".snap")).write_bytes(data)
        idx = history_index(project, rel)
        for v in idx:   # Claude's change is a new change: earlier redo points no longer apply, as in snapshot()
            if v.get("kind") == "redo":
                v["kind"] = "old-redo"
        idx.append({"id": vid, "label": label or "Saved", "time": time.time(), "size": len(data)})
        while len(idx) > MAX_VERSIONS:   # drop the oldest version, its file and picture, as snapshot() does
            old = idx.pop(0)
            for ext in (".snap", ".png"):
                try:
                    (d / (old["id"] + ext)).unlink()
                except OSError:
                    pass
        save_json(d / "index.json", idx)
        return vid


def save_upload(project, folder, name, stream, length):
    """Write an uploaded file into the project (default folder: uploads/). Never overwrites."""
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(name or "file").name).strip(" .") or "file"
    if len(name) > 120:   # Windows paths have a length limit; keep the extension
        stem, dot, ext = name.rpartition(".")
        name = (stem[:110].rstrip(" .") + "." + ext[:9]) if dot and len(ext) < 10 else name[:120].rstrip(" .")
    folder = (folder or "uploads").strip("/\\")
    if in_studio_dir(folder):
        raise StudioError("cannot upload into .studio", 403)
    d = safe_path(project, folder, must_exist=False)
    if d.exists() and not d.is_dir():
        raise StudioError("That is a file, not a folder: " + folder)
    d.mkdir(parents=True, exist_ok=True)
    target = d / name
    stem, suffix = target.stem, target.suffix
    n = 2
    while target.exists():
        target = d / ("%s (%d)%s" % (stem, n, suffix))
        n += 1
    tmp = target.with_name(target.name + ".studio-tmp")
    left = length
    with open(tmp, "wb") as f:
        while left > 0:
            chunk = stream.read(min(1024 * 1024, left))
            if not chunk:
                break
            f.write(chunk)
            left -= len(chunk)
    if left:
        tmp.unlink()
        raise StudioError("the upload was cut off")
    replace_file(tmp, target)
    return {"path": rel_of(project, target), "size": length}


def save_file(project, rel, content, label, base_mtime=None):
    p = file_path(project, rel, must_exist=False)
    with _lock:
        if base_mtime and p.exists() and str(mtime_of(p)) != str(base_mtime):
            raise StudioError("The file changed on disk since it was opened. Reload it first.", 409)
        # The editor works on text with "\n" line ends; the file keeps its own encoding and line ends (studio_text.py).
        if p.exists() and read_text(p) == studio_text.lf(content):
            return {"mtime": str(mtime_of(p)), "unchanged": True}
        snapshot(project, rel, "Before: " + (label or "save"))
        told = write_text(p, content, rel)
    after_change(project, rel)
    return {"mtime": str(mtime_of(p)), "notice": told} if told else {"mtime": str(mtime_of(p))}


def version_bytes(project, rel, vid):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9a-f]{6}", vid or ""):
        raise StudioError("bad version id")
    f = history_dir(project, rel) / (vid + ".snap")
    if not f.exists() or not within(project_root(project), f):
        raise StudioError("version not found", 404)
    return studio_system.patiently(f.read_bytes)


def version_text(project, rel, vid):
    """A version as the editor shows it: in its own encoding, with "\\n" line ends."""
    return studio_text.decode(version_bytes(project, rel, vid))[0]


def restore(project, rel, vid):
    data = version_bytes(project, rel, vid)   # the version exactly as kept, whatever it is in
    p = file_path(project, rel, must_exist=False)
    with _lock:
        if p.is_file() and studio_system.patiently(p.read_bytes) == data:
            return {"mtime": str(mtime_of(p)), "unchanged": True}
        was = next((v.get("label") for v in history_index(project, rel) if v.get("id") == vid), "") or ""
        was = re.sub(r"^(Before[^:]*|Redo): *", "", was)[:60]   # what the person sees in History, not the version's number
        snapshot(project, rel, 'Before: restore "%s"' % was if was else "Before: restore an earlier version")
        write_bytes(p, data)
    after_change(project, rel)
    return {"mtime": str(mtime_of(p))}


def _take_version(project, rel, wanted_kind, new_kind, new_label):
    """Restore the newest version of one kind ("undo" steps or "redo" points), keeping the
    current file as a version of the other kind, so Undo and Redo step instead of swapping."""
    p = file_path(project, rel, must_exist=False)
    with _lock:   # all of it: two quick Undo clicks must not both pick the same version
        idx = history_index(project, rel)
        if wanted_kind == "redo":
            pick = [v for v in idx if v.get("kind") == "redo"]
        else:
            pick = [v for v in idx if v.get("kind") not in ("redo", "old-redo")]
        if not pick:
            raise StudioError("Nothing to %s for this file." % ("redo" if wanted_kind == "redo" else "undo"))
        last = pick[-1]
        snap = history_dir(project, rel) / (last["id"] + ".snap")
        if not snap.is_file():
            raise StudioError("version not found", 404)
        data = studio_system.patiently(snap.read_bytes)   # the version exactly as kept: its line ends and bytes, not a re-encoding
        snapshot(project, rel, new_label, kind=new_kind)
        tmp = p.with_name(p.name + "." + uuid.uuid4().hex[:6] + ".studio-tmp")
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        replace_file(tmp, p)
        idx = [v for v in history_index(project, rel) if v["id"] != last["id"]]
        save_json(history_dir(project, rel) / "index.json", idx)
        try:
            snap.unlink()
        except OSError:
            pass
    after_change(project, rel)
    return {"mtime": str(mtime_of(p)), "restored": last}


def undo(project, rel):
    # The redo point is labelled with the change it takes back.
    idx = [v for v in history_index(project, rel) if v.get("kind") not in ("redo", "old-redo")]
    label = idx[-1]["label"].replace("Before: ", "").replace("Before Claude: ", "Claude: ") if idx else ""
    return _take_version(project, rel, "undo", "redo", "Redo: " + label)


def redo(project, rel):
    idx = [v for v in history_index(project, rel) if v.get("kind") == "redo"]
    label = idx[-1]["label"].replace("Redo: ", "") if idx else ""
    return _take_version(project, rel, "redo", "redone", "Before: " + label + " (redone)")


def diff(project, rel, vid):
    old = version_text(project, rel, vid).splitlines(keepends=True)
    new = read_text(file_path(project, rel)).splitlines(keepends=True)
    return "".join(difflib.unified_diff(old, new, "version " + vid, "current", n=2))


# ---------------------------------------------------------------- file operations

def _copy_folder(src, dst, leave=()):
    """A link in it stays a link: what it leads to may lie outside the project. If something can't be copied, there is no half copy either."""
    try:
        dst.mkdir(parents=True)   # from here on it is this copy's own
    except FileExistsError:
        raise StudioError("Something with that name already exists.")
    try:
        shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns(*leave), dirs_exist_ok=True)
        whole, copy = Path(os.path.realpath(src)), Path(os.path.realpath(dst))
        for f in [f for f in dst.rglob("*") if f.is_symlink()]:
            to, now = (Path(os.path.realpath(x)) for x in (src / f.relative_to(dst), f))
            to = copy / to.relative_to(whole) if whole in (to, *to.parents) else to
            if now != to:   # one with a full path led from the copy into the original, and one that leads out of a folder can start somewhere else now
                _relink(f, to)
    except (OSError, shutil.Error) as e:
        _clear(dst)
        what, why = src.name, e.strerror or e
        if isinstance(e, shutil.Error) and isinstance(e.args[0], list):   # what it could not copy: from, to, why
            what, why = Path(e.args[0][0][0]).relative_to(src.parent).as_posix(), e.args[0][0][2]
        raise StudioError("%s could not be copied, so there is no copy: %s" % (what, why))


def _relink(f, to):
    """Let a link lead somewhere else. The folder it is in can be write-protected, like the one it was copied from."""
    mode = stat.S_IMODE(f.parent.stat().st_mode)
    os.chmod(f.parent, mode | 0o700)
    try:
        f.unlink()
        f.symlink_to(os.path.relpath(to, os.path.realpath(f.parent)), target_is_directory=to.is_dir())
    finally:
        os.chmod(f.parent, mode)


def _clear(folder):
    """Take a folder away that the studio has just made, also what is write-protected in it, as git's own files are."""
    def again(do, path, _):
        try:
            for p in (Path(path).parent, Path(path)):
                if folder in (p, *p.parents) and not p.is_symlink():
                    os.chmod(p, 0o700)
            do(path)
        except (OSError, TypeError):
            pass
    shutil.rmtree(folder, **{"onexc" if sys.version_info >= (3, 12) else "onerror": again})


def duplicate(project, rel, new_rel=None):
    if not (rel or "").strip("/\\ "):
        raise StudioError("No file was given.")
    src, named = safe_path(project, rel), entry(project, rel)   # the copy of a link lies beside the link, and is no link
    if not new_rel:
        stem, suffix = named.name, ""
        m = None if src.is_dir() else re.match(r"^(.+?)((?:\.dc)?\.html?|\.[A-Za-z0-9]{1,10})$", named.name)
        if m:   # "photo-v2.png", not "photo.png-v2", which is no picture any more
            stem, suffix = m.group(1), m.group(2)
        n = 2
        while True:
            cand = named.with_name(f"{stem}-v{n}{suffix}")
            if not cand.exists():
                break
            n += 1
        dst = cand
    else:
        dst = safe_path(project, new_rel, must_exist=False)
        if dst.exists():
            raise StudioError("A file with that name already exists.")
    if src.is_dir():
        _copy_folder(src, dst)
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        studio_system.patiently(lambda: shutil.copy2(src, dst))
    _move_sections(project, rel_of(project, src), rel_of(project, dst), copy=True)   # the copy sits beside its original
    return {"path": rel_of(project, dst)}


def rename(project, rel, new_rel):
    if not (rel or "").strip("/\\ "):
        raise StudioError("No file was given.")
    src = entry(project, rel)
    if not (new_rel or "").strip("/\\ ") or in_studio_dir(new_rel):
        raise StudioError("Give it a new name.")
    link, root = is_link(src), project_root(project).resolve()
    new_name = Path(new_rel.replace("\\", "/").rstrip("/")).name
    there = safe_path(project, new_rel.replace("\\", "/").strip("/").rpartition("/")[0], must_exist=False) / new_name
    # A disk that takes both names for one, as on Windows and on most Macs, says that the new one is there already. (A link that leads to the file is not the file)
    one, other = (unicodedata.normalize("NFC", n).casefold() for n in (src.name, new_name))
    case_only = there.parent == src.parent and src.name != new_name and one == other and os.path.lexists(there) and os.path.samestat(os.lstat(src), os.lstat(there))
    dst = there if case_only else safe_path(project, new_rel, must_exist=False)
    if not case_only and dst.exists():
        raise StudioError("A file with that name already exists.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    old_h = None if link else history_dir(project, rel)   # what a link leads to keeps its own
    old_norm = src.relative_to(root).as_posix()
    if link and src.parent != dst.parent and not os.path.isabs(os.readlink(src)):   # the way to what it leads to starts in another folder now
        dst.symlink_to(os.path.relpath(os.path.realpath(src), dst.parent), target_is_directory=src.is_dir())
        src.unlink()
    elif case_only:   # Windows sees "Menu.html" and "menu.html" as one file: go through a temporary name
        tmp = src.with_name(src.name + ".rename-" + uuid.uuid4().hex[:6])
        replace_file(src, tmp)
        _or_back(lambda: replace_file(tmp, dst), tmp, src)
    else:
        replace_file(src, dst)
    new_norm = dst.relative_to(root).as_posix()

    def versions_too():
        new_h = history_dir(project, new_rel)
        if new_h.exists():   # left by a file once at the new name: set it aside, so this file keeps its own
            aside = studio_path(project, "trash", time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4], ".history", *new_norm.split("/"))
            aside.parent.mkdir(parents=True, exist_ok=True)
            replace_file(new_h, aside)
        new_h.parent.mkdir(parents=True, exist_ok=True)
        replace_file(old_h, new_h)
    if old_h and old_h.exists() and not case_only:
        _or_back(versions_too, dst, src)
    _move_sections(project, old_norm, new_norm)   # its section on the project page goes with it
    _move_page_notes(project, old_norm, new_norm)   # and its comments and review status
    try:
        import studio_ai
        studio_ai.move_author(project_root(project), old_norm, new_norm)   # and the record of who made it
        studio_ai.move_requests(project_root(project), old_norm, new_norm)   # and what the chat says of it
    except Exception:  # noqa: BLE001
        pass
    return {"path": new_norm}


def _or_back(do, now, was):
    """A file and its versions go together: if the second step fails (another program has one of them open), the first is taken back."""
    try:
        do()
    except OSError:
        replace_file(now, was)
        raise


def delete(project, rel):
    if not (rel or "").strip("/\\ "):
        raise StudioError("No file was given.")
    src, root = entry(project, rel), project_root(project).resolve()
    if src == root:
        raise StudioError("The project itself is deleted from the home page.")
    # One folder per delete, so deleting the same name twice in a second keeps both copies.
    trash = studio_path(project, "trash", time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4])
    srel = src.relative_to(root).as_posix()
    dst = trash / srel
    dst.parent.mkdir(parents=True, exist_ok=True)
    hist = None if is_link(src) else history_dir(project, rel)   # what a link leads to is still there, and keeps its own
    replace_file(src, dst)
    # Its history goes with it (trash/<when>/.history/...), so a new file given the same name starts afresh.
    if hist and hist.exists():
        keep = trash / ".history" / srel
        keep.parent.mkdir(parents=True, exist_ok=True)
        _or_back(lambda: replace_file(hist, keep), dst, src)
    _move_sections(project, srel)
    return {"trashed": dst.relative_to(project_root(project)).as_posix()}


# ---------------------------------------------------------------- props (Tweaks) and EDITMODE

PROPS_RE = re.compile(r"""(<script\b[^>]*\bdata-dc-script\b[^>]*?\bdata-props=)(["'])(.*?)\2""", re.S | re.I)
EDITMODE_RE = re.compile(r"/\*EDITMODE-BEGIN\*/([\s\S]*?)/\*EDITMODE-END\*/")


def read_props(text):
    m = PROPS_RE.search(text)
    if not m:
        return None
    try:
        return json.loads(html.unescape(m.group(3)))
    except ValueError:
        return None


def write_prop_defaults(project, rel, values):
    p = file_path(project, rel)
    text = read_text(p)
    m = PROPS_RE.search(text)
    if not m:
        raise StudioError("This page has no props to save.")
    meta = json.loads(html.unescape(m.group(3)))
    for k, v in (values or {}).items():
        if k in meta and isinstance(meta[k], dict):
            meta[k]["default"] = v
    raw = json.dumps(meta, ensure_ascii=False, separators=(",", ":"))
    enc = raw.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    enc = enc.replace('"', "&quot;") if m.group(2) == '"' else enc.replace("'", "&#39;")
    new_text = text[:m.start(3)] + enc + text[m.end(3):]
    return save_file(project, rel, new_text, "Tweaks saved as defaults")


def write_editmode(project, rel, edits):
    p = file_path(project, rel)
    text = read_text(p)
    m = EDITMODE_RE.search(text)
    if not m:
        raise StudioError("This page has no EDITMODE block.")
    try:
        data = json.loads(m.group(1))
    except ValueError:
        raise StudioError("The EDITMODE block is not plain JSON; edit it in the code view.")
    data.update(edits or {})
    body = json.dumps(data, indent=2, ensure_ascii=False)
    new_text = text[:m.start(1)] + body + text[m.end(1):]
    return save_file(project, rel, new_text, "Page tweaks saved")


# ---------------------------------------------------------------- comments and requests

def load_json(path, default):
    try:
        return studio_text.read_json(path) if path.exists() else default
    except ValueError:
        return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex[:6] + ".studio-tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    replace_file(tmp, path)


def comments_file(project):
    return studio_path(project, "comments.json")


def load_comments(project):
    """The comments of a project, each with an id. What else a damaged file may hold is left out."""
    there = load_json(comments_file(project), [])
    there = [c for c in there if isinstance(c, dict)] if isinstance(there, list) else []
    for i, c in enumerate(there):
        c["id"] = c.get("id") or "no-id-%d" % i
        if not isinstance(c.get("replies", []), list):
            del c["replies"]
    return there


def list_requests(project):
    import studio_ai
    d = studio_path(project, "requests")
    out = []
    if d.exists():
        for f in sorted(d.glob("*.json")):
            if f.name.endswith(".files.json"):
                continue
            r = load_json(f, None)
            if r and r.get("id"):
                out.append(studio_ai.view_request(d.parent.parent, r))
    return out


# ---------------------------------------------------------------- design system cards

def manifest(project):
    root = project_root(project)
    cands = [root / "_ds_manifest.json"] + sorted(root.glob("_ds/*/_ds_manifest.json"))
    for f in cands:
        if f.exists():
            data = load_json(f, {})
            base = f.parent.relative_to(root).as_posix()
            base = "" if base == "." else base + "/"
            cards = []
            for c in data.get("cards", []):
                at = base + (c.get("path") or "").lstrip("./")
                if c.get("path") and (root / at).is_file():   # (a project from before has no copy of them)
                    cards.append({**c, "path": at})
            templates = []
            # Claude Design's .dc.html templates, and plain .html ones (3D, animation) that carry an @template line
            for t in sorted(root.glob(base + "templates/*/*.html")):
                if re.search(r"-print-[0-9a-z]{6,7}\.dc\.html$", t.name):
                    continue
                head = read_text(t)[:4000]
                tm = re.search(r'@template\s+name="([^"]*)"(?:\s+description="([^"]*)")?', head)
                if not t.name.endswith(".dc.html") and not tm:
                    continue
                templates.append({"path": t.relative_to(root).as_posix(),
                                  "name": tm.group(1) if tm else t.stem,
                                  "description": html.unescape(tm.group(2)) if tm and tm.group(2) else ""})
            return {"manifest": base + "_ds_manifest.json", "name": data.get("name", ""),
                    "cards": cards, "templates": templates}
    return {"manifest": "", "cards": [], "templates": []}


# ---------------------------------------------------------------- brand check

def brand_check(project, rel, faithful=False):
    import importlib.util
    import studio_ai
    if not studio_ai.house_project(project_root(project)) or not studio_brand.AUDIT_TOOL:
        return {"file": rel, "mode": "faithful" if faithful else "brand guide", "problems": [],
                "note": studio_brand.NOT_HOUSE_CHECK}
    tool = ROOT / studio_brand.AUDIT_TOOL
    if not tool.exists():
        raise StudioError("%s is missing." % studio_brand.AUDIT_TOOL)
    spec = importlib.util.spec_from_file_location("brand_audit", tool)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    p = file_path(project, rel)
    problems = mod.audit(p, faithful)
    return {"file": rel, "mode": "faithful" if faithful else "brand guide", "problems": problems}


# ---------------------------------------------------------------- exports

def open_page_window(project, rel, query=None):
    """Open a page full size in its own window (Edge or Chrome in app mode, as the studio itself opens), to use it
    rather than edit it: a planner, a form, a tool. Only the project's own pages; query is a plain ?key=value list.
    STUDIO_NO_WINDOWS (the tests) makes it say what it would open instead."""
    import studio_render
    p = file_path(project, rel)
    if p.suffix.lower() not in (".html", ".htm"):
        raise StudioError("Only a page opens in its own window.")
    rel = rel_of(project, p)
    url = "http://127.0.0.1:%d/p/%s/%s" % (SETTINGS["_port"], quote(project), "/".join(quote(x) for x in rel.split("/")))
    if query:
        if not re.fullmatch(r"\??[\w.\-]+=[\w.\-%]*(&[\w.\-]+=[\w.\-%]*)*", str(query)):
            raise StudioError("That query cannot go on a page address.")
        url += "?" + str(query).lstrip("?")
    if os.environ.get("STUDIO_NO_WINDOWS"):
        return {"opened": False, "url": url, "dry": True}
    b = studio_render.find_browser(SETTINGS)
    if not b:
        return {"opened": False, "url": url}
    studio_system.show(b, url, window=True)
    return {"opened": True, "url": url}


def export_zip(project):
    root = project_root(project)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(root.rglob("*")):
            if f.is_file() and not leads_out(root, f) and STUDIO_DIR not in f.relative_to(root).parts and not studio_system.passing(f.name):
                z.write(f, "project/" + f.relative_to(root).as_posix())
    return buf.getvalue()


def _data_uri(p):
    import base64
    return "data:" + guess_mime(p).split(";")[0] + ";base64," + base64.b64encode(p.read_bytes()).decode("ascii")


def _is_local(url):
    return url and not re.match(r"^(?:[a-z][a-z0-9+.-]*:|//|#)", url, re.I)


def _beside(folder, url):
    """Where on the disk an address in a file of `folder` leads, or None for one that does not start there: "/a.png", and
    "\\\\computer\\share\\a.png", for which Windows would call that computer before anybody asks whether it is in the project."""
    url = unquote(url.split("#")[0].split("?")[0])
    return None if "\x00" in url or Path(url).anchor else (folder / url).resolve()


def _resolve(base_dir, url, root):
    p = _beside(base_dir, url)
    return p if p and root in p.parents and p.is_file() else None


# The attributes of a start tag, one after the other as a browser takes them: a name, and a value in double quotes, in single ones or in none.
# There may be no space between two of them, and a quote too many between them is passed over.
_ATTR_RE = re.compile(r"""(\s?)([^\s"'<>/=]+)(?:(\s*=\s*)(?:"([^"]*)"|'([^']*)'|([^\s"'>][^\s>]*)))?""")


def _attrs(tag):
    """The attributes of one start tag by lower-case name, as a browser reads them (the first of a name counts, entities
    are decoded); an attribute with no value, like disabled, is ""."""
    out = {}
    for m in _ATTR_RE.finditer(tag, re.match(r"<[^\s/>]*", tag).end()):
        out.setdefault(m.group(2).lower(), html.unescape(next((g for g in m.groups()[3:] if g is not None), "")))
    return out


# url(...) as it is written in a style sheet, a <style> block or a style="..." attribute: in quotes, in the &quot; an
# attribute may use for them, or bare
_URL_RE = re.compile(r"""url\(\s*(?:"([^"\n]+)"|'([^'\n]+)'|(&quot;|&apos;|&#0*3[49];|&#x0*2[27];)((?:(?!\3)[^"'\n])+)\3|([^\s"'()]+))\s*\)""", re.I)


def _find(base_dir, url, root):
    """The project's file that an address in a page or a style sheet names, or None."""
    if not _is_local(url) or "{{" in url or len(url) > 2000:
        return None
    return _resolve(base_dir, url, root) or (_resolve(base_dir, html.unescape(url), root) if "&" in url else None)


def _data_of(p, url):
    """The file as a data address, with the #part the address named (a picture in an SVG file of several)."""
    part = re.search(r"#[\w.:-]+$", url)
    return _data_uri(p) + (part.group(0) if part else "")


def _inline_urls(text, base_dir, root):
    """url(address) of a file of the project becomes url(data:...). A data address has no quote, space or bracket in it,
    so it fits wherever the url() stood: a style sheet, a style="..." attribute in either kind of quote (a quote
    inside the attribute would end it there, and drop the picture and every style after it), a script's string."""
    def one(m):
        u = m.group(1) or m.group(2) or m.group(4) or m.group(5)
        p = _find(base_dir, u, root)
        return "url(" + _data_of(p, u) + ")" if p else m.group(0)
    return _URL_RE.sub(one, text)


def _text_address(text, kind="css"):
    import base64
    return "data:text/%s;charset=utf-8;base64," % kind + base64.b64encode(text.encode("utf-8")).decode("ascii")


def _readdressed(tag, name, address):
    """A start tag with another address in its attribute `name`, in the quotes it has (or none: the tag may be in a script's string). A
    checksum of the file that was there no longer fits, and goes."""
    def one(m):
        if m.group(2).lower() == "integrity":
            return ""
        return _with_value(m, address) if m.group(2).lower() == name and m.group(3) else m.group(0)
    return _ATTR_RE.sub(one, tag)


def _with_value(m, value):
    """An attribute that _ATTR_RE found, with another value in the same quotes."""
    q = '"' if m.group(4) is not None else "'" if m.group(5) is not None else ""
    return m.group(1) + m.group(2) + m.group(3) + q + value + q


# What can stand before the first rule of a style sheet, with its imports: an address, and what the import is for (media, a
# layer, supports). A browser takes no notice of an import further down.
_HEAD_RE = re.compile(r"""\s+|/\*.*?\*/|<!--|-->|@charset\b[^;]*;|@layer\b[^;{]*;|"""
                      r"""@import\s*(?:url\(\s*(?:"([^"]*)"|'([^']*)'|([^\s"')]*))\s*\)|"([^"]*)"|'([^']*)')([^;]*)(?:;|\Z)""", re.I | re.S)


def _inline_css(css, css_dir, root, seen, within="", trail=(), own=False):
    """A style sheet as one text, with the sheets it imports and its pictures and fonts in it.

    An imported sheet takes the place of its import, inside a media rule if it was for some media only. Some have to stay
    imports, with the sheet in a data address: one for a layer or with supports(), and one that holds an import of a sheet on
    the web. A browser wants every import before the first rule, so those ahead of such a one stay imports as well.
    seen: how often each sheet is in already, in all and for what it was for. One that is imported again comes in again, since the
    last rule counts, but without its fonts. `within`: what this one is for. `trail`: the sheets around this one, so that two
    that import each other end. `own`: a <style> of the page itself, where every import stays one (the <style> may be a
    script's string, which rules with their quotes and lines would end)."""
    head, stays, pos = [], -1, 0   # head: (the import, the rules that can stand for it), in order; stays: the last that has no such rules
    while True:
        m = _HEAD_RE.match(css, pos)
        if not m or (m.group(0)[:6].lower() == "@layer" and any(a != b for a, b in head)):   # after an import, @layer ends them
            break
        pos = m.end()
        url = next((g for g in m.groups()[:5] if g is not None), None)
        if url is None:
            head.append((m.group(0), m.group(0)))
            continue
        p, what = _find(css_dir, url, root), m.group(6).strip()
        wants = "" if what.lower() == "all" else what
        use = (within + " / " + wants.lower()) if wants else within
        if not p:
            if own or not _is_local(url) or "{{" in url:   # a sheet on the web; one that is missing does nothing, and goes
                head.append((m.group(0), None))
                stays = len(head) - 1
            continue
        if p in trail or seen[p] == 20:   # as often is no design, but sheets that import each other in every way there is
            continue
        seen.update((p, (p, use)))
        inner = _inline_css(read_text(p), p.parent, root, seen, use, trail + (p,))
        if seen[(p, use)] > 1:
            inner = re.sub(r"@font-face\s*\{[^{}]*\}", "", inner, flags=re.I)
        rules = "@media %s {\n%s\n}" % (wants, inner) if wants else inner
        if own or re.search(r"\b(?:layer|supports)\b", wants, re.I) or _imports(inner):
            rules, stays = None, len(head)
        head.append(("@import url(%s)%s;" % (_text_address(inner), " " + wants if wants else ""), rules))
    return "".join(a if i <= stays else b for i, (a, b) in enumerate(head)) + _inline_urls(css[pos:], css_dir, root)


def _imports(css):
    """Whether a style sheet begins with an import."""
    pos = 0
    while True:
        m = _HEAD_RE.match(css, pos)
        if not m:
            return False
        if m.group(0)[:7].lower() == "@import":
            return True
        pos = m.end()


# One start tag of the names given, whatever its quoted attributes hold; and a whole <style> (one that is never closed ends where
# the next begins). As in a browser, a quote begins a value only after a "=" (in a script's string there may be a backslash between), and one
# too many is just a letter. A broken page of a megabyte must not make these start over at every "<".
_REST = r"""(?:[^<>=]|=(?!\s*\\?["'])|=\s*\\?"[^"]*"|=\s*\\?'[^']*')*"""
_TAG = r"<(?:%s)\b" + _REST + ">"
_WHOLE = r"(?![\w.:-])"   # <title-bar> is an element of a page's own, and no <title>. An <image-slot> does have a picture
_STYLE_RE = re.compile("(" + _TAG % ("style" + _WHOLE) + r")(.*?)(</style\s*>|(?=<style" + _WHOLE + r")|\Z)", re.I | re.S)
# A page from script to script. A script that is commented out stays as it is, since a "-->" in its file would end the comment. And a "<!--"
# begins no comment in a script's words, in a style, a title or a text field, or in a tag.
_STEPS_RE = re.compile(r"<!--(?:-?>|.*?(?:-->|\Z))|(" + _TAG % ("script" + _WHOLE) + r")(.*?)(</script\s*>|\Z)"
                       r"|<(style|title|textarea)" + _WHOLE + _REST + r"(?<!/)>.*?(?:</\4\s*>|\Z)|<[a-z]" + _REST + ">", re.I | re.S)
PICTURED = "img|source|image|(?:video|audio|track|(body|table|td|th))" + _WHOLE   # the tags that name a picture, a sound or a film; those of the group as their background


def _style_tag(css, attrs=""):
    return "<style%s>\n%s\n</style>" % (attrs, re.sub(r"</(?=style)", r"<\\/", css, flags=re.I))


def _script_tag(js, attrs=""):
    js = re.sub(r"</(?=script)", r"<\\/", js, flags=re.I)
    # In a script, a "<!--" and then a "<script" with no "-->" after it make a browser pass over the next "</script>", and the rest of the page is lost
    closed, end, rest = js.rpartition("-->")
    if re.search(r"<script[\s/>]", rest.partition("<!--")[2], re.I):
        rest = rest.replace("<!--", "\\x3c!--")
    return "<script" + (" " + attrs if attrs else "") + ">\n" + closed + end + rest + "\n</script>"


def export_standalone(project, rel):
    """One HTML file with local scripts, styles, fonts and images inlined.
    React still loads from unpkg (as the page does), so opening it needs internet."""
    root = project_root(project).resolve()
    page = file_path(project, rel)
    base_dir = page.parent
    text = read_text(page)
    seen = Counter()
    strict = re.search(r"""<meta\b[^>]*\bhttp-equiv\s*=\s*["']?content-security-policy""", text, re.I)   # it may allow no address with a file in it

    def own_style(m):   # what a <style> of the page imports; its url() are done with the rest of the page
        css = m.group(2)
        return m.group(1) + (_inline_css(css, base_dir, root, Counter(), own=True) if m.group(3) and _imports(css) else css) + m.group(3)
    text = _STYLE_RE.sub(own_style, text)

    def ds_base(js, js_dir):
        bm = re.search(r"""const\s+base\s*=\s*['"]([^'"]*)['"]""", js)
        lm = re.search(r"for\s*\(const\s+p\s+of\s+(\[[^\]]*\])", js)
        ds_dir = _beside(js_dir, bm.group(1)) if bm and lm else None
        if not ds_dir:
            return None
        parts = []
        try:
            css_files = json.loads(lm.group(1).replace("'", '"'))
        except ValueError:
            return None
        for c in css_files:
            p = _resolve(ds_dir, c, root)
            if p:
                parts.append(_style_tag(_inline_css(read_text(p), p.parent, root, seen, "", (p,))))
        b = _resolve(ds_dir, "_ds_bundle.js", root)
        if b:
            parts.append(_script_tag(read_text(b)))
        return "\n".join(parts)

    def script(m):
        a = _attrs(m.group(1))
        p = _find(base_dir, a.get("src", ""), root)
        if not p:
            return m.group(0)
        js = read_text(p)
        if p.name == "ds-base.js":
            out = ds_base(js, p.parent)
            if out is not None:
                return out
        if {"defer", "async", "onload", "onerror"} & set(a) and a.get("type", "").lower() in ("", "text/javascript", "application/javascript") and not strict:
            # The first two may count on finding the whole page, and the others wait to be told that the file is there. A script without an
            # address of its own runs at once and tells nobody. What its strings name comes in here, since nothing looks into the address later.
            js = re.sub(_TAG % PICTURED, told(shown), re.sub(_TAG % ("link" + _WHOLE), told(lambda tag, _=0: link(tag, True)), js, flags=re.I), flags=re.I)
            return _readdressed(m.group(1), "src", _text_address(_inline_urls(js, base_dir, root), "javascript")) + "</script>"
        # Keep the tag's other attributes: type="text/babel" (JSX), type="module", data-*.
        attrs = _ATTR_RE.sub(lambda a: "" if a.group(2).lower() == "src" else a.group(0), m.group(1)[len("<script"):-1]).strip()
        return _script_tag(js, attrs)

    def told(change):
        # The same for a tag in a script's string that has its quotes written as \" (or \'): they stay so. Those without a backslash are the
        # script's own, which puts the tag together there: "<img src=\"" + name + "\">"
        def one(m):
            for q in "\"'":
                tag = m.group(0).replace("\\" + q, "\0").replace(q, "\1").replace("\0", q)
                plain = m.re.fullmatch(tag) if q in tag and "\\" not in tag else None
                new = change(plain, True) if plain else tag
                if new != tag:
                    return new.replace(q, "\\" + q).replace("\1", q)
            return change(m)
        return one

    def link(m, inside=False):   # inside: in the text of a script
        tag = m.group(0)
        a = _attrs(tag)
        kinds = a.get("rel", "").lower().split()   # rel="alternate stylesheet" is two words
        sheet = "stylesheet" in kinds or ("onload" in a and "preload" in kinds and a.get("as", "").lower() == "style")
        p = _find(base_dir, a.get("href", ""), root) if sheet else None
        if not p:
            return tag
        # A <style> is always on. A sheet that is off, an alternate one, and one that a script of its own switches on once it has
        # loaded (media="print" onload="this.media='all'", or a preload) stay a <link>, with their own words. The address becomes
        # the sheet itself. So does one in a script's string, which a <style> with its lines would end.
        own = (("disabled" in a or "alternate" in kinds or "onload" in a) and not strict) or inside or any(start <= m.start() < end for start, end in scripts)
        css = _inline_css(read_text(p), p.parent, root, Counter() if own else seen, "" if own else a.get("media", "").strip().lower(), (p,))
        if own:
            return _readdressed(tag, "href", _text_address(css))
        # one for a screen, for print or for a width keeps saying so
        return _style_tag(css, "".join(' %s="%s"' % (k, html.escape(a[k], quote=True)) for k in ("id", "class", "media", "title") if a.get(k)))

    def address(m):   # the picture, sound or film an attribute names, or the several of a srcset
        value = next(v for v in m.groups()[3:] if v is not None)

        def data(u):
            p = _find(base_dir, u, root)
            return _data_of(p, u) if p else u
        if m.group(2).lower().endswith("srcset"):   # "a.png 1x, b.png 2x": the word that starts each candidate
            value = re.sub(r"([^\s,](?:\S*[^\s,])?)([^,]*)", lambda c: data(c.group(1)) + c.group(2), value)
        else:
            value = data(value)
        return _with_value(m, value)

    def shown(m, _=False):
        names = re.compile("background" if m.group(1) else r"[\w:-]*\b(?:src|srcset|href|poster)", re.I)
        return _ATTR_RE.sub(lambda a: address(a) if a.group(3) and names.fullmatch(a.group(2)) else a.group(0), m.group(0))

    text = _STEPS_RE.sub(lambda m: script(m) if m.group(3) else m.group(0), text)   # one with an address does not run the words in it
    scripts = [m.span(1) for m in re.finditer(_TAG % ("script" + _WHOLE) + r"(.*?)(?:</script\s*>|(?=<script" + _WHOLE + r")|\Z)", text, re.I | re.S)]
    text = re.sub(_TAG % ("link" + _WHOLE), told(link), text, flags=re.I)
    text = re.sub(_TAG % PICTURED, told(shown), text, flags=re.I)
    text = _inline_urls(text, base_dir, root)
    # photos dropped into image slots live in a file beside the page: carry them inside the one file
    slots = base_dir / ".studio-image-slots.state.json"
    if "image-slot" in text and slots.is_file():
        tag = "<script>window.__studioImageSlots = %s;</script>" % read_text(slots).replace("</", "<\\/")
        text = re.sub(r"<head[^>]*>", lambda m: m.group(0) + "\n" + tag, text, count=1, flags=re.I)
    return studio_text.declare(text)   # the file is made as UTF-8: a page that named another encoding now names this one


def deck_notes(text):
    """The speaker notes of a deck-stage deck, one per slide that is shown (skipped slides left out), or None."""
    m = re.search(r"<deck-stage\b[^>]*>", text, re.I)
    if not m:
        return None
    end = re.search(r"</deck-stage\s*>", text[m.end():], re.I)
    body = text[m.end(): m.end() + end.start()] if end else text[m.end():]
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    notes, depth = [], 0
    for t in re.finditer(r"<(/?)section\b([^>]*)>", body, re.I):
        if not t.group(1):
            if depth == 0 and not re.search(r"\sdata-deck-skip\b", t.group(2), re.I):
                nm = re.search(r"""\sdata-speaker-notes=(?:"([^"]*)"|'([^']*)')""", t.group(2), re.I)
                notes.append(html.unescape((nm.group(1) if nm.group(1) is not None else nm.group(2))) if nm else "")
            depth += 1
        elif depth:
            depth -= 1
    return notes


def _pptx_image_bytes(project, src):
    """The bytes of an image the page showed: a data: address, or a file of its own project, served at /p/<project>/…. A picture of another
    project that a page names isn't in the page's own picture either."""
    import base64
    if src.startswith("data:"):
        head, _, data = src.partition(",")
        return base64.b64decode(data) if ";base64" in head else unquote(data).encode("latin-1")
    m = re.match(r"^/p/([^/]+)/(.+?)(?:[?#].*)?$", src)
    if not m:
        return None
    try:
        f = safe_path(unquote(m.group(1)), "/".join(unquote(p) for p in m.group(2).split("/")))
        return f.read_bytes() if project_root(project).resolve() in f.parents else None
    except (StudioError, OSError):
        return None


def export_pptx(project, rel, editable=False, fonts="brand"):
    """Every page of the document as a slide in a PowerPoint file; a deck's speaker notes go in the notes.
    Pictures: each slide one exact picture. Editable: each slide's text as PowerPoint text boxes and its plain images
    as pictures, over a picture of the rest (fonts "web" swaps the brand fonts for Arial and Georgia first)."""
    import studio_pptx
    import studio_render
    page = file_path(project, rel)
    notes = deck_notes(read_text(page))
    with studio_system.for_a_moment("ds-pptx-") as tmp:
        overlays = None
        if editable:
            caps = studio_render.pptx_capture(SETTINGS, SETTINGS["_port"], project, rel, tmp, fonts=fonts)
            pages = [(c["png"], c["w"], c["h"]) for c in caps]
            overlays = []
            for c in caps:
                imgs = []
                for im in c.get("images") or []:
                    data = _pptx_image_bytes(project, im.get("src", ""))
                    if data and data[:4] in (b"\x89PNG", b"GIF8") or (data and data[:2] == b"\xff\xd8"):
                        imgs.append(dict(im, data=data))
                overlays.append({"texts": c.get("texts") or [], "images": imgs})
        else:
            pages = studio_render.page_images(SETTINGS, SETTINGS["_port"], project, rel, tmp)
        if not pages:
            raise StudioError("This page has no pages to put on slides.")
        out = Path(tmp) / "slides.pptx"
        studio_pptx.build_pptx(pages, out, title=Path(rel).stem.replace(".dc", ""),
                               notes=notes if notes and len(notes) == len(pages) else None, overlays=overlays)
        return out.read_bytes(), len(pages)


def export_handoff(project, rel):
    """A package for building the design in code ("Package for developers"): the page and the
    project's assets as they are, a picture of each page, and HANDOFF.md, which tells Claude Code (or a developer)
    what the design is, its pages and sizes, its colour tokens and fonts, the components it uses and its notes."""
    import io
    import zipfile
    import studio_kinds
    import studio_render
    root = project_root(project)
    page = file_path(project, rel)
    text = read_text(page)
    stem = Path(rel).name.replace(".dc.html", "").replace(".html", "")
    buf = io.BytesIO()
    with studio_system.for_a_moment("ds-handoff-") as tmp:
        info = studio_render.measure(SETTINGS, SETTINGS["_port"], project, rel) or {}
        shots = studio_render.page_images(SETTINGS, SETTINGS["_port"], project, rel, tmp, scale=1.0)
        tokens, fonts = [], set()
        for css in sorted(root.glob("_ds/*/colors_and_type.css")) + [p for p in [root / "colors_and_type.css"] if p.is_file()]:
            src = read_text(css)
            tokens += re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", src)
            fonts |= set(re.findall(r"font-family\s*:\s*['\"]([^'\"]+)['\"]", src))
        comps = [c for c in sorted({c for k in studio_kinds.KINDS for c in k.get("components") or []}) if c in text]
        notes = deck_notes(text) or []
        lines = ["# Handoff: %s" % stem, "",
                 "A design made in Design Studio%s, to be built in code. Open `%s` in a browser to see it"
                 " working; `screens/` holds a picture of each page. The HTML is the reference for layout, type, colour and copy:"
                 " rebuild it in the target stack with the same tokens, fonts and spacing, and keep the copy exactly." % (studio_brand.HANDOFF_FOR, rel), "",
                 "## Pages", ""]
        for i, pg in enumerate(info.get("pages") or [], 1):
            paper, _ = studio_render.paper_of(pg["w"], pg["h"])
            lines.append("- Page %d: %d × %d px%s · `screens/%s %02d.png`" % (i, pg["w"], pg["h"], " (%s)" % paper if paper else "", stem, i))
        if not info.get("pages"):
            long = (info.get("high") or 1e9) > studio_render.NO_PAGES[1]
            lines.append("- One scrolling page. `screens/` shows only its top, %d × %d px; open the HTML file for the rest." % studio_render.NO_PAGES if long else "- One scrolling page; see `screens/`.")
        if tokens:
            lines += ["", "## Design tokens (CSS custom properties)", "", "| Token | Value |", "|---|---|"]
            seen = set()
            for k, v in tokens:
                if k not in seen:
                    seen.add(k)
                    lines.append("| `%s` | `%s` |" % (k, v.strip()))
        if fonts:
            lines += ["", "## Fonts", "", "The brand fonts are in `_ds/*/fonts/` (" + ", ".join(sorted(fonts)) + "); use them as web fonts, or the licensed"
                      " copies the brand provides."]
        if comps:
            lines += ["", "## Components the page is built on", ""] + ["- `%s` (its usage notes are at the top of the file)" % c for c in comps]
        if any(notes):
            lines += ["", "## Speaker notes", ""] + ["%d. %s" % (i, n or "(none)") for i, n in enumerate(notes, 1)]
        lines += ["", "## Brand rules", "", studio_brand.HANDOFF_RULES]
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for p in root.rglob("*"):
                if not p.is_file() or leads_out(root, p) or STUDIO_DIR in p.relative_to(root).parts or studio_system.passing(p.name):
                    continue
                r = p.relative_to(root).as_posix()
                if p.suffix.lower() in (".html", ".htm") and r != rel_of(project, page):
                    continue   # other pages of the project stay out; their assets come along
                z.write(p, stem + "/" + r)
            for png, w, h in shots:
                z.write(png, "%s/screens/%s %s.png" % (stem, stem, png.stem.split("-")[-1]))
            z.writestr(stem + "/HANDOFF.md", "\n".join(lines) + "\n")
    return buf.getvalue()


def export_png(project, rel, scale=1.0):
    """Every page (slide, screen, social post…) as a PNG, zipped: scale 1 is exact pixels (for posting),
    2 or 3 is sharper for print and retina screens."""
    import io
    import zipfile
    import studio_render
    file_path(project, rel)
    stem = Path(rel).name.replace(".dc.html", "").replace(".html", "")
    buf = io.BytesIO()
    with studio_system.for_a_moment("ds-png-") as tmp:
        pages = studio_render.page_images(SETTINGS, SETTINGS["_port"], project, rel, tmp, scale=scale)
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for i, (png, w, h) in enumerate(pages, 1):
                tag = "" if scale == 1 else " @%gx" % scale
                z.write(png, "%s %02d (%d x %d)%s.png" % (stem, i, w, h, tag))
    return buf.getvalue()


# ---------------------------------------------------------------- review states (approved, needs review, changes requested)

REVIEW_STATES = ("approved", "needs-review", "changes-requested")


def reviews_file(project):
    return studio_path(project, "reviews.json")


def set_review(project, rel, status, note=""):
    file_path(project, rel)
    data = load_json(reviews_file(project), {})
    if status in REVIEW_STATES:
        data[rel] = {"status": status, "updated": time.time(), "note": note or data.get(rel, {}).get("note", "")}
    else:
        data.pop(rel, None)
    save_json(reviews_file(project), data)
    return data


# ---------------------------------------------------------------- projects: new, duplicate, rename, delete

DS_FILES = ("colors_and_type.css", "styles.css", "watercolor.css", "_ds_bundle.js", "_ds_manifest.json",
            "_adherence.oxlintrc.json", "README.md", "CLAUDE.md", "SKILL.md") + studio_brand.DS_FILES
DS_FOLDERS = ("fonts", "assets/logos", "assets/watercolor", "components", "preview")   # components: a system's shared scripts (3D look,
#   motion kit); preview: the pages behind the cards of the Design system tab


WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}


def _safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (name or "").strip()).strip(" .")
    if not name or name.startswith("."):
        raise StudioError("Give it a name.")
    name = name[:80].rstrip(" .")
    if name.split(".")[0].strip().upper() in WINDOWS_RESERVED:
        raise StudioError("Windows keeps the name %s for itself; choose another." % name)
    return name


def _newest_support(ds_root):
    """The Claude Design page runtime (support.js) a .dc.html page needs: the system's own, else another design
    system's (it is the same runtime for every brand), so a system made outside Claude Design still gets one."""
    cands = sorted((p for p in ds_root.rglob("support.js") if p.is_file() and within(ds_root, p)), key=lambda p: p.stat().st_size, reverse=True)
    if cands:
        return cands[0]
    for sp in sorted(p for p in projects_dir().iterdir() if p.is_dir() and (p / "_ds_manifest.json").exists() and p != ds_root):
        if (sp / "support.js").is_file() and within(sp, sp / "support.js"):
            return sp / "support.js"
    return None


STARTER_PAGE = studio_brand.STARTER_PAGE   # the Letter page a new project starts from (the house brand's)


def _not_its_own(root):
    """For copytree: what a design system reaches through a link in itself comes along as a file. Left out are links that lead out of it or
    nowhere, and those that would go round in a circle: to a folder they lie in, or from one linked folder into the next."""
    def leave(folder, names):
        here = Path(folder)
        inner, above = any(x.is_symlink() for x in (here, *here.parents) if root in x.parents), (here.resolve(), *here.resolve().parents)
        links = [f for f in (here / n for n in names) if f.is_symlink()]
        return [f.name for f in links if not f.exists() or not within(root, f) or (f.is_dir() and (inner or f.resolve() in above))]
    return leave


def new_project(name, ds_project, starter=True, kind=None):
    """A project using a design system: its own copy of the system, and (unless starter is false, as when the
    home page's composer makes it from a template) a starter Letter page, or a kind's starting file (Slides,
    Animation, 3D object... see studio_kinds.py)."""
    import studio_kinds
    starter = _flag(starter, "starter")
    if kind not in (None, "") and not studio_kinds.get(kind):
        raise StudioError("Unknown kind: %s" % kind)
    name = _safe_name(name)
    dest = projects_dir() / name
    if dest.exists():
        raise StudioError("A project with that name already exists.")
    ds_root = project_root(ds_project)
    if not (ds_root / "_ds_manifest.json").exists():
        raise StudioError("That project is not a design system.")
    slug = re.sub(r"[^a-z0-9]+", "-", ds_project.lower()).strip("-")
    target = dest / "_ds" / slug
    target.mkdir(parents=True)
    for f in DS_FILES:
        if (ds_root / f).is_file() and within(ds_root, ds_root / f):
            shutil.copy2(ds_root / f, target / f)
    for d in DS_FOLDERS:
        if (ds_root / d).is_dir() and within(ds_root, ds_root / d):
            shutil.copytree(ds_root / d, target / d, ignore=_not_its_own(ds_root))
    sup = _newest_support(ds_root)
    if sup:
        shutil.copy2(sup, dest / "support.js")
    page = ""
    if studio_kinds.get(kind):
        page, text = studio_kinds.starter(kind, STARTER_PAGE, ds_root)
        text = text.replace("{base}", "_ds/%s/" % slug)
        _fill_ds(ds_root, target, text, "_ds/%s/" % slug)   # files a system's own starter links to (a shared script)
        write_text(dest / page, _linked(text, "_ds/%s/" % slug, target, dest))
        studio_kinds.copy_components(kind, dest)
    elif starter is not False:
        page = "New page.dc.html"
        text = studio_kinds.letter_page(STARTER_PAGE, ds_root).replace("{base}", "_ds/%s/" % slug)
        _fill_ds(ds_root, target, text, "_ds/%s/" % slug)
        write_text(dest / page, _linked(text, "_ds/%s/" % slug, target, dest))
    save_json(dest / STUDIO_DIR / "project.json", {"title": name, "designSystem": ds_project, "created": time.time()})
    if page:
        after_change(name, page)   # its picture is made in the background, so the lists do not show an empty box
    return {"project": name, "page": page}


def duplicate_project(project, name):
    src = project_root(project)
    name = _safe_name(name)
    dest = projects_dir() / name
    if dest.exists():
        raise StudioError("A project with that name already exists.")
    _copy_folder(src, dest, [STUDIO_DIR])
    # The copy keeps how its pages are organized (group, sections, design system); history, chats and comments start afresh.
    meta = {k: v for k, v in project_meta(project).items() if k in ("group", "sections", "designSystem")}
    meta.update(title=name, created=time.time())
    try:
        os.chmod(dest, stat.S_IMODE(dest.stat().st_mode) | 0o700)   # the copy of a write-protected one is there to be worked on
        save_json(dest / STUDIO_DIR / "project.json", meta)
    except OSError:
        _clear(dest)
        raise
    return {"project": name}


def rename_project(project, name):
    src = project_root(project)
    name = _safe_name(name)
    dest = projects_dir() / name
    if dest.exists():
        raise StudioError("A project with that name already exists.")
    replace_file(src, dest)
    meta = dest / STUDIO_DIR / "project.json"
    data = load_json(meta, {})
    data["title"] = name
    save_json(meta, data)
    # Projects made from this one (a design system) keep pointing at it under its new name.
    with _lock:
        for other in projects_dir().iterdir():
            f = other / STUDIO_DIR / "project.json"
            if other.is_dir() and f.is_file():
                od = load_json(f, {})
                if isinstance(od, dict) and od.get("designSystem") == project:
                    od["designSystem"] = name
                    save_json(f, od)
    return {"project": name}


def delete_project(project):
    src = project_root(project)
    trash = projects_dir() / ".trash"
    trash.mkdir(exist_ok=True)
    dest = trash / (time.strftime("%Y%m%d-%H%M%S") + " " + src.name)
    n = 2
    while dest.exists():
        dest = trash / (time.strftime("%Y%m%d-%H%M%S") + " " + src.name + " (%d)" % n)
        n += 1
    replace_file(src, dest)
    return {"trashed": str(dest)}


# ---------------------------------------------------------------- new pages (the template picker)

def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _manifest_ns(path):
    """The namespace Claude Design gave a design system, from its _ds_manifest.json (None if absent or odd)."""
    m = load_json(path, {})
    ns = m.get("namespace") if isinstance(m, dict) else None
    return ns if isinstance(ns, str) and ns else None


def _ds_index():
    """(design-system folders, {namespace: project id}): read once for a whole project list."""
    systems = [p for p in projects_dir().iterdir() if p.is_dir() and not p.name.startswith(".") and (p / "_ds_manifest.json").exists()]
    spaces = {}
    for sp in systems:
        ns = _manifest_ns(sp / "_ds_manifest.json")
        if ns:
            spaces[ns] = sp.name
    return systems, spaces


def design_system_for(project, index=None):
    """(design-system project id, the _ds folder name inside `project` or None) for a project."""
    root = project_root(project)
    if (root / "_ds_manifest.json").exists():
        return project, None
    meta = load_json(root / STUDIO_DIR / "project.json", {})
    if not isinstance(meta, dict):
        meta = {}
    systems, spaces = index or _ds_index()
    ds_dirs = sorted(d.name for d in (root / "_ds").glob("*") if d.is_dir()) if (root / "_ds").is_dir() else []
    # Best: the namespace in the copy's manifest, which Claude Design gave the system and a rename does not change.
    for d in ds_dirs:
        ns = _manifest_ns(root / "_ds" / d / "_ds_manifest.json")
        if ns in spaces:
            return spaces[ns], d
    named = meta.get("designSystem") if isinstance(meta.get("designSystem"), str) else ""
    if named and (projects_dir() / named).is_dir():
        meta = {**meta, "designSystem": named}
        want = _slug(meta["designSystem"])
        folder = next((d for d in ds_dirs if d.startswith(want) or want.startswith(d)), ds_dirs[0] if ds_dirs else None)
        return meta["designSystem"], folder
    for d in ds_dirs:
        for sp in systems:
            if d.startswith(_slug(sp.name)) or _slug(sp.name).startswith(d):
                return sp.name, d
    return (systems[0].name if systems else None), (ds_dirs[0] if ds_dirs else None)


_THUMBS_ASKED = set()


def list_templates(project):
    ds, folder = design_system_for(project)
    if not ds:
        return {"designSystem": None, "templates": []}
    info = manifest(ds)
    reviews = load_json(reviews_file(ds), {})
    sections = project_meta(ds).get("sections") or {}
    temps = []
    import studio_render
    ds_root = project_root(ds)
    for t in info.get("templates", []):
        if re.search(r"-print(-[0-9a-z]{6,7})?\.dc\.html$", t["path"]):
            continue  # print copies are not separate templates
        # which pictures exist, so the picker asks only for those (the studio's own, or Claude Design's .thumbnail)
        folder_thumb = (ds_root / t["path"]).parent / ".thumbnail"
        has_studio = studio_render.thumb_path(ds_root, t["path"]).is_file()
        if not has_studio and not folder_thumb.is_file() and (ds, t["path"]) not in _THUMBS_ASKED and SETTINGS.get("_port"):
            _THUMBS_ASKED.add((ds, t["path"]))   # a template with no picture yet gets one, made in the background
            studio_render.thumbnail_later(SETTINGS, SETTINGS["_port"], ds_root, ds, t["path"], delay=1.0, strange=True)
        temps.append({**t, "review": (reviews.get(t["path"]) or {}).get("status", ""),
                      "section": sections.get(t["path"], ""),
                      "studioThumb": has_studio, "folderThumb": folder_thumb.is_file()})
    return {"designSystem": ds, "dsFolder": folder, "templates": temps}


# ---------------------------------------------------------------- organizing: titles, groups, archive, page sections

def project_meta(project, for_writing=False):
    f = project_root(project) / STUDIO_DIR / "project.json"
    meta = load_json(f, None)
    if meta is None or not isinstance(meta, dict):
        if for_writing and f.exists():   # damaged: keep a copy before it is written afresh, so no title or section is lost for good
            shutil.copy2(f, f.with_name("project.damaged-%s.json" % time.strftime("%Y%m%d-%H%M%S")))
        meta = {}
    return meta


def _text_or_none(value, what):
    if value is None:
        return None
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return str(value)
    raise StudioError("The %s must be text." % what)


def _flag(value, what="archived"):
    """true/false from JSON, or from "true"/"false"/"1"/"0" text (bool("false") would be True)."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str) and value.strip().lower() in ("true", "1", "yes", "false", "0", "no", ""):
        return value.strip().lower() in ("true", "1", "yes")
    raise StudioError("%s must be true or false." % what)


def _flag_lenient(value):
    """For reading a project.json someone may have edited by hand: never raises, "false" is false."""
    try:
        return bool(_flag(value))
    except StudioError:
        return False


RESERVED_GROUPS = {"design system", "archive", "other projects"}   # the home page's own headings


def live_sections(project, meta):
    """The project's page sections, leaving out pages that no longer exist (removed or renamed outside the
    studio), so a new page at an old name does not inherit a stale section. Values are always text."""
    root = project_root(project)
    out = {}
    for rel, sec in (meta.get("sections") or {}).items() if isinstance(meta.get("sections"), dict) else []:
        if isinstance(rel, str) and sec not in (None, "") and (root / rel).is_file():
            out[rel] = str(sec)
    return out


def update_project_meta(project, title=None, group=None, archived=None, favorite=None, viewed=None):
    """The project's display title, home-page group, archive and favorite flags, and when it was last opened
    (viewed: true stamps now; the home page sorts by it, "Last opened"). The folder is never renamed."""
    title, group, archived = _text_or_none(title, "name"), _text_or_none(group, "group"), _flag(archived)
    favorite, viewed = _flag(favorite, "favorite"), _flag(viewed, "viewed")
    if group is not None and re.sub(r"\s+", " ", group).strip().lower() in RESERVED_GROUPS:
        raise StudioError("\"%s\" is one of the home page's own headings; choose another group name." % group.strip())
    with _lock:   # one writer at a time for project.json
        return _update_project_meta(project, title, group, archived, favorite, viewed)


def _update_project_meta(project, title, group, archived, favorite=None, viewed=None):
    if viewed and title is None and group is None and archived is None and favorite is None:
        f = project_root(project) / STUDIO_DIR / "project.json"
        if f.exists() and not isinstance(load_json(f, None), dict):
            return {}   # damaged by hand: leave it for an explicit edit (which keeps a copy) rather than replace it on open
    meta = project_meta(project, for_writing=True)
    if favorite is not None:
        if favorite:
            meta["favorite"] = True
        else:
            meta.pop("favorite", None)
    if viewed:
        meta["viewed"] = time.time()
    if title is not None:
        title = re.sub(r"\s+", " ", title).strip()[:80]
        if not title:
            raise StudioError("Give it a name.")
        meta["title"] = title
    if group is not None:
        group = re.sub(r"\s+", " ", group).strip()[:60]
        if group:
            meta["group"] = group
        else:
            meta.pop("group", None)
    if archived is not None:
        if archived:
            meta["archived"] = True
        else:
            meta.pop("archived", None)
    save_json(project_root(project) / STUDIO_DIR / "project.json", meta)
    return meta


def set_page_section(project, rel, section):
    """A page's section on its project's page ("Menus", "Front desk"...); empty clears it."""
    rel = rel_of(project, file_path(project, rel))
    section = re.sub(r"\s+", " ", _text_or_none(section, "section") or "").strip()[:60]
    with _lock:
        meta = project_meta(project, for_writing=True)
        sections = live_sections(project, meta)   # stale entries (pages gone outside the studio) are dropped as it saves
        if section:
            sections[rel] = section
        else:
            sections.pop(rel, None)
        meta["sections"] = sections
        save_json(project_root(project) / STUDIO_DIR / "project.json", meta)
    return sections


def _move_sections(project, old_rel, new_rel=None, copy=False):
    """Keep page sections with their pages when a file or folder is renamed (new_rel), copied (copy=True)
    or deleted (None)."""
    with _lock:
        _move_sections_locked(project, old_rel, new_rel, copy)


def _move_sections_locked(project, old_rel, new_rel, copy):
    f = project_root(project) / STUDIO_DIR / "project.json"
    meta = load_json(f, {})
    if not isinstance(meta, dict):
        return
    sections = meta.get("sections") or {}
    changed = False
    for key in list(sections):
        if key == old_rel or key.startswith(old_rel + "/"):
            value = sections[key] if copy else sections.pop(key)
            if new_rel:
                sections[new_rel + key[len(old_rel):]] = value
            changed = True
    if changed:
        meta["sections"] = sections
        save_json(f, meta)


def change_comments(project, put, gone):
    """What one window of the editor did with the comments: `put` holds the new ones, and of those it had already the parts it changed; `gone`
    the ids of those it deleted. Another window may have changed the list since this one read it, or renamed a page: what this one did
    not touch stays, a comment stays with its page, and one that was deleted stays so."""
    import studio_ai
    with _lock:
        there = load_comments(project)
        for c in put if isinstance(put, list) else []:
            if not isinstance(c, dict) or not c.get("id"):
                continue
            old = next((x for x in there if x["id"] == c["id"]), None)
            if old is not None:
                had = [r for r in old.get("replies") or [] if isinstance(r, dict)]
                both = had + [r for r in c.get("replies") or [] if isinstance(r, dict) and r not in had]   # one reply in each window
                old.update(c, file=old.get("file"), **({"replies": sorted(both, key=lambda r: r.get("created") or 0)} if both else {}))
            elif c.get("file"):   # new; a part of one that is not here was changed after another window had deleted it
                there.append(dict(c, file=studio_ai.name_now(project_root(project), c["file"])))
        there = [c for c in there if c["id"] not in (gone if isinstance(gone, list) else [])]
        save_json(comments_file(project), there)
    return there


def _move_page_notes(project, old_rel, new_rel):
    """A renamed page's (or folder's) comments and review status go with it: both are kept under the page's path."""
    def moved(path):
        return new_rel + path[len(old_rel):] if path == old_rel or path.startswith(old_rel + "/") else path
    with _lock:
        comments = load_json(comments_file(project), [])
        if isinstance(comments, list):
            on = [c for c in comments if isinstance(c, dict) and isinstance(c.get("file"), str) and moved(c["file"]) != c["file"]]
            for c in on:
                c["file"] = moved(c["file"])
            if on:
                save_json(comments_file(project), comments)
        reviews = load_json(reviews_file(project), {})
        if isinstance(reviews, dict) and any(moved(k) != k for k in reviews):
            kept = {k: v for k, v in reviews.items() if moved(k) == k}   # one left at the new name by an older page: the moved one wins
            kept.update({moved(k): v for k, v in reviews.items() if moved(k) != k})
            save_json(reviews_file(project), kept)


def _fill_ds(ds_root, target, text, base):
    """Copy into a project's _ds folder what a new page needs from the design system and the
    folder lacks (older Claude Design projects carry only the CSS and fonts). Never overwrites."""
    target.mkdir(parents=True, exist_ok=True)
    wanted = set(DS_FILES) | set(re.findall(re.escape(base) + r"([A-Za-z0-9_./-]+)", text))
    for rel in sorted(wanted):
        src, dst = ds_root / rel, target / rel
        if src.is_file() and within(ds_root, src) and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    for d in DS_FOLDERS:
        if (ds_root / d).is_dir():
            for src in (ds_root / d).rglob("*"):
                dst = target / src.relative_to(ds_root)
                if src.is_file() and within(ds_root, src) and not dst.exists():
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)


def _linked(text, base, folder, beside):
    """A starting page without its links to files that are not there: style sheets that the design system does not have (watercolor.css,
    for most), and the page runtime (support.js, to lie in the folder beside) when no design system here came with one. The browser
    would ask for them, and the new page would open with an error."""
    link = r'[ \t]*<link rel="stylesheet" href="%s([\w./-]+)">\n?' % re.escape(base)
    text = re.sub(link, lambda m: m.group(0) if (folder / m.group(1)).is_file() else "", text)
    return text if (beside / "support.js").is_file() else re.sub(r'[ \t]*<script src="\./support\.js"></script>\n?', "", text)


def new_design(project, name, from_ds=None, from_path=None, kind=None):
    """A new page in `project`: a copy of a design-system template, or a blank starter page.
    In the design system itself it goes in templates/<name>/ (one template per folder, rule E1);
    in a project using the system it goes at the project's top level, its paths pointed at _ds/."""
    name = _safe_name(name)
    root = project_root(project)
    ds, folder = design_system_for(project)
    in_ds = ds == project
    import studio_kinds
    if kind not in (None, "") and not studio_kinds.get(kind):
        raise StudioError("Unknown kind: %s" % kind)
    if from_path:
        src_root = project_root(from_ds or ds)
        src = safe_path(from_ds or ds, from_path)
        text = read_text(src)
        src_dir = src.parent
    elif studio_kinds.get(kind):
        text, src_dir = studio_kinds.starter(kind, STARTER_PAGE, project_root(ds) if ds else None)[1], None
    else:
        text, src_dir = studio_kinds.letter_page(STARTER_PAGE, project_root(ds) if ds else None), None
    text = studio_text.declare(text)   # a new page is UTF-8, even when the template it is made from is not
    text = re.sub(r'(@template\s+name=")[^"]*(")', lambda m: m.group(1) + name.replace('"', "'") + m.group(2), text, count=1)
    plain = (from_path and not str(from_path).endswith(".dc.html")) or (not from_path and studio_kinds.is_html_only(kind))
    fname = name + (".html" if plain else ".dc.html")   # a plain .html template stays plain
    if in_ds:
        dest_dir = root / "templates" / (_slug(name) or "new-design")
        if dest_dir.exists():
            raise StudioError("A template folder with that name already exists.")
        dest_dir.mkdir(parents=True)
        if src_dir is not None:
            for helper in ("support.js", "ds-base.js"):
                if (src_dir / helper).is_file():
                    shutil.copy2(src_dir / helper, dest_dir / helper)
        else:
            text = text.replace("{base}", "../../")
            sup = _newest_support(root)
            if sup:
                shutil.copy2(sup, dest_dir / "support.js")
        dest = dest_dir / fname
    else:
        if not folder:
            raise StudioError("This project has no copy of a design system (_ds folder).")
        base = "_ds/%s/" % folder
        if src_dir is not None:
            # the template reached the system through ../../ and ds-base.js; point both at _ds/<folder>/
            links = ('<link rel="stylesheet" href="%scolors_and_type.css">\n  <link rel="stylesheet" href="%sstyles.css">\n'
                     '  <script src="%s_ds_bundle.js"></script>' % (base, base, base))
            text = re.sub(r'<script src="\./ds-base\.js"></script>', links, text, count=1)
            text = text.replace("../../", base)
        else:
            text = text.replace("{base}", base)
        if not (root / "support.js").exists():
            sup = _newest_support(project_root(ds)) if ds else None
            if sup:
                shutil.copy2(sup, root / "support.js")
        dest = root / fname
        if dest.exists():
            raise StudioError("A page with that name already exists.")
        if ds:
            _fill_ds(project_root(ds), root / "_ds" / folder, text, base)
    if not from_path:
        text = _linked(text, "../../" if in_ds else base, root if in_ds else root / "_ds" / folder, dest.parent)
    write_text(dest, text)
    if not from_path and studio_kinds.get(kind):
        studio_kinds.copy_components(kind, dest.parent)
    if from_path:   # what its format is built on lies beside the template: deck-stage.js for slides, three-d-stage.js for a 3D object
        for part in sorted(set(re.findall(r"""<script\b[^>]*\bsrc=["'](?:\./)?([\w.-]+\.js)["']""", text))):
            beside = src_dir / part
            there = beside if beside.is_file() and within(src_root, beside) else studio_kinds.COMPONENTS / part
            if there.is_file() and not (dest.parent / part).exists():
                shutil.copy2(there, dest.parent / part)
    if in_ds and from_path:   # a template made from another joins its section on the project page
        section = (project_meta(project).get("sections") or {}).get(rel_of(project, safe_path(from_ds or ds, from_path)) if (from_ds or ds) == project else "", "")
        if section:
            set_page_section(project, rel_of(project, dest), section)
    after_change(project, rel_of(project, dest))
    return {"path": rel_of(project, dest)}


# ---------------------------------------------------------------- import

EXPORT_FILES = {".thumbnail", "support.js", "_ds_manifest.json", "canvas.json"}   # Claude Design puts these at the top of a project


def _zip_projects(z):
    """The projects of a ZIP: ({folder: [(entry, its path in the folder)]}, [paths in no project]), folders and paths as
    tuples of names. On the way down to a file, its project starts at the first folder that looks like one:
    - it holds one of the export's own files (in a single project's download that is the ZIP itself), or
    - it is named "project" (as in the hand-off bundle, and in "<Project name>/project/<files>"), or
    - it holds a page, or
    - it has pages further down, beside things that are none (a site zipped by hand).
    Some folders are only the wrapping of projects: one around a "project" folder that has the export's own files (if it
    has such files too, only when that one is right inside it); and, of the last kind, also one around a "project" folder
    with a page somewhere in it, or with two or more downloads right inside it."""
    files = {}   # by entry, so one stored twice counts once (its newest copy is the one read)
    for info in z.infolist():
        name = info.filename
        if not (info.flag_bits & 0x800 or name.isascii()):   # not marked as UTF-8, so read as cp437; many tools only forget the mark
            try:
                name = name.encode("cp437").decode("utf-8")
            except UnicodeError:
                pass
        p = tuple(x for x in name.split("/") if x not in ("", "."))
        if p and not name.endswith("/") and "__MACOSX" not in p and p[-1] != ".DS_Store":   # not a folder, nor a Mac's own notes
            files[info.filename] = p
    paths = set(files.values())
    pages = {p for p in paths if p[-1].lower().endswith(".html")}
    beside_pages = {p[:-1] for p in pages}
    paged = {p[:i] for p in pages for i in range(len(p) + 1)}   # the pages, and every folder with a page somewhere in it
    own = {p[:-1] for p in paths if p[-1] in EXPORT_FILES}
    named = {p[:p.index("project") + 1] for p in paths if "project" in p[:-1]}

    def around(folders):
        return {f[:i] for f in folders for i in range(len(f))}
    starts = named | (own - {f[:-1] for f in named & own}) | (beside_pages - around(named & own))
    downloads = [f[:-1] for f in own & beside_pages if f]
    wrapping = around(named & (own | paged)) | {f for f in downloads if downloads.count(f) > 1}
    starts |= {p[:i] for p in paths for i in range(len(p)) if p[:i] in paged and p[:i + 1] not in paged} - wrapping
    bundles = {f[:-1] for f in named & (own | paged)} - starts   # what lies beside "project" there (a README, the chats) is no project
    projects, left = {}, []
    for entry, p in files.items():
        i = next((i for i in range(len(p)) if p[:i] in starts or p[:i] in bundles and p[i] != "project"), None)
        if i is None or p[:i] in bundles:
            left.append("/".join(p))
        else:
            projects.setdefault(p[:i], []).append((entry, p[i:]))
    return projects, left


def _as_one(name):
    """Two names that are the same here are one file on Windows and on a Mac: to both, "Logo.svg" is "logo.svg". To a Mac an é is also an e
    with its accent after it. Linux could keep all of them apart, but a project is to have the same names wherever it goes."""
    return (unicodedata.normalize("NFC", name) if studio_system.MAC else name).lower()


def _own_names(wanted, used=(), ext=r"$"):
    """A name of its own for each of the names wanted: that one where it is free, else "name (2)", "name (3)"... with the
    number before what `ext` matches. Which ones are taken for the same: _as_one."""
    used, out = set(used), {}
    for i, name in enumerate(wanted):   # everyone who can have their name gets it before any number is given out
        if _as_one(name) not in used:
            used.add(_as_one(name))
            out[i] = name
    for i, name in enumerate(wanted):
        if i not in out:
            cut, n = re.search(ext, name).start(), 2
            while _as_one(new := "%s (%d)%s" % (name[:cut], n, name[cut:])) in used:
                n += 1
            used.add(_as_one(new))
            out[i] = new
    return [out[i] for i in range(len(wanted))]


def import_zip(zip_path):
    """Bring the projects of an export into the projects folder. The ZIP may be the only copy of someone's work, so what
    was renamed, left out or could not be unpacked is said; only empty folders, a Mac's own notes and older copies of a
    file stored twice are not mentioned. Returns what happened, as lists (import_report puts them in words):
    added    the projects now here, each file read back and compared with the ZIP
    skipped  projects left in the ZIP because one of that name is already here
    renamed  {"from", "to"}: projects and files saved under another name; the pages still link to the old one
    failed   {"name", "why"}: projects that could not be unpacked; the others still come in
    left     files that are in no project"""
    zp = Path(studio_system.typed_path(zip_path))
    if not studio_system.WINDOWS and zip_path.strip() and zp.is_dir():
        raise StudioError("That is a folder, and the studio brings in ZIPs." + (" Safari unpacks a ZIP by itself when it has loaded it. In Finder, right-click the folder,"
                          " choose Compress, and bring in the ZIP that this makes." if studio_system.MAC else ""))
    if not zp.is_file():
        raise StudioError("ZIP not found: " + zip_path)
    dest_root = projects_dir()
    r = {"added": [], "skipped": [], "renamed": [], "failed": []}
    try:
        z = zipfile.ZipFile(zp)
    except Exception as e:  # noqa: BLE001 - whatever is wrong with it, it cannot be read
        if studio_system.MAC and isinstance(e, PermissionError):   # the person was asked whether Terminal may see the folder, and said no
            raise StudioError("Your Mac doesn't let the studio read %s. Allow it in System Settings, Privacy & Security, Files and Folders, for the program that"
                              " the studio runs in (Terminal). Then try again." % zp.name)
        raise StudioError("This ZIP cannot be opened. Its download may have been cut off, or another program may be using it: " + zp.name)
    with z:
        found, r["left"] = _zip_projects(z)
        if not found:
            inner = any(n.lower().endswith(".zip") for n in z.namelist())
            raise StudioError("No Claude Design project was found in this ZIP: there is no page (.html) in it."
                              + (" It holds other ZIPs: unpack it and import those one by one." if inner else ""))

        def clean(part):   # a name Windows can hold (on a Mac and on Linux too, see _as_one): ':' would make an alternate data stream, '?*<>|"' fail
            part = re.sub(r'[<>:"\\|?*\x00-\x1f]', "_", part).rstrip(" .")
            if part.split(".")[0].upper() in WINDOWS_RESERVED:
                part = "_" + part
            return part
        titles = [([zp.stem] + [x for x in folder if x != "project"])[-1] for folder in found]
        names = _own_names([clean(t.lstrip(" .")) or "Imported project" for t in titles])   # a dot would hide it from the home page
        for title, name, files in zip(titles, names, found.values()):
            target = dest_root / name
            if target.exists():
                r["skipped"].append(name)
                continue
            # Unpacked beside it first and moved in at the end, so a failure leaves no half-imported project. That folder's
            # name is at least as long as the project's, so a path that is too long for Windows shows here already.
            work = dest_root / (".importing-" + uuid.uuid4().hex[:8]).ljust(len(name), "_")
            try:
                plan = [(entry, "/".join(p), "/".join(clean(x) or "_" for x in p if x not in ("", ".", "..")) or "_") for entry, p in files]
                plan.sort(key=lambda x: x[1] != x[2])   # a file whose own name fits chooses first
                folders = {_as_one(x[2][:m.start()]) for x in plan for m in re.finditer("/", x[2])}
                saved = _own_names([x[2] for x in plan], folders, r"(?<=[^/])(\.dc)?\.\w+$|$")
                for (entry, inner, _), rel in zip(plan, saved):
                    out = work / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with z.open(entry) as src, open(out, "xb") as dst:   # x: never over a file that is there
                        shutil.copyfileobj(src, dst)
                    crc = 0
                    with open(out, "rb") as f:
                        while chunk := f.read(1 << 20):
                            crc = zlib.crc32(chunk, crc)
                    if crc != z.getinfo(entry).CRC:
                        raise OSError("%s is not the same on the disk as in the ZIP" % inner)
                replace_file(work, target)
            except Exception as e:  # noqa: BLE001 - whatever is wrong with one project, the others still come in
                if isinstance(e, PermissionError):
                    why = studio_system.NAME + " refused access: another program may be using its files, or the projects folder is read-only"
                elif isinstance(e, OSError) and e.errno == errno.ENAMETOOLONG:
                    why = "the name of %s is too long for %s; a shorter one helps" % (Path(e.filename or name).name, studio_system.NAME)
                elif isinstance(e, FileNotFoundError):
                    what = Path(e.filename or "").name
                    why = "the path of %s may be too long for Windows; a shorter name or projects folder helps" % (name if what.startswith(".importing-") else what)
                else:
                    why = str(e) or type(e).__name__
                r["failed"].append({"name": name, "why": why})
                continue
            finally:
                if work.exists():
                    shutil.rmtree(work, ignore_errors=True)
            r["added"].append(name)
            r["renamed"] += [{"from": title, "to": name}] if name != title else []
            r["renamed"] += [{"from": name + "/" + inner, "to": name + "/" + rel} for (_, inner, _), rel in zip(plan, saved) if rel != inner]
    return r


SAMPLES, SAMPLE_KIT = ROOT / "examples" / "sample", "Community Kit"
SAMPLE_FIRST = "Fair poster.html"   # unpacked last: a project's newest page is its picture, and the first in its list


def import_sample():
    """The first screen's "Try it with a sample": the made-up projects of examples/sample, brought in like any ZIP. They lie there
    without what the program has already: the studio's components, and the copy of its design system that a project carries."""
    import studio_kinds
    if not SAMPLES.is_dir():
        raise StudioError("This copy of the studio has no sample projects.")
    names = [d.name for d in sorted(SAMPLES.iterdir()) if d.is_dir()]
    parts = {}
    for name in names:
        for f in sorted((p for p in (SAMPLES / name).rglob("*") if p.is_file()), key=lambda p: (p.name == SAMPLE_FIRST, p.as_posix())):
            rel, data = f.relative_to(SAMPLES / name).as_posix(), f.read_bytes()
            parts["%s/project/%s" % (name, rel)] = data
            if name == SAMPLE_KIT and (rel in DS_FILES or rel.startswith(tuple(d + "/" for d in DS_FOLDERS))):
                parts.update({"%s/project/_ds/%s/%s" % (n, _slug(name), rel): data for n in names if n != name})
            if f.suffix == ".html":
                parts.update({"%s/project/%s" % (name, c.name): c.read_bytes() for c in studio_kinds.COMPONENTS.glob("*.js") if c.name.encode() in data})
    with studio_system.for_a_moment("ds-sample-") as tmp:
        zp = Path(tmp) / "Sample.zip"
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in parts.items():
                z.writestr(name, data)
        return import_zip(str(zp))


def picture_all(project):
    """Begin with a new picture of each page of a project (not of print copies, or the cards in its copy of the design system)."""
    import studio_render
    pages = [f["path"] for f in tree(project) if re.search(r"\.html?$", f["path"], re.I) and not f["path"].startswith("_ds/")
             and not re.search(r"-print-[0-9a-z]{6,7}\.dc\.html$", f["path"])]
    return studio_render.thumbnails_all(SETTINGS, SETTINGS["_port"], project_root(project), project, pages)


def import_report(r):
    """What an import did, in words, for the home page and the command line."""
    lines = (("Imported", r["added"] or ["nothing"]),
             ("NOT imported", ["%s (%s)" % (x["name"], x["why"]) for x in r["failed"]]),
             ("Not imported, because a project of that name is already here (it may be a different one)", r["skipped"]),
             ("Not imported, because they are in no project", r["left"]),
             ("Saved under another name (links in the pages still say the old one)", ["%s as %s" % (x["from"], x["to"]) for x in r["renamed"]]))
    return "\n".join("%s: %s." % (what, ", ".join(names)) for what, names in lines if names)


# ---------------------------------------------------------------- HTTP

# ---------------------------------------------------------------- phone access
# Off unless the owner turns it on. Then a second listener answers on the PC's network address (127.0.0.1 in a
# sandbox, so tests never touch the firewall), and every request there needs the key of a paired phone: a cookie the
# phone gets by opening a one-time pairing link from the PC (its QR code) or by typing the link's code. Only the PC
# can turn it on or off, pair or forget phones; a phone cannot change settings (but for two choices: phone_choice),
# open windows on the PC, start a sign-in there, import from the PC's disk or stop the studio. Phones are kept as hashes
# of their keys, never the keys.
PHONE_FILE = ROOT / "studio-phone.json"
PHONE_COOKIE = "studio_phone"
PHONE_CODE_LIFE = 600
PHONE_REFUSED = {"openwin", "claude-signin", "shutdown", "import", "report",   # POST routes a phone may not use
                 "codex-signin", "engine/key", "engine/test", "engine/start", "sample"}
PHONE_ENGINES = ("claude-code", "codex", "own-llm")
PHONE = {"server": None, "codes": {}, "misses": 0, "state": None}
_CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O, 1/I/L: easy to read off a screen and type


def phone_choice(b):
    """What a paired phone may change in the settings: which of the AIs that are set up on the PC answers, and the Claude model. It can write to
    whichever is chosen anyway. The rest (programs to run, addresses, files that go along) stays with the PC, and one word of it beside these two
    refuses the whole request."""
    fits = {"engine": lambda v: v in PHONE_ENGINES, "model": lambda v: isinstance(v, str) and re.fullmatch(r"claude-[a-z]{1,20}-[0-9]{1,3}(-[0-9]{1,3})?", v)}
    if not b or not all(k in fits and fits[k](v) for k, v in b.items()):
        raise StudioError("Do that on the PC.", 403)
    return b


def phone_state():
    with _lock:
        if PHONE["state"] is None:
            st = {"on": False, "port": 0, "devices": []}
            if not SETTINGS.get("_sandbox") and PHONE_FILE.exists():
                try:
                    st.update(json.loads(PHONE_FILE.read_text(encoding="utf-8")))
                except (OSError, ValueError) as e:
                    print("studio-phone.json could not be read:", e, file=sys.stderr)
            PHONE["state"] = st
        return PHONE["state"]


def phone_save():
    if not SETTINGS.get("_sandbox"):   # a sandbox keeps its phones in memory only
        PHONE_FILE.write_text(json.dumps(phone_state(), indent=1) + "\n", encoding="utf-8")


def lan_address():
    """The PC's address on its network, the one a phone on the same Wi-Fi reaches. Nothing is sent to find it."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        ip = ""
    finally:
        s.close()
    return "" if not ip or ip.startswith(("127.", "169.254.", "0.")) else ip


def phone_start():
    with _lock:
        if PHONE["server"]:
            return PHONE["server"]
        base = int(phone_state().get("port") or SETTINGS["_port"] + 1)
        host = "127.0.0.1" if SETTINGS.get("_sandbox") else "0.0.0.0"
        for attempt in range(20):
            try:
                srv = PhoneServer((host, base + attempt), Handler)
                break
            except OSError:
                continue
        else:
            raise StudioError("No free port for phone access near %d." % base, 409)
        PHONE["server"] = srv
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def phone_stop():
    with _lock:
        srv, PHONE["server"] = PHONE["server"], None
        PHONE["codes"].clear()
    if srv:
        srv.shutdown()
        srv.server_close()


def phone_address():
    srv = PHONE["server"]
    ip = "127.0.0.1" if SETTINGS.get("_sandbox") else lan_address()
    return "http://%s:%d" % (ip, srv.server_address[1]) if srv and ip else ""


def phone_status():
    return {"on": bool(PHONE["server"]), "address": phone_address(),
            "network": bool(SETTINGS.get("_sandbox") or lan_address()),
            "devices": [{k: d.get(k) for k in ("id", "name", "added", "seen")} for d in phone_state()["devices"]]}


def phone_name(agent):
    a = agent or ""
    if "iPhone" in a:
        return "iPhone"
    if "iPad" in a:
        return "iPad"
    if "Android" in a:
        return "Android phone" if "Mobile" in a else "Android tablet"
    return "Phone"


def phone_new_code():
    import secrets
    import studio_qr
    if not PHONE["server"]:
        raise StudioError("Turn on phone access first.", 409)
    code = "".join(secrets.choice(_CODE_CHARS) for _ in range(8))
    with _lock:
        now = time.time()
        PHONE["codes"] = {c: t for c, t in PHONE["codes"].items() if t > now}
        PHONE["codes"][code] = now + PHONE_CODE_LIFE
        PHONE["misses"] = 0
    addr = phone_address()
    link = addr + "/pair?code=" + code if addr else ""
    return {"code": code, "link": link, "address": addr, "expires": PHONE_CODE_LIFE, "qr": studio_qr.svg(link) if link else ""}


def phone_pair(code, agent):
    """A pairing code from the PC, used once: the phone's new key, or None."""
    import hashlib
    import hmac
    import secrets
    code = re.sub(r"[^A-Z0-9]", "", (code or "").upper())
    with _lock:
        now = time.time()
        match = next((c for c, t in PHONE["codes"].items() if t > now and hmac.compare_digest(c, code)), None)
        if not match:
            PHONE["misses"] += 1
            if PHONE["misses"] >= 10:   # someone guessing: every open code stops working until the PC makes a new one
                PHONE["codes"].clear()
            return None
        del PHONE["codes"][match]
        token = secrets.token_urlsafe(32)
        phone_state()["devices"].append({"id": secrets.token_hex(4), "name": phone_name(agent), "added": int(now), "seen": int(now),
                                         "hash": hashlib.sha256(token.encode()).hexdigest()})
        phone_save()
    return token


def phone_device(token):
    import hashlib
    import hmac
    if not token:
        return None
    h = hashlib.sha256(token.encode()).hexdigest()
    return next((d for d in phone_state()["devices"] if hmac.compare_digest(d.get("hash", ""), h)), None)


def phone_action(api, b):
    st = phone_state()
    if api == "phone/on":
        phone_start()
        st["on"] = True
        phone_save()
    elif api == "phone/off":
        phone_stop()
        st["on"] = False
        phone_save()
    elif api == "phone/pair":
        return dict(phone_status(), pairing=phone_new_code())
    elif api == "phone/forget":
        with _lock:
            st["devices"] = [d for d in st["devices"] if not b.get("all") and d.get("id") != b.get("id")]
            phone_save()
    return phone_status()


PHONE_LOCK_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Design Studio</title>
<style>:root{--table:#E2E6EB;--sheet:#FFFFFF;--ink:#11161C;--ink-2:#404A57;--rule:#C5CCD5;--edge:#748090;--mark:#B8115B;--on-mark:#FFFFFF;--cyan:#0B6E99;--err:#B02A0F;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--table:#0C1014;--sheet:#1A212A;--ink:#E8ECF1;--ink-2:#B3BDC9;--rule:#27303B;--edge:#6B7788;--mark:#FF77AE;--on-mark:#1B0711;--cyan:#3FD0E8;--err:#FF4D4D;color-scheme:dark}}
body{margin:0;min-height:100vh;background:var(--table);color:var(--ink);font:16px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,sans-serif}
main{max-width:440px;margin:0 auto;padding:36px 24px}
.brand{display:flex;align-items:center;gap:10px;margin-bottom:26px;font:600 14px/1 Bahnschrift,"Segoe UI",sans-serif;letter-spacing:.14em;text-transform:uppercase}
.brand svg{color:var(--mark)}
.sheet{padding:22px 20px 24px;background:var(--sheet);box-shadow:0 0 0 1px var(--edge),4px 4px 0 var(--rule)}
h1{margin:0 0 12px;font:600 26px/1.15 Bahnschrift,"Segoe UI",sans-serif}
p{margin:0 0 12px;color:var(--ink-2);overflow-wrap:anywhere}
a{color:var(--cyan)}
:focus-visible{outline:2px solid var(--cyan);outline-offset:2px}
form{display:flex;gap:8px;margin-top:20px}
input{flex:1;min-width:0;height:48px;padding:0 12px;border:1px solid var(--edge);border-radius:2px;background:var(--sheet);color:var(--ink);font:600 20px/1 "Cascadia Mono",Consolas,ui-monospace,monospace;letter-spacing:.12em;text-transform:uppercase}
button{height:48px;padding:0 22px;border:1px solid var(--mark);border-radius:2px;background:var(--mark);color:var(--on-mark);font:600 16px "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}
input::placeholder{color:var(--ink-2);opacity:1}
.err{color:var(--err);font-weight:600}</style></head><body><main>
<div class="brand"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="12" cy="12" r="6.2"/><path d="M12 1.5v21M1.5 12h21"/></svg>Design Studio</div>
<div class="sheet">
<h1>Open Design Studio on this phone</h1>
<p>On the PC, open Design Studio and press <b>Phone</b>. Scan its code with this phone's camera, or type the code here.</p>
%s<form action="/pair" method="get"><input name="code" autocomplete="off" autocapitalize="characters" spellcheck="false"
maxlength="12" placeholder="CODE" aria-label="Pairing code" required><button>Open</button></form>
</div></main></body></html>"""


# ---------------------------------------------------------------- pages while they are pictured
# The studio's headless browser opens pages by itself: for thumbnails, PDF, PowerPoint and the pictures the AI is shown.
# A page's scripts run there too, also in a project that came from someone else and that the owner hasn't opened yet. So
# that browser gets each project's pages from a listener of the project's own (PageServer: 127.0.0.1, any free port),
# which gives a page its project's files, what host-shim.js offers and the web research the project has saved, and
# refuses the rest. A page the owner opens in the editor is not held back: the editor works inside it, so the two share
# an address.
PAGE_MAY = {"GET": {"research"}, "POST": {"report", "storage", "writestate", "complete"}}

# What can stand ahead of a page's <head>
_AHEAD = re.compile(r"[\s\ufeff]+|<!--(?:[^-]|-(?!->))*-->|<\?[^>]*>|<!doctype[^>]*>|<html\b[^>]*>|<head\b[^>]*>", re.I)


def page_top(text):
    """Where the studio's script goes in a page: after its <head>, or else after its doctype. Ahead of that, a browser takes the page for a
    very old one and lays it out in another way than it does outside the studio. A "<head>" further down is none: it is in a script, say."""
    at = top = 0
    while True:
        m = _AHEAD.match(text, at)
        if not m:
            return top
        at = m.end()
        what = m.group(0)[:9].lower()
        if what.startswith("<head"):
            return at
        if what == "<!doctype":
            top = at


# What a tab shows when it is led to the studio and the browser doesn't vouch for a click: a PDF's link does that (its
# viewer says nothing of the click), and so can another website's script. A click here opens the address.
LINK_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Design Studio</title>
<style>:root{--table:#E2E6EB;--sheet:#FFFFFF;--ink:#11161C;--ink-2:#404A57;--rule:#C5CCD5;--edge:#748090;--mark:#B8115B;--on-mark:#FFFFFF;--cyan:#0B6E99;--err:#B02A0F;color-scheme:light}
@media (prefers-color-scheme:dark){:root{--table:#0C1014;--sheet:#1A212A;--ink:#E8ECF1;--ink-2:#B3BDC9;--rule:#27303B;--edge:#6B7788;--mark:#FF77AE;--on-mark:#1B0711;--cyan:#3FD0E8;--err:#FF4D4D;color-scheme:dark}}
body{margin:0;min-height:100vh;background:var(--table);color:var(--ink);font:16px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,sans-serif}
main{max-width:600px;margin:0 auto;padding:36px 24px}
.brand{display:flex;align-items:center;gap:10px;margin-bottom:26px;font:600 14px/1 Bahnschrift,"Segoe UI",sans-serif;letter-spacing:.14em;text-transform:uppercase}
.brand svg{color:var(--mark)}
.sheet{padding:22px 20px 24px;background:var(--sheet);box-shadow:0 0 0 1px var(--edge),4px 4px 0 var(--rule)}
h1{margin:0 0 12px;font:600 26px/1.15 Bahnschrift,"Segoe UI",sans-serif}
p{margin:0 0 12px;color:var(--ink-2);overflow-wrap:anywhere}
a{color:var(--cyan)}
:focus-visible{outline:2px solid var(--cyan);outline-offset:2px}
a{font-family:"Cascadia Mono",Consolas,ui-monospace,monospace;font-size:15px}</style></head><body><main>
<div class="brand"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="12" cy="12" r="6.2"/><path d="M12 1.5v21M1.5 12h21"/></svg>Design Studio</div>
<div class="sheet">
<h1>Open this in Design Studio?</h1>
<p>A link leads to <a href="%s">%s</a></p>
</div></main>
<script>const a = document.links[0]; a.href += location.hash; a.append(location.hash); a.onclick = () => history.replaceState(null, "", "?")</script>
</body></html>"""   # the browser keeps what follows a # to itself, and without the replaceState a click would only move within this page


class Handler(BaseHTTPRequestHandler):
    server_version = "DesignStudio/1.0"

    def log_message(self, fmt, *args):
        if "--quiet" not in sys.argv:
            sys.stderr.write("%s %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    # -- responses
    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, body, ctype, status=200, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_file(self, p):
        ctype, body = studio_text.served(guess_mime(p), studio_system.patiently(p.read_bytes))   # a page in windows-1252 is sent as that
        self.send_bytes(body, ctype)

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        self._body_left = 0 if n <= 60 * 1024 * 1024 else n
        if n > 60 * 1024 * 1024:
            raise StudioError("request too large", 413)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            text = raw.decode("utf-8")
            if "\\ud" in text:   # half of a letter, as when a page's text is cut in the middle of an emoji: no file could hold it
                text = json.dumps(json.loads(text), ensure_ascii=False).encode("utf-8", "replace").decode("utf-8")
            return json.loads(text)
        except ValueError:
            raise StudioError("bad JSON")

    # -- the PC's own listeners: for other websites only a page's pictures, styles and scripts, and little for a page
    #    that is being pictured
    def local_gate(self, method):
        if getattr(self.server, "remote", False):
            return True   # the phones' listener has its own rule, phone_gate
        # A browser says where a request comes from (Sec-Fetch-Site, which no page can change) and which address it used
        # (Host, so a website whose name leads to this PC shows itself). A link the owner clicked is welcome, and so is a
        # program that isn't a browser: it sends no Sec-Fetch at all. The pictures, styles and scripts of a page may be
        # loaded from anywhere (what a script file sets can then be read there), because a frame with the sandbox
        # attribute counts as another website even inside its own page.
        h, path = self.headers, unquote(urlparse(self.path).path)
        a_file = method == "GET" and path.startswith(("/p/", "/app/"))
        part = a_file and h.get("Sec-Fetch-Mode") == "no-cors" and h.get("Sec-Fetch-Dest") in ("image", "style", "script", "audio", "video", "track")
        clicked = h.get("Sec-Fetch-User") == "?1" and h.get("Sec-Fetch-Dest") == "document"
        host = re.sub(r":\d+$", "", h.get("Host") or "127.0.0.1").lower()
        known = host in ("127.0.0.1", "localhost", "[::1]")
        if not known or (h.get("Sec-Fetch-Site") in ("same-site", "cross-site") and not (part or clicked)):
            if known and method == "GET" and h.get("Sec-Fetch-Dest") == "document":   # a tab of its own: ask for the click
                shown = "http://127.0.0.1:%d%s" % (SETTINGS["_port"], unquote(self.path))
                self.send_bytes((LINK_PAGE % (html.escape(self.path), html.escape(shown))).encode("utf-8"), "text/html; charset=utf-8", 403)
                return False
            raise StudioError("Design Studio answers only its own pages. Open it at http://127.0.0.1:%d/." % SETTINGS["_port"], 403)
        if getattr(self.server, "project", None):   # a page that is being pictured
            if path.startswith("/p/"):
                self.own_project(path[3:].partition("/")[0])
            if not a_file and not (path.startswith("/api/") and path[5:] in PAGE_MAY[method]):
                self.not_while_pictured("A page can't do that while its picture is taken.")
        return True

    def own_project(self, project):
        """A page that is being pictured reaches its own project only."""
        mine, project = getattr(self.server, "project", None), project if project is None else str(project)
        if not mine or project in (None, mine):
            return
        there = projects_dir() / project   # one folder under two names, unless the disk takes them for two (a Mac's can)
        if studio_system.as_compared(project) != studio_system.as_compared(mine) or (there.is_dir() and not there.samefile(projects_dir() / mine)):
            self.not_while_pictured("A page can't reach another project while its picture is taken.")

    def not_while_pictured(self, why):
        """Refuse, and note it for measure() in studio_render.py: the AI isn't to take it for a fault of the page. A file that
        isn't there is one, in the editor too, so it isn't noted."""
        path, page = (unquote(urlparse(a).path) for a in (self.path, self.headers.get("Referer") or ""))
        there = path.startswith("/api/")
        if path.startswith("/p/"):
            other, _, rel = path[3:].partition("/")
            try:
                there = safe_path(other, rel).is_file()
            except (StudioError, OSError, ValueError):
                pass
        if there:
            self.server.refused.append((time.monotonic(), page, path))
        raise StudioError(why, 403)

    # -- phone access: on the phone listener, the pairing page, else a paired phone's key on every request
    def phone_gate(self, method):
        if not getattr(self.server, "remote", False):
            return True
        u = urlparse(self.path)
        if u.path == "/pair":
            code = parse_qs(u.query).get("code", [""])[0]
            token = phone_pair(code, self.headers.get("User-Agent", "")) if code else None
            if token:
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header("Set-Cookie", "%s=%s; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax" % (PHONE_COOKIE, token))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
            else:
                self.send_phone_lock("That code didn't work. A code works once, for 10 minutes: make a new one on the PC." if code else "")
            return False
        from http.cookies import CookieError, SimpleCookie
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
        except CookieError:
            pass
        dev = phone_device(jar[PHONE_COOKIE].value if PHONE_COOKIE in jar else "")
        if not dev:
            if u.path.startswith("/api/"):
                raise StudioError("This phone isn't paired with Design Studio. Pair it from the PC.", 401)
            self.send_phone_lock("")
            return False
        api = u.path[5:] if u.path.startswith("/api/") else ""
        if (method == "POST" and api in PHONE_REFUSED) or (api.startswith("phone/") and api != "phone/status"):
            raise StudioError("Do that on the PC.", 403)
        now = time.time()
        if now - dev.get("seen", 0) > 300:
            dev["seen"] = int(now)
            phone_save()
        return True

    def send_phone_lock(self, message):
        note = '<p class="err">%s</p>' % html.escape(message) if message else ""
        self.send_bytes((PHONE_LOCK_PAGE % note).encode("utf-8"), "text/html; charset=utf-8", 401)

    # -- routing
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            if self.local_gate("GET") and self.phone_gate("GET"):
                self.route_get()
        except StudioError as e:
            self.send_json({"error": str(e)}, e.status)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass   # the browser went away mid-answer (a page reloaded); nothing to tell it
        except OSError as e:
            self.send_json({"error": self.refused_by_the_system(e)}, 400)
        except Exception as e:  # noqa: BLE001 - report anything to the UI
            self.send_json({"error": self.went_wrong(e)}, 500)

    def do_POST(self):
        try:
            # A custom header forces a CORS preflight, which this server never answers,
            # so other web pages cannot post to it.
            if self.headers.get("X-Studio") != "1":
                raise StudioError("missing X-Studio header", 403)
            if self.local_gate("POST") and self.phone_gate("POST"):
                self.route_post()
        except StudioError as e:
            self.drain_body()
            self.send_json({"error": str(e)}, e.status)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass
        except OSError as e:   # the system refused (a locked file, a path too long, a folder in the way): say so plainly
            self.drain_body()
            self.send_json({"error": self.refused_by_the_system(e)}, 400)
        except Exception as e:  # noqa: BLE001
            self.drain_body()
            self.send_json({"error": self.went_wrong(e)}, 500)

    @staticmethod
    def went_wrong(e):
        """What nobody foresaw is shown with its kind, so that it can be reported; words that are meant for the person (plain) as they are."""
        return str(e) if getattr(e, "plain", False) else "%s: %s" % (type(e).__name__, e)

    @staticmethod
    def refused_by_the_system(e):
        return "%s could not do that: %s%s" % (studio_system.NAME, e.strerror or e, (" (%s)" % Path(e.filename).name) if getattr(e, "filename", None) else "")

    def drain_body(self):
        """Read what is left of a POST's body when the answer comes before it was all read (a refusal, a bad header):
        a socket closed with bytes unread makes Windows reset the connection, and the client sees an abort instead of
        the answer. `_body_left` is what a handler left unread; unset, nothing was read."""
        left = getattr(self, "_body_left", None)
        if left is None:
            try:
                left = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return
        self._body_left = 0
        if 0 < left <= 64 * 1024 * 1024:
            try:
                self.rfile.read(left)
            except OSError:
                pass

    def route_get(self):
        u = urlparse(self.path)
        path = unquote(u.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if path in ("/", "/index.html"):
            return self.send_file(APP_DIR / "index.html")
        if path.startswith("/app/"):
            p = _beside(APP_DIR, path[5:])
            if not p or APP_DIR.resolve() not in p.parents or not p.is_file():
                raise StudioError("not found", 404)
            return self.send_file(p)
        if path.startswith("/p/"):
            rest = path[3:]
            project, _, rel = rest.partition("/")
            p = safe_path(project, rel)
            if in_studio_dir(rel) or in_studio_dir(rel_of(project, p)):
                raise StudioError("not served", 403)
            q = parse_qs(u.query)
            if q.get("studio") == ["1"] and p.is_file() and p.suffix.lower() in (".html", ".htm"):
                size = re.fullmatch(r"(\d{1,4}),(\d{1,5})", (q.get("narrow") or [""])[0])
                if size:   # the picture of a page narrower than any window (studio_render.NARROW): in a frame of its own width it is laid out as on such a screen
                    frame = html.escape(re.sub(r"&narrow=[^&]*", "", self.path), quote=True)
                    return self.send_bytes(('<!DOCTYPE html><title>Frame</title><body style="margin:0"><iframe src="%s" style="display:block;border:0;width:%spx;height:%spx"></iframe>'
                                            % (frame, *size.groups())).encode("utf-8"), "text/html; charset=utf-8")
                # ?v=<version id>: an earlier version from History, shown in place (its links resolve as the page's do)
                saved = mtime_of(p)
                text = version_text(project, rel_of(project, p), q["v"][0]) if q.get("v") else read_text(p)
                made_of = "" if q.get("v") or mtime_of(p) != saved else ' data-saved="%s"' % saved   # which version of the file this is: the editor finds a part's place in it
                tag = ('<script data-studio-injected src="/app/host-shim.js" data-project="%s" data-page="%s"%s></script>'
                       % (html.escape(project, quote=True), html.escape(rel, quote=True), made_of))
                at = page_top(text)
                text = text[:at] + tag + text[at:]
                return self.send_bytes(text.encode("utf-8"), "text/html; charset=utf-8")
            if p.is_dir():   # its index.html can be a link: by its own name it is looked at like every file
                p = file_path(project, rel.rstrip("/") + "/index.html")
                if in_studio_dir(rel_of(project, p)):
                    raise StudioError("not served", 403)
            return self.send_file(p)
        if not path.startswith("/api/"):
            raise StudioError("not found", 404)
        api = path[5:]
        self.own_project(q.get("project"))
        import studio_ai
        import studio_engines
        if api == "projects":
            return self.send_json({"projects": list_projects(), "projectsDir": str(projects_dir())})
        if api == "tree":
            files = tree(q.get("project"))
            who = studio_ai.authors_view(project_root(q.get("project")), [f["path"] for f in files])
            for f in files:   # who made each file (Claude, Codex, the local LLM), for its label in the Files tab
                a = who["authors"].get(f["path"])
                if a:
                    f["author"] = a
            return self.send_json({"files": files, "origin": who["origin"]})
        if api == "authors":   # one file's maker line, for History
            root = project_root(q.get("project"))
            rel = q.get("path") or ""
            v = studio_ai.authors_view(root, [rel])
            return self.send_json({"path": rel, "label": (v["authors"].get(rel) or {}).get("label") or v["origin"],
                                   "records": studio_ai.load_authors(root).get(rel) or []})
        if api == "file":
            p = file_path(q.get("project"), q.get("path"))
            if p.suffix.lower() not in TEXT_EXT and p.name not in ("CLAUDE.md",):
                raise StudioError("not a text file")
            return self.send_json({"content": read_text(p), "mtime": str(mtime_of(p))})
        if api == "mtime":
            p = file_path(q.get("project"), q.get("path"), must_exist=False)
            return self.send_json({"mtime": str(mtime_of(p))})
        if api == "history":
            return self.send_json({"versions": history_index(q.get("project"), q.get("path"))[::-1]})
        if api == "version":
            return self.send_json({"content": version_text(q.get("project"), q.get("path"), q.get("id"))})
        if api == "verthumb":   # a small picture of an earlier version, for History (made once, kept beside it)
            import studio_render
            project, rel, vid = q.get("project"), q.get("path"), q.get("id")
            text = version_text(project, rel, vid)   # checks the id and that the version exists
            out = history_dir(project, rel) / (vid + ".png")
            if not out.is_file():
                studio_render.version_thumb(SETTINGS, SETTINGS["_port"], text, project, rel, vid, out)
            return self.send_bytes(out.read_bytes(), "image/png")
        if api == "diff":
            return self.send_json({"diff": diff(q.get("project"), q.get("path"), q.get("id"))})
        if api == "comments":
            return self.send_json({"comments": load_comments(q.get("project"))})
        if api == "instructions":
            return self.send_json({"text": studio_ai.read_instructions(project_root(q.get("project")))})
        if api == "feedback":
            return self.send_json({"feedback": studio_ai.feedback_of(project_root(q.get("project")))})
        if api == "requests":
            project = q.get("project")
            studio_ai.settle_queue(project_root(project), {"after_change": lambda r: after_change(project, r)})
            return self.send_json({"requests": list_requests(project)})
        if api == "skills":   # the skill library, offered as templates on the home page
            import studio_skills
            return self.send_json({"skills": studio_skills.list_skills(), "categories": list(studio_skills.CATEGORIES)})
        if api == "kinds":
            import studio_kinds
            return self.send_json({"kinds": studio_kinds.public()})
        if api == "manifest":
            return self.send_json(manifest(q.get("project")))
        if api == "check":
            return self.send_json(brand_check(q.get("project"), q.get("path"), q.get("faithful") == "1"))
        if api == "engine":
            return self.send_json(studio_ai.engine_status(SETTINGS, fresh=q.get("fresh") == "1"))
        if api == "job":
            return self.send_json(studio_ai.job_status(q.get("id")))
        if api == "research":   # a page's web research: its state while it runs, then the saved result
            import studio_research
            try:
                return self.send_json(studio_research.status(project_root(q.get("project")), q.get("id", ""), q.get("dir")))
            except studio_research.ResearchError as e:
                raise StudioError(str(e), e.status)
        if api == "settings":
            return self.send_json(SETTINGS)
        if api == "brand":   # what the Check tab says about the brand audit (studio_brand.py)
            return self.send_json({"name": studio_brand.NAME, "audit": bool(studio_brand.AUDIT_TOOL),
                                   "checkAbout": studio_brand.CHECK_ABOUT, "faithfulLabel": studio_brand.FAITHFUL_LABEL})
        if api == "phone/status":   # on a phone: only that it is one
            return self.send_json({"remote": True} if getattr(self.server, "remote", False) else dict(phone_status(), remote=False))
        if api == "ping":
            return self.send_json({"app": "design-studio", "pid": os.getpid(), "port": SETTINGS.get("_port")})
        if api == "thumb":
            import studio_render
            project = q.get("project")
            file_path(project, q.get("path", ""), must_exist=False)   # the page path stays inside the project
            t = studio_render.thumb_path(project_root(project), rel_of(project, safe_path(project, q.get("path", ""), must_exist=False)))
            if not t.is_file():
                raise StudioError("no thumbnail yet", 404)
            return self.send_bytes(t.read_bytes(), "image/png")
        if api == "thumbs/status":
            import studio_render
            return self.send_json(studio_render.batch_status(q.get("project")))
        if api == "reqimg":
            rid = re.sub(r"[^0-9A-Za-z_-]", "", q.get("id", ""))
            which = "after" if q.get("which") == "after" else "before"
            f = studio_path(q.get("project"), "requests", "%s-%s.png" % (rid, which))
            if which == "after":   # a fix made in the check was pictured again (-after-2.png, ...): show the newest
                later = [(int(m.group(1)), p) for p in f.parent.glob(rid + "-after-*.png")
                         for m in [re.fullmatch(re.escape(rid) + r"-after-(\d+)\.png", p.name)] if m]
                if later:
                    f = max(later)[1]
                elif not f.is_file():   # the owner's own LLM names its pictures -llm-1.png, -llm-2.png...
                    llm = [(int(m.group(1)), p) for p in f.parent.glob(rid + "-llm-*.png")
                           for m in [re.fullmatch(re.escape(rid) + r"-llm-(\d+)\.png", p.name)] if m]
                    if llm:
                        f = max(llm)[1]
            if not f.is_file():
                raise StudioError("no picture", 404)
            return self.send_bytes(f.read_bytes(), "image/png")
        if api == "chats":
            return self.send_json({"chats": studio_ai.list_chats(project_root(q.get("project")))})
        if api == "reviews":
            return self.send_json({"reviews": load_json(reviews_file(q.get("project")), {})})
        if api == "templates":
            return self.send_json(list_templates(q.get("project")))
        if api == "projectmeta":
            project = q.get("project")
            meta = project_meta(project)
            return self.send_json({"title": str(meta.get("title") or ""), "group": str(meta.get("group") or ""),
                                   "archived": _flag_lenient(meta.get("archived")), "sections": live_sections(project, meta)})
        if api == "measure":
            import studio_render
            file_path(q.get("project"), q.get("path"))
            info = studio_render.measure(SETTINGS, SETTINGS["_port"], q.get("project"), q.get("path"))
            return self.send_json({"measure": info, "text": studio_render.describe_measure(info)})
        if api == "export/pptx":
            rel = q.get("path")
            editable = q.get("editable") == "1"
            data, n = export_pptx(q.get("project"), rel, editable=editable, fonts="web" if q.get("fonts") == "web" else "brand")
            name = Path(rel).name.replace(".dc.html", "").replace(".html", "") + (" (editable)" if editable else "") + ".pptx"
            return self.send_bytes(data, "application/vnd.openxmlformats-officedocument.presentationml.presentation", filename=name)
        if api == "export/pdf":
            import studio_render
            rel = q.get("path")
            size = studio_render.preview_size(read_text(file_path(q.get("project"), rel)))
            with studio_system.for_a_moment("ds-pdf-") as tmp:
                out = studio_render.print_pdf(SETTINGS, SETTINGS["_port"], q.get("project"), rel, Path(tmp) / "page.pdf", size=size)
                data = out.read_bytes()
            return self.send_bytes(data, "application/pdf", filename=Path(rel).name.replace(".dc.html", "").replace(".html", "") + ".pdf")
        if api == "pagepic":
            # the page as the canvas shows it (same width and height; a deck's slide, an animation's moment), for Markup
            import studio_render
            rel = q.get("path")
            file_path(q.get("project"), rel)
            extra = ""
            for k in ("layout", "slide", "still"):
                if q.get(k):
                    extra += "&%s=%s" % (k, quote(q[k]))
            w = max(100, min(4000, int(float(q.get("w", 1200)))))
            h = max(100, min(8000, int(float(q.get("h", 1600)))))
            with studio_system.for_a_moment("ds-pic-") as tmp:
                out = studio_render.render(SETTINGS, studio_render.page_url(SETTINGS["_port"], q.get("project"), rel, extra=extra), Path(tmp) / "p.png", w, h)
                data = out.read_bytes()
            return self.send_bytes(data, "image/png")
        if api == "export/element":
            import studio_render
            rel = q.get("path")
            file_path(q.get("project"), rel)
            with studio_system.for_a_moment("ds-el-") as tmp:
                out = studio_render.element_image(SETTINGS, SETTINGS["_port"], q.get("project"), rel, q.get("css", "body"),
                                                  q.get("w", 800), q.get("h", 600), Path(tmp) / "el.png", own=q.get("own", ""), window=q.get("window", 0))
                data = out.read_bytes()
            name = (re.sub(r"[^\w -]+", "", q.get("name") or "") or "element").strip()[:60]
            return self.send_bytes(data, "image/png", filename=name + ".png")
        if api == "export/handoff":
            rel = q.get("path")
            data = export_handoff(q.get("project"), rel)
            return self.send_bytes(data, "application/zip", filename=Path(rel).name.replace(".dc.html", "").replace(".html", "") + " (for developers).zip")
        if api == "export/png":
            rel = q.get("path")
            try:
                scale = min(3.0, max(1.0, float(q.get("scale") or 1)))
            except ValueError:
                scale = 1.0
            data = export_png(q.get("project"), rel, scale=scale)
            name = Path(rel).name.replace(".dc.html", "").replace(".html", "") + " (PNG).zip"
            return self.send_bytes(data, "application/zip", filename=name)
        if api == "export/zip":
            project = q.get("project")
            return self.send_bytes(export_zip(project), "application/zip", filename=project + ".zip")
        if api == "export/standalone":
            rel = q.get("path")
            out = export_standalone(q.get("project"), rel).encode("utf-8")
            name = Path(rel).name.replace(".dc.html", ".html")
            if q.get("view") == "1":
                return self.send_bytes(out, "text/html; charset=utf-8")
            return self.send_bytes(out, "text/html; charset=utf-8", filename=name.replace(".html", " (standalone).html"))
        raise StudioError("unknown API " + api, 404)

    def route_post(self):
        u = urlparse(self.path)
        if not u.path.startswith("/api/"):   # phone_gate checks /api/ addresses only, so no POST route may answer at another one
            raise StudioError("not found", 404)
        api = u.path[5:]
        if api == "upload":
            # Raw file body; project, folder and file name come in the query string.
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            length = int(self.headers.get("Content-Length") or 0)
            if length > 500 * 1024 * 1024:
                raise StudioError("files over 500 MB are not accepted", 413)
            counted = _CountedReader(self.rfile)   # save_upload may refuse before, or after, reading some of it
            try:
                r = save_upload(q.get("project"), q.get("dir"), q.get("name"), counted, length)
            finally:
                self._body_left = max(0, length - counted.n)
            return self.send_json(r)
        b = self.body_json()
        if not isinstance(b, dict):
            raise StudioError("bad JSON")
        project, rel = b.get("project"), b.get("path")
        self.own_project(project)
        if api == "report":   # a headless page sending back what it reports (studio_render.dump_dom, when its dump comes back empty)
            import studio_render
            token = (parse_qs(u.query).get("token") or [""])[0]
            return self.send_json({"taken": studio_render.take_report(token, b.get("name"), b.get("content"))})
        import studio_ai
        import studio_engines
        if api == "file":
            return self.send_json(save_file(project, rel, b.get("content", ""), b.get("label") or "Saved",
                                            b.get("baseMtime")))
        if api == "restore":
            return self.send_json(restore(project, rel, b.get("id")))
        if api == "undo":
            return self.send_json(undo(project, rel))
        if api == "redo":
            return self.send_json(redo(project, rel))
        if api == "duplicate":
            return self.send_json(duplicate(project, rel, b.get("newPath")))
        if api == "rename":
            return self.send_json(rename(project, rel, b.get("newPath")))
        if api == "delete":
            return self.send_json(delete(project, rel))
        if api == "props":
            return self.send_json(write_prop_defaults(project, rel, b.get("values")))
        if api == "editmode":
            return self.send_json(write_editmode(project, rel, b.get("edits")))
        if api == "comments":   # the whole list, as windows sent it up to v0.1.2: it would undo what newer windows wrote since
            raise StudioError("Nothing was saved: this window is older than the studio's update. Reload it (F5 on a PC), then do it again.", 409)
        if api == "comments/change":   # an address of its own: at the other one, a studio still running from before the update would write an empty list
            return self.send_json({"ok": True, "comments": change_comments(project, b.get("put"), b.get("gone"))})
        if api == "ai":
            hooks = {
                "snapshot": lambda r, label: snapshot(project, r, label),
                "snapshot_content": lambda r, text, label: snapshot_content(project, r, text, label),
                "after_change": lambda r: after_change(project, r),
            }
            return self.send_json(studio_ai.start(SETTINGS, project, project_root(project), b, hooks=hooks))
        if api == "reviews":
            return self.send_json({"reviews": set_review(project, rel, b.get("status", ""), b.get("note", ""))})
        if api == "designs/new":
            r = new_design(project, b.get("name", ""), b.get("fromProject"), b.get("fromPath"), b.get("kind"))
            if b.get("skill"):
                r["skill"] = _add_skill(project_root(project), b["skill"])
            return self.send_json(r)
        if api == "projects/new":
            r = new_project(b.get("name", ""), b.get("designSystem", ""), b.get("starter", True), b.get("kind"))
            if b.get("skill"):
                r["skill"] = _add_skill(project_root(r["project"]), b["skill"])
            return self.send_json(r)
        if api in ("skills/github/list", "skills/github/import"):   # the owner adds skills from a public repository
            import studio_skills
            try:
                if api == "skills/github/list":
                    return self.send_json(studio_skills.github_list(b.get("repo", "")))
                return self.send_json({"skills": studio_skills.github_import(b.get("repo", ""), b.get("folders") or [], b.get("kinds") or {})})
            except studio_skills.SkillError as e:
                raise StudioError(str(e))
        if api == "projects/duplicate":
            return self.send_json(duplicate_project(project, b.get("name", "")))
        if api == "projects/rename":
            return self.send_json(rename_project(project, b.get("name", "")))
        if api == "projects/meta":
            return self.send_json(update_project_meta(project, b.get("title"), b.get("group"), b.get("archived"),
                                                      b.get("favorite"), b.get("viewed")))
        if api == "pages/section":
            return self.send_json({"sections": set_page_section(project, rel, b.get("section", ""))})
        if api == "projects/delete":
            return self.send_json(delete_project(project))
        if api == "chats/new":
            return self.send_json(studio_ai.new_chat(project_root(project), b.get("title") or ""))
        if api == "chats/rename":
            c = studio_ai.update_chat(project_root(project), b.get("chat", ""), title=(b.get("title") or "")[:80])
            if not c:
                raise StudioError("chat not found", 404)
            return self.send_json(c)
        if api == "writestate":
            # window.omelette.writeFile from a page: only "<name>.state.json" beside the page.
            name = re.sub(r"^\./", "", b.get("name", ""))
            if not re.fullmatch(r"\.?[\w-][\w. -]*\.state\.json", name) or ".." in name:
                raise StudioError("only *.state.json files beside the page can be written", 403)
            page = file_path(project, rel)
            target = safe_path(project, rel_of(project, page.parent / Path(name).name), must_exist=False)
            write_text(target, b.get("content", ""))
            return self.send_json({"ok": True})
        if api == "storage":
            f = safe_path(project, "data/storage.json", must_exist=False)
            with _lock:   # a page may set two keys at once; each must see the other's write
                data = load_json(f, {})
                if b.get("op") == "set":
                    data[str(b.get("key"))] = b.get("value")
                    save_json(f, data)
                elif b.get("op") == "remove":
                    data.pop(str(b.get("key")), None)
                    save_json(f, data)
            return self.send_json({"data": data})
        if api == "instructions":
            return self.send_json({"text": studio_ai.write_instructions(project_root(project), str(b.get("text") or "")[:8000])})
        if api == "feedback":
            rid = re.sub(r"[^0-9A-Za-z_-]", "", b.get("id", ""))
            if not studio_path(project, "requests", rid + ".json").exists():
                raise StudioError("request not found", 404)
            try:
                return self.send_json(studio_ai.add_feedback(project_root(project), rid, b.get("rating"), b.get("reasons") or [], b.get("note") or ""))
            except ValueError as e:
                raise StudioError(str(e))
        if api == "requests/stop":
            rid = re.sub(r"[^0-9A-Za-z_-]", "", b.get("id", ""))
            if not studio_path(project, "requests", rid + ".json").exists():
                raise StudioError("request not found", 404)
            return self.send_json({"stopped": studio_ai.stop(rid)})
        if api == "requests/update":
            f = studio_path(project, "requests", re.sub(r"[^0-9A-Za-z_-]", "", b.get("id", "")) + ".json")
            r = load_json(f, None)
            if not r:
                raise StudioError("request not found", 404)
            r["status"] = b.get("status") or r.get("status")
            r["updated"] = time.time()
            save_json(f, r)
            return self.send_json(r)
        if api in ("import", "sample"):
            r = import_sample() if api == "sample" else import_zip(b.get("zipPath", ""))
            if api == "sample":   # the first look at them is not at empty boxes
                import studio_render
                for name in r["added"] if studio_render.find_browser(SETTINGS) else []:
                    picture_all(name)
            return self.send_json(dict(r, message=import_report(r)))
        if api in ("phone/on", "phone/off", "phone/pair", "phone/forget"):
            return self.send_json(phone_action(api, b))
        if api == "settings":
            if getattr(self.server, "remote", False):
                b = phone_choice(b)
            allowed = set(DEFAULT_SETTINGS)
            new = {}
            for k, v in b.items():
                if k in allowed:
                    new[k] = clean_setting(k, v)
            SETTINGS.update(new)
            if "engine" in new:   # the owner's choice in Settings outlasts a run-only --engine
                SETTINGS.pop("_engine_saved", None)
            if new.keys() & {"engine", "claude_path", "codex_path", "codex_model", "own_llm"}:
                studio_ai._status_cache["time"] = 0   # the next look at the engines is fresh
            save_settings(SETTINGS)
            return self.send_json(SETTINGS)
        if api == "engine/key":   # the owner's own LLM's key: kept sealed, never sent back
            studio_engines.set_secret(SETTINGS, "own_llm_key", str(b.get("key") or ""))
            studio_ai._status_cache["time"] = 0
            return self.send_json({"hasKey": studio_engines.has_secret(SETTINGS, "own_llm_key")})
        if api == "engine/test":
            try:
                return self.send_json(studio_engines.test_own_llm(SETTINGS))
            except Exception as e:  # noqa: BLE001
                return self.send_json({"ok": False, "error": str(e)})
        if api == "engine/start":
            try:
                return self.send_json(studio_engines.start_own_llm(SETTINGS))
            except RuntimeError as e:
                raise StudioError(str(e))
        if api == "codex-signin":
            exe = studio_engines.find_codex(SETTINGS)
            if not exe:
                raise StudioError("Codex was not found on this PC.")
            return self.sign_in([str(exe), "login"])
        if api == "openwin":
            return self.send_json(open_page_window(project, rel, b.get("query")))
        if api in ("research", "research/stop"):   # web research for a page (studio_research.py)
            import studio_research
            try:
                if api == "research/stop":
                    return self.send_json({"stopped": studio_research.stop(b.get("id", ""))})
                return self.send_json(studio_research.start(SETTINGS, project, project_root(project), b))
            except studio_research.ResearchError as e:
                raise StudioError(str(e), e.status)
        if api == "thumbnail":
            import studio_render
            root = project_root(project)
            file_path(project, rel)
            if b.get("background"):
                studio_render.thumbnail_later(SETTINGS, SETTINGS["_port"], root, project, rel, delay=0.5)
                return self.send_json({"queued": True})
            out = studio_render.thumbnail(SETTINGS, SETTINGS["_port"], root, project, rel)
            if b.get("cover"):
                keep = root / STUDIO_DIR / "original-cover.thumbnail"   # Claude Design's own cover, kept once
                if (root / ".thumbnail").exists() and not keep.exists():
                    shutil.copyfile(root / ".thumbnail", keep)
                shutil.copyfile(out, root / ".thumbnail")
            return self.send_json({"thumb": rel, "cover": bool(b.get("cover"))})
        if api == "thumbs/all":
            return self.send_json(picture_all(project))
        if api == "claude-signin":
            exe = studio_ai.find_claude(SETTINGS)
            if not exe:
                raise StudioError("Claude Code was not found on this PC.")
            return self.sign_in([str(exe), "auth", "login"])
        if api == "shutdown":
            threading.Thread(target=lambda: (time.sleep(0.3), HTTPD.shutdown()), daemon=True).start()
            return self.send_json({"stopping": True})
        if api == "complete":
            try:
                return self.send_json(studio_ai.complete(SETTINGS, b.get("prompt", "")))
            except RuntimeError as e:
                raise StudioError(str(e), 503)
        if api == "snapshot":
            return self.send_json({"id": snapshot(project, rel, b.get("label") or "Snapshot")})
        raise StudioError("unknown API " + api, 404)

    def sign_in(self, args):
        """A program's own sign-in, in a new terminal window; the owner completes it in the browser."""
        if not studio_system.in_a_terminal(args):
            raise StudioError("No terminal window could be opened. Open one yourself and run: \"%s\" %s" % (args[0], " ".join(args[1:])))
        return self.send_json({"opened": True})


HTTPD = None
RUNTIME_FILE = ROOT / ".runtime.json"


class StudioServer(ThreadingHTTPServer):
    """The port is this studio's alone. Python's servers set SO_REUSEADDR, which on Windows lets a second
    program bind a port already in use: a second studio would share 8765 and answer half the requests."""
    allow_reuse_address = os.name != "nt"
    daemon_threads = True
    request_queue_size = 128   # a browser opens six connections at once: with Python's 5, a busy PC turned some away, and a page lacked a file

    def server_bind(self):
        import socket
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        if studio_system.WINDOWS:
            return super().server_bind()
        socketserver.TCPServer.server_bind(self)   # without the next step of Python's own: it looks up this computer's name, which a Mac can take half a minute for
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        # A browser that goes on before its answer has come is no fault: it wrote a screenful of errors into the studio's window
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


class _CountedReader:
    """A request body that counts what was read from it (so a refusal can read the rest; see Handler.drain_body)."""

    def __init__(self, f):
        self.f, self.n = f, 0

    def read(self, size=-1):
        b = self.f.read(size)
        self.n += len(b)
        return b


class PageServer(StudioServer):
    """Where the studio's own browser gets one project's pages from when it pictures them (see PAGE_MAY)."""

    def __init__(self, project):
        super().__init__(("127.0.0.1", 0), Handler)
        self.project = project
        self.refused = deque(maxlen=200)   # (when, the page or style sheet that asked, the address it asked for)
        threading.Thread(target=self.serve_forever, args=(60,), daemon=True).start()


_page_servers = {}   # project -> its PageServer, made when the first of its pages is pictured
_page_servers_lock = threading.Lock()


def page_server(project):
    with _page_servers_lock:
        if project not in _page_servers:
            _page_servers[project] = PageServer(project)
        return _page_servers[project]


class PhoneServer(StudioServer):
    """The listener a paired phone reaches (see phone access): every request is checked for its key."""
    remote = True


def serve(port, open_browser):
    global HTTPD
    sys.path.insert(0, str(ROOT))
    for attempt in range(20):
        try:
            HTTPD = StudioServer(("127.0.0.1", port + attempt), Handler)
            break
        except OSError:
            continue
    else:
        raise SystemExit("No free port near %d" % port)
    SETTINGS["_port"] = HTTPD.server_address[1]
    SETTINGS["_system"] = studio_system.NAME   # some words of the editor go by it
    import studio_render
    studio_render.PAGES_AT[SETTINGS["_port"]] = page_server
    if SETTINGS.get("_sandbox") or SETTINGS["_port"] != DEFAULT_SETTINGS["port"]:
        studio_render.use_profiles(SETTINGS["_port"])   # two studios that run at once never share a render profile
    if not SETTINGS.get("_sandbox"):
        try:
            RUNTIME_FILE.write_text(json.dumps({"port": SETTINGS["_port"], "pid": os.getpid()}), encoding="utf-8")
        except OSError as e:
            raise SystemExit("Design Studio can't write in its own folder, %s (%s). Move that folder to a place of your own, such as your Documents, and start it again." % (ROOT, e.strerror or e))
    url = "http://127.0.0.1:%d/" % SETTINGS["_port"]
    print("Design Studio is running at " + url)
    print("Projects folder: " + str(projects_dir()))
    print("Close this window or press Ctrl+C to stop.")
    if phone_state().get("on"):
        try:
            phone_start()
            print("Phone access is on: " + (phone_address() or "this PC is not on a network"))
        except StudioError as e:
            print("Phone access could not start:", e)
    if open_browser:
        threading.Timer(0.8, lambda: studio_system.show(studio_render.find_browser(SETTINGS), url)).start()
    try:
        HTTPD.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if not studio_system.WINDOWS:
            studio_render.stop_all()
        try:
            if not SETTINGS.get("_sandbox") and json.loads(RUNTIME_FILE.read_text(encoding="utf-8")).get("pid") == os.getpid():
                RUNTIME_FILE.unlink()
        except (OSError, ValueError):
            pass


def main():
    ap = argparse.ArgumentParser(description="Design Studio: a local editor for Claude Design projects.")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--open", action="store_true", help="open the browser")
    ap.add_argument("--import", dest="import_zip", metavar="ZIP", help="import a Claude Design export ZIP")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--projects", metavar="DIR",
                    help="a sandbox: serve this projects folder; settings are not saved and the desktop launcher ignores it")
    ap.add_argument("--engine", help="AI engine for this run only (auto, claude-code, api, queue, codex, own-llm)")
    a = ap.parse_args()
    if a.projects:
        SETTINGS["_projects_dir"] = str(Path(a.projects).resolve())
        SETTINGS["_sandbox"] = True
    if a.engine:
        SETTINGS["_engine_saved"] = SETTINGS.get("engine") or "auto"
        SETTINGS["engine"] = a.engine
    if a.import_zip:
        if sys.stdout:
            sys.stdout.reconfigure(errors="backslashreplace")   # a name the console cannot show must not stop the report
        try:
            r = import_zip(a.import_zip)
        except StudioError as e:
            raise SystemExit("Nothing was imported. %s" % e)
        print(import_report(r))
        if r["failed"]:
            raise SystemExit(1)
        return
    serve(a.port or int(SETTINGS.get("port") or 8765), a.open)


if __name__ == "__main__":
    main()
