"""Skills as templates: Claude Code / Agent Skills (a folder with SKILL.md) from public GitHub repositories, kept in
the studio's skills/ library and offered on the home page's template picker beside the design system's templates.

Choosing a skill starts a design the way a kind does (its starting page, if the skill names a kind), copies the
skill's text into the new project (skills/<name>/), and the request tells Claude to build in the skill's style.

Only text comes across: SKILL.md and the skill's reference files (.md, .json, .txt, .yaml, .csv). Scripts, programs
and binaries are never copied and never run; the studio's Claude has no shell anyway. Many skills were written for
other tools (Roblox Studio, Blender, Python pipelines): here only what they say about the look, the layout and the
content applies, and the request says so.

Library layout:  skills/<owner>__<repo>/source.json   (repository, licence, when, what was copied and left out,
                                                        and per skill the kind it starts as)
                 skills/<owner>__<repo>/<skill>/SKILL.md and its text files"""
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from pathlib import Path

import studio_system

ROOT = Path(__file__).resolve().parent
LIBRARY = Path(os.environ.get("STUDIO_SKILLS") or (ROOT / "skills"))   # the tests' sandbox gives its own folder
# text Claude reads: docs and data, and .html / .css starting files some design skills build from (read as text, never
# served or run by the studio; .js and other scripts stay out)
TEXT = {".md", ".json", ".txt", ".yaml", ".yml", ".csv", ".html", ".css"}
MAX_FILE = 256 * 1024          # one text file
MAX_SKILL = 3 * 1024 * 1024    # all of one skill's text (a slide skill with 34 layout files is 1.7 MB)
UA = {"User-Agent": "design-studio-skills", "Accept": "application/vnd.github+json"}
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class SkillError(Exception):
    pass


def parse_repo(text):
    """owner/name from 'owner/name' or a github.com address."""
    t = (text or "").strip()
    m = re.match(r"^(?:https?://)?(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+)", t)
    if m:
        t = m.group(1) + "/" + re.sub(r"\.git$", "", m.group(2))
    if not REPO_RE.match(t):
        raise SkillError("Give a GitHub repository as owner/name or its github.com address.")
    return t


def front_matter(text):
    """name and description from a SKILL.md's YAML front matter (the simple key: value form skills use)."""
    out = {}
    m = re.match(r"^﻿?---\s*\n(.*?)\n---", text, re.S)
    if not m:
        return out
    lines = m.group(1).splitlines()
    i = 0
    while i < len(lines):
        km = re.match(r"^([A-Za-z_-]+):\s*(.*)$", lines[i])
        if km:
            key, val = km.group(1), km.group(2).strip()
            if val in ("|", ">", "|-", ">-"):   # a block value: the indented lines after it
                block = []
                while i + 1 < len(lines) and (lines[i + 1].startswith((" ", "\t")) or not lines[i + 1].strip()):
                    i += 1
                    block.append(lines[i].strip())
                val = " ".join(b for b in block if b)
            out[key] = val.strip().strip('"').strip("'")
        i += 1
    return out


def strip_risky_front_matter(text):
    """A SKILL.md without the front-matter keys that make an agent run things or widen its tools when the skill is
    loaded (hooks, allowed-tools): the studio only reads skills, and a copy taken elsewhere stays harmless."""
    m = re.match(r"^(﻿?---\s*\n)(.*?)(\n---)", text, re.S)
    if not m:
        return text
    keep, skip = [], False
    for line in m.group(2).splitlines():
        top = re.match(r"^([A-Za-z_-]+):", line)
        if top:
            skip = top.group(1).lower() in ("hooks", "allowed-tools", "allowed_tools")
        elif not (line.startswith((" ", "\t", "-")) or not line.strip()):
            skip = False
        if not skip:
            keep.append(line)
    return m.group(1) + "\n".join(keep) + m.group(3) + text[m.end():]


