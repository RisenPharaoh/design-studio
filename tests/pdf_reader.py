"""Just enough of a reader for the PDFs that Edge and Chrome make: the size of each sheet, the words on it, and how many gradients there are.

    read(data)  ->  {"pages": [{"px": (816, 1056), "words": "…", "curves": (200, 200), "fills": {"#ffcc00"}}, …], "shadings": 0, "curved_clips": 0}
    (curves: how wide and high all that is round on the sheet is together; fills: the colors that something is filled with)
"""
import re
import zlib


def objects(data):
    out = {}
    for m in re.finditer(rb"(\d+) 0 obj\b(.*?)\bendobj", data, re.S):
        body = m.group(2)
        s = re.search(rb"stream\r?\n(.*)\r?\nendstream", body, re.S)
        head = body[:s.start()] if s else body
        stream = None
        if s:
            stream = s.group(1)
            if b"/FlateDecode" in head:
                stream = zlib.decompressobj().decompress(stream)
        out[int(m.group(1))] = (head.decode("latin-1"), stream)
    return out


def cmap(text):
    m = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for a, b in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            m[int(a, 16)] = bytes.fromhex(b).decode("utf-16-be", "replace")
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        for a, b, c in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            for i, g in enumerate(range(int(a, 16), int(b, 16) + 1)):
                m[g] = chr(int(c, 16) + i)
    return m


def refs(head, key):
    m = re.search(r"/%s\s*<<(.*?)>>" % key, head, re.S)
    return {a: int(b) for a, b in re.findall(r"/(\w+)\s+(\d+)\s+0\s+R", m.group(1))} if m else {}


def words(objs, head, content, depth=0):
    res = head
    m = re.search(r"/Resources\s+(\d+)\s+0\s+R", head)
    if m:
        res = objs[int(m.group(1))][0]
    fonts = {}
    for name, n in refs(res, "Font").items():
        tu = re.search(r"/ToUnicode\s+(\d+)\s+0\s+R", objs[n][0])
        fonts[name] = cmap(objs[int(tu.group(1))][1].decode("latin-1")) if tu else {}
    xo = refs(res, "XObject")
    text, font = [], {}
    for m in re.finditer(r"/(\w+)\s+[\d.]+\s+Tf|<([0-9A-Fa-f]+)>\s*Tj|\[(.*?)\]\s*TJ|/(\w+)\s+Do|\bET\b", content, re.S):
        if m.group(1):
            font = fonts.get(m.group(1), {})
        elif m.group(2) or m.group(3) is not None:
            for h in ([m.group(2)] if m.group(2) else re.findall(r"<([0-9A-Fa-f]+)>", m.group(3))):
                text.append("".join(font.get(int(h[i:i + 4], 16), "?") for i in range(0, len(h), 4)))
        elif m.group(4) and depth < 4 and m.group(4) in xo and "/Form" in objs[xo[m.group(4)]][0]:
            h, s = objs[xo[m.group(4)]]
            text.append(words(objs, h, s.decode("latin-1"), depth + 1))
        elif m.group(0) == "ET":
            text.append(" ")
    return "".join(text)


def read(data):
    objs = objects(data)
    pages = []
    root = next(n for n, (h, s) in objs.items() if re.search(r"/Type\s*/Pages\b", h) and "/Parent" not in h)

    def walk(n):
        h = objs[n][0]
        if re.search(r"/Type\s*/Pages\b", h):
            for k in re.findall(r"(\d+)\s+0\s+R", re.search(r"/Kids\s*\[(.*?)\]", h, re.S).group(1)):
                walk(int(k))
        else:
            box = [float(x) for x in re.search(r"/MediaBox\s*\[(.*?)\]", h, re.S).group(1).split()]
            cont = "".join(objs[int(k)][1].decode("latin-1") for k in re.findall(r"(\d+)\s+0\s+R", re.search(r"/Contents\s*(\[[^\]]*\]|\d+\s+0\s+R)", h).group(1)))
            at = [float(x) for six in re.findall(r"([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+) ([-\d.]+) c\b", cont) for x in six]
            fills = {"#" + "".join("%02x" % round(float(x) * 255) for x in rgb) for rgb in re.findall(r"([\d.]+) ([\d.]+) ([\d.]+) rg\b", cont)}
            pages.append({"fills": fills, "curves": (round(max(at[::2]) - min(at[::2])), round(max(at[1::2]) - min(at[1::2]))) if at else None, "px": (round(box[2] * 4 / 3), round(box[3] * 4 / 3)), "in": (round(box[2] / 72, 2), round(box[3] / 72, 2)), "words": re.sub(r"\s+", " ", words(objs, h, cont)).strip()})
    walk(root)
    everything = "\n".join(h for h, s in objs.values())
    streams = "\n".join(s.decode("latin-1") for h, s in objs.values() if s and len(s) < 2000000)
    return {"pages": pages, "shadings": len(re.findall(r"/ShadingType", everything)), "curved_clips": len(re.findall(r" c\n(?:[^\n]*\n){0,4}?h?\s*W\*? n", streams))}
