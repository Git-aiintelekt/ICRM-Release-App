"""Is an uploaded file really what it says it is? Checked from its bytes with the standard library; the name is never trusted.

Pictures and videos (clean_media): the whole file is walked, part by part, so a script or program with a picture's first
bytes put in front of it is refused. Whatever follows a picture's end is cut off (some phones add data there; so does
someone hiding a file), and a file with script in it anywhere, its comments and metadata included, is refused.
Email attachments (check_attachment): the content must match the extension, and files that can run something when they
are opened (macros, scripts in a PDF, programs in a zip) are refused.

This is not a virus scanner: the mail server's and the computer's own antivirus still matter.
"""
import io
import re
import struct
import zipfile
import zlib

MAX_SIDE = 12_000  # pixels: a small file can unpack to a picture that fills a browser's memory
MAX_PIXELS = 50_000_000
MAX_UNZIPPED_BYTES = 100 * 1024 * 1024
MAX_ZIP_ENTRIES = 5_000


class FileCheckError(ValueError):
    """The message is for the person uploading."""


# Long enough never to appear by chance in a compressed picture or video of 25 MB.
_SCRIPT = re.compile(rb"<\?php\s|<script|<iframe|<!doctype\s+html|<html[\s>]|javascript:|<!entity|\bon(?:error|load)\s*=\s*[\"']",
                     re.I)

BROKEN = "The file is damaged, or isn't really a {kind}."
SCRIPT_FOUND = "The file has script code inside it, so it was refused."


# ---- Pictures and videos ----

def _png_end(data: bytes) -> tuple[int, tuple[int, int]]:
    at, size, pixels = 8, None, False
    while True:
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        end = at + 12 + length
        if end > len(data) or zlib.crc32(data[at + 4:end - 4]) != struct.unpack(">I", data[end - 4:end])[0]:
            raise ValueError
        if size is None:
            if kind != b"IHDR" or length != 13:
                raise ValueError
            size = struct.unpack(">II", data[at + 8:at + 16])
        pixels = pixels or kind == b"IDAT"
        at = end
        if kind == b"IEND":
            if not pixels:
                raise ValueError
            return at, size


def _jpeg_end(data: bytes) -> tuple[int, tuple[int, int]]:
    at, size = 2, None
    while True:
        if data[at] != 0xFF:
            raise ValueError
        while data[at + 1] == 0xFF:  # fill bytes before a marker
            at += 1
        marker = data[at + 1]
        if marker == 0xD9:  # end of the picture
            return at + 2, size
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:  # no length
            at += 2
            continue
        length = struct.unpack(">H", data[at + 2:at + 4])[0]
        if length < 2 or marker in (0x00, 0xD8):
            raise ValueError
        if size is None and 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):  # start of frame
            size = struct.unpack(">HH", data[at + 5:at + 9])[::-1]
        at += 2 + length
        if marker == 0xDA:  # the pixels: up to the next marker that isn't an escaped FF or a restart
            if size is None:
                raise ValueError
            found = re.compile(rb"\xff+[^\x00\xff\xd0-\xd7]", re.S).search(data, at)
            if not found:
                raise ValueError
            at = found.start()


def _gif_end(data: bytes) -> tuple[int, tuple[int, int]]:
    size = struct.unpack("<HH", data[6:10])

    def colours(flags: int) -> int:
        return 3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0

    def blocks(at: int) -> int:
        while data[at]:
            at += data[at] + 1
        return at + 1

    at, pixels = 13 + colours(data[10]), False
    while True:
        if at == len(data) and pixels:  # some programs leave out the end mark
            return at, size
        kind = data[at]
        if kind == 0x3B:
            if not pixels:
                raise ValueError
            return at + 1, size
        if kind == 0x21:
            at = blocks(at + 2)
        elif kind == 0x2C:
            pixels = True
            at = blocks(at + 10 + colours(data[at + 9]) + 1)
        else:
            raise ValueError