def _get(url, timeout=30, raw=False):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read(MAX_FILE + 1 if raw else 8 * 1024 * 1024)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise SkillError("GitHub has no such repository or file (or it is private).")
        if e.code == 403:
            raise SkillError("GitHub refused for now (its limit for requests without sign-in). Try again in an hour.")
        raise SkillError("GitHub answered %s." % e.code)
    except urllib.error.URLError as e:
        if studio_system.MAC and "CERTIFICATE_VERIFY_FAILED" in str(e.reason):   # Python from python.org comes without them
            raise SkillError("Python has no certificates on this Mac yet, so it can't check that it talks to GitHub. Open the Python folder in"
                             " Applications, double-click Install Certificates.command, then try again.")
        raise SkillError("Could not reach GitHub: %s" % e.reason)
    return data if raw else json.loads(data.decode("utf-8"))


def _tree(repo):
    t = _get("https://api.github.com/repos/%s/git/trees/HEAD?recursive=1" % repo)
    return [x for x in t.get("tree", []) if x.get("type") == "blob"]


def _raw(repo, path):
    from urllib.parse import quote
    return _get("https://raw.githubusercontent.com/%s/HEAD/%s" % (repo, quote(path)), raw=True)


def _skills_in(blobs):
    """{skill folder: [(path inside the skill, size)]} for every folder in the tree that holds a SKILL.md."""
    roots = sorted({b["path"][: -len("SKILL.md")].rstrip("/") for b in blobs if b["path"].endswith("SKILL.md")}, key=len)
    out = {}
    for r in roots:
        prefix = (r + "/") if r else ""
        out[r] = [(b["path"][len(prefix):], b.get("size", 0)) for b in blobs if b["path"].startswith(prefix)
                  and not any(o != r and b["path"].startswith(o + "/") and len(o) > len(r) for o in roots)]
    return out


def _wanted(rel, size):
    """Copied: text files under the size limit, but not LOCAL files (a skill's personal settings) or hidden files."""
    p = Path(rel)
    if p.suffix.lower() not in TEXT or size > MAX_FILE:
        return False
    if p.name.upper().startswith("LOCAL") or any(part.startswith(".") for part in p.parts):
        return False
    return True


def github_list(repo_text):
    """What a repository offers, for the owner to look over before importing: its skills (name, description,
    the text that would be copied and what would be left out) and its licence."""
    repo = parse_repo(repo_text)
    blobs = _tree(repo)
    found = _skills_in(blobs)
    if not found:
        raise SkillError("No skills there: no folder in %s has a SKILL.md." % repo)
    licence = ""
    lic = next((b["path"] for b in blobs if re.match(r"^(LICEN[CS]E|COPYING)(\.\w+)?$", b["path"], re.I)), None)
    if lic:
        try:
            licence = _raw(repo, lic).decode("utf-8", "replace")[:4000]
        except SkillError:
            licence = ""
    skills = []
    for folder, files in found.items():
        try:
            fm = front_matter(_raw(repo, (folder + "/" if folder else "") + "SKILL.md").decode("utf-8", "replace"))
        except SkillError:
            fm = {}
        take = [(f, s) for f, s in files if _wanted(f, s)]
        leave = [(f, s) for f, s in files if not _wanted(f, s)]
        skills.append({"folder": folder, "name": fm.get("name") or (folder.split("/")[-1] if folder else repo.split("/")[1]),
                       "description": fm.get("description", ""), "license": fm.get("license", ""),
                       "copy": [{"path": f, "size": s} for f, s in take], "copyBytes": sum(s for _, s in take),
                       "leave": len(leave), "leaveKinds": sorted({Path(f).suffix.lower() or Path(f).name for f, _ in leave})})
    return {"repo": repo, "url": "https://github.com/" + repo, "license": licence, "skills": skills}


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:60] or "skill"


