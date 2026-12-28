"""How Design Studio reads and writes the text files of a project (pages, style sheets, scripts, notes) without changing a
letter that nobody meant to change.

One rule finds the encoding a file is in. Every place that reads or writes a project's text follows it:

  1. A byte order mark at the start of the file says it: UTF-8, or UTF-16 (little or big endian).
  2. Else UTF-8, if the bytes are valid UTF-8 and hold a letter beyond plain English. Claude Design writes UTF-8, and it is
     what Claude Code, Codex and a browser that is handed the page by the studio expect. Only a file that is not plain
     English can tell, so a stale line in it that names another encoding does not decide.
  3. Else the encoding the file names itself (<meta charset> in a page, encoding= in an XML or SVG file, @charset in a
     style sheet), if the bytes fit it exactly.
  4. Else UTF-8, if the bytes are valid UTF-8 (a page in plain English).
  5. Else UTF-8 with a few letters of another encoding in it, if the file says it is UTF-8 or if most of its letters are.
     Such a letter (a lone byte that is not UTF-8) is taken for the one it is in windows-1252, where most of them come from.
     The page is shown with these letters too, and a change writes the whole file as UTF-8 and tells the person.
  6. Else windows-1252 (what Notepad calls "ANSI").

The editor, the AI and the browser are given plain text with "\\n" for every line end. A change is written back in the
file's own encoding, with its own byte order mark and line ends (a file that mixes the two kinds of line end is written with
the one it uses most). A letter the file's encoding has no place for, a check mark in a windows-1252 page, is neither dropped
nor turned into a "?": the file is written as UTF-8 instead, the line in it that names the encoding is changed to say so, and
the person is told. Undo brings the old file back. Standard library only."""
import codecs
import json
import re
import time
from collections import namedtuple

# How the bytes of a file become letters, and back: its byte order mark, its codec, the name a browser knows the encoding by,
# the line end it uses most, and how many letters of another encoding are in it (rule 5).
Layout = namedtuple("Layout", "bom codec label newline strays", defaults=(0,))
_MARKS = ((b"\xef\xbb\xbf", "utf-8", "utf-8"), (b"\xff\xfe", "utf-16-le", "utf-16le"), (b"\xfe\xff", "utf-16-be", "utf-16be"))
# What a file may call its encoding, in its first bytes: a page, an XML or SVG file, a style sheet
_NAMES = (re.compile(rb"""<meta\b[^>]*?\bcharset\s*=\s*["']?\s*([\w.:-]+)""", re.I),
          re.compile(rb"""\A\s*<\?xml\b[^>]*?\bencoding\s*=\s*["']([\w.:-]+)""", re.I),
          re.compile(rb"""\A@charset\s+["']([\w.:-]+)["']""", re.I))
# A browser reads some names as a bigger encoding that has the same letters and more
_AS_A_BROWSER = {"ascii": "cp1252", "iso8859-1": "cp1252", "iso8859-9": "cp1254", "iso8859-11": "cp874", "tis-620": "cp874", "gb2312": "gb18030",
                 "gbk": "gb18030", "shift_jis": "cp932", "euc_kr": "cp949", "big5": "big5hkscs"}
# The encodings of the web that a page may name and Python has under another name. Others are not taken from a file's word.
_KNOWN = re.compile(r"utf-8|cp125\d|cp874|cp866|iso8859-\d+|koi8-[ru]|mac[-_]\w+|big5(?:hkscs)?|gb2312|gbk|gb18030|euc[-_]jp|euc[-_]kr|"
                    r"shift_jis|cp932|cp949|cp950|tis-620")



def _unused(e):
    """windows-1252 gives five bytes no letter. A browser keeps them as they are, and so does this."""
    part = e.object[e.start:e.end]
    if isinstance(e, UnicodeDecodeError):
        return part.decode("latin-1"), e.end
    if set(part) <= set("\x81\x8d\x8f\x90\x9d"):
        return part.encode("latin-1"), e.end
    raise e


def _stray(e):
    """A lone byte that is not UTF-8 as the letter it is in windows-1252 (rule 5). What follows it is looked at afresh."""
    return e.object[e.start:e.start + 1].decode("cp1252", "studio-unused"), e.start + 1


