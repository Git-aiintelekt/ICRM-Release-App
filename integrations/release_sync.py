"""Published releases follow their release branch: Jira issues committed to it after publishing are added to the
release notes by themselves.

Whenever a product's releases are read (the Release Notes page, the public page), a background thread syncs them, at
most once per INTEGRATION_CACHE_SECONDS per product; the page answers at once and shows the new issues next time.
For each published release whose release/ branch is in the scope, every Jira issue mentioned in the branch's version
commits (the same commits Draft from Bitbucket reads) that the release doesn't have yet is added, whatever its Jira
status, with its Jira summary, description and category. Issues added together go on top (newest first).

Not added: keys Jira doesn't know (a typo in a commit message), an issue already in the release under its new key
(moved to another project), and issues an admin removed from the release (REMOVED_ISSUE scope rows).
"""
import logging
import threading

from django.core.cache import cache as django_cache
from django.db import connections, transaction
from django.db.models import Max
from django.utils import timezone

from audit import models as audit
from audit.service import record
from releases.models import Product, ReleaseItem, ReleaseVersion

from . import jira_client, release_generator, repos, scope
from .jira_client import JiraClient
from .models import REMOVED_ISSUE, IntegrationScope

log = logging.getLogger(__name__)
SYNC_BY = "Bitbucket sync"


def removed_scope(product_id, version) -> str:
    return f"{product_id}:{version}"[:100]


def remember_removed(release: ReleaseVersion, key: str | None) -> None:
    """An admin took `key` out of the release (deleted it, or changed its Jira ID): the sync must not add it back."""
    key = (key or "").strip().upper()
    if key:
        IntegrationScope.objects.get_or_create(kind=REMOVED_ISSUE, repository=removed_scope(release.product_id, release.version),
                                               value=key[:200])


def forget_removed(release: ReleaseVersion) -> None:
    """The whole release was deleted: a new one of that version starts with nothing removed."""
    IntegrationScope.objects.filter(kind=REMOVED_ISSUE, repository=removed_scope(release.product_id, release.version)).delete()


def sync_in_background(product) -> bool:
    """Start a sync of the product's releases unless one ran within INTEGRATION_CACHE_SECONDS (or is running)."""
    from django.conf import settings
    if product is None or not settings.RELEASE_BRANCH_SYNC:
        return False
    if not (jira_client.is_configured() and repos.any_configured()):
        return False
    if not django_cache.add(f"release-sync:{product.id}", True, timeout=settings.INTEGRATION_CACHE_SECONDS):
        return False
    threading.Thread(target=_run, args=(product.id,), daemon=True, name=f"release-sync-{product.id}").start()
    return True


def _run(product_id) -> None:
    try:
        product = Product.objects.filter(pk=product_id).first()
        if product is not None:
            sync_product(product)
    except Exception:  # noqa: BLE001 - a failed sync changes nothing; the next one tries again
        log.exception("Syncing the releases of product %s from Bitbucket failed", product_id)
    finally:
        connections.close_all()  # this thread's database connection


def sync_product(product) -> dict[str, list[str]]:
    """{version: Jira keys added} for the product's published releases with a release branch in the scope."""
    added = {}
    for entry in release_generator.published_branches(product, scope.current()["branches"]):
        keys = sync_release(product, entry)
        if keys:
            added[entry["version"]] = keys
    return added


def sync_release(product, entry) -> list[str]:
    """Add the Jira issues on the release's branch that it doesn't have yet; returns their keys."""
    release = ReleaseVersion.objects.filter(product_id=product.id, version=entry["version"]).first()
    if release is None:
        return []
    client = repos.Client()
    keys, _, _ = release_generator.commit_keys(client, release_generator.branch_repositories(client, entry["branches"]))
    existing = {k.upper() for k in release.items.exclude(jira_id__isnull=True).exclude(jira_id="")
                .values_list("jira_id", flat=True)}
    removed = set(IntegrationScope.objects.filter(kind=REMOVED_ISSUE, repository=removed_scope(product.id, release.version))
                  .values_list("value", flat=True))
    candidates = [k for k in keys if k not in existing and k not in removed]
    if not candidates:
        return []

    # A moved issue answers to its old key with its new one: compare by the key each issue has in Jira now.
    statuses = JiraClient().issue_statuses(candidates + sorted(existing))
    have = existing | {statuses[k]["key"] for k in existing if k in statuses and statuses[k].get("key")}
    new = []
    for key in candidates:
        issue = statuses.get(key)
        current = (issue or {}).get("key") or key
        if issue is None or current in have or current in removed or current in new:
            continue
        new.append(current)
    if not new:
        return []

    # A client that shares its product's branch (client_rules.py) gets only its own issues.
    details, _, new, _ = release_generator.client_issues(product, new)
    added = []
    with transaction.atomic():
        added_at = timezone.now()  # one time: the issues added together stay together, on top
        next_order = {}
        for key in new:
            issue = details.get(key)
            if issue is None:
                continue
            category = release_generator.category_for(issue["issueType"], issue["labels"], issue["summary"])
            if category not in next_order:
                next_order[category] = (release.items.filter(category=category).aggregate(m=Max("display_order"))["m"]
                                        or 0) + 1
            ReleaseItem.objects.create(
                release_version=release, category=category, title=(issue["summary"] or key)[:release_generator.TITLE_MAX],
                description=issue["description"], jira_id=key, display_order=next_order[category], created_at=added_at,
            )
            next_order[category] += 1
            added.append(key)
        if added:
            ReleaseVersion.objects.filter(pk=release.pk).update(updated_at=added_at)
            branches = ", ".join(f"{b['repository']}:{b['branch']}" for b in entry["branches"])
            shown = ", ".join(added[:30]) + (" …" if len(added) > 30 else "")
            record(None, audit.RELEASE_EDIT, username=SYNC_BY, target=str(release),
                   details=f"added {len(added)} Jira issues committed to {branches}: {shown}")
    log.info("Release %s: added %s Jira issues from its release branch", release, len(added))
    return added
