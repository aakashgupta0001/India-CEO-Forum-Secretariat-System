"""Word and PowerPoint files written directly, with no extra libraries.

Input is a list of blocks: ("h1"|"h2"|"p"|"bullet", text) or ("table", [[cell, ...], ...]).
"""
import io
import posixpath
import re
import struct
import zipfile
from copy import copy
from xml.sax.saxutils import escape

from openpyxl import load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from .services import safe_cell

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
CT = "application/vnd.openxmlformats-officedocument."


def clean(text):
    return escape(ILLEGAL_CHARACTERS_RE.sub("", str(text)))


def relationships(pairs):
    body = "".join(f'<Relationship Id="rId{i}" Type="{R}/{kind}" Target="{target}"/>'
                   for i, (kind, target) in enumerate(pairs, 1))
    return f'{HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>'


def content_types(overrides):
    body = "".join(f'<Override PartName="{name}" ContentType="{CT}{kind}"/>' for name, kind in overrides)
    return (f'{HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            f'<Default Extension="xml" ContentType="application/xml"/>{body}</Types>')


# ---- Word -----------------------------------------------------------------------

def paragraph(text, style=None):
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f'<w:p>{props}<w:r><w:t xml:space="preserve">{clean(text)}</w:t></w:r></w:p>'


def word_table(rows):
    width = max(len(r) for r in rows)
    border = "".join(f'<w:{s} w:val="single" w:sz="4" w:color="999999"/>'
                     for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    out = [f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{border}</w:tblBorders></w:tblPr>'
           f'<w:tblGrid>{"<w:gridCol/>" * width}</w:tblGrid>']
    for number, row in enumerate(rows):
        out.append("<w:tr>")
        for cell in list(row) + [""] * (width - len(row)):
            bold = "<w:rPr><w:b/></w:rPr>" if number == 0 else ""
            out.append(f'<w:tc><w:p><w:r>{bold}<w:t xml:space="preserve">{clean(cell)}</w:t></w:r></w:p></w:tc>')
        out.append("</w:tr>")
    out.append("</w:tbl><w:p/>")
    return "".join(out)


PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
TURNS = {3: 10800000, 6: 5400000, 8: 16200000}  # EXIF orientation -> rotation


def picture(value):
    """Reads a photograph and its size. None if it cannot be embedded."""
    try:
        data = open(value["path"], "rb").read()
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            kind, (width, height), turn = "png", struct.unpack(">II", data[16:24]), 1
        elif data[:6] in (b"GIF87a", b"GIF89a"):
            kind, (width, height), turn = "gif", struct.unpack("<HH", data[6:10]), 1
        elif data[:2] == b"\xff\xd8":
            kind, width, height, turn, at = "jpeg", 0, 0, 1, 2
            while at + 9 < len(data) and data[at] == 0xFF:
                marker, size = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
                if marker == 0xE1 and data[at + 4:at + 10] == b"Exif\0\0":
                    turn = orientation(data[at + 10:at + 2 + size])
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    height, width = struct.unpack(">HH", data[at + 5:at + 9])
                    break
                at += 2 + size
        else:
            return None
    except (OSError, struct.error, IndexError):
        return None
    if not width or not height:
        return None
    return {"data": data, "kind": kind, "width": width, "height": height, "turn": turn,
            "caption": value["caption"]}


def orientation(tiff):
    order = "<" if tiff[:2] == b"II" else ">"
    start = struct.unpack(order + "I", tiff[4:8])[0]
    for n in range(struct.unpack(order + "H", tiff[start:start + 2])[0]):
        entry = tiff[start + 2 + 12 * n:start + 14 + 12 * n]
        if struct.unpack(order + "H", entry[:2])[0] == 0x0112:
            return struct.unpack(order + "H", entry[8:10])[0]
    return 1


def fit(pic, max_width, max_height):
    """Size of the stored image (before rotation) so that what is seen fits the box."""
    sideways = pic["turn"] in (6, 8)
    seen = (pic["height"], pic["width"]) if sideways else (pic["width"], pic["height"])
    scale = min(max_width / seen[0], max_height / seen[1])
    return int(pic["width"] * scale), int(pic["height"] * scale)


def word_picture(number, pic):
    cx, cy = fit(pic, 5486400, 3657600)
    turn = TURNS.get(pic["turn"], 0)
    # for a quarter turn the layout box is padded so the turned picture does not overlap the text
    side, top = (max((cy - cx) // 2, 0), max((cx - cy) // 2, 0)) if pic["turn"] in (6, 8) else (0, 0)
    name = f'id="{1000 + number}" name="Photo {number}"'
    return (f'<w:p><w:r><w:drawing><wp:inline xmlns:wp="{WP}"><wp:extent cx="{cx}" cy="{cy}"/>'
            f'<wp:effectExtent l="{side}" t="{top}" r="{side}" b="{top}"/><wp:docPr {name}/>'
            f'<a:graphic xmlns:a="{A}"><a:graphicData uri="{PIC}"><pic:pic xmlns:pic="{PIC}">'
            f'<pic:nvPicPr><pic:cNvPr {name}/><pic:cNvPicPr/></pic:nvPicPr>'
            f'<pic:blipFill><a:blip xmlns:r="{R}" r:embed="rIdForumPhoto{number}"/><a:stretch><a:fillRect/></a:stretch>'
            f'</pic:blipFill><pic:spPr><a:xfrm rot="{turn}"><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
            '</wp:inline></w:drawing></w:r></w:p>' + paragraph(pic["caption"]))


def word_body(blocks, pictures):
    styles = {"h1": "Heading1", "h2": "Heading2", "bullet": "ListBullet", "p": None}
    out = []
    for kind, value in blocks:
        if kind == "table":
            out.append(word_table(value))
        elif kind == "image":
            pic = picture(value)
            if pic:
                pictures.append(pic)
                out.append(word_picture(len(pictures), pic))
            else:
                out.append(paragraph(f'{value["caption"]} [photograph format not supported]'))
        else:
            out.append(paragraph(("• " if kind == "bullet" else "") + value, styles[kind]))
    return "".join(out)


def picture_relationships(pictures):
    return "".join(f'<Relationship Id="rIdForumPhoto{n}" Type="{R}/image" Target="media/forum-photo-{n}.{p["kind"]}"/>'
                   for n, p in enumerate(pictures, 1))


def with_picture_types(xml, pictures):
    for kind in sorted({p["kind"] for p in pictures}):
        if f'Extension="{kind}"' not in xml:
            xml = xml.replace("</Types>", f'<Default Extension="{kind}" ContentType="image/{kind}"/></Types>')
    return xml


def word_styles():
    def style(name, label, size, extra=""):
        return (f'<w:style w:type="paragraph" w:styleId="{name}"><w:name w:val="{label}"/>'
                f'<w:pPr><w:spacing w:before="120" w:after="80"/>{extra}</w:pPr>'
                f'<w:rPr><w:sz w:val="{size}"/>{"<w:b/>" if name.startswith("Heading") else ""}</w:rPr></w:style>')

    return (f'{HEAD}<w:styles xmlns:w="{W}">' + style("Normal", "Normal", 21) + style("Heading1", "heading 1", 32)
            + style("Heading2", "heading 2", 26) + style("ListBullet", "List Bullet", 21, '<w:ind w:left="360"/>')
            + "</w:styles>")


def docx(blocks, template=None):
    """With a template, its styles, header, footer and page setup are kept and only the body is replaced."""
    out = io.BytesIO()
    pictures = []
    body = word_body(blocks, pictures)
    if template:
        with zipfile.ZipFile(template) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
            for info in source.infolist():
                data = source.read(info)
                if info.filename == "word/document.xml":
                    xml = data.decode("utf-8")
                    section = re.search(r"<w:sectPr\b(?:(?!<w:sectPr\b).)*</w:sectPr>\s*</w:body>", xml, re.S)
                    tail = section.group(0) if section else "</w:body>"
                    start = xml.index("<w:body>") + len("<w:body>")
                    end = xml.index("</w:body>") + len("</w:body>")
                    data = (xml[:start] + body + tail + xml[end:]).encode("utf-8")
                elif info.filename == "[Content_Types].xml":
                    data = with_picture_types(data.decode("utf-8"), pictures).encode("utf-8")
                elif info.filename == "word/_rels/document.xml.rels":
                    data = data.decode("utf-8").replace(
                        "</Relationships>", picture_relationships(pictures) + "</Relationships>").encode("utf-8")
                target.writestr(info, data)
            if pictures and "word/_rels/document.xml.rels" not in source.namelist():
                target.writestr("word/_rels/document.xml.rels", relationships([]).replace(
                    "</Relationships>", picture_relationships(pictures) + "</Relationships>"))
            for n, pic in enumerate(pictures, 1):
                target.writestr(f"word/media/forum-photo-{n}.{pic['kind']}", pic["data"])
        return out.getvalue()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", with_picture_types(content_types([
            ("/word/document.xml", "wordprocessingml.document.main+xml"),
            ("/word/styles.xml", "wordprocessingml.styles+xml")]), pictures))
        z.writestr("_rels/.rels", relationships([("officeDocument", "word/document.xml")]))
        z.writestr("word/_rels/document.xml.rels", relationships([("styles", "styles.xml")]).replace(
            "</Relationships>", picture_relationships(pictures) + "</Relationships>"))
        for n, pic in enumerate(pictures, 1):
            z.writestr(f"word/media/forum-photo-{n}.{pic['kind']}", pic["data"])
        z.writestr("word/styles.xml", word_styles())
        z.writestr("word/document.xml", f'{HEAD}<w:document xmlns:w="{W}"><w:body>{body}<w:sectPr>'
                   '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" '
                   'w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>')
    return out.getvalue()


