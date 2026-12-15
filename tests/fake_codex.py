"""Stands in for codex.exe so the tests can run Design Studio's Codex engine without the real Codex CLI.

`codex login status` says it is signed in. `codex exec ... -` reads its prompt from stdin and answers in `--json`'s
JSONL events (thread.started, item.started / item.completed, turn.completed). On the first turn of a message it reads
the request the studio wrote, adds a marker comment to the open page and replies; on the check turn it just replies.
A message saying CODEX FAILS ends the turn with turn.failed. Every call is logged to FAKE_CODEX_LOG if set.
"""
import json
import os
import re
import sys
from pathlib import Path

args = sys.argv[1:]
if args[:2] == ["login", "status"]:
    print("Logged in using ChatGPT")
    sys.exit(0)
if args[:1] == ["--version"]:
    print("codex-cli 0.0.0-stand-in")
    sys.exit(0)
if not args or args[0] != "exec":
    print("unexpected arguments: %s" % args, file=sys.stderr)
    sys.exit(2)
prompt = sys.stdin.read() if args[-1] == "-" else args[-1]
resume = args[-2] if "resume" in args else None   # `codex exec [options] resume [options] <id> -`
images = [args[i + 1] for i, a in enumerate(args) if a == "-i"]
log = os.environ.get("FAKE_CODEX_LOG")
if log:
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"args": args, "resume": resume, "images": images, "prompt": prompt[:3000],
                            "brief": "Your brief follows" in prompt, "cwd": os.getcwd()}) + "\n")


def say(ev):
    print(json.dumps(ev))
    sys.stdout.flush()


sid = resume or "fake-codex-thread-1"
say({"type": "thread.started", "thread_id": sid})
say({"type": "turn.started"})
m = re.search(r"Read (\.studio/requests/[0-9A-Za-z_-]+)\.md", prompt)
req_md = Path(m.group(1) + ".md").read_text(encoding="utf-8") if m else ""
if "CODEX FAILS" in req_md:
    say({"type": "error", "message": "stream error: retrying"})
    say({"type": "turn.failed", "error": {"message": "Codex could not reach the model"}})
    sys.exit(1)
if m:
    say({"type": "item.started", "item": {"id": "item_0", "type": "command_execution", "command": "Get-Content " + m.group(1) + ".md", "status": "in_progress"}})
    page = re.search(r"Open page: `([^`]+)`", req_md)
    if page:
        p = Path(page.group(1))
        s = p.read_text(encoding="utf-8")
        p.write_text(s.replace("</body>", "<!-- fake codex edit -->\n</body>", 1) if "</body>" in s else s + "\n<!-- fake codex edit -->\n",
                     encoding="utf-8", newline="")
        say({"type": "item.completed", "item": {"id": "item_1", "type": "file_change", "status": "completed",
                                                "changes": [{"path": str(p.resolve()), "kind": "update"}]}})
    reply = "Codex marked the page."
else:
    reply = "Codex checked the picture; it looks right."
say({"type": "item.completed", "item": {"id": "item_2", "type": "agent_message", "text": reply}})
say({"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 5}})
if "-o" in args:
    Path(args[args.index("-o") + 1]).write_text(reply, encoding="utf-8")