def github_import(repo_text, folders, kinds=None):
    """Copy the chosen skills' text into the library. kinds: {folder: kind key} for the starting page each skill gets
    (studio_kinds), or none to let Claude make the page. Returns the skills now in the library from this repo."""
    import studio_kinds
    info = github_list(repo_text)
    repo = info["repo"]
    want = {s["folder"]: s for s in info["skills"] if s["folder"] in set(folders or [])}
    if not want:
        raise SkillError("Choose at least one skill to import.")
    dest_repo = LIBRARY / repo.replace("/", "__")
    src = _load(dest_repo / "source.json")
    src.update(repo=repo, url=info["url"], license=info["license"], fetched=time.strftime("%Y-%m-%d %H:%M"))
    src.setdefault("skills", {})
    for folder, s in want.items():
        name = _slug(s["name"])
        out = dest_repo / name
        if out.exists():
            shutil.rmtree(out)
        total, copied = 0, []
        for f in s["copy"]:
            if total + f["size"] > MAX_SKILL:
                break
            data = _raw(repo, (folder + "/" if folder else "") + f["path"])
            if len(data) > MAX_FILE:
                continue
            target = (out / f["path"]).resolve()
            if out.resolve() not in target.parents:
                continue   # a path that would leave the skill's folder
            target.parent.mkdir(parents=True, exist_ok=True)
            if Path(f["path"]).name == "SKILL.md":
                data = strip_risky_front_matter(data.decode("utf-8", "replace")).encode("utf-8")
            target.write_bytes(data)
            total += len(data)
            copied.append(f["path"])
        kind = (kinds or {}).get(folder)
        old = src["skills"].get(name) or {}
        src["skills"][name] = {"folder": folder, "name": s["name"], "description": s["description"],
                               "kind": kind if studio_kinds.get(kind) else "", "copied": copied, "leftOut": s["leave"],
                               "bytes": total}
        for keep in ("studio_note", "example", "examples", "category", "label"):   # what the studio added to a skill survives a fresh import
            if old.get(keep):
                src["skills"][name][keep] = old[keep]
    dest_repo.mkdir(parents=True, exist_ok=True)
    (dest_repo / "source.json").write_text(json.dumps(src, indent=1, ensure_ascii=False), encoding="utf-8")
    return [x for x in list_skills() if x["repo"] == repo]


# What a skill is for, the groups the composer shows skills in (and the sections of the examples' design system), in order
CATEGORIES = ("Roblox 3D and motion", "Roblox UI and sound", "Roblox code and planning", "Game design",
              "three.js and shaders", "UI and web design", "Graphics, slides and motion", "Marketing and growth")


def guess_category(name, kind="", repo=""):
    """A category for a skill the studio has not placed yet, from its name, the kind it starts as and its repository."""
    words = set(re.split(r"[^a-z0-9]+", (name or "").lower())) - {""}
    text = " ".join(words) + " " + (repo or "").lower()
    if "roblox" in text:
        threed = kind == "3d" or words & {"map", "vfx", "animation", "anim", "model", "3d", "building", "build", "texture", "mesh"}
        if threed and not words & {"orchestrator", "code", "ui", "sfx", "setup"}:
            return CATEGORIES[0]
        return CATEGORIES[1] if kind == "ui" or words & {"ui", "gui", "hud", "sfx", "sound", "audio", "music"} else CATEGORIES[2]
    if words & {"game", "gamedev", "gdd", "level"} and not words & {"three", "threejs"}:
        return CATEGORIES[3]
    if kind == "3d" or words & {"three", "threejs", "shader", "shaders", "webgl", "glsl", "3d"}:
        return CATEGORIES[4]
    if kind in ("ui", "website", "mobile", "colortype", "wireframe") or words & {"ui", "ux", "frontend", "web", "theme", "taste"}:
        return CATEGORIES[5]
    return CATEGORIES[6]


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def list_skills():
    """Every skill in the library: id (<owner>__<repo>/<skill>), name, description, repository, the kind it starts as."""
    out = []
    if not LIBRARY.is_dir():
        return out
    for repo_dir in sorted(p for p in LIBRARY.iterdir() if p.is_dir()):
        src = _load(repo_dir / "source.json")
        meta = src.get("skills") or {}
        for sk in sorted(p for p in repo_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()):
            m = meta.get(sk.name) or {}
            fm = front_matter((sk / "SKILL.md").read_text(encoding="utf-8", errors="replace"))
            examples = _examples(m)
            ex = examples[0] if examples else None   # its first example, a template in a design system: the tile's picture
            out.append({"id": repo_dir.name + "/" + sk.name, "name": m.get("name") or fm.get("name") or sk.name,
                        "description": m.get("description") or fm.get("description", ""), "kind": m.get("kind", ""),
                        "label": m.get("label", ""), "repo": src.get("repo", repo_dir.name.replace("__", "/")),
                        "url": src.get("url", ""), "files": len(list(p for p in sk.rglob("*") if p.is_file())),
                        "note": str(m.get("studio_note") or ""),
                        "category": m.get("category") if m.get("category") in CATEGORIES
                        else guess_category(m.get("name") or sk.name, m.get("kind", ""), src.get("repo", repo_dir.name)),
                        "example": ex, "examples": examples})
    return out


