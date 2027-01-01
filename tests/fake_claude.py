"""Stands in for claude.exe so the tests can run Design Studio's Claude Code engine without the real Claude.

It answers in Claude Code's stream-json format. On the first turn of a message it reads the request
the studio wrote, adds a marker comment to the open page, makes notes/new-note.md and fills in the
request's reply; on the check turn it just replies (or, for a message saying FIX ON CHECK, changes the page
once more on the first check, as if the picture showed a problem). Every call is logged to FAKE_CLAUDE_LOG if set.
"""
import json
import os
import re
import sys
from pathlib import Path

args = sys.argv[1:]
if args[:2] == ["auth", "status"]:
    print(json.dumps({"loggedIn": True}))
    sys.exit(0)
if args == ["--version"]:   # a test can write another one beside the log
    told = Path(os.environ.get("FAKE_CLAUDE_LOG", "") + ".version")
    print(told.read_text(encoding="utf-8") if told.is_file() else "2.1.354 (Claude Code)")
    sys.exit(0)

prompt = args[args.index("-p") + 1] if "-p" in args else ""
resume = args[args.index("--resume") + 1] if "--resume" in args else None
log = os.environ.get("FAKE_CLAUDE_LOG")
if log:
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"resume": resume, "prompt": prompt[:6000], "brief": "--append-system-prompt-file" in args,
                            "sources": args[args.index("--setting-sources") + 1] if "--setting-sources" in args else None,
                            "add": args[args.index("--add-dir") + 1] if "--add-dir" in args else None,
                            "model": args[args.index("--model") + 1] if "--model" in args else None,
                            "loads": os.environ.get("CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD"),
                            "settings": json.loads(args[args.index("--settings") + 1]) if "--settings" in args else {},
                            "tools": args[args.index("--allowedTools") + 1:] if "--allowedTools" in args else []}) + "\n")

sid = resume or "fake-session-1"
print(json.dumps({"type": "system", "subtype": "init", "session_id": sid}))

# ---- a page's web research (studio_research.py): answer with an object made from the schema in the prompt
RESEARCH_MARK = "Rules for this research:"
if RESEARCH_MARK in prompt or (resume and prompt.startswith("Your answer could not be read")):
    import time as _t
    first = os.environ.get("FAKE_CLAUDE_LAST_RESEARCH", "")
    if RESEARCH_MARK in prompt:
        Path(".fake-research-prompt.txt").write_text(prompt, encoding="utf-8")
    else:
        prompt = Path(".fake-research-prompt.txt").read_text(encoding="utf-8")
    schema = json.loads(prompt[prompt.rindex("no code fence):") + len("no code fence):"):].strip())

    def make(sch, key="x", i=0):
        t = sch.get("type")
        if isinstance(t, list):
            t = [x for x in t if x != "null"][0]
        if "enum" in sch:
            return sch["enum"][i % len(sch["enum"])]
        if t == "object":
            return {k: make(v, k, i) for k, v in (sch.get("properties") or {}).items()}
        if t == "array":
            return [make(sch.get("items") or {"type": "string"}, key, j) for j in range(sch.get("minItems", 3) or 3)]
        if t in ("number", "integer"):
            return 40 + 60 * (i + 1)
        if t == "boolean":
            return i % 2 == 0
        if sch.get("format") == "uri" or key in ("url", "website", "source") or key.endswith("Url"):
            return "https://example.org/%s/%d" % (key, i + 1)
        if key == "email":
            return "events%d@example.org" % (i + 1)
        if key == "phone":
            return "(555) 555-01%02d" % (i + 1)
        return "Sample %s %d" % (key, i + 1)
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebSearch", "input": {"query": "stand-in"}}]}}))
    print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebFetch", "input": {"url": "https://example.org"}}]}}))
    sys.stdout.flush()
    if "RESEARCH SLOW" in prompt:
        _t.sleep(40)
    if "RESEARCH FAIL" in prompt:
        print(json.dumps({"type": "result", "result": "API Error: 529 overloaded", "session_id": sid, "is_error": True}))
        sys.exit(1)
    obj = make(schema)
    if "RESEARCH PROSE FIRST" in prompt and not resume:
        out = "Here is what I found: several groups meet each spring. (no JSON yet)"
    elif "RESEARCH ALWAYS PROSE" in prompt:
        out = "I could not format it."
    elif "RESEARCH FENCED" in prompt:
        fence = "`" * 3
        out = "Found these:" + chr(10) + fence + "json" + chr(10) + json.dumps(obj) + chr(10) + fence + chr(10) + "Done."
    else:
        out = json.dumps(obj)
    print(json.dumps({"type": "result", "result": out, "session_id": sid, "is_error": False}))
    sys.exit(0)