# ---- PowerPoint -----------------------------------------------------------------

NS = f'xmlns:a="{A}" xmlns:r="{R}" xmlns:p="{P}"'
GROUP = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
PER_SLIDE = 11


def slides_from(blocks):
    slides, title, lines = [], "Report", []

    def flush():
        for start in range(0, len(lines), PER_SLIDE):
            slides.append((title if start == 0 else f"{title} (continued)", lines[start:start + PER_SLIDE]))

    for kind, value in blocks:
        if kind == "image":
            pic = picture(value)
            if pic:
                flush()
                lines = []
                slides.append((value["caption"][:120] or title, pic))
            else:
                lines.append(value["caption"][:300])
        elif kind in ("h1", "h2"):
            flush()
            title = value
            lines = []
        elif kind == "table":
            lines += ["  |  ".join(str(c) for c in row)[:140] for row in value]
        else:
            lines.append(value[:300])
    flush()
    return slides or [(title, [])]


def textbox(number, x, y, cx, cy, paragraphs, size, bold=False):
    body = "".join(f'<a:p><a:r><a:rPr lang="en-IN" sz="{size}" b="{int(bold)}"/><a:t>{clean(t)}</a:t></a:r></a:p>'
                   for t in paragraphs) or "<a:p/>"
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="Text {number}"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
            f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'
            f'<p:txBody><a:bodyPr wrap="square"><a:normAutofit/></a:bodyPr><a:lstStyle/>{body}</p:txBody></p:sp>')


