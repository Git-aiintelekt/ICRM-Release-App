"""One release's notes as a Word document (.docx), written with the standard library: a .docx is a zip of XML files.

The document's only links are to the videos: Jira numbers are plain text, and web addresses inside titles, descriptions and notes are
taken out (they point to internal systems the reader can't open). Code in a description is shown in a grey box.
Screenshots are put in as pictures, except WebP images, which Word can't be relied on to show; a video is a
link that opens it in the browser.
"""
import io
import re
import struct
import zipfile
from xml.sax.saxutils import escape

from . import code_blocks

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
MIME_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_XML_HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
# Characters XML 1.0 doesn't allow; Word refuses a file that has one.
_NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
_WIKI_LINK = re.compile(r"\[([^\]|\n]+)\|(?:https?://|www\.|mailto:)[^\]\n]*\]", re.I)  # Jira's [text|address]
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]*[^\s<>\"')\].,;:!?]", re.I)


def without_links(text: str | None) -> str:
    """The text with [text|address] reduced to its text and bare web addresses removed."""
    text = _WIKI_LINK.sub(r"\1", text or "")
    if not _URL.search(text):
        return text.strip()
    lines = []
    for line in text.splitlines():
        if _URL.search(line):
            line = re.sub(r"\(\s*\)|\[\s*\]|<\s*>", "", _URL.sub("", line))
            line = re.sub(r"[ \t]+([.,;:!?])", r"\1", re.sub(r"[ \t]{2,}", " ", line)).strip()
            if not re.search(r"\w", line):
                continue
        lines.append(line)
    return "\n".join(lines).strip()


def _run(text: str, props: str = "") -> str:
    parts = [f'<w:t xml:space="preserve">{escape(line)}</w:t>' for line in _NOT_XML.sub("", text).splitlines()]
    return f"<w:r>{f'<w:rPr>{props}</w:rPr>' if props else ''}{'<w:br/>'.join(parts)}</w:r>"


def _paragraph(style: str, *runs: str) -> str:
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr>{"".join(runs)}</w:p>'


CODE_RUN = ('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:color w:val="1F2937"/><w:sz w:val="18"/>'
            '<w:shd w:val="clear" w:color="auto" w:fill="F1F3F6"/>')


def _description(text: str) -> list[str]:
    """Paragraphs of prose, each code block as one boxed paragraph."""
    out, runs = [], []

    def close():
        if runs:
            out.append(_paragraph("ChangeDetails", *runs))
            runs.clear()

    for part in code_blocks.parts(without_links(text)):
        if part["kind"] == "code":
            close()
            out.append(_paragraph("Code", _run(part["text"].replace("\t", "    ").replace("\xa0", " "))))
        elif part["kind"] == "inline":
            runs.append(_run(part["text"], CODE_RUN))
        else:
            # A line break right beside a code box would leave an empty line.
            piece = part["text"] if runs else part["text"].lstrip("\n")
            runs.append(_run(piece))
    close()
    return out


PICTURE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif"}
EMU_PER_PIXEL = 9525  # at 96 dpi
MAX_WIDTH, MAX_HEIGHT = 5_800_000, 7_500_000  # EMU: the text width beside the bullets, and most of a page


def image_size(data: bytes, content_type: str) -> tuple[int, int] | None:
    """(width, height) in pixels, read from the file's header; None when it can't be read."""
    try:
        if content_type == "image/png":
            size = struct.unpack(">II", data[16:24])
        elif content_type == "image/gif":
            size = struct.unpack("<HH", data[6:10])
        else:
            size, at = None, 2
            while size is None:
                while data[at + 1] == 0xFF:  # fill bytes before a marker
                    at += 1
                marker, length = data[at + 1], struct.unpack(">H", data[at + 2:at + 4])[0]
                if data[at] != 0xFF or length < 2:
                    return None
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):  # start of frame
                    size = struct.unpack(">HH", data[at + 5:at + 9])[::-1]
                at += 2 + length
    except (struct.error, IndexError):
        return None
    return size if all(size) else None


