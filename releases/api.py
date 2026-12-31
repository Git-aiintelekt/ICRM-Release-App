"""Release endpoints, same URLs and JSON as python-backend.

Signed in: GET /api/releases, /api/releases/<id>, /api/releases/version/<version>, /api/release-images/<id>
Public:   GET /api/public/releases, /api/public/releases/version/<version>, /api/public/release-images/<id>,
          /api/public/product, only while PUBLIC_RELEASE_NOTES=true (404 otherwise): the same release notes without Jira
          numbers, for the public page, and POST /api/public/assistant/ask, its robot. ?key=<the product's public key> picks the product or client (never its id).
Admins:   POST /api/admin/releases/parse (read a .docx or .csv, save nothing), POST /api/admin/releases (publish),
          and the edit endpoints below; POST /api/admin/releases/<id>/items/import adds a CSV's changes to a version. Every edit returns the whole updated release.
          GET /api/admin/releases/<id>/notes-file and POST /api/admin/releases/<id>/email: one release's notes as a
          Word document, downloaded or emailed as an attachment, with its approved changes only.
          GET /api/admin/releases/<id>/code-changes?key=CT-1: the files changed for a Jira issue of the version, with the
          lines before and after, read live from its commits; .../code-changes/file (key repeated, lines=1) as a Word document.
          POST /api/admin/email-files keeps a picture or video for an email, which attaches it or links to it
          (GET /api/public/email-files/<token>, for whoever has the link).
          GET/POST /api/admin/email-logos, DELETE .../<id> and GET .../<id>/image: the logos an email can have on top.
          POST /api/admin/release-items/<id>/approval and /api/admin/releases/<id>/approval {approved} (super admins): approve one
          change or all of them, or move them back to draft.
          POST /api/admin/release-items/<id>/safe {safe}: show a change that was hidden for sensitive information.
Products: GET /api/products (signed in; the header's product and client pickers); admins POST /api/admin/products
          (with parentId: a client of that product), DELETE /api/admin/products/<id> and POST
          /api/admin/products/<id>/public-key (a new public link; the old one stops working). Every release call
          is about the product or client of the request (products.from_request).
"""
import logging
import mimetypes
import re
import smtplib
from pathlib import Path

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Max
from django.http import FileResponse, Http404, HttpResponse, StreamingHttpResponse
from django.utils import timezone
from django.utils.http import content_disposition_header
from rest_framework import exceptions, serializers, status
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from audit import models as audit
from audit.service import record
from accounts.areas import can_open
from accounts.authentication import BearerTokenAuthentication
from config.api import (AiThrottle, AssistantThrottle, CamelCaseJSONParser, CanOpen, IsAdmin, IsSignedIn, IsSuperAdmin, NotFound,
                        PublicReadThrottle, bad_request, not_found)
from config.mail import delivery_mode
from integrations import code_changes, release_generator, release_sync, scope
from integrations.http import IntegrationError
from integrations.models import ROBOT_MENU

from . import access, products
from .models import CATEGORY_ORDER, Category, EmailContact, EmailLogo, EmailTemplate, Product, ReleaseImage, ReleaseItem, ReleaseUpload, ReleaseVersion, Status
from .models import new_public_key as new_key
from .services import ai_assistant, app_assistant, code_changes_docx, email_links, file_check, image_store, release_docx, release_email, sensitive
from .services.csv_parser import NO_VERSION, CsvParseError, parse_csv
from .services.docx_parser import MAX_BYTES, DocxParseError, parse_docx
from .services.latest import refresh_latest
from .services.release_json import all_releases_json, one_release_json, public_release_json, visible

log = logging.getLogger(__name__)

MAX_IMAGES = 40
MAX_RECIPIENTS = 20
MAX_LOGOS, MAX_LOGO_BYTES = 50, 1024 * 1024
# Files an admin adds to a release notes email, besides the notes themselves: documents and pictures here; pictures and
# videos that may go as links are uploaded one by one first (email_file_add). release_email.pack limits their size.
MAX_EMAIL_FILES = 10
EMAIL_FILE_TYPES = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".ppt", ".pptx", ".txt", ".png", ".jpg", ".jpeg",
                    ".gif", ".zip"}
EMAIL_PICTURES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif"}
VERSION_PATTERN = r"^[0-9A-Za-z][0-9A-Za-z._-]*$"
EXISTING_VERSION = ("{product} version {version} already exists. An upload can only add a new version: edit, add or delete its "
                    "changes on the Release Notes page, or delete the whole version first and upload it again.")


HIDDEN_VERSION = ("{product} version {version} is hidden because its release branch was removed, and its saved notes are kept. "
                  "Only a super admin can publish it again (that replaces the saved notes), or add the branch back on "
                  "the Repositories page to show them.")
ARCHIVED_VERSION = ("{product} version {version} is archived, so it can't be published again. Restore it on Settings → "
                    "Archive versions to show and edit it.")


# ---- Signed in: every user who has signed in reads the release notes ----

@api_view(["GET"])
@permission_classes([IsSignedIn])
def list_releases(request):
    """Changes with unchecked sensitive information are left out; ?hidden=1 includes them, marked, for admins."""
    product = products.from_request(request)
    release_sync.sync_in_background(product)  # new changes on the release branches show on the next view
    include = request.query_params.get("hidden") == "1" and bool(getattr(request.user, "is_admin", False))
    return Response(access.limit_releases(all_releases_json(product, include_hidden=include),
                                          access.projects_for(request.user, product)))


def _release_or_404(**lookup) -> dict:
    body = one_release_json(**lookup)
    if body is None or body["version"] in scope.hidden_versions(body["productId"]):
        what = f"version {lookup['version']}" if "version" in lookup else f"id {lookup['pk']}"
        raise NotFound(f"Release not found for {what}")
    return visible(body)


def _for_reader(user, release: dict) -> dict:
    """The release as this person may see it: 404 for a product, or a version, that isn't theirs."""
    allowed = access.for_user(user)
    if allowed is None:
        return release
    projects = allowed.get(release["productId"])
    if projects is not None:
        release = access.limit_release(release, projects)
        if release["items"] or not projects:
            return release
    raise NotFound("Release not found.")


@api_view(["GET"])
@permission_classes([IsSignedIn])
def release_by_id(request, release_id):
    return Response(_for_reader(request.user, _release_or_404(pk=release_id)))


@api_view(["GET"])
@permission_classes([IsSignedIn])
def release_by_version(request, version):
    return Response(_for_reader(request.user, _release_or_404(version=version, product=products.from_request(request))))


def _signed_in_user(request):
    """From the Django session (what an <img> tag sends) or the app's Bearer token; None when not signed in."""
    if request.user.is_authenticated:
        return None if request.user.must_change_password else request.user
    try:
        found = BearerTokenAuthentication().authenticate(request)
    except exceptions.APIException:
        return None
    return found[0] if found else None


def _may_see_image(user, image_id) -> bool:
    """A screenshot follows its release notes: the person's products, and the Jira projects they're limited to."""
    allowed = access.for_user(user)
    if allowed is None:
        return True
    image = ReleaseImage.objects.select_related("release_version__product", "release_item").filter(pk=image_id).first()
    projects = allowed.get(image.release_version.product_id) if image else None
    if projects is None:
        return False
    if image.release_item_id is None:  # the gallery: access.limit_release
        return not projects or image.release_version.product.parent_id is not None
    return access.key_allowed(image.release_item.jira_id, projects)


RANGE_PATTERN = re.compile(r"^bytes=(\d*)-(\d*)$")


def _byte_range(header: str, size: int) -> tuple[int, int] | None:
    """(first, last) of a single "Range: bytes=..." header; None when there is none or it can't be served."""
    match = RANGE_PATTERN.match(header.strip())
    if not match or match.groups() == ("", ""):
        return None
    first, last = match.groups()
    if first == "":  # bytes=-500: the last 500 bytes
        return max(size - int(last), 0), size - 1
    first, last = int(first), min(int(last), size - 1) if last else size - 1
    return (first, last) if first <= last else None