def slide_picture(pic, x=None, y=None, cx=None, cy=None):
    if cx is None:
        cx, cy = fit(pic, 10972800, 4846320)
        x, y = (12192000 - cx) // 2, 1463040 + (4846320 - cy) // 2  # a turn is about the centre
    return ('<p:pic><p:nvPicPr><p:cNvPr id="3" name="Photo"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            '<p:blipFill><a:blip r:embed="rId2"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            f'<p:spPr><a:xfrm rot="{TURNS.get(pic["turn"], 0)}"><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/>'
            '</a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>')


def theme():
    colours = {"dk1": "000000", "lt1": "FFFFFF", "dk2": "0F1E4D", "lt2": "F8FAFC", "accent1": "1E40AF",
               "accent2": "D97706", "accent3": "15803D", "accent4": "7E22CE", "accent5": "0F766E",
               "accent6": "DC2626", "hlink": "1E40AF", "folHlink": "7E22CE"}
    scheme = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in colours.items())
    font = '<a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/>'
    fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    line = f'<a:ln w="9525">{fill}</a:ln>'
    effect = "<a:effectStyle><a:effectLst/></a:effectStyle>"
    return (f'{HEAD}<a:theme xmlns:a="{A}" name="Forum"><a:themeElements><a:clrScheme name="Forum">{scheme}</a:clrScheme>'
            f'<a:fontScheme name="Forum"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme>'
            f'<a:fmtScheme name="Forum"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>{line * 3}</a:lnStyleLst>'
            f'<a:effectStyleLst>{effect * 3}</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst>'
            '</a:fmtScheme></a:themeElements></a:theme>')