class _Pictures:
    """The document's pictures, numbered as they are placed: each is a file in word/media and a relationship."""

    def __init__(self):
        self.files = []  # [(name in word/, bytes)]
        self.links = []  # the videos' addresses

    def _video(self, video: dict) -> str:
        self.links.append(video["url"])
        caption = " ".join(without_links(video.get("caption")).split())
        label = _run(f"▶ Watch the video{f': {caption}' if caption else ''}", '<w:color w:val="2563EB"/><w:u w:val="single"/>')
        return _paragraph("ChangeDetails", f'<w:hyperlink r:id="rIdLink{len(self.links)}">{label}</w:hyperlink>',
                          _run(f"  (link works until {video['until']:%B} {video['until'].day}, {video['until'].year})"))

    def paragraphs(self, images: list[dict]) -> list[str]:
        out = []
        for image in images:
            if image.get("url"):
                out.append(self._video(image))
                continue
            size = image_size(image["data"], image["contentType"]) if image["contentType"] in PICTURE_TYPES else None
            if size is None:
                continue
            number = len(self.files) + 1
            self.files.append((f"media/image{number}.{PICTURE_TYPES[image['contentType']]}", image["data"]))
            width, height = (n * EMU_PER_PIXEL for n in size)
            scale = min(1, MAX_WIDTH / width, MAX_HEIGHT / height)
            caption = without_links(image.get("caption"))
            alt = escape(_NOT_XML.sub("", caption) or f"Screenshot {number}", {'"': "&quot;", "\n": " "})
            out.append(_paragraph("ChangeDetails", _drawing(number, alt, max(1, int(width * scale)), max(1, int(height * scale)))))
            if caption:
                out.append(_paragraph("ChangeDetails", _run(caption, "<w:i/>")))
        return out


def _drawing(number: int, alt: str, width: int, height: int) -> str:
    return (f'<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{width}" cy="{height}"/>'
            f'<wp:docPr id="{number}" name="Picture {number}" descr="{alt}"/><a:graphic xmlns:a="{A}">'
            f'<a:graphicData uri="{PIC}"><pic:pic xmlns:pic="{PIC}"><pic:nvPicPr><pic:cNvPr id="{number}" name="Picture {number}"/>'
            f'<pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rIdImage{number}"/><a:stretch><a:fillRect/></a:stretch>'
            f'</pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{width}" cy="{height}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline>'
            '</w:drawing></w:r>')


def _bullets(title: str, lines: list[str]) -> list[str]:
    lines = [text for text in map(without_links, lines) if text]
    return [_paragraph("Heading1", _run(title)), *(_paragraph("ListBullet", _run(line)) for line in lines)] if lines else []


def build(*, title: str, when: str, summary: str | None, highlights: list[str], sections: list[tuple[str, list[dict]]],
          known_issues: list[str], upgrade_notes: list[str], images: list[dict] = ()) -> bytes:
    """sections: [(heading, changes)], each change with title, description, jiraId and pictures. images: the release's own
    screenshots. Every picture is {data, contentType, caption}, every video {url, until, caption}."""
    pictures = _Pictures()
    body = [_paragraph("Title", _run(title)), _paragraph("Subtitle", _run(when))]
    if without_links(summary):
        body.append(_paragraph("Normal", _run(without_links(summary))))
    body += _bullets("Highlights", highlights)
    gallery = pictures.paragraphs(images)
    if gallery:
        body += [_paragraph("Heading1", _run("Screenshots" if pictures.files else "Videos")), *gallery]
    for heading, items in sections:
        body.append(_paragraph("Heading1", _run(heading)))
        for item in items:
            key = item.get("jiraId")
            runs = [_run(f"{key}  ", '<w:color w:val="59636E"/>')] if key else []
            body.append(_paragraph("ListBullet", *runs, _run(without_links(item["title"]) or "Change", "<w:b/>")))
            if without_links(item.get("description")):
                body += _description(item["description"])
            body += pictures.paragraphs(item.get("pictures") or [])
    body += _bullets("Known issues", known_issues)
    body += _bullets("Upgrade notes", upgrade_notes)
    return package(title, "".join(body), files=pictures.files, links=pictures.links)


