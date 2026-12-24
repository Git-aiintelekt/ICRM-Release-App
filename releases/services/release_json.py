"""Releases as the JSON the React app reads (the shape python-backend's /api/releases returned).

Used by the API and by the OFBiz package generator, so the packaged viewer shows exactly what the API does.
"""
from django.db.models import Case, IntegerField, Prefetch, Value, When

from integrations import scope

from ..models import ReleaseImage, ReleaseItem, ReleaseVersion
from . import code_blocks, commit_text, sensitive


def image_json(image: ReleaseImage, url: str | None = None) -> dict:
    """contentType tells the page to show a video player (video/mp4, video/webm) instead of an image."""
    return {"id": image.id, "url": url or image.url, "caption": image.caption, "contentType": image.content_type}


def _description_parts(description: str | None) -> list[dict] | None:
    """The description split into prose and code; None when it is prose only (the page then shows it as it is)."""
    split = code_blocks.parts(description)
    return split if code_blocks.has_code(split) else None


CUT_FROM = 800  # a cut description is nearly as long as the limit (1,000 characters before releases/0008)


def is_cut(item: ReleaseItem) -> bool:
    """Whether the Jira issue has more text than the description: the cut leaves an "…" at the end."""
    text = item.description or ""
    return bool(item.jira_id) and len(text) > CUT_FROM and text.endswith("…")


def visible(release: dict) -> dict:
    """The release without the changes that hold unchecked sensitive information: what anyone but an admin checking them
    may get (the pages, the Word document, emails, the assistants)."""
    return {**release, "items": [i for i in release["items"] if not i.get("sensitive")]}


def release_json(release: ReleaseVersion, image_url=None) -> dict:
    """image_url(image) -> str overrides screenshot URLs (the OFBiz package serves them as static files)."""
    url = image_url or (lambda image: image.url)
    images = list(release.images.all())
    by_item: dict[int, list[ReleaseImage]] = {}
    for image in images:
        if image.release_item_id is not None:
            by_item.setdefault(image.release_item_id, []).append(image)
    return {
        "id": release.id,
        "productId": release.product_id,
        "productName": release.product.label,
        "isClient": release.product.parent_id is not None,
        "version": release.version,
        "releaseDate": release.release_date.isoformat(),
        "description": release.description,
        "isLatest": release.latest,
        "status": release.status,
        "plannedLabel": release.planned_label,
        "highlights": ReleaseVersion.lines(release.highlights),
        "knownIssues": ReleaseVersion.lines(release.known_issues),
        "upgradeNotes": ReleaseVersion.lines(release.upgrade_notes),
        "images": [image_json(i, url(i)) for i in images if i.release_item_id is None],
        "items": [
            {
                "id": item.id,
                "category": item.category,
                "title": item.title,
                "description": _text(item),
                "jiraId": item.jira_id,
                "approved": item.approved,
                "descriptionCut": is_cut(item),
                "descriptionParts": _description_parts(_text(item)),
                "sensitive": sensitive.unchecked(item),  # findings: hidden until an admin edits it or marks it safe
                "markedSafe": sensitive.is_cleared(item),
                "images": [image_json(i, url(i)) for i in by_item.get(item.id, [])],
            }
            for item in release.items.all()
        ],
    }


def _text(item) -> str | None:
    """A change without a Jira number may come from a GitHub commit: without the message's own line wrapping."""
    return item.description if item.jira_id else commit_text.unwrap(item.description)


def releases_queryset():
    """Upcoming releases first, then newest first; items last added first; screenshots in display order."""
    return (
        ReleaseVersion.objects.annotate(
            upcoming=Case(When(status="UPCOMING", then=Value(1)), default=Value(0), output_field=IntegerField())
        )
        .order_by("-upcoming", "-release_date")
        .select_related("product", "product__parent")
        .prefetch_related(
            # Last added first; changes added together (one upload, draft or CSV) keep their own order.
            Prefetch("items", queryset=ReleaseItem.objects.order_by("-created_at", "display_order", "id")),
            Prefetch("images", queryset=ReleaseImage.objects.order_by("display_order", "id")),
        )
    )


def all_releases_json(product=None, image_url=None, *, include_hidden=False) -> list[dict]:
    """Every release of the product (of every product when None). include_hidden: with the changes that hold unchecked
    sensitive information, for an admin to check them. A product's versions whose release branch was removed are left out."""
    releases = releases_queryset()
    if product is not None:
        releases = releases.filter(product=product).exclude(version__in=scope.hidden_versions(product.pk))
    found = [release_json(r, image_url) for r in releases]
    return found if include_hidden else [visible(r) for r in found]


def one_release_json(**lookup) -> dict | None:
    """With its hidden changes: the answer to an admin's edit. Pass it through visible() for anything else."""
    release = releases_queryset().filter(**lookup).first()
    return release_json(release) if release else None


PRIVATE_ITEM_FIELDS = ("jiraId", "descriptionCut", "approved", "sensitive", "markedSafe")


def public_release_json(releases: list[dict], key: str | None = None) -> list[dict]:
    """The releases as the public page shows them: approved changes only (a version with none isn't there), no Jira numbers, approval state or product id, screenshots from the public
    image URL (with the link's key, without which only the first product's screenshots are served)."""
    suffix = f"?key={key}" if key else ""

    def image(i: dict) -> dict:
        return {**i, "url": f"/api/public/release-images/{i['id']}{suffix}"}

    approved = [{**r, "items": [i for i in r["items"] if i.get("approved")]} for r in map(visible, releases)]
    return [
        {
            **{k: v for k, v in release.items() if k not in ("productId", "isClient")},
            "images": [image(i) for i in release["images"]],
            "items": [
                {**{k: v for k, v in item.items() if k not in PRIVATE_ITEM_FIELDS}, "images": [image(i) for i in item["images"]]}
                for item in release["items"]
            ],
        }
        for release in approved if release["items"]
    ]