def _file_chunks(path, first: int, length: int, chunk_size: int = 64 * 1024):
    with open(path, "rb") as f:
        f.seek(first)
        while length > 0:
            data = f.read(min(chunk_size, length))
            if not data:
                break
            length -= len(data)
            yield data


def _image_response(request, image_id, cache_control: str):
    """The screenshot or video file."""
    image = ReleaseImage.objects.filter(pk=image_id).first()
    path = image_store.path_for(image.file_name) if image else None
    if path is None:
        raise Http404("Image not found.")
    return _media_response(request, path, image.content_type, cache_control)


def _media_response(request, path, content_type: str, cache_control: str):
    """A stored picture or video. Range requests get 206 and that part only: browsers need it to play videos."""
    size = path.stat().st_size
    byte_range = _byte_range(request.headers.get("Range", ""), size) if size else None
    if byte_range:
        first, last = byte_range
        response = StreamingHttpResponse(_file_chunks(path, first, last - first + 1), status=206,
                                         content_type=content_type)
        response["Content-Range"] = f"bytes {first}-{last}/{size}"
        response["Content-Length"] = str(last - first + 1)
    else:
        response = FileResponse(open(path, "rb"), content_type=content_type)
    response["Accept-Ranges"] = "bytes"
    response["Cache-Control"] = cache_control
    response["X-Content-Type-Options"] = "nosniff"
    return response


def release_image(request, image_id):
    """Screenshots need a signed-in user, like the release notes they belong to."""
    user = _signed_in_user(request)
    if user is None:
        return HttpResponse("Sign in to see this screenshot.", status=401, content_type="text/plain")
    if not _may_see_image(user, image_id):
        raise Http404("Image not found.")
    return _image_response(request, image_id, "private, max-age=86400")


# ---- Public: the release notes page anyone can open, while PUBLIC_RELEASE_NOTES=true ----

def _public_or_404() -> None:
    if not settings.PUBLIC_RELEASE_NOTES:
        raise Http404("Not found.")


@api_view(["GET"])
@throttle_classes([PublicReadThrottle])
def public_releases(request):
    _public_or_404()
    product = products.from_public_request(request)
    release_sync.sync_in_background(product)
    return Response(public_release_json(all_releases_json(product), request.query_params.get("key")))


@api_view(["GET"])
@throttle_classes([PublicReadThrottle])
def public_release_by_version(request, version):
    _public_or_404()
    product = products.from_public_request(request)
    found = public_release_json([_release_or_404(version=version, product=product)], request.query_params.get("key"))
    if not found:  # every change is still a draft
        raise NotFound(f"Release not found for version {version}")
    return Response(found[0])


@api_view(["GET"])
@throttle_classes([PublicReadThrottle])
def public_product(request):
    """What the public page's header shows for its link: the product's or client's name, its latest version, and whether
    the robot is on (Settings -> Menu)."""
    _public_or_404()
    product = products.from_public_request(request)
    latest = ReleaseVersion.objects.filter(product_id=product.id, latest=True, items__approved=True).values_list("version", flat=True).first()
    return Response({"label": product.label, "latestVersion": latest, "robot": ROBOT_MENU not in scope.hidden_menus()})


class AskSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=500, allow_blank=True)


@api_view(["POST"])
@throttle_classes([AssistantThrottle])
def public_assistant_ask(request):
    """The robot on the public page (?key=): answers from that page's release notes only; no Jira, no AI."""
    _public_or_404()
    product = products.from_public_request(request)
    if ROBOT_MENU in scope.hidden_menus():
        raise not_found("The assistant is turned off.")
    return Response(app_assistant.answer_public(_valid(AskSerializer, request)["question"], product=product))


def public_release_image(request, image_id):
    """A screenshot of the link's product or client (?key=), as public as its release notes: of an approved change, or the
    gallery of a version with one. Any other is a 404, so screenshot numbers can't be tried one by one."""
    _public_or_404()
    try:
        product = products.from_public_request(Request(request))
    except exceptions.NotFound:
        raise Http404("Image not found.")
    images = ReleaseImage.objects.filter(pk=image_id, release_version__product_id=product.id)
    hidden = scope.hidden_versions(product.id)
    if hidden:
        images = images.exclude(release_version__version__in=hidden)
    image = images.select_related("release_item").first()
    if image is None or not _is_approved(image):
        raise Http404("Image not found.")
    return _image_response(request, image_id, "public, max-age=86400")


def _is_approved(image: ReleaseImage) -> bool:
    """A screenshot of an approved change, or the gallery of a version with one."""
    if image.release_item_id is not None:
        return image.release_item.approved and not sensitive.unchecked(image.release_item)
    return ReleaseItem.objects.filter(release_version_id=image.release_version_id, approved=True).exists()


def email_linked_file(request, token):
    """The picture or video a release notes email links to (services/email_links.py), for whoever has the link: no sign-in,
    also while the public page is off. A screenshot of the release notes opens only while it is still approved there;
    archiving its version doesn't end links already sent."""
    try:
        found = email_links.read(token)
        if "r" in found:
            image = ReleaseImage.objects.select_related("release_version", "release_item").filter(pk=found["r"]).first()
            path = image_store.path_for(image.file_name) if image else None
            if path is None or not _is_approved(image) \
                    or image.release_version.version in scope.replaceable_versions(image.release_version.product_id):
                raise email_links.LinkError("No longer shown.")
            found = {"path": path, "name": path.name, "contentType": image.content_type}
    except email_links.LinkError:
        return HttpResponse("This link has ended or isn't valid. Ask the person who sent the email for a new one.",
                            status=404, content_type="text/plain")
    response = _media_response(request, found["path"], found["contentType"], "private, max-age=3600")
    response["Content-Disposition"] = content_disposition_header(False, found["name"])
    response["X-Robots-Tag"] = "noindex"
    return response


# ---- Shared helpers ----

def _lines(values) -> str | None:
    text = "\n".join(v.strip().replace("\n", " ") for v in values or [] if v and v.strip())
    return text or None


def _text(value) -> str | None:
    return (value or "").strip() or None


def _get_release(release_id) -> ReleaseVersion:
    release = ReleaseVersion.objects.filter(pk=release_id).first()
    if release is None:
        raise not_found("Release not found.")
    return release


def _get_item(item_id) -> ReleaseItem:
    item = ReleaseItem.objects.select_related("release_version").filter(pk=item_id).first()
    if item is None:
        raise not_found("Change not found.")
    return item


def _get_image(image_id) -> ReleaseImage:
    image = ReleaseImage.objects.select_related("release_version", "release_item").filter(pk=image_id).first()
    if image is None:
        raise not_found("Screenshot not found.")
    return image


def _edited(request, release: ReleaseVersion, details: str) -> None:
    ReleaseVersion.objects.filter(pk=release.pk).update(edited_at=timezone.now(), updated_at=timezone.now())
    record(request, audit.RELEASE_EDIT, request.user, target=str(release), details=details)


def _next_order(release: ReleaseVersion, category: str) -> int:
    return (release.items.filter(category=category).aggregate(m=Max("display_order"))["m"] or 0) + 1


def _valid(serializer_class, request, **kwargs):
    serializer = serializer_class(data=request.data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


# ---- Admin: Word document upload ----

class ParsedImageSerializer(serializers.Serializer):
    # data: URL so the preview can show it without another request; stored on publish.
    data_url = serializers.CharField(max_length=7_500_000)
    caption = serializers.CharField(max_length=255, required=False, allow_null=True, allow_blank=True)


class ParsedItemSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=Category.values)
    title = serializers.CharField(min_length=1, max_length=500)
    description = serializers.CharField(max_length=ReleaseItem.DESCRIPTION_MAX, required=False, allow_null=True, allow_blank=True)
    jira_id = serializers.CharField(max_length=20, required=False, allow_null=True, allow_blank=True)
    images = ParsedImageSerializer(many=True, required=False, default=list, max_length=MAX_IMAGES)


