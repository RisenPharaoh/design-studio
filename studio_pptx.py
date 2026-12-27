"""Write a PowerPoint file (.pptx) with one picture per slide, using only the standard library.

Each page of a document is rendered to PNG by studio_render and placed full-bleed on its own
slide. The slide size follows the first page at 72 px per inch (a Letter page makes an
8.5 × 11 in slide; a 1920 × 1080 page a 26.7 × 15 in slide). Other pages are fitted inside.
"""
import struct
import time
import zipfile
from xml.sax.saxutils import escape

EMU_PER_PX = 12700  # 914400 EMU per inch ÷ 72 px per inch

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
GRP = ('<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
       '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/>'
       '<a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
R_SLIDE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
R_LAYOUT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout"
R_MASTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster"
R_THEME = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme"
R_IMAGE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"

THEME = HEAD + '''<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Design Studio"><a:themeElements>
<a:clrScheme name="Design Studio"><a:dk1><a:srgbClr val="404041"/></a:dk1><a:lt1><a:srgbClr val="FFFFFF"/></a:lt1><a:dk2><a:srgbClr val="808284"/></a:dk2><a:lt2><a:srgbClr val="E3DCCD"/></a:lt2>
<a:accent1><a:srgbClr val="007CC1"/></a:accent1><a:accent2><a:srgbClr val="E5B368"/></a:accent2><a:accent3><a:srgbClr val="E3DCCD"/></a:accent3><a:accent4><a:srgbClr val="808284"/></a:accent4><a:accent5><a:srgbClr val="404041"/></a:accent5><a:accent6><a:srgbClr val="007CC1"/></a:accent6>
<a:hlink><a:srgbClr val="007CC1"/></a:hlink><a:folHlink><a:srgbClr val="808284"/></a:folHlink></a:clrScheme>
<a:fontScheme name="Design Studio"><a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont><a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>
<a:fmtScheme name="Design Studio"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>
<a:lnStyleLst><a:ln w="6350"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="12700"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="19050"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>
<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>
<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme>
</a:themeElements><a:objectDefaults/><a:extraClrSchemeLst/></a:theme>'''


def _png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def _rels(items):
    body = "".join('<Relationship Id="%s" Type="%s" Target="%s"/>' % (rid, typ, escape(target)) for rid, typ, target in items)
    return HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + body + "</Relationships>"


R_NOTES = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
R_NOTES_MASTER = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster"
R_SLIDE_BACK = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
# the notes page (portrait 7.5 x 10 in): the slide picture on top, the speaker notes below
NOTES_BODY_XFRM = '<a:xfrm><a:off x="685800" y="4400550"/><a:ext cx="5486400" cy="3600450"/></a:xfrm>'
NOTES_IMG_XFRM = '<a:xfrm><a:off x="685800" y="685800"/><a:ext cx="5486400" cy="3086100"/></a:xfrm>'


def _rgb(css):
    """'rgb(r, g, b)' / 'rgba(r, g, b, a)' -> ('RRGGBB', alpha 0..1)."""
    import re
    m = re.match(r"rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:\s*[,/]\s*([\d.]+%?))?", css or "")
    if not m:
        return "000000", 1.0
    a = m.group(4)
    alpha = 1.0 if a is None else (float(a[:-1]) / 100 if a.endswith("%") else float(a))
    return "%02X%02X%02X" % tuple(int(round(float(m.group(i)))) for i in (1, 2, 3)), alpha


def _text_shape(sid, t, X, Y, k):
    """One text block as a PowerPoint text box. X(px), Y(px) map page px to EMU; k is EMU per page px."""
    pt = k / 12700.0   # points per page px
    ind = int(t.get("indent", 0) * k) if t.get("bullet") else 0
    x, y = X(t["x"]) - (0 if t.get("rtl") else ind), Y(t["y"])   # room for the mark of a list
    cx, cy = max(12700, int(t["w"] * k) + ind), max(12700, int(t["h"] * k))
    algn = t.get("align", "l")
    lh = int(round(t.get("lineHeight", 0) * pt * 100))
    ppr = '<a:pPr algn="%s"%s%s>' % (algn, ' marL="%d" indent="-%d"' % (ind, ind) if ind else "", ' rtl="1"' if t.get("rtl") else "")
    ppr += ('<a:lnSpc><a:spcPts val="%d"/></a:lnSpc>' % lh if lh > 0 else "")
    if t.get("bullet") == "disc":
        ppr += '<a:buClr><a:srgbClr val="%s"/></a:buClr><a:buFont typeface="Arial"/><a:buChar char="%s"/>' % (_rgb(t.get("signColor"))[0], "".join("&#%d;" % ord(c) for c in t.get("sign") or "\u2022"))
    else:
        ppr += "<a:buNone/>"
    ppr += "</a:pPr>"
    runs = []
    if t.get("bullet") == "decimal" and t.get("num"):
        first = next((r for r in t["runs"] if not r.get("br")), None)
        if first:
            runs.append(dict(first, text="%d. " % t["num"]))
    runs += t["runs"]
    body = []
    for r in runs:
        if r.get("br"):
            body.append("<a:br><a:rPr lang=\"en-US\"/></a:br>")
            continue
        col, alpha = _rgb(r.get("color"))
        alpha = max(0.0, min(1.0, alpha * float(r.get("opacity", 1))))
        attrs = 'lang="en-US" sz="%d" b="%d" i="%d" dirty="0"' % (max(100, int(round(r.get("size", 16) * pt * 100))), 1 if r.get("weight", 400) >= 600 else 0, 1 if r.get("italic") else 0)
        if r.get("spacing"):
            attrs += ' spc="%d"' % int(round(r["spacing"] * pt * 100))
        if r.get("caps"):
            attrs += ' cap="all"'
        if r.get("underline"):
            attrs += ' u="sng"'
        if r.get("strike"):
            attrs += ' strike="sngStrike"'
        if r.get("valign") in ("super", "sub"):
            attrs += ' baseline="%d"' % (30000 if r["valign"] == "super" else -25000)
        face = escape(r.get("font") or "Calibri", {'"': "&quot;"})
        body.append('<a:r><a:rPr %s><a:solidFill><a:srgbClr val="%s"><a:alpha val="%d"/></a:srgbClr></a:solidFill>'
                    '<a:latin typeface="%s"/><a:cs typeface="%s"/></a:rPr><a:t>%s</a:t></a:r>'
                    % (attrs, col, int(alpha * 100000), face, face, escape(r.get("text", ""))))
    wrap = "none" if t.get("single") else "square"
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="Text %d"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
            '<p:txBody><a:bodyPr wrap="%s" lIns="0" tIns="0" rIns="0" bIns="0" rtlCol="0" anchor="t"><a:noAutofit/></a:bodyPr><a:lstStyle/>'
            '<a:p>%s%s</a:p></p:txBody></p:sp>') % (sid, sid, x, y, cx, cy, wrap, ppr, "".join(body))


