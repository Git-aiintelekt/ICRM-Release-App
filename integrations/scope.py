"""The branches and Jira fix versions admins limited the screens to, and the Jira projects they added
(see models.IntegrationScope)."""
from django.core.cache import cache

from .models import (ARCHIVED_VERSION, BRANCH, CLIENT_KINDS, FIX_VERSION, HIDDEN_VERSION, JIRA_PROJECT, MENU_HIDDEN, REMOVED_ISSUE, REPOSITORY, REPOSITORY_HIDDEN,
                     VERSION_START, IntegrationScope)

_EXTRAS_KEY = "integrations:scope-extras"
_EXTRA_KINDS = (JIRA_PROJECT, REPOSITORY, REPOSITORY_HIDDEN, MENU_HIDDEN)


def _extras() -> dict:
    """Projects and repositories admins added or removed. Read on every Jira key lookup and repository list, so
    cached until the next add / remove."""
    extras = cache.get(_EXTRAS_KEY)
    if extras is None:
        extras = {kind: [] for kind in _EXTRA_KINDS}
        for kind, value in IntegrationScope.objects.filter(kind__in=_EXTRA_KINDS).values_list("kind", "value"):
            extras[kind].append(value)
        cache.set(_EXTRAS_KEY, extras, timeout=None)
    return extras


def jira_projects() -> list[str]:
    return _extras()[JIRA_PROJECT]


def repository_changes() -> tuple[list[str], list[str]]:
    """(added repository slugs, removed .env slugs)."""
    extras = _extras()
    return extras[REPOSITORY], extras[REPOSITORY_HIDDEN]


def hidden_menus() -> list[str]:
    """The left-menu pages an admin turned off (paths such as "/jira"), sent with every user's /api/auth/me."""
    return _extras()[MENU_HIDDEN]


def version_key(product_id, version) -> str:
    return f"{product_id}:{version}"[:100]


def hidden_versions(product_id) -> set[str]:
    """The product's versions that no screen shows: their last linked release branch was removed, or they are archived."""
    return _versions(product_id, HIDDEN_VERSION, ARCHIVED_VERSION)


def archived_versions(product_id) -> set[str]:
    return _versions(product_id, ARCHIVED_VERSION)


def replaceable_versions(product_id) -> set[str]:
    """Hidden with their branch and not archived: these count as not published, so a new publish may replace them."""
    return hidden_versions(product_id) - archived_versions(product_id)


def _versions(product_id, *kinds) -> set[str]:
    keys = IntegrationScope.objects.filter(kind__in=kinds, repository__startswith=f"{product_id}:")
    return {key.split(":", 1)[1] for key in keys.values_list("repository", flat=True)}


def archive_version(product_id, version, user=None) -> bool:
    """Whether it wasn't archived yet."""
    return IntegrationScope.objects.get_or_create(kind=ARCHIVED_VERSION, repository=version_key(product_id, version),
                                                  value="archived", defaults={"added_by": user})[1]


def restore_version(product_id, version) -> bool:
    """Whether it was archived."""
    return IntegrationScope.objects.filter(kind=ARCHIVED_VERSION,
                                           repository=version_key(product_id, version)).delete()[0] > 0


def hide_version(product_id, version, branch: str, user=None) -> None:
    IntegrationScope.objects.get_or_create(kind=HIDDEN_VERSION, repository=version_key(product_id, version),
                                           defaults={"value": branch[:200], "added_by": user})


def show_version(product_id, version) -> bool:
    """Whether the version was hidden."""
    return IntegrationScope.objects.filter(kind=HIDDEN_VERSION,
                                           repository=version_key(product_id, version)).delete()[0] > 0


def forget() -> None:
    cache.delete(_EXTRAS_KEY)


def current() -> dict:
    """{"branches": {slug: [names]}, "fixVersions": [names], "entries": [...]}: one query, read once per request."""
    branches: dict[str, list[str]] = {}
    fix_versions: list[str] = []
    projects: list[str] = []
    version_starts: dict[str, str] = {}
    entries = []
    # Removed issues, hidden and archived versions belong to releases and client rules to clients (client_rules.py), not to the screens.
    for row in IntegrationScope.objects.exclude(kind__in=(REMOVED_ISSUE, HIDDEN_VERSION, ARCHIVED_VERSION, *CLIENT_KINDS)):
        if row.kind == BRANCH:
            branches.setdefault(row.repository, []).append(row.value)
        elif row.kind == FIX_VERSION:
            fix_versions.append(row.value)
        elif row.kind == JIRA_PROJECT:
            projects.append(row.value)
        elif row.kind == VERSION_START:
            version_starts[row.repository] = row.value
        entries.append({"id": row.id, "kind": row.kind, "repository": row.repository or None, "value": row.value,
                        "addedAt": row.added_at.isoformat() if row.added_at else None})
    return {"branches": branches, "fixVersions": fix_versions, "jiraProjects": projects, "versionStarts": version_starts,
            "entries": entries}