class SourceBranchSerializer(serializers.Serializer):
    repository = serializers.CharField(max_length=100)
    branch = serializers.CharField(max_length=200)


class PublishSerializer(serializers.Serializer):
    """Required: version and at least one change. Everything else is optional."""

    file_name = serializers.CharField(min_length=1, max_length=255)
    version = serializers.RegexField(VERSION_PATTERN, min_length=1, max_length=50)
    release_date = serializers.DateField()
    status = serializers.ChoiceField(choices=Status.values, default=Status.RELEASED)
    planned_label = serializers.CharField(max_length=100, required=False, allow_null=True, allow_blank=True)
    summary = serializers.CharField(max_length=1000, required=False, default="", allow_blank=True)
    highlights = serializers.ListField(child=serializers.CharField(allow_blank=True), required=False, default=list, max_length=50)
    known_issues = serializers.ListField(child=serializers.CharField(allow_blank=True), required=False, default=list, max_length=100)
    upgrade_notes = serializers.ListField(child=serializers.CharField(allow_blank=True), required=False, default=list, max_length=100)
    images = ParsedImageSerializer(many=True, required=False, default=list, max_length=MAX_IMAGES)
    items = ParsedItemSerializer(many=True, min_length=1)
    # Drafted from Bitbucket: the version's release branches, which the integration screens are then limited to.
    branches = SourceBranchSerializer(many=True, required=False, default=list, max_length=20)
    # Titles of drafted GitHub commits removed or renamed in the review: the branch sync mustn't add them back.
    left_out = serializers.ListField(child=serializers.CharField(max_length=500), required=False, default=list, max_length=2000)


@api_view(["POST"])
@permission_classes([CanOpen("import")])
@parser_classes([MultiPartParser, FormParser])
def parse_upload(request):
    """Read a Word document or CSV file and return the release it describes, without saving anything."""
    upload = request.FILES.get("file")
    name = (upload.name or "").lower() if upload else ""
    if not name.endswith((".docx", ".csv")):
        raise bad_request("Please upload a Word document (.docx) or a CSV file (.csv).")
    data = upload.read(MAX_BYTES + 1)
    try:
        parsed = parse_csv(data) if name.endswith(".csv") else parse_docx(data)
    except (DocxParseError, CsvParseError) as exc:
        raise bad_request(str(exc))
    product = products.from_request(request)
    existing = parsed.version is not None and ReleaseVersion.objects.filter(product=product, version=parsed.version).exists() \
        and parsed.version not in scope.replaceable_versions(product.id)
    return Response({
        "fileName": upload.name,
        "version": parsed.version,
        "releaseDate": parsed.release_date.isoformat() if parsed.release_date else None,
        "status": parsed.status,
        "plannedLabel": parsed.planned_label,
        "summary": parsed.summary,
        "highlights": parsed.highlights,
        "knownIssues": parsed.known_issues,
        "upgradeNotes": parsed.upgrade_notes,
        "images": parsed.images,
        "items": parsed.items,
        "warnings": parsed.warnings,
        "existingVersion": existing,
    })


def _store_images(release, images, item, saved: list[str]) -> None:
    siblings = release.images.filter(release_item=item) if item else release.images.filter(release_item__isnull=True)
    start = siblings.count()
    for order, image in enumerate(images, start=start + 1):
        try:
            file_name, content_type = image_store.save_data_url(image["data_url"])
        except image_store.ImageError as exc:
            raise bad_request(str(exc))
        saved.append(file_name)
        ReleaseImage.objects.create(release_version=release, release_item=item, file_name=file_name,
                                    content_type=content_type, caption=_text(image.get("caption")), display_order=order)


@api_view(["POST"])
@permission_classes([CanOpen("import")])
@parser_classes([CamelCaseJSONParser])
def publish(request):
    """Create a new version from reviewed upload items.

    An upload never overwrites or adds to a version that already exists: change that version's fixes one at a time
    (add / edit / delete), or delete the whole version first and upload it again. The exception is a version hidden
    because its release branch was removed: it counts as not published, so a super admin's publish replaces it.
    """
    body = _valid(PublishSerializer, request)
    product = products.from_request(request)
    existing = EXISTING_VERSION.format(product=product.label, version=body["version"])
    old = None
    if ReleaseVersion.objects.filter(product=product, version=body["version"]).exists():
        if body["version"] in scope.archived_versions(product.id):
            detail = ARCHIVED_VERSION.format(product=product.label, version=body["version"])
            return Response({"detail": detail}, status=status.HTTP_409_CONFLICT)
        if body["version"] not in scope.replaceable_versions(product.id):
            return Response({"detail": existing}, status=status.HTTP_409_CONFLICT)
        if not request.user.is_super_admin:  # replacing deletes the saved notes, as deleting a version does
            detail = HIDDEN_VERSION.format(product=product.label, version=body["version"])
            return Response({"detail": detail}, status=status.HTTP_409_CONFLICT)
        old = ReleaseVersion.objects.filter(product=product, version=body["version"]).first()
    saved_files: list[str] = []
    try:
        with transaction.atomic():
            if old is not None:
                record(request, audit.RELEASE_DELETE, request.user, target=str(old),
                       details="hidden version replaced by a new publish")
                release_sync.forget_removed(old)
                old.delete()
            scope.show_version(product.id, body["version"])
            scope.restore_version(product.id, body["version"])  # left by a deleted version of that number
            release = ReleaseVersion.objects.create(product=product, version=body["version"],
                                                    release_date=body["release_date"], description="", latest=False)
            release.description = body["summary"].strip()
            release.status = body["status"]
            release.planned_label = _text(body.get("planned_label")) if body["status"] == Status.UPCOMING else None
            release.highlights = _lines(body["highlights"])
            release.known_issues = _lines(body["known_issues"])
            release.upgrade_notes = _lines(body["upgrade_notes"])

            next_order = {c: _next_order(release, c) for c in CATEGORY_ORDER}
            added_at = timezone.now()  # one time for the whole upload: it stays together, in its own order
            for parsed in body["items"]:
                item = ReleaseItem.objects.create(
                    release_version=release, category=parsed["category"], title=parsed["title"].strip(),
                    description=_text(parsed.get("description")), jira_id=_text(parsed.get("jira_id")),
                    display_order=next_order[parsed["category"]], created_at=added_at,
                )
                next_order[parsed["category"]] += 1
                _store_images(release, parsed.get("images", []), item, saved_files)
            _store_images(release, body["images"], None, saved_files)
            for title in body["left_out"]:
                release_sync.remember_removed(release, None, title)

            release.save()
            refresh_latest(product)

            image_count = len(body["images"]) + sum(len(i.get("images", [])) for i in body["items"])
            ReleaseUpload.objects.create(release_version=release, file_name=body["file_name"],
                                         item_count=len(body["items"]), mode="new", uploaded_by=request.user)
            record(request, audit.RELEASE_PUBLISH, request.user, target=str(release),
                   details=f"new {len(body['items'])} items, {image_count} screenshots from {body['file_name']}")
            linked = release_generator.link_branches(product, release.version, body["branches"], request.user)
            if linked:
                record(request, audit.INTEGRATION_SCOPE, request.user, target=str(release),
                       details="added release branches " + ", ".join(linked))
    except IntegrityError:  # the same version was uploaded at the same moment
        for file_name in saved_files:
            image_store.delete(file_name)
        return Response({"detail": existing}, status=status.HTTP_409_CONFLICT)
    except Exception:
        for file_name in saved_files:
            image_store.delete(file_name)
        raise
    return Response(one_release_json(pk=release.pk), status=status.HTTP_201_CREATED)


# ---- Admin: edit a published release ----