def _image_shape(sid, im, rid, X, Y, k):
    """A plain image as a picture, cropped as the page showed it (object-fit cover)."""
    x, y, cx, cy = X(im["x"]), Y(im["y"]), max(12700, int(im["w"] * k)), max(12700, int(im["h"] * k))
    crop = ""
    nw, nh = float(im.get("nw") or 0), float(im.get("nh") or 0)
    if im.get("fit") == "cover" and nw and nh and im["w"] and im["h"]:
        box, nat = im["w"] / float(im["h"]), nw / nh
        if nat > box + 1e-3:   # wider than its box: crop the sides
            cut = (1 - box / nat) / 2
            crop = '<a:srcRect l="%d" r="%d"/>' % (cut * 100000, cut * 100000)
        elif nat < box - 1e-3:
            cut = (1 - nat / box) / 2
            crop = '<a:srcRect t="%d" b="%d"/>' % (cut * 100000, cut * 100000)
    alpha = float(im.get("opacity", 1))
    blip = '<a:blip r:embed="%s">%s</a:blip>' % (rid, '<a:alphaModFix amt="%d"/>' % int(alpha * 100000) if alpha < 0.999 else "")
    return ('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="Picture %d"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
            '<p:blipFill>%s%s<a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            % (sid, sid, blip, crop, x, y, cx, cy))


def _img_ext(data):
    return "png" if data[:4] == b"\x89PNG" else "gif" if data[:4] == b"GIF8" else "jpeg"


def _notes_paragraphs(text):
    out = []
    for line in (text or "").replace("\r\n", "\n").split("\n"):
        out.append('<a:p><a:r><a:rPr lang="en-US" dirty="0"/><a:t>%s</a:t></a:r></a:p>' % escape(line) if line.strip() else '<a:p><a:endParaRPr lang="en-US"/></a:p>')
    return "".join(out) or '<a:p><a:endParaRPr lang="en-US"/></a:p>'


def build_pptx(pages, out_path, title="Design Studio export", notes=None, overlays=None):
    """pages: [(png_path, page_width_px, page_height_px)]; notes: speaker notes per page (or None); overlays: per page
    {"texts": [...], "images": [{..., "data": bytes}]} to lay over the page's picture as editable PowerPoint text
    boxes and pictures (studio_render.pptx_capture). Writes out_path."""
    if not pages:
        raise ValueError("no pages")
    pw0, ph0 = pages[0][1], pages[0][2]
    emu = EMU_PER_PX
    if pw0 >= 1280 and abs(pw0 / float(ph0) - 16 / 9.0) < 0.01:
        emu = 12192000.0 / pw0   # a 16:9 deck or screen: PowerPoint's own 13.33 x 7.5 in slide
    elif pw0 in (816, 1056) and (ph0 in (816, 1056) or ph0 % 1056 == 0):
        emu = 9525.0             # a Letter page drawn at 96 px per inch (816 x 1056): still an 8.5 x 11 in slide
    sw, sh = int(pw0 * emu), int(ph0 * emu)
    sw, sh = max(914400, min(sw, 51206400)), max(914400, min(sh, 51206400))  # PowerPoint allows 1–56 in
    n = len(pages)
    notes = list(notes or [])[:n]
    has_notes = any((t or "").strip() for t in notes)
    notes += [""] * (n - len(notes))
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        ct = [
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
            '<Default Extension="xml" ContentType="application/xml"/>',
            '<Default Extension="png" ContentType="image/png"/>',
            '<Default Extension="jpeg" ContentType="image/jpeg"/>',
            '<Default Extension="gif" ContentType="image/gif"/>',
            '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
            '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
            '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
            '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
            '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
            '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
        ] + ['<Override PartName="/ppt/slides/slide%d.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' % i
             for i in range(1, n + 1)]
        if has_notes:
            ct += ['<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>',
                   '<Override PartName="/ppt/theme/theme2.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>']
            ct += ['<Override PartName="/ppt/notesSlides/notesSlide%d.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>' % i
                   for i in range(1, n + 1)]
        z.writestr("[Content_Types].xml", HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' + "".join(ct) + "</Types>")
        z.writestr("_rels/.rels", _rels([
            ("rId1", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument", "ppt/presentation.xml"),
            ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", "docProps/core.xml"),
            ("rId3", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties", "docProps/app.xml"),
        ]))
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        z.writestr("docProps/core.xml", HEAD + (
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<dc:title>%s</dc:title><dc:creator>Design Studio</dc:creator>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">%s</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">%s</dcterms:modified>'
            '</cp:coreProperties>') % (escape(title), now, now))
        z.writestr("docProps/app.xml", HEAD + (
            '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
            'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
            '<Application>Design Studio</Application><Slides>%d</Slides></Properties>') % n)
        notes_master_ref = '<p:notesMasterIdLst><p:notesMasterId r:id="rId%d"/></p:notesMasterIdLst>' % (n + 3) if has_notes else ""
        z.writestr("ppt/presentation.xml", HEAD + (
            '<p:presentation %s saveSubsetFonts="1"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>%s'
            '<p:sldIdLst>%s</p:sldIdLst><p:sldSz cx="%d" cy="%d"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
            % (NS, notes_master_ref, "".join('<p:sldId id="%d" r:id="rId%d"/>' % (255 + i, i + 1) for i in range(1, n + 1)), sw, sh))
        z.writestr("ppt/_rels/presentation.xml.rels", _rels(
            [("rId1", R_MASTER, "slideMasters/slideMaster1.xml")]
            + [("rId%d" % (i + 1), R_SLIDE, "slides/slide%d.xml" % i) for i in range(1, n + 1)]
            + [("rId%d" % (n + 2), R_THEME, "theme/theme1.xml")]
            + ([("rId%d" % (n + 3), R_NOTES_MASTER, "notesMasters/notesMaster1.xml")] if has_notes else [])))
        if has_notes:
            # the notes master: a slide picture placeholder and the notes body, on a 7.5 x 10 in page
            z.writestr("ppt/notesMasters/notesMaster1.xml", HEAD + (
                '<p:notesMaster %s><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg><p:spTree>%s'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr>'
                '<p:nvPr><p:ph type="sldImg" idx="2"/></p:nvPr></p:nvSpPr><p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>'
                '<a:ln w="12700"><a:solidFill><a:prstClr val="black"/></a:solidFill></a:ln></p:spPr></p:sp>'
                '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                '<p:nvPr><p:ph type="body" sz="quarter" idx="3"/></p:nvPr></p:nvSpPr><p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
                '<p:txBody><a:bodyPr vert="horz" lIns="91440" tIns="45720" rIns="91440" bIns="45720" rtlCol="0"/><a:lstStyle/>'
                '<a:p><a:pPr lvl="0"/><a:r><a:rPr lang="en-US"/><a:t>Notes</a:t></a:r></a:p></p:txBody></p:sp>'
                '</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" '
                'accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
                '<p:notesStyle><a:lvl1pPr marL="0" algn="l" defTabSz="914400" rtl="0" eaLnBrk="1" latinLnBrk="0" hangingPunct="1">'
                '<a:defRPr sz="1200" kern="1200"><a:solidFill><a:schemeClr val="tx1"/></a:solidFill><a:latin typeface="+mn-lt"/><a:ea typeface="+mn-ea"/>'
                '<a:cs typeface="+mn-cs"/></a:defRPr></a:lvl1pPr></p:notesStyle></p:notesMaster>') % (NS, GRP, NOTES_IMG_XFRM, NOTES_BODY_XFRM))
            z.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels", _rels([("rId1", R_THEME, "../theme/theme2.xml")]))
            z.writestr("ppt/theme/theme2.xml", THEME)
        z.writestr("ppt/slideMasters/slideMaster1.xml", HEAD + (
            '<p:sldMaster %s><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg><p:spTree>%s</p:spTree></p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" '
            'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>') % (NS, GRP))
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", _rels([
            ("rId1", R_LAYOUT, "../slideLayouts/slideLayout1.xml"), ("rId2", R_THEME, "../theme/theme1.xml")]))
        z.writestr("ppt/slideLayouts/slideLayout1.xml", HEAD + (
            '<p:sldLayout %s type="blank" preserve="1"><p:cSld name="Blank"><p:spTree>%s</p:spTree></p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>') % (NS, GRP))
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", _rels([("rId1", R_MASTER, "../slideMasters/slideMaster1.xml")]))
        z.writestr("ppt/theme/theme1.xml", THEME)
        for i, (png, pw, ph) in enumerate(pages, 1):
            # fit the page inside the slide, centred
            s = min(sw / float(pw * emu), sh / float(ph * emu))
            cx, cy = int(pw * emu * s), int(ph * emu * s)
            x, y = (sw - cx) // 2, (sh - cy) // 2
            k = emu * s   # EMU per page px on this slide
            extra_rels, extra_xml, sid = [], [], 3
            over = (overlays[i - 1] if overlays and i - 1 < len(overlays) else None) or {}
            for j, im in enumerate(over.get("images") or [], 1):
                name = "img%d_%d.%s" % (i, j, _img_ext(im["data"]))
                rid = "rId%d" % (10 + j)
                z.writestr("ppt/media/" + name, im["data"])
                extra_rels.append((rid, R_IMAGE, "../media/" + name))
                extra_xml.append(_image_shape(sid, im, rid, lambda v: x + int(v * k), lambda v: y + int(v * k), k))
                sid += 1
            for t in over.get("texts") or []:
                if not t.get("runs"):
                    continue
                extra_xml.append(_text_shape(sid, t, lambda v: x + int(v * k), lambda v: y + int(v * k), k))
                sid += 1
            z.writestr("ppt/slides/slide%d.xml" % i, HEAD + (
                '<p:sld %s><p:cSld><p:spTree>%s<p:pic><p:nvPicPr><p:cNvPr id="2" name="Page %d"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                '<p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                '<p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
                '%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>') % (NS, GRP, i, x, y, cx, cy, "".join(extra_xml)))
            z.writestr("ppt/slides/_rels/slide%d.xml.rels" % i, _rels([
                ("rId1", R_LAYOUT, "../slideLayouts/slideLayout1.xml"), ("rId2", R_IMAGE, "../media/image%d.png" % i)]
                + ([("rId3", R_NOTES, "../notesSlides/notesSlide%d.xml" % i)] if has_notes else []) + extra_rels))
            z.write(png, "ppt/media/image%d.png" % i)
            if has_notes:
                z.writestr("ppt/notesSlides/notesSlide%d.xml" % i, HEAD + (
                    '<p:notes %s><p:cSld><p:spTree>%s'
                    '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr>'
                    '<p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr><p:spPr/></p:sp>'
                    '<p:sp><p:nvSpPr><p:cNvPr id="3" name="Notes Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>'
                    '<p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/>'
                    '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
                    '</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>') % (NS, GRP, _notes_paragraphs(notes[i - 1])))
                z.writestr("ppt/notesSlides/_rels/notesSlide%d.xml.rels" % i, _rels([
                    ("rId1", R_NOTES_MASTER, "../notesMasters/notesMaster1.xml"), ("rId2", R_SLIDE_BACK, "../slides/slide%d.xml" % i)]))
    return out_path
