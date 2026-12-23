"""One release's notes as a Word document (release_docx.py), and the email that carries it as an attachment.

Built from release_json (the same data the site shows), with its approved changes only: callers pass approved_only().
Screenshots are in the document as pictures.
"""
import re
from datetime import date

from django.core.mail import EmailMultiAlternatives

from ..models import CATEGORY_ORDER, ReleaseImage
from . import image_store, release_docx
from .release_json import visible

HEADINGS = {"NEW_FEATURE": "What's new", "IMPROVEMENT": "Improvements", "BUG_FIX": "Bug fixes", "SECURITY": "Security"}


def approved_only(release: dict) -> dict:
    """The release without its draft and hidden (sensitive) changes: what may be sent or downloaded."""
    release = visible(release)
    return {**release, "items": [i for i in release["items"] if i.get("approved")]}


def _product(release: dict) -> str:
    return release.get("productName") or "C360"


def file_name(release: dict) -> str:
    """Named after the client alone ("C360 – Citi" gives Citi-release-notes-10.9.0.docx), or the product without one."""
    name = _product(release).split(" – ", 1)[-1]
    return (re.sub(r"[^0-9A-Za-z._-]+", "_", name) + "-release-notes-"
            + re.sub(r"[^0-9A-Za-z._-]", "_", release["version"]) + ".docx")


def _when(release: dict) -> str:
    if release["status"] == "UPCOMING":
        return "Coming " + (release.get("plannedLabel") or "soon")
    d = date.fromisoformat(release["releaseDate"])
    return f"Released on {d:%B} {d.day}, {d.year}"


def _grouped(release: dict):
    for category in CATEGORY_ORDER:
        items = [i for i in release["items"] if i["category"] == category]
        if items:
            yield category, items


def _with_pictures(release: dict) -> dict:
    """The release with its screenshots read from disk: "pictures" on the release and on each change."""
    wanted = [i["id"] for holder in (release, *release["items"]) for i in holder.get("images") or []
              if i["contentType"] in release_docx.PICTURE_TYPES]
    names = dict(ReleaseImage.objects.filter(pk__in=wanted).values_list("id", "file_name")) if wanted else {}

    def pictures(holder: dict) -> list[dict]:
        paths = [(i, image_store.path_for(names[i["id"]])) for i in holder.get("images") or [] if i["id"] in names]
        return [{"data": path.read_bytes(), "contentType": i["contentType"], "caption": i["caption"]} for i, path in paths if path]

    return {**release, "pictures": pictures(release), "items": [{**i, "pictures": pictures(i)} for i in release["items"]]}


def notes_docx(release: dict) -> bytes:
    """The attachment: a Word document without links."""
    release = _with_pictures(release)
    count = len(release["items"])
    return release_docx.build(
        title=f"{_product(release)} Release {release['version']}",
        when=f"{_when(release)} · {count} {'change' if count == 1 else 'changes'}",
        summary=release.get("description"), highlights=release["highlights"],
        sections=[(HEADINGS[category], items) for category, items in _grouped(release)],
        known_issues=release["knownIssues"], upgrade_notes=release["upgradeNotes"], images=release["pictures"],
    )


def attached_line(release: dict) -> str:
    """Added below the sender's message when the email is sent."""
    return f"The release notes are attached as {file_name(release)}."


def build_email(release: dict, *, to: list[str], cc: list[str], message: str,
                reply_to: str | None = None, files: list[tuple[str, bytes, str]] = ()) -> EmailMultiAlternatives:
    """The body is the sender's message and a line naming the attached document; the changes are only in the document.
    files: extra attachments the sender added, [(name, content, mime type)], after the notes."""
    message = message.strip()
    # Not twice, when the sender already named the file.
    parts = [message] if file_name(release) in message else [message, attached_line(release)]
    body = "\n\n".join(p for p in parts if p) + "\n"
    email = EmailMultiAlternatives(subject=f"{_product(release)} Release {release['version']} - release notes", body=body,
                                   to=to, cc=cc, reply_to=[reply_to] if reply_to else None)
    email.attach(file_name(release), notes_docx(release), release_docx.MIME_TYPE)
    for name, content, mimetype in files:
        email.attach(name, content, mimetype)
    return email
