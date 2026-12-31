"""One release's notes as a Word document (release_docx.py), and the email about it, with the document only if asked.

Built from release_json (the same data the site shows), with its approved changes only: callers pass approved_only().
Screenshots are in the document as pictures; what is too large to send, and every video, is a link (email_links.py).
"""
import re
from datetime import date
from email.message import MIMEPart
from html import escape

from django.core.mail import EmailMultiAlternatives

from ..models import CATEGORY_ORDER, ReleaseImage
from . import email_links, image_store, release_docx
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


def _media(release: dict):
    """Every screenshot and video of the release, with the change it belongs to (None: the gallery)."""
    for holder in (release, *release["items"]):
        for image in holder.get("images") or []:
            yield image, None if holder is release else holder


def _with_pictures(release: dict, *, screenshots: bool = True) -> dict:
    """The release with "pictures" on it and on each change: its screenshots read from disk (if wanted), its videos as links."""
    def shown(image: dict) -> bool:
        return image_store.is_video(image["contentType"]) or screenshots and image["contentType"] in release_docx.PICTURE_TYPES

    wanted = [i["id"] for holder in (release, *release["items"]) for i in holder.get("images") or []
              if shown(i)]
    names = dict(ReleaseImage.objects.filter(pk__in=wanted).values_list("id", "file_name")) if wanted else {}

    def pictures(holder: dict) -> list[dict]:
        paths = [(i, image_store.path_for(names[i["id"]])) for i in holder.get("images") or [] if i["id"] in names]
        return [{"contentType": i["contentType"], "caption": i.get("caption"),
                 **({"url": email_links.url(email_links.for_release_image(i["id"])), "until": email_links.until()}
                    if image_store.is_video(i["contentType"]) else {"data": path.read_bytes()})} for i, path in paths if path]

    return {**release, "pictures": pictures(release), "items": [{**i, "pictures": pictures(i)} for i in release["items"]]}


def _heading(release: dict) -> dict:
    count = len(release["items"])
    return {"title": f"{_product(release)} Release {release['version']}",
            "when": f"{_when(release)} · {count} {'change' if count == 1 else 'changes'}"}


def notes_docx(release: dict, *, pictures: bool = True) -> bytes:
    """The attachment: a Word document, its videos as links. pictures=False leaves the screenshots out."""
    release = _with_pictures(release, screenshots=pictures)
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


# What an email carries, all together. In an email files grow by a third (base64): 10 MB is sent as about 13.7 MB, well
# under the 25 MB Gmail and most mail servers take. Pictures that don't fit, and every video, are sent as links.
MAX_ATTACHED_BYTES = 10 * 1024 * 1024


class TooLarge(ValueError):
    pass


def _size(size: int) -> str:
    return f"{max(1, round(size / 1024))} KB" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f} MB"


def _release_links(release: dict, *, pictures: bool) -> list[dict]:
    """Links to the release's videos and WebP pictures, which a Word document can't show; pictures: to all of them."""
    wanted = [(image, item) for image, item in _media(release)
              if pictures or image["contentType"] not in release_docx.PICTURE_TYPES]
    names = dict(ReleaseImage.objects.filter(pk__in=[i["id"] for i, _ in wanted]).values_list("id", "file_name")) if wanted else {}
    links = []
    for image, item in wanted:
        path = image_store.path_for(names[image["id"]]) if image["id"] in names else None
        if path:
            kind = "Video" if image_store.is_video(image["contentType"]) else "Screenshot"
            about = image.get("caption") or (item and release_docx.without_links(item["title"])) or f"release {release['version']}"
            links.append({"name": f"{kind}: {' '.join(about.split())}", "size": path.stat().st_size,
                          "url": email_links.url(email_links.for_release_image(image["id"]))})
    return links


def pack(release: dict, *, notes: bool, files=(), media=(), logo: dict | None = None) -> dict:
    """What is attached and what is linked: {"notes": bytes | None, "files": [(name, content, mime type)],
    "links": [{name, size, url}], "picturesLinked": bool}.
    files: documents, always attached. media: [{token, path, name, contentType}] uploaded for this email (email_links).
    Pictures are attached while everything fits MAX_ATTACHED_BYTES, the smallest first."""
    used = sum(len(content) for _, content, _ in files) + (len(logo["data"]) if logo else 0)
    document, pictures_linked, links = None, False, []
    if notes:
        document = notes_docx(release)
        if used + len(document) > MAX_ATTACHED_BYTES and any(i["contentType"] in release_docx.PICTURE_TYPES for i, _ in _media(release)):
            document, pictures_linked = notes_docx(release, pictures=False), True
        links = _release_links(release, pictures=pictures_linked)
        used += len(document)
    if used > MAX_ATTACHED_BYTES:
        raise TooLarge(f"The attached documents are larger than {MAX_ATTACHED_BYTES // (1024 * 1024)} MB together, which mail servers "
                       "refuse. Remove one, or send them in separate emails.")
    fits = set()
    for one in sorted(media, key=lambda m: m["path"].stat().st_size):
        size = one["path"].stat().st_size
        if not image_store.is_video(one["contentType"]) and used + size <= MAX_ATTACHED_BYTES:
            fits.add(one["token"])
            used += size
    links += [{"name": m["name"], "size": m["path"].stat().st_size, "url": email_links.url(m["token"])}
              for m in media if m["token"] not in fits]
    attached = [*files, *((m["name"], m["path"].read_bytes(), m["contentType"]) for m in media if m["token"] in fits)]
    return {"notes": document, "files": attached, "links": links, "picturesLinked": pictures_linked}


