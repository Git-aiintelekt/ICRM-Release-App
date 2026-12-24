"""Which products and clients a person may see, and which Jira projects of each.

Super admins and admins see everything. Users and Jira viewers see only what a super admin gave them on
Settings -> Users & access (UserProductAccess rows): nothing until then. A product and its clients are given one by one.
A row's Jira projects ("CT") limit it further: only the changes and tickets of those projects; none = all of them.

products.from_request applies the product rule to every endpoint about the request's product; the ones that find
something by its id, or show Jira tickets or repositories, ask here too.
"""
from rest_framework import exceptions

from .models import UserProductAccess

NOTHING_YET = "No product or client is assigned to your account yet. Ask a super admin to add it (Settings, Users & access)."


def for_user(user) -> dict[int, list[str]] | None:
    """{product id: its Jira projects ([] = all)}; None: no limits (admins and super admins)."""
    if getattr(user, "is_admin", False):
        return None
    return {row.product_id: row.projects for row in UserProductAccess.objects.filter(user_id=user.id)}


def projects_for(user, product) -> list[str]:
    """The Jira projects this person is limited to for the product; [] = no limit."""
    allowed = for_user(user)
    return [] if allowed is None else allowed.get(product.id, [])


def key_allowed(key: str | None, projects: list[str]) -> bool:
    """With a limit, a change without a Jira key isn't shown: nothing says whose it is."""
    return not projects or (key or "").strip().upper().rsplit("-", 1)[0] in projects


def limit_release(release: dict, projects: list[str]) -> dict:
    """The release JSON with only these projects' changes. The texts and gallery of a product's shared notes are about
    every client's work, so they are left out; a client's own notes keep them."""
    if not projects:
        return release
    release = {**release, "items": [i for i in release["items"] if key_allowed(i.get("jiraId"), projects)]}
    if not release.get("isClient"):
        release.update(description="", highlights=[], knownIssues=[], upgradeNotes=[], images=[])
    return release


def limit_releases(releases: list[dict], projects: list[str]) -> list[dict]:
    """limit_release for each; a version without any change of these projects isn't listed."""
    if not projects:
        return releases
    return [r for r in (limit_release(r, projects) for r in releases) if r["items"]]


def refuse_if_limited(user, product) -> None:
    """For what can't be cut down to some Jira projects: branches, commits and pull requests name everyone's work."""
    projects = projects_for(user, product)
    if projects:
        raise exceptions.PermissionDenied(f"Your access to {product.label} is limited to the Jira projects "
                                          f"{', '.join(projects)}, so its repositories aren't shown.")