def package(title: str, body: str, *, files=(), links=(), landscape: bool = False) -> bytes:
    """The .docx file of these paragraphs and tables. files: [(name, data)] and links: [url], used as rIdImage1, rIdLink1..."""
    size = 'w:w="16838" w:h="11906" w:orient="landscape"' if landscape else 'w:w="11906" w:h="16838"'
    document = (f'{_XML_HEAD}<w:document xmlns:w="{W}" xmlns:r="{_REL}" xmlns:wp="{WP}"><w:body>{body}<w:sectPr><w:pgSz {size}/>'
                '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/>'
                "</w:sectPr></w:body></w:document>")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as docx:
        docx.writestr("[Content_Types].xml", _CONTENT_TYPES)
        docx.writestr("_rels/.rels", _RELS)
        docx.writestr("docProps/core.xml", _CORE.format(title=escape(_NOT_XML.sub("", title))))
        docx.writestr("word/document.xml", document)
        docx.writestr("word/styles.xml", _STYLES)
        docx.writestr("word/numbering.xml", _NUMBERING)
        rels = "".join(f'<Relationship Id="rIdImage{n}" Type="{_REL}/image" Target="{name}"/>'
                        for n, (name, _) in enumerate(files, 1))
        rels += "".join(f'<Relationship Id="rIdLink{n}" Type="{_REL}/hyperlink" Target="{escape(url, {chr(34): "&quot;"})}" TargetMode="External"/>'
                         for n, url in enumerate(links, 1))
        docx.writestr("word/_rels/document.xml.rels", _DOCUMENT_RELS.replace("</Relationships>", rels + "</Relationships>"))
        for name, data in files:
            docx.writestr(f"word/{name}", data, zipfile.ZIP_STORED)  # compressed already
    return out.getvalue()


_PART = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

_CONTENT_TYPES = f"""{_XML_HEAD}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
{"".join(f'<Default Extension="{ext}" ContentType="{kind}"/>' for kind, ext in PICTURE_TYPES.items())}
<Override PartName="/word/document.xml" ContentType="{_PART}.document.main+xml"/>
<Override PartName="/word/styles.xml" ContentType="{_PART}.styles+xml"/>
<Override PartName="/word/numbering.xml" ContentType="{_PART}.numbering+xml"/>
<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>"""

_RELS = f"""{_XML_HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="word/document.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>"""

_DOCUMENT_RELS = f"""{_XML_HEAD}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="{_REL}/styles" Target="styles.xml"/>
<Relationship Id="rId2" Type="{_REL}/numbering" Target="numbering.xml"/>
</Relationships>"""

_CORE = (_XML_HEAD + '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
         'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title></cp:coreProperties>')


def _style(style_id: str, name: str, *, ppr: str = "", rpr: str = "", default: bool = False) -> str:
    return (f'<w:style w:type="paragraph"{" w:default=\"1\"" if default else ""} w:styleId="{style_id}"><w:name w:val="{name}"/>'
            f'{"" if default else "<w:basedOn w:val=\"Normal\"/>"}<w:qFormat/>'
            f'{f"<w:pPr>{ppr}</w:pPr>" if ppr else ""}{f"<w:rPr>{rpr}</w:rPr>" if rpr else ""}</w:style>')


_STYLES = "".join([
    f'{_XML_HEAD}<w:styles xmlns:w="{W}"><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" '
    'w:eastAsia="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-US"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>',
    _style("Normal", "Normal", default=True),
    _style("Title", "Title", ppr='<w:spacing w:after="40"/>', rpr='<w:b/><w:color w:val="1F2937"/><w:sz w:val="44"/>'),
    _style("Subtitle", "Subtitle", ppr='<w:spacing w:after="240"/>', rpr='<w:color w:val="59636E"/>'),
    _style("Heading1", "heading 1", rpr='<w:b/><w:color w:val="2563EB"/><w:sz w:val="28"/>',
           ppr='<w:keepNext/><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="2" w:color="D8DEE4"/></w:pBdr>'
               '<w:spacing w:before="320" w:after="120"/><w:outlineLvl w:val="0"/>'),
    _style("ListBullet", "List Bullet", ppr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr><w:spacing w:after="60"/>'),
    _style("ChangeDetails", "Change Details", ppr='<w:spacing w:after="120"/><w:ind w:left="425"/>',
           rpr='<w:color w:val="59636E"/>'),
    _style("Code", "Code", rpr='<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:color w:val="1F2937"/><w:sz w:val="18"/>',
           ppr="<w:pBdr>" + "".join(f'<w:{side} w:val="single" w:sz="4" w:space="5" w:color="C5CCD6"/>'
                                    for side in ("top", "left", "bottom", "right"))
               + '</w:pBdr><w:shd w:val="clear" w:color="auto" w:fill="F1F3F6"/><w:spacing w:before="120" w:after="180" w:line="240" '
                 'w:lineRule="auto"/><w:ind w:left="540" w:right="115"/>'),
    "</w:styles>",
])

_NUMBERING = (f'{_XML_HEAD}<w:numbering xmlns:w="{W}"><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>'
              '<w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/>'
              '<w:pPr><w:ind w:left="425" w:hanging="283"/></w:pPr></w:lvl></w:abstractNum>'
              '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
