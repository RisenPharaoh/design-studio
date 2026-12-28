"""The formats the new-page box offers: seventeen, in four groups (Documents, Screens, Pictures, Moving and 3D).

Choosing a format types its opening words into the box ("A slide deck about "), and a format also gives the new page a
starting file in the right format (starters/), with the components it is built on (starters/components/:
deck-stage.js for slides, anim-stage.js for animation, three-d-stage.js for 3D, device-frames.js for phone and browser
frames, image-slot.js for photo placeholders, watercolor-kit.js for code-painted watercolor). The request carries the
format's key (the code says "kind") so Claude follows that format's rules in its brief (prompts/assistant.md, "Kinds")."""
import re
import shutil
from pathlib import Path

import studio_brand

STARTERS = Path(__file__).resolve().parent / "starters"
COMPONENTS = STARTERS / "components"

# key, label, the opening words (a noun phrase that ends in a space, for the owner to finish), group, tile glyph, the new
# file's name, its starter (a file in starters/, or "letter:" + headline + "|" + hook width for a Letter page), and the
# components copied beside the page. The order here is the order of the tiles, each group together. Keys and file names
# are what saved pages and requests use, so they stay when a label changes.
GROUPS = ["Documents", "Screens", "Pictures", "Moving and 3D"]
KINDS = [
    {"key": "document", "label": "Document", "phrase": "A document about ", "group": "Documents", "glyph": "≣", "file": "Document.dc.html", "starter": "letter:Document title.|9"},
    {"key": "resume", "label": "Résumé", "phrase": "A one-page résumé for ", "group": "Documents", "glyph": "☰", "file": "Resume.dc.html", "starter": "letter:Your name.|8.5"},
    {"key": "research", "label": "Research report", "phrase": "A research report on ", "group": "Documents", "glyph": "⌕", "file": "Research report.dc.html", "starter": "letter:Research report.|8.5"},
    {"key": "flier", "label": "Flier", "phrase": "A flier for ", "group": "Documents", "glyph": "▤", "file": "Flier.dc.html", "starter": "letter:Flier headline.|7"},
    {"key": "mobile", "label": "App screens", "phrase": "App screens for ", "group": "Screens", "glyph": "▯", "file": "App screens.html", "starter": "mobile.html", "components": ["device-frames.js"]},
    {"key": "ui", "label": "UI mockups", "phrase": "UI mockups for ", "group": "Screens", "glyph": "◫", "file": "UI mockups.html", "starter": "ui.html", "components": ["device-frames.js"]},
    {"key": "wireframe", "label": "Wireframes", "phrase": "Wireframes for ", "group": "Screens", "glyph": "▦", "file": "Wireframes.dc.html", "starter": "wireframe.dc.html"},
    {"key": "website", "label": "Landing page", "phrase": "A landing page for ", "group": "Screens", "glyph": "⌂", "file": "Landing page.html", "starter": "website.html", "components": ["image-slot.js"]},
    {"key": "email", "label": "HTML email", "phrase": "An HTML email for ", "group": "Screens", "glyph": "✉", "file": "Email.html", "starter": "email.html"},
    {"key": "slides", "label": "Slides", "phrase": "A slide deck about ", "group": "Pictures", "glyph": "▭", "file": "Slides.html", "starter": "slides.html", "components": ["deck-stage.js"]},
    {"key": "social", "label": "Social media", "phrase": "Social posts for ", "group": "Pictures", "glyph": "◰", "file": "Social media.html", "starter": "social.html", "components": ["image-slot.js"]},
    {"key": "diagram", "label": "Diagram", "phrase": "A diagram of ", "group": "Pictures", "glyph": "⤳", "file": "Diagram.dc.html", "starter": "diagram.dc.html"},
    {"key": "dataviz", "label": "Data visualization", "phrase": "A chart of ", "group": "Pictures", "glyph": "▥", "file": "Data visualization.html", "starter": "dataviz.html"},
    {"key": "colortype", "label": "Color and type", "phrase": "Color and type options for ", "group": "Pictures", "glyph": "Aa", "file": "Color and type.dc.html", "starter": "colortype.dc.html"},
    {"key": "watercolor", "label": "Watercolor", "phrase": "A watercolor of ", "group": "Pictures", "glyph": "✿", "file": "Watercolor.html", "starter": "watercolor.html", "components": ["watercolor-kit.js"]},
    {"key": "animation", "label": "Animation", "phrase": "An animation of ", "group": "Moving and 3D", "glyph": "◔", "file": "Animation.html", "starter": "animation.html", "components": ["anim-stage.js"]},
    {"key": "3d", "label": "3D object", "phrase": "A 3D model of ", "group": "Moving and 3D", "glyph": "⬢", "file": "3D object.html", "starter": "3d.html", "components": ["three-d-stage.js"]},
]
BY_KEY = {k["key"]: k for k in KINDS}
LETTER_NOTES = studio_brand.LETTER_NOTES   # the Letter kinds' names, descriptions and first lines


