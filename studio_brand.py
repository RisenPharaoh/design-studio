"""The house brand: the design system a copy of Design Studio is made for, if any.

Everything brand-specific the studio's code says or makes lives here, so the rest of the code names no brand: which
design systems count as the house brand's, its brand audit, the lines the AI is given about it, the Letter page a
new project starts from, and the notes the Letter kinds carry.

This copy has no house brand: every project follows its own design system's CLAUDE.md, SKILL.md and README.md, there
is no brand audit, and a new project starts from a plain Letter page that takes its type and colours from the design
system's CSS. To make Design Studio your own brand's, set NAMESPACE_PREFIX to the start of your design system's
manifest namespace, point AUDIT_TOOL at a checker with an audit(path, faithful) function, and write the lines below.
"""

NAME = None
NAMESPACE_PREFIX = None     # e.g. "acme": a design system whose _ds_manifest.json namespace starts with it is the house brand's
MARKER_FILE = None          # or a file that marks a design system as the house brand's (e.g. "brand-audit.md")
UNKNOWN_IS_HOUSE = False    # whether a project with no design-system copy counts as the house brand's
AUDIT_TOOL = ""             # a brand audit relative to the studio's folder: a Python file with audit(path, faithful) -> [problems]
DS_FILES = ()               # extra files of the design system a new project copies with its CSS and rules

CHECK_ABOUT = ("No brand audit is set up in this copy of Design Studio (see studio_brand.py). The studio still measures"
               " every page in the render: its size, overflow and headline marks.")
FAITHFUL_LABEL = "Faithful mode (used by a brand audit, when one is set up)"
NOT_HOUSE_CHECK = "No brand audit is set up for this project's design system (see studio_brand.py)."
NOT_HOUSE_LINE = ""         # said to the AI about a project that is not on the house brand; nothing without one
NOT_HOUSE_TOOL = "There is no brand audit for this project's design system: follow its own CLAUDE.md, SKILL.md and README.md."
BRAND_CHECK_TOOL = "Run the brand audit on an HTML page and list its problems (when one is set up for the project's design system)."
HANDOFF_FOR = ""
HANDOFF_RULES = ("The design system's `README.md`, `SKILL.md` and `CLAUDE.md` (in `_ds/*/`) hold the brand rules: the type"
                 " roles, the colour tokens, the logo and the legal lines. Keep them when building.")

# The Letter kinds' names, descriptions and first lines
LETTER_NOTES = {
    "document": ("Document", "A Letter document: pages of 612 x 792 that continue with the same masthead and footer", "A summary line."),
    "resume": ("Résumé", "A one-page Letter résumé: name, role and contact line, then experience, education and skills", "Role · city · email · phone, from what the owner gives; nothing invented."),
    "research": ("Research report", "A Letter research report: the question, the short answer, findings, and the sources with their links", "What was asked, and the short answer."),
    "flier": ("Flier", "A Letter flier: one idea, a strong headline, the details and a call to action", "The details in one line."),
}

# Taken out of a Letter kind's notes when the page is a design system's own
OWN_PAGE_DROPS = ()

# The house headline mark's note in a Letter kind's page, sized for its headline (None: no mark)
HOOK_COMMENT_RE = None
HOOK_COMMENT = ""

# The Letter page a new project starts from, with {base} for its design system's folder. Its type and colours come
# from the design system's CSS (with plain fallbacks), and its logo is a placeholder box.
STARTER_PAGE = """<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<!-- @template name="New page" description="Letter page from the design system: replace the headline and copy, or ask Claude in the chat to build the piece" -->
<helmet>
  <link rel="stylesheet" href="{base}colors_and_type.css">
  <link rel="stylesheet" href="{base}styles.css">
  <style>
    html, body { margin: 0; background: #eceae3; }
    * { box-sizing: border-box; }
    .stack { display: flex; justify-content: center; padding: 28px 0; }
    @page { size: letter portrait; margin: 0; }
    @media print {
      * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
      html, body { background: #fff; }
      .stack { padding: 0; }
      .page { box-shadow: none !important; zoom: 1.333333; }
    }
  </style>
</helmet>
<div class="stack">
  <article class="page" style="width: 612px; height: 792px; background: var(--paper, #ffffff); box-shadow: 0 14px 40px rgba(64,64,65,0.14); position: relative; overflow: hidden; display: flex; flex-direction: column; font-family: var(--font-sans, system-ui, sans-serif); color: var(--gray-dark, #333333);">
    <div style="position: relative; padding: 48px 48px 0;">
      <h1 style="font-family: var(--font-display, Georgia, serif); font-style: normal; font-weight: 500; font-size: 44px; line-height: 1.25; color: var(--gray-dark, #333333); letter-spacing: 0; margin: 0;">New page.</h1>
      <p style="font-family: var(--font-display, Georgia, serif); font-style: italic; font-weight: 400; font-size: 15px; line-height: 1.4; color: var(--gray-dark, #333333); margin: 12px 0 0;">Replace this line, or ask Claude in the chat to build the piece.</p>
    </div>
    <div style="position: relative; padding: 24px 48px 0; flex: 1;">
      <p style="font-family: var(--font-sans, system-ui, sans-serif); font-size: 13px; line-height: 1.6; color: var(--gray-dark, #333333); margin: 0; max-width: 440px;">Body copy goes here, in the design system's body type.</p>
    </div>
    <div style="position: relative; padding: 0 48px 24px; display: flex; justify-content: space-between; align-items: flex-end;">
      <span style="font-family: var(--font-sans, system-ui, sans-serif); font-size: 7px; color: var(--gray-medium, #777777);">&copy; 2026 Your Company. All rights reserved.</span>
      <span style="display: inline-flex; align-items: center; justify-content: center; height: 18px; width: 124px; border: 1px dashed var(--gray-medium, #777777); font-family: var(--font-sans, system-ui, sans-serif); font-size: 8px; letter-spacing: 0.1em; color: var(--gray-medium, #777777);">YOUR LOGO</span>
    </div>
  </article>
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props="{
  &quot;$preview&quot;: { &quot;width&quot;: 668, &quot;height&quot;: 848 }
}">
class Component extends DCLogic {
  renderVals() {
    return {};
  }
}
</script>
</body>
</html>
"""
