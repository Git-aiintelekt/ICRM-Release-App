"""Published releases follow their release branch: Jira issues, and GitHub commits without a Jira key, committed to it
after publishing are added to the release notes by themselves, as drafts. The Refresh button on Release Notes does it
at once (refresh_product).

Every AUTO_SYNC_MINUTES (60) start_timer's thread syncs every product, so nobody has to open a page. Also, whenever a product's releases are read (the Release Notes page, the public page), a background thread syncs them, at
most once per INTEGRATION_CACHE_SECONDS per product; the page answers at once and shows the new issues next time.
For each published release whose release/ branch is in the scope, every Jira issue mentioned in the branch's version
commits (the same commits Draft from Bitbucket reads) that the release doesn't have yet is added, whatever its Jira
status, with its Jira summary, description and category. Issues added together go on top (newest first).

In a GitHub repository a commit without a Jira key is a change itself, as in a draft (release_generator.commit_changes);
its title says whether the release has it already. A client with Jira rules gets only its Jira issues.

Not added: keys Jira doesn't know (a typo in a commit message), an issue already in the release under its new key
(moved to another project), and changes an admin removed from the release, renamed, or left out of the draft (REMOVED_ISSUE scope rows: the Jira key,
or COMMIT:<fingerprint of the commit's title>).
"""
import hashlib
import logging
import threading
import time
from collections import defaultdict

from django.conf import settings
from django.core.cache import cache as django_cache
from django.db import connections, transaction
from django.db.models import Max
from django.utils import timezone

from audit import models as audit
from audit.service import record
from releases.models import Product, ReleaseItem, ReleaseVersion

from . import cache, client_rules, jira_client, release_generator, repos, scope
from .jira_client import JiraClient
from .models import REMOVED_ISSUE, IntegrationScope

log = logging.getLogger(__name__)
SYNC_BY = "Branch sync"
# One sync of a product at a time, so two can't add the same change (the app runs as one process).
_locks: dict = defaultdict(threading.Lock)


def removed_scope(product_id, version) -> str:
    return f"{product_id}:{version}"[:100]


def commit_mark(title: str) -> str:
    """How a commit without a Jira key is remembered: its title can be longer than the column."""
    return "COMMIT:" + hashlib.sha1((title or "").strip().lower().encode(), usedforsecurity=False).hexdigest().upper()


def remember_removed(release: ReleaseVersion, key: str | None, title: str | None = None) -> None:
    """An admin took a change out of the release (deleted it, or changed its Jira ID or title): the sync must not add
    it back. title: for a change without a Jira ID, which may come from a commit."""
    key = (key or "").strip().upper() or (commit_mark(title) if title else "")
    if key:
        IntegrationScope.objects.get_or_create(kind=REMOVED_ISSUE, repository=removed_scope(release.product_id, release.version),
                                               value=key[:200])


def forget_removed(release: ReleaseVersion) -> None:
    """The whole release was deleted: a new one of that version starts with nothing removed."""
    IntegrationScope.objects.filter(kind=REMOVED_ISSUE, repository=removed_scope(release.product_id, release.version)).delete()


def _ran(product_id) -> str:
    return f"release-sync:{product_id}"


def refresh_product(product) -> dict[str, list[str]]:
    """The Refresh button: read the branches and Jira again now, and wait for it. {version: changes added}."""
    cache.invalidate()
    added = sync_product(product)
    django_cache.set(_ran(product.id), True, timeout=settings.INTEGRATION_CACHE_SECONDS)
    return added


def sync_in_background(product) -> bool:
    """Start a sync of the product's releases unless one ran within INTEGRATION_CACHE_SECONDS (or is running)."""
    if product is None or not settings.RELEASE_BRANCH_SYNC:
        return False
    if not repos.any_configured():
        return False
    if not django_cache.add(_ran(product.id), True, timeout=settings.INTEGRATION_CACHE_SECONDS):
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


def sync_all() -> None:
    """One round of the timer: every product, products before their clients; one that fails doesn't stop the others."""
    if repos.any_configured():
        products = Product.objects.order_by("parent_id", "id").values_list("id", flat=True)  # MySQL: no parent comes first
        for product_id in list(products):
            django_cache.set(_ran(product_id), True, timeout=settings.INTEGRATION_CACHE_SECONDS)
            _run(product_id)