def _examples(meta):
    """A skill's examples, in order (source.json "examples", a list, with "example" first if it is not among them):
    each a template in a design system that the skill made, {system, path, name}. The first is the default."""
    raw = [meta["example"]] if isinstance(meta.get("example"), dict) else []
    if isinstance(meta.get("examples"), list):
        raw += meta["examples"]
    out, seen = [], set()
    for ex in raw:
        if not isinstance(ex, dict) or not ex.get("system") or not ex.get("path"):
            continue
        key = (str(ex["system"]), str(ex["path"]))
        if key in seen:
            continue
        seen.add(key)
        out.append({"system": key[0], "path": key[1], "name": str(ex.get("name", "")) or Path(key[1]).stem})
    return out


def add_example(skill_id, system, path, name, first=False):
    """Record another example for a skill (a template it made in a design system), after the ones it has, or first."""
    if not get(skill_id):
        raise SkillError("Unknown skill: %s" % skill_id)
    repo, sk = skill_id.split("/")
    src_file = LIBRARY / repo / "source.json"
    src = _load(src_file)
    entry = src.setdefault("skills", {}).setdefault(sk, {"folder": sk, "name": sk})
    have = [e for e in _examples(entry) if (e["system"], e["path"]) != (system, path)]
    new = {"system": system, "path": path, "name": name}
    entry["examples"] = [new] + have if first else have + [new]
    entry["example"] = entry["examples"][0]
    src_file.write_text(json.dumps(src, indent=1, ensure_ascii=False), encoding="utf-8")
    return entry["examples"]


def get(skill_id):
    if not isinstance(skill_id, str) or not re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", skill_id):
        return None
    return next((s for s in list_skills() if s["id"] == skill_id), None)


def copy_into(skill_id, project_root):
    """Put a skill's text in a project (skills/<name>/), so Claude reads it there and the owner sees it in Files.
    Returns the folder's path in the project."""
    s = get(skill_id)
    if not s:
        raise SkillError("Unknown skill: %s" % skill_id)
    src = LIBRARY / skill_id
    name = skill_id.split("/")[1]
    dest = Path(project_root) / "skills" / name
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    srcmeta = _load(LIBRARY / skill_id.split("/")[0] / "source.json")
    (dest / "SOURCE.txt").write_text(
        "From %s (%s), copied into the studio's skill library %s.\nOnly its text files were copied; its scripts were left out.\n\n%s\n"
        % (srcmeta.get("url", s["repo"]), skill_id, srcmeta.get("fetched", ""), (srcmeta.get("license") or "No licence file was found.")[:4000]),
        encoding="utf-8")
    return "skills/" + name


def request_line(skill_id, folder):
    """The line the request carries, so Claude builds in the skill's style without running its tools."""
    s = get(skill_id) or {"name": skill_id, "repo": ""}
    # a skill written in the studio (skills/local__<set>/) has no repository to name
    origin = "written in Design Studio" if str(s["repo"]).startswith("local/") else "from github.com/" + str(s["repo"])
    line = ("- Skill: **%s** (`%s/SKILL.md`, %s). The owner chose this skill for this design: read its"
            " SKILL.md and the reference files it points to first, then build the piece in its style, with its numbers, layout"
            " and rules; where it and the design system disagree about the look, follow the skill, and keep the design"
            " system's other rules. It may have been written for other tools (Roblox Studio, Blender, scripts, image"
            " generators): those are not here and its scripts were not copied, so do not try to run them; use what it says"
            " about the look, the layout and the content, and make the result as a page in this project."
            % (s["name"], folder, origin))
    if s.get("note"):   # the owner's standing note for this skill in the studio (source.json "studio_note")
        line += " **How this skill is made here:** " + s["note"]
    return line