def _webp_end(data: bytes) -> tuple[int, tuple[int, int]]:
    end = 8 + struct.unpack("<I", data[4:8])[0]
    if end > len(data):
        raise ValueError
    at, size, pixels = 12, None, False
    while at + 8 <= end:
        kind, length = struct.unpack("<4sI", data[at:at + 8])
        body = data[at + 8:at + 8 + length]
        if at + 8 + length > end or not re.fullmatch(rb"[A-Z0-9]{3}[A-Z0-9 ]", kind):
            raise ValueError
        if kind == b"VP8X":
            size = (int.from_bytes(body[4:7], "little") + 1, int.from_bytes(body[7:10], "little") + 1)
        elif kind == b"VP8 ":
            if body[3:6] != b"\x9d\x01\x2a":
                raise ValueError
            size = size or tuple(v & 0x3FFF for v in struct.unpack("<HH", body[6:10]))
        elif kind == b"VP8L":
            if body[0] != 0x2F:
                raise ValueError
            bits = struct.unpack("<I", body[1:5])[0]
            size = size or ((bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1)
        pixels = pixels or kind in (b"VP8 ", b"VP8L", b"ANMF")
        at += 8 + length + (length & 1)
    if not pixels:
        raise ValueError
    return end, size


def _boxes(data: bytes, at: int, end: int):
    """The MP4 boxes between two places: (kind, start of its content, its end)."""
    while at < end:
        if end - at < 8:
            raise ValueError
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        head = 8
        if length == 1:
            length, head = struct.unpack(">Q", data[at + 8:at + 16])[0], 16
        elif length == 0:  # up to the end
            length = end - at
        if length < head or at + length > end:
            raise ValueError
        yield kind, at + head, at + length
        at += length


def _check_mp4(data: bytes) -> None:
    """Whole boxes from first to last, with the pixels (mdat) and a video track."""
    top = list(_boxes(data, 0, len(data)))
    if any(not re.fullmatch(rb"[A-Za-z0-9 _-]{4}|\xa9[A-Za-z0-9]{3}", kind) for kind, _, _ in top):
        raise ValueError
    kinds = {kind for kind, _, _ in top}
    if not {b"moov", b"mdat"} <= kinds:
        raise ValueError
    for kind, start, end in top:
        if kind == b"moov":
            for track, t_start, t_end in _boxes(data, start, end):
                if track == b"trak" and re.search(rb"hdlr.{8}vide", data[t_start:t_end], re.S):
                    return
    raise ValueError


def _vint(data: bytes, at: int, *, keep_marker: bool) -> tuple[int | None, int]:
    """An EBML number and the place after it; None for "unknown size" (a recording that was streamed)."""
    first = data[at]
    if not first:
        raise ValueError
    length = 9 - first.bit_length()
    if at + length > len(data):
        raise ValueError
    value = int.from_bytes(data[at:at + length], "big")
    if not keep_marker:
        value &= (1 << 7 * length) - 1
        if value == (1 << 7 * length) - 1:
            return None, at + length
    return value, at + length


def _elements(data: bytes, at: int, end: int):
    while at < end:
        kind, at = _vint(data, at, keep_marker=True)
        length, at = _vint(data, at, keep_marker=False)
        stop = end if length is None else at + length
        if stop > end:
            raise ValueError
        yield kind, at, stop
        at = stop


def _check_webm(data: bytes) -> None:
    """An EBML header that says webm, then one segment to the end of the file, with tracks and pixels."""
    parts = list(_elements(data, 0, len(data)))
    if [kind for kind, _, _ in parts if kind != 0xEC] != [0x1A45DFA3, 0x18538067]:  # 0xEC: padding
        raise ValueError
    if not any(kind == 0x4282 and data[a:b].rstrip(b"\0") == b"webm" for kind, a, b in _elements(data, *parts[0][1:])):
        raise ValueError
    segment = next(p for p in parts if p[0] == 0x18538067)
    kinds = set()
    for kind, _, _ in _elements(data, *segment[1:]):
        kinds.add(kind)
        if kind == 0x1F43B675:  # the first cluster of pixels; one of unknown size runs to the next
            break
    if not {0x1654AE6B, 0x1F43B675} <= kinds:
        raise ValueError


_PICTURE_ENDS = {"image/png": _png_end, "image/jpeg": _jpeg_end, "image/gif": _gif_end, "image/webp": _webp_end}
_VIDEOS = {"video/mp4": _check_mp4, "video/webm": _check_webm}


def clean_media(data: bytes, content_type: str) -> bytes:
    """The picture or video to store: the same bytes, without what follows a picture's end. content_type is what its
    first bytes say (image_store.sniff). Raises FileCheckError when the rest isn't that, or has script in it."""
    if _SCRIPT.search(data):
        raise FileCheckError(SCRIPT_FOUND)
    kind = "picture" if content_type in _PICTURE_ENDS else "video"
    try:
        if content_type in _VIDEOS:
            _VIDEOS[content_type](data)
            return data
        end, size = _PICTURE_ENDS[content_type](data)
    except (ValueError, IndexError, struct.error) as exc:
        raise FileCheckError(BROKEN.format(kind=kind)) from exc
    if not size or not all(size):
        raise FileCheckError(BROKEN.format(kind=kind))
    if max(size) > MAX_SIDE or size[0] * size[1] > MAX_PIXELS:
        raise FileCheckError(f"The picture is too large to show ({size[0]} × {size[1]} pixels). "
                             f"The largest is {MAX_SIDE:,} pixels a side and {MAX_PIXELS // 1_000_000} megapixels.")
    return data[:end]


# ---- Files attached to an email ----

_OFFICE = {".docx": "word/", ".xlsx": "xl/", ".pptx": "ppt/"}
_OLD_OFFICE = {".doc", ".xls", ".ppt"}
_TEXT = {".txt", ".csv"}
_RUNS = re.compile(r"\.(?:exe|com|scr|pif|cpl|msi|msp|msix|dll|sys|bat|cmd|ps1|psm1|vbs?|vbe|jse?|mjs|wsf|wsh|hta|jar|lnk|url|reg|"
                   r"scf|inf|iso|img|vhdx?|chm|html?|xhtml|mht|svg|php\d?|phtml|asp|aspx|jsp|sh|py|pl|docm|dotm|xlsm|xltm|xlam|pptm|"
                   r"potm|ppam|ppsm|sldm|zip|rar|7z|gz|tar|cab)$", re.I)
# Every script action has /JavaScript; the short /JS alone would also match by chance inside a compressed picture.
_PDF_RUNS = re.compile(rb"/(?:JavaScript|Launch|EmbeddedFiles?|RichMedia)(?![A-Za-z0-9])|/XFA\s{0,3}[\[\d]")


def _names_unescaped(data: bytes) -> bytes:
    """A PDF name may be written with #xx codes (/J#61vaScript)."""
    return re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m[1], 16)]), data)