def start_timer() -> bool:
    """Called once by config/wsgi.py, so by the web server only and not by commands or tests."""
    if not settings.RELEASE_BRANCH_SYNC or not settings.AUTO_SYNC_MINUTES:
        return False
    def rounds():
        time.sleep(60)  # let the app start first
        while True:
            try:
                sync_all()
            except Exception:  # noqa: BLE001 - the database may be away: the next round tries again
                log.exception("The hourly sync failed")
            finally:
                connections.close_all()
            time.sleep(settings.AUTO_SYNC_MINUTES * 60)
    threading.Thread(target=rounds, daemon=True, name="release-sync-timer").start()
    return True


def sync_product(product) -> dict[str, list[str]]:
    """{version: Jira keys and commit titles added} for the product's published releases with a release branch in the
    scope."""
    added = {}
    with _locks[product.id]:
        for entry in release_generator.published_branches(product, scope.current()["branches"]):
            changes = sync_release(product, entry)
            if changes:
                added[entry["version"]] = changes
    return added


def _new_issues(keys: list[str], existing: set[str], removed: set[str]) -> list[str]:
    """The Jira keys the release doesn't have yet, as Jira names them now."""
    candidates = [k for k in keys if k not in existing and k not in removed]
    if not candidates or not jira_client.is_configured():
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
    return new


def _new_commits(product, client, release: ReleaseVersion, repositories: list[dict], removed: set[str]) -> list[dict]:
    """The GitHub commits without a Jira key that the release doesn't have yet, as changes (newest first)."""
    changes = release_generator.commit_changes(client, repositories)
    if not changes or client_rules.is_active(client_rules.rules_for(product)):
        return []
    titles = {(t or "").strip().lower() for t in release.items.values_list("title", flat=True)}
    return [c for c in changes if c["title"].strip().lower() not in titles and commit_mark(c["title"]) not in removed]


def sync_release(product, entry) -> list[str]:
    """Add the Jira issues and GitHub commits on the release's branch that it doesn't have yet; returns the keys and
    titles added."""
    release = ReleaseVersion.objects.filter(product_id=product.id, version=entry["version"]).first()
    if release is None:
        return []
    client = repos.Client()
    repositories = release_generator.branch_repositories(client, entry["branches"])
    keys, _, _ = release_generator.commit_keys(client, repositories)
    existing = {k.upper() for k in release.items.exclude(jira_id__isnull=True).exclude(jira_id="")
                .values_list("jira_id", flat=True)}
    removed = set(IntegrationScope.objects.filter(kind=REMOVED_ISSUE, repository=removed_scope(product.id, release.version))
                  .values_list("value", flat=True))
    new = _new_issues(keys, existing, removed)
    commits = _new_commits(product, client, release, repositories, removed)
    if not new and not commits:
        return []

    details = {}
    if new:  # a client that shares its product's branch (client_rules.py) gets only its own issues
        details, _, new, _ = release_generator.client_issues(product, new)
    rows = [{"category": release_generator.category_for(i["issueType"], i["labels"], i["summary"]),
             "title": (i["summary"] or key)[:release_generator.TITLE_MAX], "description": i["description"], "jira_id": key}
            for key, i in ((k, details.get(k)) for k in new) if i is not None]
    issues = len(rows)
    rows += [{"category": c["category"], "title": c["title"].strip(), "description": c["description"], "jira_id": None}
             for c in commits]
    if not rows:
        return []
    added = [r["jira_id"] or r["title"] for r in rows]
    with transaction.atomic():
        added_at = timezone.now()  # one time: the changes added together stay together, on top
        next_order = {}
        for row in rows:
            category = row["category"]
            if category not in next_order:
                next_order[category] = (release.items.filter(category=category).aggregate(m=Max("display_order"))["m"]
                                        or 0) + 1
            ReleaseItem.objects.create(release_version=release, display_order=next_order[category], created_at=added_at, **row)
            next_order[category] += 1
        ReleaseVersion.objects.filter(pk=release.pk).update(updated_at=added_at)
        branches = ", ".join(f"{b['repository']}:{b['branch']}" for b in entry["branches"])
        what = " and ".join(filter(None, [f"{issues} Jira issues" if issues else "",
                                          f"{len(commits)} GitHub commits" if commits else ""]))
        shown = ", ".join(a[:60] for a in added[:30]) + (" …" if len(added) > 30 else "")
        record(None, audit.RELEASE_EDIT, username=SYNC_BY, target=str(release),
               details=f"added {what} committed to {branches}: {shown}")
    log.info("Release %s: added %s from its release branch", release, what)
    return added