def pptx(blocks, template=None):
    slides = slides_from(blocks)
    if template:
        return pptx_from_template(slides, template)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        overrides = [("/ppt/presentation.xml", "presentationml.presentation.main+xml"),
                     ("/ppt/slideMasters/slideMaster1.xml", "presentationml.slideMaster+xml"),
                     ("/ppt/slideLayouts/slideLayout1.xml", "presentationml.slideLayout+xml"),
                     ("/ppt/theme/theme1.xml", "theme+xml")]
        overrides += [(f"/ppt/slides/slide{n}.xml", "presentationml.slide+xml") for n in range(1, len(slides) + 1)]
        photos = [content for _, content in slides if isinstance(content, dict)]
        z.writestr("[Content_Types].xml", with_picture_types(content_types(overrides), photos))
        z.writestr("_rels/.rels", relationships([("officeDocument", "ppt/presentation.xml")]))
        ids = "".join(f'<p:sldId id="{255 + n}" r:id="rId{n + 1}"/>' for n in range(1, len(slides) + 1))
        z.writestr("ppt/presentation.xml", f'{HEAD}<p:presentation {NS}><p:sldMasterIdLst>'
                   '<p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
                   f'<p:sldIdLst>{ids}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/>'
                   '<p:notesSz cx="6858000" cy="9144000"/></p:presentation>')
        z.writestr("ppt/_rels/presentation.xml.rels", relationships(
            [("slideMaster", "slideMasters/slideMaster1.xml")]
            + [("slide", f"slides/slide{n}.xml") for n in range(1, len(slides) + 1)]))
        z.writestr("ppt/theme/theme1.xml", theme())
        colour_map = ('<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" '
                      'accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" '
                      'folHlink="folHlink"/>')
        z.writestr("ppt/slideMasters/slideMaster1.xml", f'{HEAD}<p:sldMaster {NS}><p:cSld><p:spTree>{GROUP}</p:spTree>'
                   f'</p:cSld>{colour_map}<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/>'
                   '</p:sldLayoutIdLst></p:sldMaster>')
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", relationships(
            [("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml")]))
        z.writestr("ppt/slideLayouts/slideLayout1.xml", f'{HEAD}<p:sldLayout {NS} type="blank"><p:cSld name="Blank">'
                   f'<p:spTree>{GROUP}</p:spTree></p:cSld></p:sldLayout>')
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", relationships(
            [("slideMaster", "../slideMasters/slideMaster1.xml")]))
        for number, (title, lines) in enumerate(slides, 1):
            shapes = textbox(2, 609600, 365760, 10972800, 914400, [title], 2800, True)
            links = [("slideLayout", "../slideLayouts/slideLayout1.xml")]
            if isinstance(lines, dict):
                shapes += slide_picture(lines)
                z.writestr(f"ppt/media/forum-photo-{number}.{lines['kind']}", lines["data"])
                links.append(("image", f"../media/forum-photo-{number}.{lines['kind']}"))
            else:
                shapes += textbox(3, 609600, 1463040, 10972800, 4846320, lines, 1400)
            z.writestr(f"ppt/slides/slide{number}.xml",
                       f'{HEAD}<p:sld {NS}><p:cSld><p:spTree>{GROUP}{shapes}</p:spTree></p:cSld></p:sld>')
            z.writestr(f"ppt/slides/_rels/slide{number}.xml.rels", relationships(links))
    return out.getvalue()