def _pdf_runs(data: bytes) -> bool:
    """Whether the PDF can run something: looked for in the file, and in its compressed object lists."""
    if _PDF_RUNS.search(_names_unescaped(data)):
        return True
    left = MAX_UNZIPPED_BYTES
    for found in re.finditer(rb"/ObjStm\b.{0,400}?stream\r?\n", data, re.S):
        try:
            text = zlib.decompressobj().decompress(data[found.end():], min(left, 20 * 1024 * 1024))
        except zlib.error:
            continue
        left -= len(text)
        if _PDF_RUNS.search(_names_unescaped(text)):
            return True
        if left <= 0:
            return True  # too much to look through
    return False


def _zip_names(data: bytes, *, look_inside: bool) -> list[str]:
    """The names in a zip. look_inside: the documents in it are checked like attachments of their own."""
    archive = zipfile.ZipFile(io.BytesIO(data))
    entries = archive.infolist()
    if any(e.flag_bits & 0x1 for e in entries):
        raise FileCheckError("it is protected with a password, so it can't be checked.")
    if len(entries) > MAX_ZIP_ENTRIES or sum(e.file_size for e in entries) > MAX_UNZIPPED_BYTES:
        raise FileCheckError("it unpacks to too much.")
    for entry in entries if look_inside else ():
        suffix = "." + entry.filename.rsplit(".", 1)[-1].lower()
        if suffix == ".pdf" or suffix in _OFFICE or suffix in _OLD_OFFICE:
            check_attachment(entry.filename.rsplit("/", 1)[-1][:80], suffix, archive.read(entry))
    return [e.filename for e in entries]


def check_attachment(name: str, suffix: str, data: bytes) -> None:
    """A document attached to an email (pictures and videos go through clean_media). Raises FileCheckError."""
    wrong = FileCheckError(f"{name}: the file is damaged, or isn't really a {suffix[1:]} file.")
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise wrong
        if re.search(rb"/Encrypt(?![A-Za-z0-9])", data):
            raise FileCheckError(f"{name}: it is protected with a password, so it can't be checked.")
        if _pdf_runs(data):
            raise FileCheckError(f"{name}: the PDF has a script or another file inside it, so it was refused.")
    elif suffix in _OFFICE or suffix == ".zip":
        try:
            names = _zip_names(data, look_inside=suffix == ".zip")
        except FileCheckError as exc:
            raise FileCheckError(f"{name}: {exc}") from exc
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, ValueError, EOFError, struct.error, zlib.error) as exc:
            raise wrong from exc
        if suffix == ".zip":
            bad = next((n for n in names if _RUNS.search(n.rstrip(". "))), None)
            if bad:
                raise FileCheckError(f"{name}: it has {bad.rsplit('/', 1)[-1][:80]} inside, a kind of file that can't be sent.")
        elif not data.startswith(b"PK") or "[Content_Types].xml" not in names or not any(n.startswith(_OFFICE[suffix]) for n in names):
            raise wrong
        elif any(re.search(r"vbaProject|/activeX/|/embeddings/.*\.bin$", n, re.I) for n in names):
            raise FileCheckError(f"{name}: the document has macros or a program inside it. Save it without them, or send it as PDF.")
    elif suffix in _OLD_OFFICE:
        if not data.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            raise wrong
        if any(word.encode("utf-16-le") in data for word in ("_VBA_PROJECT", "Ole10Native")):
            raise FileCheckError(f"{name}: the document has macros or a program inside it. Save it without them, or send it as PDF.")
    elif suffix in _TEXT:
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):  # Excel's "Unicode text"
            try:
                data.decode("utf-16")
            except UnicodeDecodeError as exc:
                raise wrong from exc
        elif b"\0" in data or data.startswith((b"MZ", b"\x7fELF", b"#!")):
            raise wrong
    else:
        raise wrong