codecs.register_error("studio-unused", _unused)
codecs.register_error("studio-stray", _stray)


def _errors(codec):
    return "studio-unused" if codec == "cp1252" else "strict"


def _newline(raw):
    crlf = raw.count("\r\n")
    lf, cr = raw.count("\n") - crlf, raw.count("\r") - crlf
    if crlf and crlf >= lf and crlf >= cr:
        return "\r\n"
    return "\r" if cr > lf else "\n"


def lf(text):
    """Text with "\\n" for every line end."""
    return text.replace("\r\n", "\n").replace("\r", "\n") if "\r" in text else text


def _codec(label):
    """The codec for the name a file gives its encoding, as a browser takes it, or None."""
    try:
        codec = codecs.lookup(label.decode("ascii").lower()).name
    except (LookupError, UnicodeDecodeError):
        return None
    codec = _AS_A_BROWSER.get(codec, codec)
    return codec if _KNOWN.fullmatch(codec) else None


def _fits(data, codec):
    """The text of the bytes in `codec` if they fit it exactly, else None."""
    try:
        raw = data.decode(codec, _errors(codec))
        # some encodings write one letter in more than one way: a file that would not come back as it was does not fit
        return raw if raw.encode(codec, _errors(codec)) == data else None
    except UnicodeError:
        return None


def _mix(data):
    """(how many letters beyond plain English are in UTF-8, how many bytes are not), for rule 5. Python's own decoder counts them,
    since a big file has millions."""
    text = data.decode("utf-8", "replace")
    broken = text.count("\ufffd") - data.count("\ufffd".encode("utf-8"))   # each one shows as this sign, three bytes long; the others are in the file
    return len(text) - len(text.encode("ascii", "ignore")) - broken, len(data) - len(text.encode("utf-8")) + 3 * broken


def sniff(data):
    """(text with the file's own line ends, its Layout) for the bytes of a file, by the rule at the top of this file."""
    says = None
    for mark, codec, label in _MARKS:
        if data.startswith(mark):
            says = codec
            try:
                raw = data[len(mark):].decode(codec)
                return raw, Layout(mark, codec, label, _newline(raw))
            except UnicodeDecodeError:
                break   # not all of it is what its first bytes say: read it as it comes
    try:
        raw = data.decode("utf-8")
    except UnicodeDecodeError:
        raw = None
    if raw is None or data.isascii():
        for rx in _NAMES:
            m = rx.search(data[:4096])
            codec = m and _codec(m.group(1))
            if codec == "utf-8":
                says = says or codec
            named = _fits(data, codec) if codec and codec != "utf-8" else None
            if named is not None:
                label = "windows-1252" if codec == "cp1252" else m.group(1).decode("ascii").lower()
                return named, Layout(b"", codec, label, _newline(named))
    if raw is not None:
        return raw, Layout(b"", "utf-8", "utf-8", _newline(raw))
    letters, strays = _mix(data)
    if says == "utf-8" or letters > strays:
        mark = _MARKS[0][0] if data.startswith(_MARKS[0][0]) else b""
        raw = data[len(mark):].decode("utf-8", "studio-stray")
        return raw, Layout(mark, "utf-8", "utf-8", _newline(raw), strays)
    raw = data.decode("cp1252", "studio-unused")
    return raw, Layout(b"", "cp1252", "windows-1252", _newline(raw))


def decode(data):
    """(text with "\\n" line ends, Layout) for the bytes of a file: what the editor, the AI and the browser are given."""
    raw, layout = sniff(data)
    return lf(raw), layout


def read(path):
    """The text of a file, in the form the editor works on."""
    return decode(path.read_bytes())[0]


def put(raw, layout):
    """Text with the file's own line ends (what sniff gives) as the bytes of the file. UnicodeEncodeError if the encoding cannot hold it."""
    return layout.bom + raw.encode(layout.codec, _errors(layout.codec))


def encode(text, layout):
    """Text of the editor's form as the bytes of the file it came from. UnicodeEncodeError if the encoding cannot hold it."""
    text = lf(text)
    return put(text.replace("\n", layout.newline) if layout.newline != "\n" else text, layout)