class ReleaseDetailsSerializer(serializers.Serializer):
    """Only the fields sent are changed."""

    release_date = serializers.DateField(required=False, allow_null=True)
    status = serializers.ChoiceField(choices=Status.values, required=False, allow_null=True)
    planned_label = serializers.CharField(max_length=100, required=False, allow_null=True, allow_blank=True)
    summary = serializers.CharField(max_length=1000, required=False, allow_null=True, allow_blank=True)
    highlights = serializers.ListField(child=serializers.CharField(allow_blank=True), required=False, allow_null=True, max_length=50)
    known_issues = serializers.ListField(child=serializers.CharField(allow_blank=True), required=False, allow_null=True, max_length=100)
    upgrade_notes = serializers.ListField(child=serializers.CharField(allow_blank=True), required=False, allow_null=True, max_length=100)


class ItemSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=Category.values)
    title = serializers.CharField(min_length=1, max_length=500)
    description = serializers.CharField(max_length=ReleaseItem.DESCRIPTION_MAX, required=False, allow_null=True, allow_blank=True)
    jira_id = serializers.CharField(max_length=20, required=False, allow_null=True, allow_blank=True)


class CaptionSerializer(serializers.Serializer):
    caption = serializers.CharField(max_length=255, required=False, allow_null=True, allow_blank=True)


FIELD_NAMES = {"release_date": "date", "planned_label": "planned date", "known_issues": "known issues",
               "upgrade_notes": "upgrade notes"}


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAdmin])
def release_detail(request, release_id):
    release = _get_release(release_id)
    if request.method == "DELETE":
        if not request.user.is_super_admin:
            raise exceptions.PermissionDenied("Only a super admin can delete a whole version.")
        return _delete_release(request, release)
    body = _valid(ReleaseDetailsSerializer, request)
    changed = set(body)
    with transaction.atomic():
        if body.get("release_date"):
            release.release_date = body["release_date"]
        if body.get("status"):
            release.status = body["status"]
        if "planned_label" in changed:
            release.planned_label = _text(body["planned_label"])
        if release.status != Status.UPCOMING:
            release.planned_label = None
        if "summary" in changed:
            release.description = (body["summary"] or "").strip()
        for field in ("highlights", "known_issues", "upgrade_notes"):
            if field in changed:
                setattr(release, field, _lines(body[field]))
        release.edited_at = timezone.now()
        release.save()
        refresh_latest(release.product)  # a version that becomes "coming soon", or is released, can change which one is latest
        record(request, audit.RELEASE_EDIT, request.user, target=str(release),
               details="edited " + ", ".join(FIELD_NAMES.get(f, f) for f in sorted(changed)))
    return Response(one_release_json(pk=release.pk))


def _delete_release(request, release):
    with transaction.atomic():
        count = release.images.count()
        record(request, audit.RELEASE_DELETE, request.user, target=str(release), details=f"deleted with {count} screenshots")
        release_sync.forget_removed(release)
        scope.restore_version(release.product_id, release.version)
        unlinked = release_generator.unlink_version(release.product, release.version)
        if unlinked:
            record(request, audit.INTEGRATION_SCOPE, request.user, target=str(release),
                   details="removed release branches " + ", ".join(unlinked))
        release.delete()  # items, screenshots (and their files) and upload history go with it
        refresh_latest(release.product)
    return Response(status=status.HTTP_204_NO_CONTENT)


def _versions_json(product) -> list[dict]:
    """Every version of the product, archived ones too, newest first."""
    archived, hidden = scope.archived_versions(product.id), scope.replaceable_versions(product.id)
    found = ReleaseVersion.objects.filter(product_id=product.id).annotate(changes=Count("items")).order_by("-release_date", "-id")
    return [{"id": r.id, "version": r.version, "releaseDate": r.release_date.isoformat(), "status": r.status,
             "isLatest": r.latest, "changes": r.changes, "archived": r.version in archived,
             "hiddenWithBranch": r.version in hidden} for r in found]


@api_view(["GET"])
@permission_classes([CanOpen("integrations")])
def release_versions(request):
    """Settings → Archive versions: the product's versions, and which are archived."""
    return Response(_versions_json(products.from_request(request)))


class ArchiveSerializer(serializers.Serializer):
    archived = serializers.BooleanField()


@api_view(["POST"])
@permission_classes([CanOpen("integrations")])
def archive_release(request, release_id):
    """{archived}: true hides the version from every screen and keeps its notes; false shows it again. Answers the
    product's versions."""
    release = _get_release(release_id)
    archived = _valid(ArchiveSerializer, request)["archived"]
    with transaction.atomic():
        if archived:
            changed = scope.archive_version(release.product_id, release.version, request.user)
        else:
            changed = scope.restore_version(release.product_id, release.version)
        if changed:
            refresh_latest(release.product)  # an archived version is never the latest
            record(request, audit.RELEASE_EDIT, request.user, target=str(release),
                   details="archived" if archived else "restored from the archive")
    return Response(_versions_json(release.product))


@api_view(["POST"])
@permission_classes([IsAdmin])
def add_item(request, release_id):
    release = _get_release(release_id)
    body = _valid(ItemSerializer, request)
    with transaction.atomic():
        item = ReleaseItem.objects.create(
            release_version=release, category=body["category"], title=body["title"].strip(),
            description=_text(body.get("description")), jira_id=_text(body.get("jira_id")),
            display_order=_next_order(release, body["category"]), edited_at=timezone.now(),
        )
        _edited(request, release, f"added change {item.label}")
    return Response(one_release_json(pk=release.pk), status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsAdmin])
@parser_classes([MultiPartParser, FormParser])
def import_items(request, release_id):
    """Add every change in a CSV file to an existing version. Rows for a different version are left out."""
    release = _get_release(release_id)
    upload = request.FILES.get("file")
    if upload is None or not (upload.name or "").lower().endswith(".csv"):
        raise bad_request("Please upload a CSV file (.csv).")
    try:
        parsed = parse_csv(upload.read(MAX_BYTES + 1))
    except CsvParseError as exc:
        raise bad_request(str(exc))
    if parsed.version and parsed.version != release.version:
        raise bad_request(f"This CSV file is for version {parsed.version}, not {release.version}. "
                          f"Change its Version column, or leave it empty.")
    if not parsed.items:
        raise bad_request("No changes were found in the CSV file: it needs a Title column with at least one row.")
    with transaction.atomic():
        next_order = {c: _next_order(release, c) for c in CATEGORY_ORDER}
        added_at = timezone.now()  # one time for the whole file: it stays together, in its own order
        for parsed_item in parsed.items:
            ReleaseItem.objects.create(
                release_version=release, category=parsed_item["category"], title=parsed_item["title"],
                description=parsed_item["description"], jira_id=parsed_item["jira_id"],
                display_order=next_order[parsed_item["category"]], edited_at=added_at, created_at=added_at,
            )
            next_order[parsed_item["category"]] += 1
        ReleaseUpload.objects.create(release_version=release, file_name=upload.name[:255],
                                     item_count=len(parsed.items), mode="add", uploaded_by=request.user)
        _edited(request, release, f"added {len(parsed.items)} changes from {upload.name}")
    return Response({"release": one_release_json(pk=release.pk), "added": len(parsed.items),
                     # The changes go to this version: the file needs no Version column.
                     "warnings": [w for w in parsed.warnings if w != NO_VERSION]},
                    status=status.HTTP_201_CREATED)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAdmin])
def item_detail(request, item_id):
    item = _get_item(item_id)
    release = item.release_version
    with transaction.atomic():
        if request.method == "DELETE":
            label = item.label
            release_sync.remember_removed(release, item.jira_id, item.title)  # the branch sync mustn't add it back
            item.delete()  # its screenshots (and their files) go with it
            _edited(request, release, f"removed change {label}")
        else:
            body = _valid(ItemSerializer, request)
            if body["category"] != item.category:
                item.display_order = _next_order(release, body["category"])
            item.category = body["category"]
            old_title = item.title
            item.title = body["title"].strip()
            item.description = _text(body.get("description"))
            new_jira_id = _text(body.get("jira_id"))
            if not item.jira_id and (new_jira_id or old_title.strip().lower() != item.title.lower()):
                release_sync.remember_removed(release, None, old_title)  # perhaps a commit's change: not added again
            if (item.jira_id or "").upper() != (new_jira_id or "").upper():
                release_sync.remember_removed(release, item.jira_id)  # its old Jira issue is out of the release
            item.jira_id = new_jira_id
            item.edited_at = timezone.now()
            item.save()
            _edited(request, release, f"edited change {item.label}")
    return Response(one_release_json(pk=release.pk))