def public():
    """What the editor needs to draw the tiles."""
    return [{k: v for k, v in kind.items() if k in ("key", "label", "phrase", "group", "glyph")} for kind in KINDS]


def get(key):
    return BY_KEY.get(key) if isinstance(key, str) else None


def is_html_only(key):
    """True for kinds made as plain .html (they run their own script), not as a .dc.html component."""
    kind = get(key)
    return bool(kind) and not kind["file"].endswith(".dc.html")


def components(key):
    kind = get(key)
    return list(kind.get("components") or []) if kind else []


def copy_components(key, dest_dir):
    """Put the kind's components beside its page. A copy that is already there is replaced only when it is one of
    the studio's own (an older version); a file of the same name from elsewhere (a Claude Design export) is kept."""
    copied = []
    for name in components(key):
        src = COMPONENTS / name
        dest = Path(dest_dir) / name
        if not src.is_file():
            continue
        if dest.exists():
            try:
                old = dest.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if "Design Studio" not in old[:400] or old == src.read_text(encoding="utf-8"):
                continue
        shutil.copyfile(src, dest)
        copied.append(name)
    return copied


def letter_page(starter_page, ds_root=None):
    """The Letter page a new page starts from: the system's own (starters/letter.dc.html) when it brings one, so a
    system other than the house brand's gets none of the house look, fonts, logo or legal line; else the studio's."""
    own = Path(ds_root) / "starters" / "letter.dc.html" if ds_root else None
    return own.read_text(encoding="utf-8") if own and own.is_file() else starter_page


def starter(key, starter_page, ds_root=None):
    """(file name, text with {base} left for the caller) of a kind's starting file. starter_page is the studio's
    Letter starter, which the Letter kinds adapt (headline, hook width, the @template line). A design system may
    bring its own starting file for a kind in its starters/ folder, under the studio's file name (starters/3d.html
    for 3D objects), and its own Letter page (starters/letter.dc.html) for the Letter kinds: a system other than
    the house brand's gets its own look and legal lines instead of the house ones (studio_brand.py)."""
    kind = BY_KEY[key]
    spec = kind["starter"]
    if not spec.startswith("letter:"):
        own = Path(ds_root) / "starters" / spec if ds_root else None
        return kind["file"], (own if own and own.is_file() else STARTERS / spec).read_text(encoding="utf-8")
    headline, width = spec[len("letter:"):].split("|")
    name, description, line = LETTER_NOTES[key]
    text = letter_page(starter_page, ds_root)
    if text is not starter_page:   # the system's own page: none of the house brand's type words in its notes
        for drop in studio_brand.OWN_PAGE_DROPS:
            description, line = description.replace(drop, ""), line.replace(drop, "")
    text = re.sub(r'<!-- @template name="[^"]*" description="[^"]*" -->',
                  '<!-- @template name="%s" description="%s" -->' % (name, description), text, count=1)
    if studio_brand.HOOK_COMMENT_RE:   # the house brand's headline hook, sized for this kind's headline
        text = re.sub(studio_brand.HOOK_COMMENT_RE, studio_brand.HOOK_COMMENT % width, text, count=1)
    text = text.replace("width: 10px; height: 29px;", "width: %spx; height: 29px;" % width, 1)
    text = text.replace(">New page.</h1>", ">%s</h1>" % headline, 1)
    text = re.sub(r"Replace this line, or ask Claude in the chat to build the (?:page|piece)\.", lambda m: line, text, count=1)   # ("piece" in pages from before v0.2.0)
    return kind["file"], text
