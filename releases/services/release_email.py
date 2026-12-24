"""One release's notes as a Word document (release_docx.py), and the email about it, with the document only if asked.

Built from release_json (the same data the site shows), with its approved changes only: callers pass approved_only().
Screenshots are in the document as pictures.
"""
import re
from datetime import date
from email.message import MIMEPart
from html import escape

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


def _heading(release: dict) -> dict:
    count = len(release["items"])
    return {"title": f"{_product(release)} Release {release['version']}",
            "when": f"{_when(release)} · {count} {'change' if count == 1 else 'changes'}"}


def notes_docx(release: dict) -> bytes:
    """The attachment: a Word document without links."""
    release = _with_pictures(release)
    return release_docx.build(
        **_heading(release),
        summary=release.get("description"), highlights=release["highlights"],
        sections=[(HEADINGS[category], items) for category, items in _grouped(release)],
        known_issues=release["knownIssues"], upgrade_notes=release["upgradeNotes"], images=release["pictures"],
    )


LOGO_BOX = (240, 80)  # the largest a logo is shown, in pixels


def logo_size(data: bytes, content_type: str) -> tuple[int, int] | None:
    """(width, height) the logo is shown at: its own size, made smaller to fit LOGO_BOX. None when it can't be read."""
    size = release_docx.image_size(data, content_type) if content_type in release_docx.PICTURE_TYPES else None
    if size is None:
        return None
    scale = min(1, LOGO_BOX[0] / size[0], LOGO_BOX[1] / size[1])
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))


def _add_logo(email: EmailMultiAlternatives, logo: dict) -> None:
    """The same message as HTML with the logo above it. The picture travels in the email: nothing is loaded from a server."""
    width, height = logo["size"]
    text = escape(email.body.strip()).replace("\n", "<br>\n")
    email.attach_alternative(
        '<html><body style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#1f2937">'
        f'<p align="{logo["align"]}" style="margin:0 0 20px;text-align:{logo["align"]}"><img src="cid:logo" alt="{escape(logo["name"])}" width="{width}" height="{height}"></p>'
        f"<div>{text}</div></body></html>", "text/html")
    maintype, subtype = logo["contentType"].split("/")
    part = MIMEPart()
    part.set_content(logo["data"], maintype=maintype, subtype=subtype, cid="<logo>", disposition="inline",
                     filename=f"logo.{release_docx.PICTURE_TYPES[logo['contentType']]}")
    email.attach(part)


def build_email(release: dict, *, to: list[str], cc: list[str], message: str,
                reply_to: str | None = None, files: list[tuple[str, bytes, str]] = (),
                logo: dict | None = None, notes: bool = False) -> EmailMultiAlternatives:
    """The body is the sender's message and nothing else.
    notes: attach the release notes document. The sender chooses it; nothing is attached by itself.
    files: extra attachments the sender added, [(name, content, mime type)], after the notes.
    logo: {name, data, contentType, size, align}, shown above the message; without one the email is plain text."""
    body = message.strip() + "\n"
    email = EmailMultiAlternatives(subject=f"{_product(release)} Release {release['version']} - release notes", body=body,
                                   to=to, cc=cc, reply_to=[reply_to] if reply_to else None)
    if notes:
        email.attach(file_name(release), notes_docx(release), release_docx.MIME_TYPE)
    for name, content, mimetype in files:
        email.attach(name, content, mimetype)
    if logo:
        _add_logo(email, logo)
    return email


def preview(release: dict, email: EmailMultiAlternatives, notes: bool) -> dict:
    """What `email` (from build_email) says, and with notes the text of the document attached to it (else None),
    to check before sending."""
    text = release_docx.without_links

    def pictures(holder: dict) -> int:
        return sum(i["contentType"] in release_docx.PICTURE_TYPES for i in holder.get("images") or [])

    return {
        "from": email.from_email, "replyTo": email.reply_to, "to": email.to, "cc": email.cc,
        "subject": email.subject, "body": email.body.strip(),
        "attachment": {"name": email.attachments[0][0], "size": len(email.attachments[0][1])} if notes else None,
        "document": {
            **_heading(release), "summary": text(release.get("description")), "pictures": pictures(release),
            "highlights": [text(line) for line in release["highlights"]],
            "sections": [{"heading": HEADINGS[category],
                          "items": [{"jiraId": i.get("jiraId"), "title": text(i["title"]),
                                     "description": text(i.get("description")), "pictures": pictures(i)} for i in items]}
                         for category, items in _grouped(release)],
            "knownIssues": [text(line) for line in release["knownIssues"]],
            "upgradeNotes": [text(line) for line in release["upgradeNotes"]],
        } if notes else None,
    }