_DECLARED = (re.compile(r"""(<meta\b[^>]*?\bcharset\s*=\s*["']?\s*)([\w.:-]+)""", re.I),
             re.compile(r"""(\A\s*<\?xml\b[^>]*?\bencoding\s*=\s*["'])([\w.:-]+)""", re.I),
             re.compile(r"""(\A@charset\s+["'])([\w.:-]+)""", re.I))


def declare(text, label="utf-8"):
    """The text with the encoding it names itself (see rule 3) changed to `label`. A text that names none, or already names
    that one, is as it was."""
    head, rest = text[:4096], text[4096:]
    for rx in _DECLARED:
        head = rx.sub(lambda m: m.group(0) if m.group(2).lower().replace("-", "") == label.replace("-", "") else m.group(1) + label, head, count=1)
    return head + rest


def _shown(c):
    return '"%s"' % c if c.isprintable() and not c.isspace() else "U+%04X" % ord(c)


def to_bytes(text, old=None, name=""):
    """(the bytes to write, what the person is to be told or "") for text of the editor's form that replaces the file
    whose bytes are `old`: in the file's own encoding, with its byte order mark and line ends. No `old` (a new file): UTF-8,
    as it is. When the file's encoding has no place for a letter of the text, the file is written as UTF-8 and told so."""
    if old is None:
        return text.encode("utf-8"), ""
    layout, name = sniff(old)[1], name or "This file"
    if layout.codec == "utf-8" and old.isascii() and not text.isascii():
        text = declare(text)   # in plain English it could name an encoding this module does not know (iso-2022-jp); with other letters it is UTF-8
    try:
        made = encode(text, layout)
        if layout.codec.startswith("utf") or decode(made)[0] == lf(text):
            n = layout.strays
            told = ("%s should be UTF-8, but %s in it %s not. The studio read %s (windows-1252) and saved the whole file as UTF-8. If %s wrong, Undo "
                    "brings the old file back.")
            one, more = ("1 letter", "was", "it as a Western European one", "it looks"), ("%d letters" % n, "were", "them as Western European ones", "they look")
            return made, told % ((name,) + (one if n == 1 else more)) if n else ""
        why = "where its new letters would be read as others"
    except UnicodeEncodeError:
        if layout.codec.startswith("utf"):
            raise   # a half of a pair of letters that nothing can write
        missing = []
        for c in dict.fromkeys(text):
            try:
                c.encode(layout.codec, _errors(layout.codec))
            except UnicodeEncodeError:
                missing.append(c)
        why = "which has no place for " + ", ".join(_shown(c) for c in missing[:5]) + (" and %d more" % (len(missing) - 5) if len(missing) > 5 else "")
    said = declare(text)
    told = "%s was saved in %s, %s. So that no letter is lost, it is now saved as UTF-8%s. Undo brings the old file back." % (
        name, layout.label, why, " (the line in it that names the encoding says so too)" if said != text else "")
    return encode(said, layout._replace(bom=b"", codec="utf-8", label="utf-8")), told


def served(ctype, body):
    """(the Content-Type to send a text file with, the bytes to send). The studio says charset=utf-8, as it always did, unless the
    file is in another encoding and carries no byte order mark: then that one, so a browser shows the letters that are in the
    file. A file by rule 5 is sent with all its letters in UTF-8, so that a page is shown as the editor has it."""
    if "charset=utf-8" not in ctype or body.startswith((b"\xff\xfe", b"\xfe\xff")):
        return ctype, body
    try:
        body.decode("utf-8")
        return ctype, body
    except UnicodeDecodeError:
        layout = sniff(body)[1]
    return (ctype, body.decode("utf-8", "studio-stray").encode("utf-8")) if layout.strays else (ctype.replace("charset=utf-8", "charset=" + layout.label), body)


def read_json(path):
    """One of the studio's own records (a chat's messages, comments, a history). Windows does not let a file be read for a moment
    while another thread puts a new one in its place. That is waited for, so a record is never taken for one that is missing."""
    for i in range(20):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except PermissionError:
            if i == 19:
                raise
            time.sleep(0.05)