@api_view(["POST"])
@permission_classes([IsAdmin])
@parser_classes([MultiPartParser, FormParser])
def add_image(request, release_id):
    """Add a screenshot to a change (itemId) or to the release's gallery (no itemId)."""
    release = _get_release(release_id)
    upload = request.FILES.get("file")
    if upload is None:
        return Response({"timestamp": timezone.now().isoformat(), "status": 400, "error": "Bad Request",
                         "errors": {"file": "Field required"}}, status=400)
    caption = request.data.get("caption")
    if caption and len(caption) > 255:
        raise bad_request("The caption is longer than 255 characters.")
    item = None
    item_id = request.data.get("itemId")
    if item_id:
        try:
            item = _get_item(int(item_id))
        except ValueError:
            raise bad_request("itemId must be a number.")
        if item.release_version_id != release.id:
            raise bad_request("That change belongs to another release.")
    try:
        file_name, content_type = image_store.save_bytes(upload.read(image_store.MAX_UPLOAD_BYTES + 1))
    except image_store.ImageError as exc:
        raise bad_request(str(exc))
    try:
        with transaction.atomic():
            siblings = release.images.filter(release_item=item) if item else release.images.filter(release_item__isnull=True)
            ReleaseImage.objects.create(
                release_version=release, release_item=item, file_name=file_name, content_type=content_type,
                caption=_text(caption), display_order=(siblings.aggregate(m=Max("display_order"))["m"] or 0) + 1,
            )
            if item:
                ReleaseItem.objects.filter(pk=item.pk).update(edited_at=timezone.now())
            _edited(request, release, f"added a screenshot to {item.label if item else 'the gallery'}")
    except Exception:
        image_store.delete(file_name)
        raise
    return Response(one_release_json(pk=release.pk), status=status.HTTP_201_CREATED)


@api_view(["PATCH", "DELETE"])
@permission_classes([IsAdmin])
def image_detail(request, image_id):
    image = _get_image(image_id)
    release = image.release_version
    with transaction.atomic():
        if request.method == "DELETE":
            where = image.release_item.label if image.release_item else "the gallery"
            image.delete()  # the file is removed after the commit
            _edited(request, release, f"removed a screenshot from {where}")
        else:
            image.caption = _text(_valid(CaptionSerializer, request).get("caption"))
            image.save(update_fields=["caption"])
            _edited(request, release, "edited a screenshot caption")
    return Response(one_release_json(pk=release.pk))


class ApprovalSerializer(serializers.Serializer):
    approved = serializers.BooleanField()


@api_view(["POST"])
@permission_classes([IsSuperAdmin])
def approve_item(request, item_id):
    """Approve one change, or move it back to draft. Super admins only: admins write and edit, they don't approve."""
    item = _get_item(item_id)
    approved = _valid(ApprovalSerializer, request)["approved"]
    if approved and sensitive.unchecked(item):
        raise bad_request("This change has sensitive information: edit it, or mark it as safe, before approving it.")
    if item.approved != approved:
        with transaction.atomic():
            item.approved = approved
            item.save(update_fields=["approved", "updated_at"])
            _edited(request, item.release_version, f"{'approved' if approved else 'moved to draft:'} change {item.label}")
    return Response(one_release_json(pk=item.release_version_id))


@api_view(["POST"])
@permission_classes([IsSuperAdmin])
def approve_release(request, release_id):
    """Approve every change of the release (not the ones hidden for sensitive information), or move all back to draft."""
    release = _get_release(release_id)
    approved = _valid(ApprovalSerializer, request)["approved"]
    with transaction.atomic():
        items = release.items.filter(approved=not approved)
        if approved:
            items = items.exclude(pk__in=[i.pk for i in items if sensitive.unchecked(i)])
        count = items.update(approved=approved, updated_at=timezone.now())
        if count:
            _edited(request, release, f"{'approved' if approved else 'moved to draft:'} {count} changes")
    return Response(one_release_json(pk=release.pk))


class SafeSerializer(serializers.Serializer):
    safe = serializers.BooleanField()


@api_view(["POST"])
@permission_classes([IsAdmin])
def mark_item_safe(request, item_id):
    """Show a change that was hidden for sensitive information (its text was checked), or hide it again. Changing the
    text later has it checked again."""
    item = _get_item(item_id)
    safe = _valid(SafeSerializer, request)["safe"]
    with transaction.atomic():
        item.sensitive_cleared = sensitive.fingerprint(item.title, item.description) if safe else None
        item.save(update_fields=["sensitive_cleared", "updated_at"])
        kinds = ", ".join(sorted({f["kind"].lower() for f in sensitive.find(item.title, item.description)}))
        _edited(request, item.release_version,
                f"{'marked as safe' if safe else 'hid again'} change {item.label} ({kinds or 'nothing found'})")
    return Response(one_release_json(pk=item.release_version_id))


# ---- Release notes as a file: download, or email as an attachment ----

def _approved_release(release_id) -> dict:
    """The release with its approved changes only; refused while every change is still a draft."""
    release = release_email.approved_only(_release_or_404(pk=release_id))
    if not release["items"]:
        raise bad_request("No change of this release is approved yet. A super admin approves them on the Release Notes page first: "
                          "only approved ones go into the document.")
    return release


@api_view(["GET"])
@permission_classes([IsAdmin])
def release_notes_file(request, release_id):
    release = _approved_release(release_id)
    response = HttpResponse(release_email.notes_docx(release), content_type=release_docx.MIME_TYPE)
    response["Content-Disposition"] = f'attachment; filename="{release_email.file_name(release)}"'
    return response


MAX_CODE_KEYS = 30


def _code_changes(release: dict, keys: list[str]) -> list[dict]:
    """code_changes.for_issues for Jira issues of this release; any other key is refused."""
    keys = list(dict.fromkeys(k.strip().upper() for k in keys if k.strip()))
    known = {(i.get("jiraId") or "").upper() for i in release["items"]}
    if not keys:
        raise bad_request("Choose a Jira issue.")
    if len(keys) > MAX_CODE_KEYS:
        raise bad_request(f"Choose at most {MAX_CODE_KEYS} Jira issues.")
    wrong = [k for k in keys if k not in known]
    if wrong:
        raise bad_request(f"{', '.join(wrong)[:200]} isn't a change of version {release['version']} that can be used here.")
    product = Product.objects.select_related("parent").get(pk=release["productId"])
    try:
        return code_changes.for_issues(product, release["version"], keys)
    except code_changes.TooMany as exc:
        raise bad_request(str(exc))
    except IntegrationError as exc:
        error = exceptions.APIException(str(exc))
        error.status_code = exc.status
        raise error


def _code_document(release: dict, issues: list[dict], lines: bool) -> tuple[str, bytes, int]:
    """(file name, document, values hidden in it)."""
    titles = {(i.get("jiraId") or "").upper(): i["title"] for i in release["items"]}
    data, hidden = code_changes_docx.build(product=release["productName"], version=release["version"], issues=issues,
                                           titles=titles, lines=lines)
    return release_email.file_name(release).replace("release-notes", "code-changes"), data, hidden


@api_view(["GET"])
@permission_classes([CanOpen("commits")])
def release_code_changes(request, release_id):
    """Source code, so for admins who have the Commits page only."""
    return Response(_code_changes(_release_or_404(pk=release_id), [request.query_params.get("key") or ""])[0])


@api_view(["GET"])
@permission_classes([CanOpen("commits")])
def release_code_changes_file(request, release_id):
    release = _release_or_404(pk=release_id)
    issues = _code_changes(release, request.query_params.getlist("key"))
    name, data, _ = _code_document(release, issues, request.query_params.get("lines") == "1")
    response = HttpResponse(data, content_type=release_docx.MIME_TYPE)
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


