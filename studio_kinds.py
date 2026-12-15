"""The kinds on the home page's template picker: Claude Design's (Mobile app design, Slides, Document, Wireframe,
Animation, UI mockups, Résumé, 3D object, Research, HTML email, Color + type pairing, Diagram, Flier) and the four it
offers only to some accounts (Web landing page, Social media, Data visualization, Watercolor illustration).

As in Claude Design, choosing a kind types its opening words into the box ("Make a slide deck about "); here a kind
also gives the new design a starting file in the right format (starters/), with the components it is built on
(starters/components/: deck-stage.js for slides, anim-stage.js for animation, three-d-stage.js for 3D,
device-frames.js for phone and browser frames, image-slot.js for photo placeholders, watercolor-kit.js for
code-painted watercolor), and the request carries the
kind so Claude follows that kind's rules in its brief (prompts/assistant.md, "Kinds")."""
import re
import shutil
from pathlib import Path

import studio_brand

STARTERS = Path(__file__).resolve().parent / "starters"
COMPONENTS = STARTERS / "components"

# key, label, Claude Design's opening words (read from claude.ai/design on 2026-12-07; its client code lists the
# same words for the three extra kinds), tile glyph, the new file's name, its starter (a file in starters/, or
# "letter:" + headline + "|" + hook width for a Letter page), and the components copied beside the page
KINDS = [
    {"key": "mobile", "label": "Mobile app design", "phrase": "Design a mobile app for ", "glyph": "▯", "file": "App screens.html", "starter": "mobile.html", "components": ["device-frames.js"]},
    {"key": "slides", "label": "Slides", "phrase": "Make a slide deck about ", "glyph": "▭", "file": "Slides.html", "starter": "slides.html", "components": ["deck-stage.js"]},
    {"key": "document", "label": "Document", "phrase": "Write a document: ", "glyph": "≣", "file": "Document.dc.html", "starter": "letter:Document title.|9"},
    {"key": "wireframe", "label": "Wireframe", "phrase": "Wireframe the screens for ", "glyph": "▦", "file": "Wireframes.dc.html", "starter": "wireframe.dc.html"},
    {"key": "animation", "label": "Animation", "phrase": "Animate ", "glyph": "◔", "file": "Animation.html", "starter": "animation.html", "components": ["anim-stage.js"]},
    {"key": "ui", "label": "UI mockups", "phrase": "Make UI mockups for ", "glyph": "◫", "file": "UI mockups.html", "starter": "ui.html", "components": ["device-frames.js"]},
    {"key": "resume", "label": "Résumé", "phrase": "Make a résumé for ", "glyph": "☰", "file": "Resume.dc.html", "starter": "letter:Your name.|8.5"},
    {"key": "3d", "label": "3D object", "phrase": "Model a 3D object: ", "glyph": "⬢", "file": "3D object.html", "starter": "3d.html", "components": ["three-d-stage.js"]},
    {"key": "research", "label": "Research", "phrase": "Put together a research report on ", "glyph": "⌕", "file": "Research report.dc.html", "starter": "letter:Research report.|8.5"},
    {"key": "email", "label": "HTML email", "phrase": "Design an HTML email for ", "glyph": "✉", "file": "Email.html", "starter": "email.html"},
    {"key": "colortype", "label": "Color + type pairing", "phrase": "Explore color and type pairings for ", "glyph": "Aa", "file": "Color and type.dc.html", "starter": "colortype.dc.html"},
    {"key": "diagram", "label": "Diagram", "phrase": "Draw a diagram of ", "glyph": "⤳", "file": "Diagram.dc.html", "starter": "diagram.dc.html"},
    {"key": "flier", "label": "Flier", "phrase": "Make a flier for ", "glyph": "▤", "file": "Flier.dc.html", "starter": "letter:Flier headline.|7"},
    {"key": "website", "label": "Web landing page", "phrase": "Make a landing page for ", "glyph": "⌂", "file": "Landing page.html", "starter": "website.html", "components": ["image-slot.js"]},
    {"key": "social", "label": "Social media", "phrase": "Make social media content for ", "glyph": "◰", "file": "Social media.html", "starter": "social.html", "components": ["image-slot.js"]},
    {"key": "dataviz", "label": "Data visualization", "phrase": "Make a data visualization of ", "glyph": "▥", "file": "Data visualization.html", "starter": "dataviz.html"},
    {"key": "watercolor", "label": "Watercolor illustration", "phrase": "Paint a watercolor of ", "glyph": "✿", "file": "Watercolor.html", "starter": "watercolor.html", "components": ["watercolor-kit.js"]},
]
BY_KEY = {k["key"]: k for k in KINDS}
LETTER_NOTES = studio_brand.LETTER_NOTES   # the Letter kinds' names, descriptions and first lines


def public():
    """What the editor needs to draw the tiles."""
    return [{k: v for k, v in kind.items() if k in ("key", "label", "phrase", "glyph")} for kind in KINDS]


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
    text = text.replace("Replace this line, or ask Claude in the chat to build the piece.", line, 1)
    return kind["file"], text