print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "Reading the request."}]}}))

m = re.search(r"Read (\.studio/requests/[0-9A-Za-z_-]+)\.md", prompt)
req_md = Path(m.group(1) + ".md").read_text(encoding="utf-8") if m else ""
said_m = re.search(r"## The owner says\s*\n(.*?)(?=\n## |\Z)", req_md, re.S)
said = said_m.group(1) if said_m else req_md   # this message's own words (the chat title and history repeat older ones)
if m and "JUST A QUESTION" in req_md:   # answer only, change nothing
    print(json.dumps({"type": "result", "result": "Here is the answer.", "session_id": sid, "is_error": False}))
    sys.exit(0)
if m and "ASK ME FIRST" in said:   # ask the owner structured questions instead of guessing (the questions block)
    q = {"intro": "Two things only you know:", "questions": [
        {"id": "audience", "text": "Who is it for?", "options": ["Hotel guests", "Meeting planners", "Staff"], "default": "Hotel guests"},
        {"id": "tone", "text": "Which feel?", "options": ["Calm", "Lively", "Formal"], "multi": True}]}
    print(json.dumps({"type": "result", "result": "Before I start:\n\n```questions\n" + json.dumps(q) + "\n```",
                      "session_id": sid, "is_error": False}))
    sys.exit(0)
if m:
    page = re.search(r"Open page: `([^`]+)`", req_md)
    if page:
        p = Path(page.group(1))
        s = p.read_text(encoding="utf-8")
        p.write_text(s.replace("</body>", "<!-- fake edit -->\n</body>", 1) if "</body>" in s else s + "\n<!-- fake edit -->\n",
                     encoding="utf-8", newline="")
        print(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit",
                                                                        "input": {"file_path": str(p.resolve())}}]}}))
    if "TAKE YOUR TIME" in said:   # the edit lands, then a long pause, so the owner can press Stop
        import time
        sys.stdout.flush()
        time.sleep(40)
    if "FAIL AFTER EDIT" in req_md:   # the edit lands, then the turn fails (an API error, a timeout)
        print(json.dumps({"type": "result", "result": "API Error: 529 overloaded", "session_id": sid, "is_error": True}))
        sys.exit(1)
    Path("notes").mkdir(exist_ok=True)
    Path("notes/new-note.md").write_text("made by the stand-in\n", encoding="utf-8")
    reply = "Marked the page and added notes/new-note.md."
    if "SUGGEST NEXT" in said:   # offer next steps as buttons (the next block)
        reply += "\n\n```next\n" + json.dumps(["Add a Spanish version", "Make a 4 x 6 card from it", "Check it against the brand"]) + "\n```"
else:
    reply = "Checked the picture; it looks right."
    shot = re.search(r"rendered in (\.studio/requests/[0-9A-Za-z_-]+?)-after(-\d+)?\.png", prompt)
    md = Path(shot.group(1) + ".md") if shot else None
    if md and md.is_file() and "FIX ON CHECK" in md.read_text(encoding="utf-8") and not shot.group(2):
        # the first picture shows a problem: fix it, so the studio pictures the page again
        page = re.search(r"Open page: `([^`]+)`", md.read_text(encoding="utf-8"))
        if page:
            p = Path(page.group(1))
            p.write_text(p.read_text(encoding="utf-8") + "\n<!-- fixed on check -->\n", encoding="utf-8", newline="")
            reply = "The picture showed a problem; I fixed it."
print(json.dumps({"type": "result", "result": reply, "session_id": sid, "is_error": False}))