def placeholder(layout, kinds):
    """The <p:ph> tag of the first placeholder of one of these kinds ("" = no type, i.e. content)."""
    for tag in re.findall(r"<p:ph\b[^>]*>", layout):
        kind = re.search(r'\btype="(\w+)"', tag)
        if (kind.group(1) if kind else "") in kinds:
            return tag.rstrip("/>") + "/>"
    return None


def held_text(number, ph, paragraphs, size=None):
    props = f' sz="{size}"' if size else ""
    body = "".join(f'<a:p><a:r><a:rPr lang="en-IN"{props}/><a:t>{clean(t)}</a:t></a:r></a:p>'
                   for t in paragraphs) or "<a:p/>"
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="Text {number}"/><p:cNvSpPr><a:spLocks noGrp="1"/>'
            f'</p:cNvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr><a:normAutofit/></a:bodyPr>'
            f'<a:lstStyle/>{body}</p:txBody></p:sp>')


def pptx_from_template(slides, template):
    """Keeps the template's design (masters, layouts, theme). Its sample slides are removed."""
    with zipfile.ZipFile(template) as source:
        files = {name: source.read(name) for name in source.namelist()}
    deck = files["ppt/presentation.xml"].decode("utf-8")
    rels = files["ppt/_rels/presentation.xml.rels"].decode("utf-8")
    types = files["[Content_Types].xml"].decode("utf-8")

    def target_of(folder, target):
        return target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))

    def rels_of(part):
        folder, name = posixpath.split(part)
        return f"{folder}/_rels/{name}.rels"

    gone = []
    for rel in re.findall(r"<Relationship\b[^>]*/>", rels):
        if '/relationships/slide"' in rel:
            slide = target_of("ppt", re.search(r'Target="([^"]+)"', rel).group(1))
            rels = rels.replace(rel, "")
            gone.append(slide)
            for note in re.findall(r'Target="([^"]*notesSlide[^"]*)"', files.get(rels_of(slide), b"").decode("utf-8")):
                gone.append(target_of("ppt/slides", note))
    for part in gone:
        files.pop(part, None)
        files.pop(rels_of(part), None)
        types = re.sub(rf'<Override\b[^>]*PartName="/{re.escape(part)}"[^>]*/>', "", types)

    deck = re.sub(r"<p:sldIdLst\s*/>|<p:sldIdLst>.*?</p:sldIdLst>", "", deck, flags=re.S)
    deck = re.sub(r'<p:ext uri="\{521415D9-36F7-43E2-AB2F-B90AF26B5E84\}">.*?</p:ext>', "", deck, flags=re.S)
    deck = re.sub(r"<p:custShowLst>.*?</p:custShowLst>", "", deck, flags=re.S)
    ids = "".join(f'<p:sldId id="{255 + n}" r:id="rIdForum{n}"/>' for n in range(1, len(slides) + 1))
    after = max(re.finditer(r"</p:(?:sldMasterIdLst|notesMasterIdLst|handoutMasterIdLst)>", deck),
                key=lambda hit: hit.end()).end()
    deck = deck[:after] + f"<p:sldIdLst>{ids}</p:sldIdLst>" + deck[after:]
    size = re.search(r'<p:sldSz\b[^>]*?cx="(\d+)"[^>]*?cy="(\d+)"', deck)
    width, height = int(size.group(1)), int(size.group(2))

    layouts = sorted((n for n in files if re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", n)),
                     key=lambda n: int(re.search(r"(\d+)\.xml", n).group(1)))

    def score(name):
        xml = files[name].decode("utf-8")
        return (bool(re.search(r'<p:sldLayout\b[^>]*type="obj"', xml)),
                bool(placeholder(xml, ("title", "ctrTitle")) and placeholder(xml, ("", "obj", "body"))))

    layout = max(layouts, key=score)
    xml = files[layout].decode("utf-8")
    title_ph, body_ph = placeholder(xml, ("title", "ctrTitle")), placeholder(xml, ("", "obj", "body"))
    margin, top = width // 20, height * 22 // 100
    area = (width - 2 * margin, height - top - height // 8)  # leave room for footer bands

    new_rels = ""
    for number, (title, content) in enumerate(slides, 1):
        part = f"ppt/slides/slide{number}.xml"
        shapes = (held_text(2, title_ph, [title]) if title_ph
                  else textbox(2, margin, height // 20, area[0], height // 8, [title], 2800, True))
        links = [("slideLayout", f"../slideLayouts/{posixpath.basename(layout)}")]
        if isinstance(content, dict):
            cx, cy = fit(content, *area)
            media = f"forum-photo-{number}.{content['kind']}"
            shapes += slide_picture(content, (width - cx) // 2, top + (area[1] - cy) // 2, cx, cy)
            files[f"ppt/media/{media}"] = content["data"]
            types = with_picture_types(types, [content])
            links.append(("image", f"../media/{media}"))
        elif body_ph:
            shapes += held_text(3, body_ph, content, 1400)
        else:
            shapes += textbox(3, margin, top, area[0], area[1], content, 1400)
        files[part] = f'{HEAD}<p:sld {NS}><p:cSld><p:spTree>{GROUP}{shapes}</p:spTree></p:cSld></p:sld>'.encode()
        files[rels_of(part)] = relationships(links).encode()
        types = types.replace("</Types>", f'<Override PartName="/{part}" ContentType="{CT}presentationml.slide+xml"/>'
                                          "</Types>")
        new_rels += f'<Relationship Id="rIdForum{number}" Type="{R}/slide" Target="slides/slide{number}.xml"/>'

    files["ppt/presentation.xml"] = deck.encode("utf-8")
    files["ppt/_rels/presentation.xml.rels"] = rels.replace("</Relationships>",
                                                            new_rels + "</Relationships>").encode("utf-8")
    files["[Content_Types].xml"] = types.encode("utf-8")
    # drop pictures that only the removed sample slides used
    used = set()
    for name, data in files.items():
        if name.endswith(".rels"):
            folder = posixpath.dirname(posixpath.dirname(name))
            used |= {target_of(folder, t) for t in re.findall(r'Target="([^"]+)"', data.decode("utf-8"))}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            if not name.startswith("ppt/media/") or name in used:
                z.writestr(name, data)
    return out.getvalue()


# ---- Excel ------------------------------------------------------------------------

def xlsx(blocks, template):
    """Writes the report below whatever the template already holds on its first sheet."""
    book = load_workbook(template)
    sheet = book.worksheets[0]
    row = sheet.max_row + 2 if any(c.value is not None for r in sheet.iter_rows() for c in r) else 1

    def write(values, bold=False, size=None):
        nonlocal row
        for column, value in enumerate(values, 1):
            cell = sheet.cell(row=row, column=column, value=safe_cell(value))
            if bold:
                font = copy(cell.font)
                font.b, font.sz = True, size or font.sz
                cell.font = font
        row += 1

    for kind, value in blocks:
        if kind == "table":
            for number, values in enumerate(value):
                write(values, bold=number == 0)
            row += 1
        elif kind == "image":
            write([value["caption"]])
        else:
            write([value], bold=kind in ("h1", "h2"), size={"h1": 16, "h2": 13}.get(kind))
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