def _links_until() -> str:
    day = email_links.until()
    return f"These links work until {day:%B} {day.day}, {day.year}."


def _add_html(email: EmailMultiAlternatives, message: str, links: list[dict], logo: dict | None) -> None:
    """The same message as HTML: the logo above it, the links by name under it. The logo travels in the email: nothing is
    loaded from a server."""
    top = bottom = ""
    if logo:
        width, height = logo["size"]
        top = (f'<p align="{logo["align"]}" style="margin:0 0 20px;text-align:{logo["align"]}"><img src="cid:logo" '
               f'alt="{escape(logo["name"])}" width="{width}" height="{height}"></p>')
    if links:
        rows = "".join(f'<li style="margin:0 0 6px"><a href="{escape(link["url"])}">{escape(link["name"])}</a> ({_size(link["size"])})</li>'
                       for link in links)
        bottom = (f'<p style="margin:20px 0 6px"><strong>{LINKS_HEADING}</strong></p><ul style="margin:0;padding-left:20px">{rows}</ul>'
                  f'<p style="color:#6b7280;font-size:12px">{_links_until()}</p>')
    text = escape(message.strip()).replace("\n", "<br>\n")
    email.attach_alternative(
        '<html><body style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#1f2937">'
        f"{top}<div>{text}</div>{bottom}</body></html>", "text/html")
    if logo:
        maintype, subtype = logo["contentType"].split("/")
        part = MIMEPart()
        part.set_content(logo["data"], maintype=maintype, subtype=subtype, cid="<logo>", disposition="inline",
                         filename=f"logo.{release_docx.PICTURE_TYPES[logo['contentType']]}")
        email.attach(part)


LINKS_HEADING = "Images and videos"


def build_email(release: dict, *, to: list[str], cc: list[str], message: str, packed: dict,
                reply_to: str | None = None, logo: dict | None = None) -> EmailMultiAlternatives:
    """The body is the sender's message, and under it the links to what is too large to attach.
    packed: from pack(): the notes document if the sender chose it, the sender's files, and the links.
    logo: {name, data, contentType, size, align}, shown above the message. Without a logo and links it is plain text."""
    links = packed["links"]
    body = message.strip() + "\n"
    if links:
        rows = "".join(f"- {link['name']} ({_size(link['size'])}): {link['url']}\n" for link in links)
        body = f"{body}\n{LINKS_HEADING}:\n{rows}\n{_links_until()}\n".lstrip()
    email = EmailMultiAlternatives(subject=f"{_product(release)} Release {release['version']} - release notes", body=body,
                                   to=to, cc=cc, reply_to=[reply_to] if reply_to else None)
    if packed["notes"] is not None:
        email.attach(file_name(release), packed["notes"], release_docx.MIME_TYPE)
    for name, content, mimetype in packed["files"]:
        email.attach(name, content, mimetype)
    if logo or links:
        _add_html(email, message, links, logo)
    return email


def preview(release: dict, email: EmailMultiAlternatives, message: str, packed: dict) -> dict:
    """What `email` (from build_email) says, carries and links to, and with the notes the text of the document attached to
    it (else None), to check before sending."""
    text, notes = release_docx.without_links, packed["notes"]

    def pictures(holder: dict) -> int:
        return 0 if packed["picturesLinked"] else sum(i["contentType"] in release_docx.PICTURE_TYPES for i in holder.get("images") or [])

    return {
        "from": email.from_email, "replyTo": email.reply_to, "to": email.to, "cc": email.cc,
        "subject": email.subject, "body": message.strip(),
        "attachment": {"name": file_name(release), "size": len(notes)} if notes is not None else None,
        "files": [{"name": name, "size": len(content)} for name, content, _ in packed["files"]],
        "links": packed["links"], "linksUntil": _links_until() if packed["links"] else None,
        "linksLocal": bool(packed["links"]) and email_links.only_on_this_computer(),
        "picturesLinked": packed["picturesLinked"],
        "document": {
            **_heading(release), "summary": text(release.get("description")), "pictures": pictures(release),
            "highlights": [text(line) for line in release["highlights"]],
            "sections": [{"heading": HEADINGS[category],
                          "items": [{"jiraId": i.get("jiraId"), "title": text(i["title"]),
                                     "description": text(i.get("description")), "pictures": pictures(i)} for i in items]}
                         for category, items in _grouped(release)],
            "knownIssues": [text(line) for line in release["knownIssues"]],
            "upgradeNotes": [text(line) for line in release["upgradeNotes"]],
        } if notes is not None else None,
    }
