"""The smallest valid picture and video of each kind, for the tests and scripts/smoke_api.py."""
import struct
import zlib


def png(width=1, height=1, *extra: tuple[bytes, bytes]) -> bytes:
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + b"".join(chunk(*e) for e in extra) + chunk(b"IDAT", zlib.compress(b"\0" * 2)) + chunk(b"IEND", b""))


def box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + kind + body


def mp4(size=16) -> bytes:
    handler = box(b"hdlr", b"\0" * 8 + b"vide" + b"\0" * 13)
    return (box(b"ftyp", b"mp42" + b"\0" * 4 + b"isom") + box(b"moov", box(b"trak", box(b"mdia", handler)))
            + box(b"mdat", b"\0" * size))


GIF = (b"GIF89a" + struct.pack("<HH", 10, 10) + b"\x80\0\0" + b"\0" * 6
       + b"\x2c" + b"\0" * 4 + struct.pack("<HH", 10, 10) + b"\0" + b"\x02\x02\x4c\x01\0" + b"\x3b")
JPEG = (b"\xff\xd8\xff\xe0\0\x04ab" + b"\xff\xc0\0\x0b\x08" + struct.pack(">HH", 30, 40) + b"\x01\x01\x11\0"
        + b"\xff\xda\0\x08\x01\x01\0\0\x3f\0" + b"\x12\xff\0\x34" + b"\xff\xd9")
_VP8L = b"\x2f" + struct.pack("<I", 9 | 9 << 14) + b"\0"
WEBP = b"RIFF" + struct.pack("<I", 12 + len(_VP8L)) + b"WEBPVP8L" + struct.pack("<I", len(_VP8L)) + _VP8L
WEBM = (b"\x1a\x45\xdf\xa3\x87" + b"\x42\x82\x84webm" + b"\x18\x53\x80\x67\x8c" + b"\x16\x54\xae\x6b\x81\0"
        + b"\x1f\x43\xb6\x75\x81\0")
