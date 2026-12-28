"""Runs a file of tests for the workflow and says in short what came of it, as notes on the run's page: each test that failed with the
end of what it said. Anybody can read those. GitHub shows the whole log only to people who are signed in.

    python -B .github/in_short.py tests/test_public.py
"""
import os
import re
import subprocess
import sys
import threading

LINE = re.compile(r"(?m)^={70}\n")   # what unittest draws over each test that failed
MINUTES = float(os.environ.get("MINUTES") or 25)   # tests that hang are ended here: when GitHub ends the run, nobody sees where it stood


def note(kind, title, text):
    """One of GitHub's workflow commands: https://docs.github.com/actions/reference/workflow-commands-for-github-actions"""
    text = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    title = title.replace("%", "%25").replace(":", "%3A").replace(",", "%2C").replace("\n", " ")
    print("::%s title=%s::%s" % (kind, title, text), flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    what, said = " ".join(sys.argv[1:]), []
    tests = subprocess.Popen([sys.executable, "-B"] + sys.argv[1:], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                             errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    ended = threading.Event()
    late = threading.Timer(60 * MINUTES, lambda: (ended.set(), tests.kill()))
    late.start()
    for line in tests.stdout:
        print(line, end="", flush=True)
        said.append(line)
    late.cancel()
    code, said = tests.wait(), "".join(said)
    if ended.is_set():
        said += "\n(It was ended after %g minutes.)" % MINUTES
        print(flush=True)   # a note begins on a line of its own
    failed = [part.split("\n" + "-" * 70 + "\nRan ")[0].strip() for part in LINE.split(said)[1:]]
    ran = re.findall(r"(?m)^Ran .*|^OK.*|^FAILED .*", said)
    if not code:
        note("notice", what, " ".join(ran) or "passed")
        return 0
    for part in failed[:9]:   # GitHub shows ten errors of a step
        note("error", part.split("\n")[0], part[-3000:])
    if not failed or len(failed) > 9:
        note("error", what, "\n".join(part.split("\n")[0] for part in failed[9:]) or "It ended with code %s:\n%s" % (code, said[-3000:]))
    return code


if __name__ == "__main__":
    sys.exit(main())