class ReleaseEmailSerializer(serializers.Serializer):
    to = serializers.ListField(child=serializers.EmailField(max_length=191), min_length=1, max_length=MAX_RECIPIENTS)
    cc = serializers.ListField(child=serializers.EmailField(max_length=191), required=False, default=list,
                               max_length=MAX_RECIPIENTS)
    message = serializers.CharField(required=False, allow_blank=True, default="", max_length=2000)
    logo = serializers.IntegerField(required=False, allow_null=True, default=None)  # an EmailLogo id
    align = serializers.ChoiceField(choices=["left", "center", "right"], default="left")  # where the logo goes
    notes = serializers.BooleanField(default=False)  # attach the release notes document
    # Attach the files changed for these Jira issues; diff: with the lines before and after.
    code = serializers.ListField(child=serializers.CharField(max_length=60), required=False, default=list, max_length=MAX_CODE_KEYS)
    diff = serializers.BooleanField(default=False)
    # Pictures and videos uploaded for this email: the tokens email_file_add answered with.
    media = serializers.ListField(child=serializers.CharField(max_length=1000), required=False, default=list, max_length=MAX_EMAIL_FILES)


def email_files(request) -> list[tuple[str, bytes, str]]:
    """The files attached to the email form (multipart "files"), checked: at most MAX_EMAIL_FILES, only
    EMAIL_FILE_TYPES, the content what the name says and nothing in it that runs (services/file_check.py).
    Names are reduced to their last part."""
    uploads = request.FILES.getlist("files") if hasattr(request, "FILES") else []
    if len(uploads) > MAX_EMAIL_FILES:
        raise bad_request(f"Attach at most {MAX_EMAIL_FILES} files.")
    if sum(f.size for f in uploads) > release_email.MAX_ATTACHED_BYTES:  # before reading them
        raise bad_request(f"The attached documents are larger than {release_email.MAX_ATTACHED_BYTES // (1024 * 1024)} MB together.")
    files = []
    for upload in uploads:
        name = re.sub(r"[\\/\r\n\t\x00]", "_", upload.name.replace("\\", "/").rsplit("/", 1)[-1]).strip()[:150] or "file"
        suffix = Path(name).suffix.lower()
        if suffix not in EMAIL_FILE_TYPES:
            raise bad_request(f"{name}: this kind of file can't be attached. Allowed: "
                              f"{', '.join(sorted(t[1:] for t in EMAIL_FILE_TYPES))}.")
        data = upload.read()
        content_type = EMAIL_PICTURES.get(suffix)
        try:
            if content_type is None:
                file_check.check_attachment(name, suffix, data)
            elif image_store.sniff(data) != content_type:
                raise bad_request(f"{name}: the file is damaged, or isn't really a {suffix[1:]} picture.")
            else:
                data = file_check.clean_media(data, content_type)
        except file_check.FileCheckError as exc:
            raise bad_request(str(exc) if content_type is None else f"{name}: {exc}")
        files.append((name, data, content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"))
    return files


@api_view(["POST"])
@permission_classes([IsAdmin])
@parser_classes([MultiPartParser, FormParser])
def email_file_add(request):
    """Upload one picture or video ("file") for an email: checked and kept for EMAIL_LINK_DAYS. Answers {token, name, size,
    contentType}; the email is then sent with the token in "media". One at a time, so a request stays under the server's
    limit however many there are."""
    upload = request.FILES.get("file")
    if upload is None:
        raise bad_request("Choose a picture or video.")
    try:
        added = email_links.add(upload.read(image_store.MAX_UPLOAD_BYTES + 1), upload.name or "")
    except image_store.ImageError as exc:
        raise bad_request(f"{email_links.clean_name(upload.name or '', upload.name or '')}: {exc}")
    return Response(added, status=status.HTTP_201_CREATED)


def _packed(request, release: dict, logo: dict | None) -> dict:
    """What this email attaches and links to (release_email.pack)."""
    body, files, media = _valid(ReleaseEmailSerializer, request), email_files(request), []
    for token in dict.fromkeys(body["media"]):
        try:
            found = email_links.read(token)
        except email_links.LinkError:
            found = {}
        if "path" not in found:
            raise bad_request("A picture or video added to this email is no longer kept: remove it and add it again.")
        media.append({"token": token, **found})
    if len(files) + len(media) > MAX_EMAIL_FILES:
        raise bad_request(f"Add at most {MAX_EMAIL_FILES} files.")
    code = None
    if body["code"]:
        if not can_open(request.user, "commits"):
            raise exceptions.PermissionDenied(CanOpen("commits").message)
        issues = _code_changes(release, body["code"])
        empty = [i["key"] for i in issues if not i["files"]]
        if empty:
            raise bad_request(f"No changed files were found for {', '.join(empty)}: remove it from the code changes.")
        name, data, hidden = _code_document(release, issues, body["diff"])
        files.append((name, data, release_docx.MIME_TYPE))
        code = {"name": name, "lines": body["diff"], "hidden": hidden,
                "issues": [{"key": i["key"], "files": [f["path"] for f in i["files"]]} for i in issues]}
    try:
        return {**release_email.pack(release, notes=body["notes"], files=files, media=media, logo=logo), "code": code}
    except release_email.TooLarge as exc:
        raise bad_request(str(exc))


def _built_email(request, release: dict, packed: dict, logo: dict | None = None):
    """The email the form describes, as it is sent (email_release) or only shown (email_preview)."""
    body = _valid(ReleaseEmailSerializer, request)
    to = list(dict.fromkeys(a.lower() for a in body["to"]))
    cc = [a for a in dict.fromkeys(a.lower() for a in body["cc"]) if a not in to]
    return release_email.build_email(release, to=to, cc=cc, message=body["message"], logo=logo, packed=packed,
                                     reply_to=getattr(request.user, "email", None))


def _chosen_logo(request) -> dict | None:
    """The logo picked for this email ("logo": its id), read from disk; None without one."""
    body = _valid(ReleaseEmailSerializer, request)
    logo_id = body["logo"]
    if logo_id is None:
        return None
    logo = EmailLogo.objects.filter(pk=logo_id).first()
    path = image_store.path_for(logo.file_name) if logo else None
    data = path.read_bytes() if path else b""
    size = release_email.logo_size(data, logo.content_type) if data else None
    if size is None:
        raise bad_request("That logo is no longer available: pick another one, or No logo.")
    return {"id": logo.id, "name": logo.name, "data": data, "contentType": logo.content_type, "size": size,
            "align": body["align"]}


@api_view(["POST"])
@permission_classes([IsAdmin])
@parser_classes([CamelCaseJSONParser, MultiPartParser, FormParser])
def email_preview(request, release_id):
    """The same request as email_release: the email as it would be sent, what it attaches and links to, and its
    document's text. Sends nothing."""
    release = _approved_release(release_id)
    logo = _chosen_logo(request)
    packed = _packed(request, release, logo)
    message = _valid(ReleaseEmailSerializer, request)["message"]
    shown = logo and {**_logo_json(logo["id"], logo["name"]), "width": logo["size"][0], "height": logo["size"][1],
                      "align": logo["align"]}
    return Response({**release_email.preview(release, _built_email(request, release, packed, logo), message, packed), "logo": shown,
                     "code": packed["code"], "delivery": delivery_mode()})


@api_view(["POST"])
@permission_classes([IsAdmin])
@parser_classes([CamelCaseJSONParser, MultiPartParser, FormParser])
def email_release(request, release_id):
    """JSON {to, cc, message, logo, align, notes, media}, or multipart with the same fields (to / cc / media repeated) and
    "files" to attach. media: tokens from email_file_add."""
    release = _approved_release(release_id)
    logo = _chosen_logo(request)
    packed = _packed(request, release, logo)
    files, links = [name for name, _, _ in packed["files"]], [link["name"] for link in packed["links"]]
    email = _built_email(request, release, packed, logo)
    to, cc, user = email.to, email.cc, request.user
    notes = release_email.file_name(release) if _valid(ReleaseEmailSerializer, request)["notes"] else None
    if not (email.body.strip() or notes or files):  # links are in the body
        raise bad_request("The email is empty: type a message, or attach the release notes or a file.")
    mode = delivery_mode()
    target = f"{release['productName']} {release['version']}"
    try:
        email.send(fail_silently=False)
    except (smtplib.SMTPException, OSError) as exc:
        # The reason is logged for the server admin; the browser gets a message without server details.
        log.warning("Release notes email for %s failed: %s: %s", target, type(exc).__name__, exc)
        record(request, audit.RELEASE_EMAIL, user, target=target, details=f"failed ({type(exc).__name__})")
        if getattr(exc, "smtp_code", None) == 552:  # over the server's own size limit
            detail = "The mail server says this email is too large. Attach fewer or smaller files."
        else:
            detail = "The mail server didn't accept the email. Check the SMTP settings; the server log has the reason."
        return Response({"detail": detail}, status=status.HTTP_502_BAD_GATEWAY)
    record(request, audit.RELEASE_EMAIL, user, target=target,
           details=(f"{mode}: to {', '.join(to)}" + (f"; cc {', '.join(cc)}" if cc else "")
                    + (f"; {notes}" if notes else "; without the release notes document")
                    + (f"; files {', '.join(files)}" if files else "")
                    + (f"; code of {', '.join(i['key'] for i in packed['code']['issues'])}" if packed["code"] else "")
                    + (f"; links {', '.join(links)}" if links else "")
                    + (f"; logo {logo['name']}" if logo else ""))[:1000])
    return Response({"delivery": mode, "recipients": to + cc, "attachment": notes,
                     "files": files, "links": links})


# ---- Products: the header's picker (anyone), added and removed by admins ----

class ProductSerializer(serializers.Serializer):
    """A product, or with parent_id a client of that product (clients have no clients of their own)."""

    name = serializers.CharField(min_length=1, max_length=50)
    parent_id = serializers.IntegerField(required=False, allow_null=True, default=None)

    def validate(self, data):
        name = " ".join(data["name"].split())
        if not name or any(ord(c) < 32 for c in name):
            raise serializers.ValidationError({"name": "Invalid name."})
        parent = None
        if data["parent_id"] is not None:
            parent = Product.objects.filter(pk=data["parent_id"], parent__isnull=True).first()
            if parent is None:
                raise serializers.ValidationError({"parentId": "Clients are added to a product, e.g. IUC."})
        if Product.objects.filter(parent=parent, name__iexact=name).exists():
            what = f"a client of {parent.name}" if parent else "a product"
            raise serializers.ValidationError({"name": f"{name} is already {what}."})
        return {"name": name, "parent": parent}


@api_view(["GET"])
@permission_classes([IsSignedIn])
def list_products(request):
    admin = bool(getattr(request.user, "is_admin", False))
    return Response([products.product_json(p, admin) for p in products.visible_to(request.user)])


@api_view(["POST"])
@permission_classes([CanOpen("products")])
@parser_classes([CamelCaseJSONParser])
def add_product(request):
    body = _valid(ProductSerializer, request, context={"request": request})
    name, parent = body["name"], body["parent"]
    order = (Product.objects.aggregate(m=Max("display_order"))["m"] or 0) + 1
    try:
        product = Product.objects.create(name=name, parent=parent, display_order=order)
    except IntegrityError:  # added at the same moment
        raise bad_request(f"{name} already exists.")
    record(request, audit.PRODUCT_CHANGE, request.user, target=product.label,
           details=f"added client of {parent.name}" if parent else "added product")
    return Response(products.product_json(product, admin=True), status=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@permission_classes([CanOpen("products")])
def remove_product(request, product_id):
    """A product or client with release notes can't be removed (delete its versions first), nor can a product with
    clients (remove them first), nor the last product."""
    product = Product.objects.select_related("parent").filter(pk=product_id).first()
    if product is None:
        raise not_found("Product not found.")
    count = product.releases.count()
    if count:
        raise bad_request(f"{product.label} has {count} release version(s). Delete them on the Release Notes page "
                          "first, then remove it.")
    clients = product.clients.count()
    if clients:
        raise bad_request(f"{product.name} has {clients} client(s). Remove them first.")
    if product.parent_id is None and Product.objects.filter(parent__isnull=True).count() == 1:
        raise bad_request("At least one product must stay; add another one first.")
    name = product.label
    product.delete()  # its repository links go with it; the repositories themselves stay in the app
    record(request, audit.PRODUCT_CHANGE, request.user, target=name, details="removed product")
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@permission_classes([CanOpen("products")])
def new_public_key(request, product_id):
    """A new public link for the product or client, e.g. after the old one was shared too widely."""
    product = Product.objects.select_related("parent").filter(pk=product_id).first()
    if product is None:
        raise not_found("Product not found.")
    product.public_key = new_key()
    product.save(update_fields=["public_key"])
    record(request, audit.PRODUCT_CHANGE, request.user, target=product.label, details="new public link")
    return Response(products.product_json(product, admin=True))


# ---- The "Email / download" form: saved To / Cc addresses per product or client, and saved messages (admins) ----

MAX_CONTACTS = 200


def _email_settings_json(product: Product) -> dict:
    contacts = EmailContact.objects.filter(product=product)
    return {
        "to": [{"id": c.id, "email": c.email} for c in contacts if c.kind == EmailContact.TO],
        "cc": [{"id": c.id, "email": c.email} for c in contacts if c.kind == EmailContact.CC],
        "templates": [{"id": t.id, "name": t.name, "message": t.message} for t in EmailTemplate.objects.all()],
        "logos": _logos_json(),
    }


def _logo_json(logo_id: int, name: str) -> dict:
    return {"id": logo_id, "name": name, "url": f"/api/admin/email-logos/{logo_id}/image"}


def _logos_json() -> list[dict]:
    return [_logo_json(logo.id, logo.name) for logo in EmailLogo.objects.all()]


class EmailContactSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["to", "cc"])
    emails = serializers.ListField(child=serializers.EmailField(max_length=191), min_length=1, max_length=MAX_RECIPIENTS)


class EmailTemplateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    message = serializers.CharField(max_length=2000)

    def validate_name(self, value):
        value = value.strip()
        if not value:
            raise serializers.ValidationError("Give the message a name.")
        return value


@api_view(["GET"])
@permission_classes([IsAdmin])
def email_settings(request):
    """The selected product's or client's saved addresses, and every saved message."""
    return Response(_email_settings_json(products.from_request(request)))


@api_view(["POST"])
@permission_classes([IsAdmin])
@parser_classes([CamelCaseJSONParser])
def email_contact_add(request):
    """Save addresses as the selected product's or client's To or Cc (ones it has already are skipped)."""
    product = products.from_request(request)
    body = _valid(EmailContactSerializer, request)
    kind = EmailContact.TO if body["kind"] == "to" else EmailContact.CC
    have = set(EmailContact.objects.filter(product=product, kind=kind).values_list("email", flat=True))
    new = [e for e in dict.fromkeys(e.lower() for e in body["emails"]) if e not in have]
    if len(have) + len(new) > MAX_CONTACTS:
        raise bad_request(f"A product or client keeps at most {MAX_CONTACTS} {body['kind'].title()} addresses.")
    EmailContact.objects.bulk_create([EmailContact(product=product, kind=kind, email=e) for e in new])
    if new:
        record(request, audit.PRODUCT_CHANGE, request.user, target=product.label,
               details=f"saved {body['kind'].title()} addresses: {', '.join(new)}"[:1000])
    return Response(_email_settings_json(product), status=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@permission_classes([IsAdmin])
def email_contact_remove(request, contact_id):
    product = products.from_request(request)
    contact = EmailContact.objects.filter(pk=contact_id, product=product).first()
    if contact is None:
        raise not_found("That address isn't saved for this product.")
    contact.delete()
    record(request, audit.PRODUCT_CHANGE, request.user, target=product.label,
           details=f"removed {contact.kind.title()} address {contact.email}")
    return Response(_email_settings_json(product))


@api_view(["POST"])
@permission_classes([IsAdmin])
@parser_classes([CamelCaseJSONParser])
def email_template_add(request):
    body = _valid(EmailTemplateSerializer, request)
    if EmailTemplate.objects.filter(name__iexact=body["name"]).exists():
        raise bad_request(f"A message named {body['name']} exists already: pick another name, or update that one.")
    EmailTemplate.objects.create(name=body["name"], message=body["message"], updated_by=request.user)
    record(request, audit.PRODUCT_CHANGE, request.user, target="Saved email messages", details=f"added {body['name']}")
    return Response(_email_settings_json(products.from_request(request)), status=status.HTTP_201_CREATED)


@api_view(["PUT", "DELETE"])
@permission_classes([IsAdmin])
@parser_classes([CamelCaseJSONParser])
def email_template_change(request, template_id):
    template = EmailTemplate.objects.filter(pk=template_id).first()
    if template is None:
        raise not_found("No such saved message.")
    if request.method == "DELETE":
        template.delete()
        done = f"removed {template.name}"
    else:
        body = _valid(EmailTemplateSerializer, request)
        if EmailTemplate.objects.filter(name__iexact=body["name"]).exclude(pk=template.pk).exists():
            raise bad_request(f"A message named {body['name']} exists already.")
        template.name, template.message = body["name"], body["message"]
        template.updated_at, template.updated_by = timezone.now(), request.user
        template.save()
        done = f"updated {template.name}"
    record(request, audit.PRODUCT_CHANGE, request.user, target="Saved email messages", details=done)
    return Response(_email_settings_json(products.from_request(request)))


@api_view(["GET", "POST"])
@permission_classes([IsAdmin])
@parser_classes([MultiPartParser, FormParser])
def email_logos(request):
    """The logos every product's emails can use. POST multipart {name, file} adds one. Both answer with the whole list."""
    if request.method == "GET":
        return Response(_logos_json())
    if not can_open(request.user, "logos"):
        raise exceptions.PermissionDenied(CanOpen().message)
    name = " ".join(str(request.data.get("name") or "").split())
    upload = request.FILES.get("file")
    if not name or len(name) > 100:
        raise bad_request("Give the logo a name of up to 100 characters.")
    if upload is None:
        raise bad_request("Choose a picture for the logo.")
    if EmailLogo.objects.filter(name__iexact=name).exists():
        raise bad_request(f"A logo named {name} exists already: pick another name, or remove that one first.")
    if EmailLogo.objects.count() >= MAX_LOGOS:
        raise bad_request(f"At most {MAX_LOGOS} logos are kept: remove one first.")
    data = upload.read(MAX_LOGO_BYTES + 1)
    if len(data) > MAX_LOGO_BYTES:
        raise bad_request("The logo is larger than 1 MB.")
    if release_email.logo_size(data, image_store.sniff(data) or "") is None:
        raise bad_request("A logo must be a PNG, JPG or GIF picture.")  # what every mail program shows
    file_name, content_type = image_store.save_bytes(data)
    try:
        EmailLogo.objects.create(name=name, file_name=file_name, content_type=content_type, added_by=request.user)
    except Exception:
        image_store.delete(file_name)
        raise
    record(request, audit.PRODUCT_CHANGE, request.user, target="Email logos", details=f"added {name}")
    return Response(_logos_json(), status=status.HTTP_201_CREATED)


@api_view(["DELETE"])
@permission_classes([CanOpen("logos")])
def email_logo_remove(request, logo_id):
    """Emails already sent keep their logo: it is inside them."""
    logo = EmailLogo.objects.filter(pk=logo_id).first()
    if logo is None:
        raise not_found("No such logo.")
    logo.delete()  # and its file (signals.py)
    record(request, audit.PRODUCT_CHANGE, request.user, target="Email logos", details=f"removed {logo.name}")
    return Response(_logos_json())


def email_logo_image(request, logo_id):
    """The picture, for the admins' pages (an <img> tag, so like release_image: session or token)."""
    user = _signed_in_user(request)
    if user is None or not user.is_admin:
        return HttpResponse("Only admins can see this logo.", status=401 if user is None else 403, content_type="text/plain")
    logo = EmailLogo.objects.filter(pk=logo_id).first()
    path = image_store.path_for(logo.file_name) if logo else None
    if path is None:
        raise Http404("Logo not found.")
    response = FileResponse(open(path, "rb"), content_type=logo.content_type)
    response["Cache-Control"] = "private, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---- AI (Claude): the Release assistant, and writing help for admins (services/ai_assistant.py) ----

def _ai_failed(exc: ai_assistant.AiUnavailable) -> Response:
    return Response({"detail": str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)


class ChatTurnSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=["user", "assistant"])
    content = serializers.CharField(max_length=8000)


class ChatSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=2000)
    history = ChatTurnSerializer(many=True, required=False, default=list, max_length=40)


@api_view(["POST"])
@permission_classes([IsSignedIn])
@throttle_classes([AiThrottle])
def ai_chat(request):
    """The Release assistant: answers about the selected product's or client's release notes (the X-Product)."""
    body = _valid(ChatSerializer, request)
    product = products.from_request(request)
    try:
        releases = access.limit_releases(all_releases_json(product), access.projects_for(request.user, product))
        result = ai_assistant.chat(product.label, releases, body["history"], body["question"].strip())
    except ai_assistant.AiUnavailable as exc:
        return _ai_failed(exc)
    return Response(result)


@api_view(["POST"])
@permission_classes([IsSignedIn])
@throttle_classes([AssistantThrottle])
def assistant_ask(request):
    """The in-app assistant (the robot): answers from this app's data about the X-Product, no AI service (see
    releases/services/app_assistant.py). Jira answers only for admins and Jira viewers."""
    body = _valid(AskSerializer, request)
    return Response(app_assistant.answer(body["question"], product=products.from_request(request), user=request.user))


class DraftItemSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=Category.values)
    title = serializers.CharField(max_length=500)
    description = serializers.CharField(max_length=ReleaseItem.DESCRIPTION_MAX, required=False, allow_blank=True, allow_null=True)


class SummarySerializer(serializers.Serializer):
    """releaseId (a published version), or version + items (a draft in the review, not saved yet)."""
    release_id = serializers.IntegerField(required=False)
    version = serializers.CharField(max_length=50, required=False)
    items = DraftItemSerializer(many=True, required=False, max_length=2000)


@api_view(["POST"])
@permission_classes([IsAdmin])
@throttle_classes([AiThrottle])
def ai_release_summary(request):
    body = _valid(SummarySerializer, request)
    product = products.from_request(request)
    if body.get("release_id"):
        release = _release_or_404(pk=body["release_id"])
    elif body.get("version") and body.get("items"):
        release = {"productName": product.label, "version": body["version"], "releaseDate": "", "status": "RELEASED",
                   "items": [{**i, "jiraId": None} for i in body["items"]]}
    else:
        raise bad_request("Give releaseId, or version and items.")
    try:
        return Response(ai_assistant.release_summary(release["productName"], release))
    except ai_assistant.AiUnavailable as exc:
        return _ai_failed(exc)


class EmailMessageSerializer(serializers.Serializer):
    release_id = serializers.IntegerField()
    instructions = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    notes = serializers.BooleanField(default=False)  # the release notes document is attached


@api_view(["POST"])
@permission_classes([IsAdmin])
@throttle_classes([AiThrottle])
def ai_email_message(request):
    body = _valid(EmailMessageSerializer, request)
    release = _approved_release(body["release_id"])  # the message mustn't mention drafts either
    user = request.user
    try:
        message = ai_assistant.email_message(release["productName"], release,
                                             getattr(user, "display_name", None) or user.username, body["instructions"],
                                             notes=body["notes"])
    except ai_assistant.AiUnavailable as exc:
        return _ai_failed(exc)
    return Response({"message": message})
