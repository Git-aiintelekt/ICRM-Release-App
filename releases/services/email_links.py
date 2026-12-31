"""Pictures and videos an email links to instead of carrying: ones too large to attach, and every video. The Word document
of the release notes links to its videos the same way, also when it is downloaded.

A link is /api/public/email-files/<token>. The token is signed (django.core.signing), so it can't be guessed or changed,
and stops working after EMAIL_LINK_DAYS. Whoever has the link can open that one file without signing in: the people an
email goes to often have no account. It names either a file uploaded for an email (<UPLOAD_DIR>/email-files/, deleted
once its links have ended) or a screenshot or video of the release notes (which must still be shown there).
"""
import re
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from django.conf import settings
from django.core import signing

from . import image_store

SALT = "releases.email-link"
DAY = 24 * 60 * 60


class LinkError(ValueError):
    pass


def folder() -> Path:
    return Path(settings.EMAIL_FILE_DIR)


def clean_name(name: str, file_name: str) -> str:
    """What the reader sees: the uploaded name's last part, with the extension of what the file really is."""
    stem = re.sub(r"[\\/\x00-\x1f\x7f\"<>]", "_", name.replace("\\", "/").rsplit("/", 1)[-1]).strip()
    return (stem.rsplit(".", 1)[0].strip()[:100] or "file") + Path(file_name).suffix


def add(data: bytes, name: str) -> dict:
    """Check and keep a picture or video for an email: {token, name, size, contentType}. Raises image_store.ImageError."""
    delete_old()
    file_name, content_type = image_store.save_bytes(data, folder())
    name = clean_name(name, file_name)
    return {"token": signing.dumps({"f": file_name, "n": name, "t": content_type}, salt=SALT), "name": name,
            "size": (folder() / file_name).stat().st_size, "contentType": content_type}


def for_release_image(image_id: int) -> str:
    return signing.dumps({"r": image_id}, salt=SALT)


def read(token: str) -> dict:
    """What a token names: {"r": screenshot id}, or {"path", "name", "contentType"}. Raises LinkError."""
    try:
        found = signing.loads(token, salt=SALT, max_age=settings.EMAIL_LINK_DAYS * DAY)
    except signing.BadSignature as exc:  # changed, made up, or past its days
        raise LinkError("This link isn't valid any more.") from exc
    if "r" in found:
        return found
    path = image_store.path_for(found["f"], folder())
    if path is None:
        raise LinkError("This file is no longer kept.")
    return {"path": path, "name": found["n"], "contentType": found["t"]}


def url(token: str) -> str:
    return f"{settings.APP_BASE_URL}/api/public/email-files/{token}"


def until() -> date:
    """The last day links made now work for sure."""
    return date.today() + timedelta(days=settings.EMAIL_LINK_DAYS - 1)


def only_on_this_computer() -> bool:
    """APP_BASE_URL is still localhost: nobody else can open the links."""
    return (urlsplit(settings.APP_BASE_URL).hostname or "localhost") in ("localhost", "127.0.0.1", "::1")


def delete_old() -> None:
    """Files whose links have ended (a day later, so none goes while its link still works)."""
    before = time.time() - (settings.EMAIL_LINK_DAYS + 1) * DAY
    if folder().is_dir():
        for path in folder().iterdir():
            if image_store.path_for(path.name, folder()) and path.stat().st_mtime < before:
                path.unlink(missing_ok=True)
