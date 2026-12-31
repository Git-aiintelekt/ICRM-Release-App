"""/api/integrations/...: live Jira, Bitbucket and GitHub data, read through the server so tokens never reach the
browser. Repositories can be Bitbucket ("slug") or GitHub ("owner/name"); repos.Client sends each call to the right one.

Reading: every role (super admin, admin, JIRA_VIEWER; the same rule, and the same audited denial, as /api/jira-issues).
Refreshing the cache: admins, audited as INTEGRATION_REFRESH.
Scope: super admins can limit every screen to chosen Bitbucket branches (per repository) and Jira fix versions
(POST/DELETE /api/integrations/scope, audited as INTEGRATION_SCOPE). Requests for anything outside it get a 400.
Connection settings: super admins enter the Jira / Bitbucket URL, accounts and tokens (GET/PUT
/api/integrations/credentials, audited as INTEGRATION_SETTINGS); tokens are never sent back.
Release notes from Bitbucket: an admin lists the versions that have a release/ branch and drafts one version's
notes from its commits and Jira (release_generator.py). Nothing is saved: the draft is published like an upload.
Products: every screen shows the repositories linked to the product of the request (releases.products); a super admin
links and unlinks them (POST / DELETE /api/integrations/products/<id>/repositories, audited as PRODUCT_CHANGE).
Failures of one service come back as {"detail": "..."} with 400/404/502/503; the dashboard reports each section
separately, so one service being down doesn't hide the other.
"""
import functools
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from urllib.parse import urlsplit

from django.conf import settings
from django.db import transaction
from rest_framework import exceptions, serializers
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, parser_classes, permission_classes, throttle_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from audit import models as audit
from audit.service import record
from accounts.areas import can_open
from config.api import CacheClearThrottle, CanOpen, IsAdmin, IsSuperAdmin, LoginThrottle, PageOpen
from jira.api import JiraAccess
from releases import access, products
from releases.models import Product, ProductRepository, ReleaseItem, ReleaseVersion

from . import bitbucket_client, cache, client_rules, credentials, github_client, jira_client, key_sheet, release_generator, release_sync, repos, scope
from .bitbucket_client import BRANCH_RE, SLUG_RE, BitbucketClient
from .github_client import GitHubClient
from .repo_names import INVALID_TEXT, is_github, is_valid
from .http import BadQuery, IntegrationError, NotFoundUpstream
from .jira_client import PROJECT_KEY_RE, JiraClient
from .models import (BRANCH, CLIENT_ISSUE, CLIENT_KINDS, CLIENT_PROJECT, CLIENT_SOURCE, FIX_VERSION, HIDEABLE_MENUS, JIRA_PROJECT, MENU_HIDDEN, REPOSITORY, REPOSITORY_HIDDEN,
                     VERSION_START, IntegrationScope)

TOKEN_RE = re.compile(r"^[A-Za-z0-9+/=_.:\-]{1,4096}$")
NAME_MAX = 100


def service_errors(view):
    """Answer an IntegrationError with its safe message instead of a 500."""
    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        try:
            return view(request, *args, **kwargs)
        except IntegrationError as exc:
            return Response({"detail": str(exc)}, status=exc.status)
    return wrapper


def _names(request, param) -> list[str]:
    """Repeated (?status=A&status=B) or comma-free single values; each trimmed and length-checked."""
    values = [v.strip() for v in request.query_params.getlist(param) if v.strip()]
    for value in values:
        if len(value) > NAME_MAX or any(ord(c) < 32 for c in value):
            raise serializers.ValidationError({param: "Invalid value."})
    return values[:20]


class PageSerializer(serializers.Serializer):
    page = serializers.IntegerField(required=False, min_value=1, max_value=1000, default=1)
    limit = serializers.IntegerField(required=False, min_value=1, max_value=100, default=25)


def _paging(request) -> dict:
    s = PageSerializer(data={k: v for k, v in request.query_params.items() if k in ("page", "limit")})
    s.is_valid(raise_exception=True)
    return s.validated_data


def _fix_versions(request, sc) -> list[str]:
    """The fix versions asked for, which must be inside the admin's scope; none asked for = the whole scope."""
    asked, allowed = _names(request, "fixVersion"), sc["fixVersions"]
    if allowed and any(v not in allowed for v in asked):
        raise serializers.ValidationError({"fixVersion": "Only these Jira fix versions can be shown: " + ", ".join(allowed) + "."})
    return asked or allowed


def _branches(request, slug, sc) -> list[str]:
    """The branch asked for, which must be inside the admin's scope for this repository; none = the whole scope."""
    asked, allowed = (request.query_params.get("branch") or "").strip(), sc["branches"].get(slug, [])
    if asked and allowed and asked not in allowed:
        raise serializers.ValidationError({"branch": f"Only these branches of {slug} can be shown: " + ", ".join(allowed) + "."})
    return [asked] if asked else allowed


def _app_versions(product) -> list[str]:
    hidden = scope.hidden_versions(product.id)
    found = ReleaseVersion.objects.filter(product_id=product.id).order_by("-release_date").values_list("version", flat=True)
    return [v for v in found if v not in hidden]


def _service_status(module, service) -> dict:
    return {"configured": module.is_configured(), "missingSettings": module.missing_settings(), **cache.health(service)}


def status_json(product, sc=None) -> dict:
    """`bitbucket.repositories`: the product's; `allRepositories`: every repository linked to the app."""
    sc = sc or scope.current()
    return {
        "scope": sc,
        "product": products.product_json(product),
        "jira": {**_service_status(jira_client, jira_client.SERVICE), "baseUrl": credentials.get("JIRA_BASE_URL") or None,
                 "projectKeys": jira_client.project_keys(), "baseProjectKeys": jira_client.base_project_keys()},
        # `repositories` etc. list every repository, Bitbucket and GitHub (owner/name): the screens show them together.
        "bitbucket": {**_service_status(bitbucket_client, bitbucket_client.SERVICE),
                      "workspace": credentials.get("BITBUCKET_WORKSPACE") or None, "repositories": bitbucket_client.repositories(product),
                      "allRepositories": bitbucket_client.repositories(),
                      "baseRepositories": bitbucket_client.base_repositories()},
        "github": {**_service_status(github_client, github_client.SERVICE),
                   "repositories": github_client.own_repositories(product),
                   "used": bool(github_client.own_repositories()) or github_client.is_configured()},
        "cacheSeconds": settings.INTEGRATION_CACHE_SECONDS,
    }


def _status_for(user, product, sc=None) -> dict:
    """status_json; for a person with assigned products, without the names of other products' repositories."""
    body = status_json(product, sc)
    if access.for_user(user) is None:
        return body
    own = [] if access.projects_for(user, product) else body["bitbucket"]["repositories"]
    branches = {slug: names for slug, names in body["scope"]["branches"].items() if slug in own}
    return {**body, "scope": {**body["scope"], "branches": branches, "entries": []},
            "bitbucket": {**body["bitbucket"], "repositories": own, "allRepositories": own, "baseRepositories": []},
            "github": {**body["github"], "repositories": [r for r in body["github"]["repositories"] if r in own]}}


def _refuse_totals(request) -> None:
    """Counts over every Jira project aren't for a person who has only some products or clients."""
    if access.for_user(request.user) is not None:
        raise exceptions.PermissionDenied("These totals cover every product and client. Open the Dashboard for yours.")


def _own_repository(request, slug) -> None:
    """A person with assigned products reads only the repositories of the one picked."""
    if access.for_user(request.user) is None:
        return
    product = products.from_request(request)
    access.refuse_if_limited(request.user, product)
    if slug not in bitbucket_client.repositories(product):
        raise exceptions.PermissionDenied(f"{slug} is not a repository of {product.label}.")


# ---- status / refresh ----

@api_view(["GET"])
@permission_classes([JiraAccess])
def status(request):
    return Response(_status_for(request.user, products.from_request(request)))


@api_view(["POST"])
@permission_classes([IsAdmin])
@throttle_classes([CacheClearThrottle])
@service_errors
def refresh_release_notes(request):
    """The Refresh button on Release Notes: adds what was committed to the published releases' branches since, as
    drafts, now instead of at the next automatic sync."""
    product = products.from_request(request)
    added = release_sync.refresh_product(product)
    count = sum(map(len, added.values()))
    record(request, audit.INTEGRATION_REFRESH, request.user, target=product.label,
           details=f"release notes refreshed from their branches: {count} changes added")
    return Response({"added": count, "versions": {version: len(changes) for version, changes in added.items()}})


@api_view(["POST"])
@permission_classes([JiraAccess])
@throttle_classes([CacheClearThrottle])
def clear_cache(request):
    """Forget every saved Jira / Bitbucket / GitHub answer (the Clear cache & refresh button), so a ticket closed or
    moved in Jira a moment ago shows at once. The next page reads everything again."""
    cache.invalidate()
    record(request, audit.INTEGRATION_REFRESH, request.user, target="integrations", details="cache cleared")
    return Response({"cleared": True})


@api_view(["POST"])
@permission_classes([IsAdmin])
@throttle_classes([CacheClearThrottle])
def refresh(request):
    """Drop cached responses and test each configured service now."""
    cache.invalidate()
    checks, outcomes = {}, []
    services = [("jira", jira_client, JiraClient), ("bitbucket", bitbucket_client, BitbucketClient)]
    if github_client.is_configured() or github_client.own_repositories():
        services.append(("github", github_client, GitHubClient))
    for name, module, client in services:
        if not module.is_configured():
            checks[name] = {"ok": False, "detail": "Not configured."}
            outcomes.append(f"{name}: not configured")
            continue
        try:
            checks[name] = {"ok": True, **client().check()}
            cache.mark_ok(module.SERVICE)  # a check that skips the cache (GitHub's) still counts as a success
            outcomes.append(f"{name}: ok")
        except IntegrationError as exc:
            cache.mark_error(module.SERVICE, exc)
            checks[name] = {"ok": False, "detail": str(exc)}
            outcomes.append(f"{name}: failed")
    # Outcome only: error texts stay out of the audit log.
    record(request, audit.INTEGRATION_REFRESH, request.user, target="integrations", details="; ".join(outcomes))
    return Response({**status_json(products.from_request(request)), "checks": checks})


# ---- Jira ----

@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("jira", "integrations")])
@service_errors
def jira_filters(request):
    client = JiraClient()
    meta = client.metadata()
    d = client.definitions(meta)
    allowed = scope.current()["fixVersions"]
    # Admins: every name, to choose the scope from on Settings → Integrations.
    every = list(dict.fromkeys(v["name"] for v in meta["fixVersions"])) if request.user.is_admin else None
    if allowed:  # the version filter offers only the admin's chosen fix versions
        meta = {**meta, "fixVersions": [v for v in meta["fixVersions"] if v["name"] in allowed]}
    return Response({**meta, "scopeFixVersions": allowed, "allFixVersions": every, "definitions": {k: d[k] for k in ("resolvedStatuses", "closedStatuses", "bugTypes")},
                     "warnings": d["warnings"]})


@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("jira")])
@service_errors
def jira_summary(request):
    _refuse_totals(request)
    return Response(JiraClient().summary(_fix_versions(request, scope.current())))


ISSUE_STATES = ("open", "done", "resolved", "closed", "bug")


def _date(params, name) -> date | None:
    value = (params.get(name) or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise serializers.ValidationError({name: "Use a date like 2025-11-01."})


@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("jira")])
@service_errors
def jira_issues(request):
    params = request.query_params
    text = (params.get("q") or "").strip()
    if len(text) > 200:
        raise serializers.ValidationError({"q": "Search text is limited to 200 characters."})
    state = params.get("state") or None
    if state and state not in ISSUE_STATES:
        raise serializers.ValidationError({"state": "Must be one of " + ", ".join(ISSUE_STATES) + "."})
    token = params.get("pageToken") or None
    if token and not TOKEN_RE.match(token):
        raise serializers.ValidationError({"pageToken": "Invalid page token."})
    limit = _paging(request)["limit"]
    created_from, created_to = _date(params, "createdFrom"), _date(params, "createdTo")
    if created_from and created_to and created_from > created_to:
        raise serializers.ValidationError({"createdTo": "The end date is before the start date."})
    client = JiraClient()
    release = (params.get("release") or "").strip()
    product = products.from_request(request)
    projects = access.projects_for(request.user, product)
    keys = _release_keys(client, product, release, projects) if release else None
    # No release: every ticket in Jira, but for a client only its own (its Jira rules as a JQL condition).
    extra = None if release else client_rules.jql_clause(client_rules.rules_for(product))
    if projects:
        extra = " AND ".join(filter(None, [extra, f"project in {jira_client.jql_list(projects)}"]))
    elif not release and extra is None and access.for_user(request.user) is not None:
        # Without Jira projects or client rules nothing says which tickets are this product's: all would be everyone's.
        raise BadQuery(f"All Jira tickets can't be shown for {product.label}: no Jira projects are set for it or for "
                       "your account. Pick a release, or ask a super admin to add the projects.")
    jql = client.build_jql(text=text, issue_types=_names(request, "type"), statuses=_names(request, "status"),
                           state=state, fix_versions=_fix_versions(request, scope.current()),
                           created_from=created_from, created_to=created_to, keys=keys, extra=extra)
    shown = jql.split(" ORDER BY ")[0]
    if keys:  # the key list is long; say what it is instead
        shown = shown.replace(f"key in {jira_client.jql_list(keys)}", f"key in (the {len(keys)} issues of {release})")
    return Response({**client.search(jql, page_token=token, limit=limit), "jql": shown})


def _release_keys(client, product, version: str, projects=()) -> list[str]:
    """The Jira IDs of a published release (found in its release branch's commits) that Jira shows this account."""
    if not ReleaseVersion.objects.filter(product_id=product.id, version=version).exists() \
            or version in scope.hidden_versions(product.id):
        raise serializers.ValidationError({"release": f"No published {product.label} release {version}."})
    keys = sorted({k.upper() for k in ReleaseItem.objects.filter(release_version__product_id=product.id,
                                                                 release_version__version=version)
                   .exclude(jira_id__isnull=True).exclude(jira_id="").values_list("jira_id", flat=True)})
    keys = [k for k in keys if access.key_allowed(k, projects)]
    known = client.issue_statuses(keys)
    return [k for k in keys if k in known]


@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("jira")])
@service_errors
def jira_releases(request):
    _refuse_totals(request)
    return Response(JiraClient().release_summaries(_app_versions(products.from_request(request)),
                                                   only=scope.current()["fixVersions"]))


# ---- Bitbucket ----

def with_jira_status(items: list[dict]) -> tuple[list[dict], str | None]:
    """Attach the live Jira status of every key found in the items. A missing status is reported, never guessed."""
    keys = {k for item in items for k in item["jiraKeys"]}
    if not keys:
        for item in items:
            item["jiraIssues"] = []
        return items, None
    warning, found = None, {}
    if not jira_client.is_configured():
        warning = "Jira is not configured, so the status of linked issues is unknown."
    else:
        try:
            found = JiraClient().issue_statuses(keys)
        except IntegrationError as exc:
            warning = f"Status of linked Jira issues is unavailable: {exc}"
    def linked(key):
        if key in found:
            return {k: found[key][k] for k in ("key", "summary", "status", "statusCategory", "issueType", "url")}
        # Unknown: either Jira wasn't asked (warning set) or it has no such issue visible to this account.
        return {"key": key, "summary": None, "status": None, "statusCategory": None, "issueType": None,
                "url": jira_client.browse_url(key) if credentials.get("JIRA_BASE_URL") else None, "notFound": warning is None}

    for item in items:
        item["jiraIssues"] = [linked(key) for key in item["jiraKeys"]]
    return items, warning


@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("repositories")])
@service_errors
def bitbucket_repositories(request):
    """The product's or client's repositories, and the branches added to each of them (other products' left out)."""
    client = repos.Client()
    product = products.from_request(request)
    access.refuse_if_limited(request.user, product)
    slugs = bitbucket_client.repositories(product)
    found = []
    for slug in slugs:
        try:
            found.append(client.repository(slug))
        except IntegrationError as exc:
            found.append({"slug": slug, "workspace": slug.split("/")[0] if is_github(slug) else client.workspace,
                          "provider": "github" if is_github(slug) else "bitbucket", "error": str(exc)})
    branches = {slug: names for slug, names in scope.current()["branches"].items() if slug in slugs}
    return Response({"workspace": client.workspace, "repositories": found, "branches": branches})


@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("repositories")])
@service_errors
def bitbucket_branches(request, slug):
    _own_repository(request, slug)
    q = (request.query_params.get("q") or "").strip() or None
    only = scope.current()["branches"].get(slug, [])
    return Response({**repos.Client().branches(slug, query=q, only=only, **_paging(request)), "scopeBranches": only})


@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("commits")])
@service_errors
def bitbucket_commits(request, slug):
    _own_repository(request, slug)
    client = repos.Client()
    branches = _branches(request, slug, scope.current())
    data = client.commits(slug, branches=branches, exclude=release_generator.previous_branches(client, slug, branches),
                          **_paging(request))
    values, warning = with_jira_status([dict(c) for c in data["values"]])
    return Response({**data, "values": values, "jiraWarning": warning})


@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("commits")])
@service_errors
def bitbucket_pull_requests(request, slug):
    _own_repository(request, slug)
    state = (request.query_params.get("state") or "").strip().upper() or None
    data = repos.Client().pull_requests(slug, state=state, branches=_branches(request, slug, scope.current()),
                                           **_paging(request))
    values, warning = with_jira_status([dict(p) for p in data["values"]])
    return Response({**data, "values": values, "jiraWarning": warning})


# ---- Dashboard: one request, every section from the shared cache ----

def _section(fn):
    try:
        return {"data": fn(), "error": None}
    except IntegrationError as exc:
        return {"data": None, "error": str(exc)}


def _status_counts(keys, issues) -> dict:
    """Open / done for these issue keys, done split into resolved, closed and other by status name (a split is None
    when no such status is configured). Keys Jira doesn't show (a typo in a commit message, or no permission) aren't
    counted at all, so total = open + done; the caller reports them as notFound."""
    resolved_names, closed_names = set(settings.JIRA_RESOLVED_STATUSES), set(settings.JIRA_CLOSED_STATUSES)
    done = [k for k in keys if issues.get(k, {}).get("statusCategory") == "done"]
    statuses = [issues[k].get("status") for k in done]
    resolved = sum(1 for s in statuses if s in resolved_names)
    closed = sum(1 for s in statuses if s in closed_names and s not in resolved_names)
    return {"total": sum(1 for k in keys if k in issues), "open": sum(1 for k in keys if k in issues and k not in done),
            "done": len(done),
            "resolved": resolved if resolved_names else None, "closed": closed if closed_names else None,
            "doneOther": len(done) - resolved - closed}


def _saved_keys(product, version) -> list[str]:
    return sorted({k.upper() for k in ReleaseItem.objects.filter(release_version__product_id=product.id,
                                                                 release_version__version=version)
                   .exclude(jira_id__isnull=True).exclude(jira_id="").values_list("jira_id", flat=True)})


def _branch_keys(entry) -> dict:
    """The Jira keys in the release branches' commits now (those not on the previous version's branch, as a draft from
    Bitbucket reads them), so issues committed after publishing count too. If Bitbucket can't be read, the Jira IDs
    saved when the release was published, with source "published"."""
    try:
        client = repos.Client()
        keys, _, cut = release_generator.commit_keys(client, release_generator.branch_repositories(client, entry["branches"]))
        return {"keys": keys, "source": "branch", "commitsCut": bool(cut), "bitbucketError": None}
    except IntegrationError as exc:
        return {"keys": None, "source": "published", "commitsCut": False, "bitbucketError": str(exc)}


def _release_branch_counts(client, product, sc, projects=()) -> list[dict]:
    """Per published release from a release/ branch in the scope: its Jira issues (the keys in the branch's commits now)
    with their live status, all and bugs only. projects: only these Jira projects' issues. Newest version first. Releases are counted in parallel."""
    entries = release_generator.published_branches(product, sc["branches"])
    saved = {e["version"]: _saved_keys(product, e["version"]) for e in entries}  # the database is read here only
    rules = client_rules.rules_for(product)

    def count(entry):
        found = _branch_keys(entry)
        keys = found.pop("keys")
        if keys is None:
            keys = saved[entry["version"]]  # the client's own published issues already
        elif client_rules.is_active(rules):
            # A client sharing the product's branch: only its own issues, as its release notes were drafted.
            found["clientIssues"] = True
            keys = release_generator.client_issues(product, keys, rules)[2]
        return _counted_row(client, entry, found, [k for k in keys if access.key_allowed(k, projects)])

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(count, entries))
    rows.sort(key=lambda r: tuple(int(p) for p in r["version"].split(".")), reverse=True)
    return rows


def _counted_row(client, entry, found, keys) -> dict:
    issues = client.issue_statuses(keys)
    # An issue moved to another project can be mentioned under its old and its new key: count it once, by the key it
    # has in Jira now.
    current, missing = {}, []
    for key in sorted({k.upper() for k in keys}):
        if key in issues:
            current.setdefault(issues[key].get("key") or key, issues[key])
        else:
            missing.append(key)
    counted = sorted(current) + missing
    bugs = [k for k in current if (current[k].get("issueType") or "") in settings.JIRA_BUG_ISSUE_TYPES]
    return {**entry, **found, "issues": _status_counts(counted, current), "bugs": _status_counts(bugs, current),
            "notFound": len(missing), "notFoundKeys": missing[:20], **_breakdown(current)}


MAX_OPEN_LISTED = 5  # the Dashboard lists these; "View all" opens Jira Tickets for the rest


def _tally(values) -> list[dict]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value or "—"] = counts.get(value or "—", 0) + 1
    return [{"name": name, "count": n} for name, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]


def _breakdown(current: dict) -> dict:
    """The release's issues by status (with its Jira category), issue type and Jira project, and the open ones
    (not Done), for the Dashboard's panels under the counts."""
    category = {}
    for issue in current.values():
        category.setdefault(issue.get("status") or "—", issue.get("statusCategory"))
    open_issues = sorted(((key, i) for key, i in current.items() if i.get("statusCategory") != "done"),
                         key=lambda kv: kv[0])
    return {
        "byStatus": [{**row, "category": category.get(row["name"])} for row in _tally(i.get("status") for i in current.values())],
        "byType": _tally(i.get("issueType") for i in current.values()),
        "byProject": _tally(key.split("-", 1)[0] for key in current),
        "openIssues": [{"key": key, "summary": i.get("summary"), "status": i.get("status"), "issueType": i.get("issueType")}
                       for key, i in open_issues[:MAX_OPEN_LISTED]],
    }


def release_counts(product, *, client=None, sc=None, fresh=False, projects=()) -> tuple[list[dict], float]:
    """The Dashboard's rows (each published release branch's Jira counts, breakdown and open tickets) and when they
    were read: cached, the last value at once (see cached_or_stale). Also used by the in-app assistant."""
    sc = sc or scope.current()
    client = client or JiraClient()
    rules = client_rules.rules_for(product)  # a changed rule must not show counts made with the old ones
    return cache.cached_or_stale("Jira", "dashboard-counts",
                                 [product.id, sc["branches"], {k: sorted(e["value"] for e in v) for k, v in rules.items()},
                                  sorted(projects)],
                                 lambda: _release_branch_counts(client, product, sc, projects), fresh=fresh)


@api_view(["GET"])
@permission_classes([JiraAccess, PageOpen("dashboard")])
def dashboard(request):
    """The ticket counts of the published release branches (none published yet: no counts) and integration health.

    Reading every release branch's commits takes seconds, so the last counts are returned at once and refreshed in the
    background once older than INTEGRATION_CACHE_SECONDS (`updatedAt` says when they were read). ?fresh=1 (the
    Reload button) waits for new counts."""
    body = {}
    sc = scope.current()
    product = products.from_request(request)
    if jira_client.is_configured():
        client = JiraClient()
        fresh = request.query_params.get("fresh") == "1"

        def counts():
            rows, fetched_at = release_counts(product, client=client, sc=sc, fresh=fresh,
                                              projects=access.projects_for(request.user, product))
            body["updatedAt"] = datetime.fromtimestamp(fetched_at).isoformat(timespec="seconds")
            return rows

        body["releaseBranches"] = _section(counts)
    else:
        body["releaseBranches"] = {"data": None, "error": None, "notConfigured": True}
    # Nothing else here reads the repository services: one cached repository read each keeps their health current.
    if bitbucket_client.is_configured():
        _section(lambda: BitbucketClient().repository(bitbucket_client.own_repositories()[0]))
    if github_client.is_configured() and github_client.own_repositories():
        _section(lambda: GitHubClient().repository(github_client.own_repositories()[0]))
    body["status"] = _status_for(request.user, product, sc)
    return Response(body)


# ---- Scope: the branches and fix versions every screen is limited to, and added projects / repositories (admins) ----

class ScopeSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=[BRANCH, FIX_VERSION, JIRA_PROJECT, REPOSITORY, REPOSITORY_HIDDEN, VERSION_START,
                                            MENU_HIDDEN])
    repository = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    value = serializers.CharField(max_length=NAME_MAX)

    def validate(self, data):
        data["value"] = data["value"].strip()
        if not data["value"] or any(ord(c) < 32 for c in data["value"]):
            raise serializers.ValidationError({"value": "Invalid value."})
        if data["kind"] == BRANCH:
            if data["repository"] not in bitbucket_client.repositories():
                raise serializers.ValidationError({"repository": "Choose one of the configured repositories."})
            if not BRANCH_RE.match(data["value"]):
                raise serializers.ValidationError({"value": "Branch names contain only letters, digits, '.', '_', '-' and '/'."})
        elif data["kind"] == JIRA_PROJECT:
            data["repository"], data["value"] = "", data["value"].upper()
            if not PROJECT_KEY_RE.match(data["value"]):
                raise serializers.ValidationError({"value": "A Jira project key is 2-10 letters or digits, starting with a letter (e.g. CS)."})
            if data["value"] in jira_client.base_project_keys():
                raise serializers.ValidationError({"value": f"{data['value']} is already included (JIRA_PROJECT_KEYS)."})
        elif data["kind"] == VERSION_START:
            if data["repository"] not in _app_versions(products.from_request(self.context["request"])):
                raise serializers.ValidationError({"repository": "Choose one of the release versions."})
            try:
                data["value"] = date.fromisoformat(data["value"]).isoformat()
            except ValueError:
                raise serializers.ValidationError({"value": "Use a date like 2025-11-01."})
        elif data["kind"] == MENU_HIDDEN:
            data["repository"] = ""
            if data["value"] not in HIDEABLE_MENUS:
                raise serializers.ValidationError({"value": "Only these menus can be turned off: " + ", ".join(HIDEABLE_MENUS) + "."})
        elif data["kind"] in (REPOSITORY, REPOSITORY_HIDDEN):
            data["repository"] = ""
            if not is_valid(data["value"]):
                raise serializers.ValidationError({"value": INVALID_TEXT})
            if data["kind"] == REPOSITORY_HIDDEN and data["value"] not in bitbucket_client.base_repositories():
                raise serializers.ValidationError({"value": "Only a repository from BITBUCKET_REPOSITORIES can be removed this way."})
        else:
            data["repository"] = ""
        return data


def _check_exists(kind, repository, value) -> None:
    """Refuse a branch or fix version the service doesn't have (checked live, so a typo can't empty the screens)."""
    if kind == BRANCH:
        if not repos.Client().branches(repository, only=[value], limit=1)["values"]:
            raise serializers.ValidationError({"value": f"Branch {value} was not found in {repository}."})
    elif kind == REPOSITORY:
        if is_github(value):
            if not GitHubClient().exists(value):
                raise serializers.ValidationError({"value": f"GitHub has no repository {value}, or the token for it "
                                                            "can't see it: connect its owner on Settings → Integrations → GitHub accounts."})
        elif not BitbucketClient().exists(value):
            raise serializers.ValidationError({"value": f"Bitbucket has no repository {value} in this workspace, or this "
                                                        "account can't see it."})
    elif kind in (REPOSITORY_HIDDEN, VERSION_START, MENU_HIDDEN):
        pass
    elif kind == JIRA_PROJECT:
        try:
            JiraClient()._call("GET", f"/rest/api/3/project/{value}")
        except NotFoundUpstream:
            raise serializers.ValidationError({"value": f"Jira has no project {value}, or this Jira account can't see it."})
    elif value not in {v["name"] for v in JiraClient().metadata()["fixVersions"]}:
        raise serializers.ValidationError({"value": f"Jira has no fix version named {value} in these projects."})


def _scope_label(row) -> str:
    if row.kind == VERSION_START:
        return f"start date {row.value} of version {row.repository}"
    return {BRANCH: "branch ", JIRA_PROJECT: "Jira project ", REPOSITORY: "repository ",
            REPOSITORY_HIDDEN: "hidden repository ", MENU_HIDDEN: "turned-off menu "}.get(row.kind, "fix version ") + str(row)


def _versions_changed(request, releases, details) -> None:
    for release in releases:
        record(request, audit.RELEASE_EDIT, request.user, target=release, details=details)


def _scope_changed(request, row, verb) -> Response:
    scope.forget()
    cache.invalidate()
    record(request, audit.INTEGRATION_SCOPE, request.user, target=str(row), details=f"{verb} {_scope_label(row)}")
    return Response(status_json(products.from_request(request)), status=201 if verb == "added" else 200)


def _drop_branches(slug) -> None:
    """A repository leaving the list takes its chosen branches with it."""
    IntegrationScope.objects.filter(kind=BRANCH, repository=slug).delete()


def _refuse_last_repository(slug) -> None:
    if bitbucket_client.repositories() == [slug]:
        raise serializers.ValidationError({"value": "At least one repository must stay; add another one first."})


def _repository_add(request, slug):
    """Add a repository, or bring back a .env one that was removed."""
    hidden = IntegrationScope.objects.filter(kind=REPOSITORY_HIDDEN, value=slug).first()
    if hidden is not None:
        hidden.delete()
        hidden.kind = REPOSITORY  # for the audit text: the repository is back
        return _scope_changed(request, hidden, "added")
    if slug in bitbucket_client.repositories():
        raise serializers.ValidationError({"value": f"{slug} is already in the list."})
    _check_exists(REPOSITORY, "", slug)
    row = IntegrationScope.objects.create(kind=REPOSITORY, value=slug, added_by=request.user)
    return _scope_changed(request, row, "added")


def _refuse_scope(request, kind) -> None:
    """The menu switches belong to the Menu tab, every other scope setting to Integrations."""
    if not can_open(request.user, "menu" if kind == MENU_HIDDEN else "integrations"):
        raise exceptions.PermissionDenied(CanOpen().message)


@api_view(["POST"])
@permission_classes([IsAdmin])
@service_errors
def scope_add(request):
    _refuse_scope(request, request.data.get("kind") if isinstance(request.data, dict) else None)
    s = ScopeSerializer(data=request.data, context={"request": request})
    s.is_valid(raise_exception=True)
    kind, repository, value = s.validated_data["kind"], s.validated_data["repository"], s.validated_data["value"]
    if kind == REPOSITORY:
        return _repository_add(request, value)
    if kind == VERSION_START:  # one start date per version: a new one replaces the old
        IntegrationScope.objects.filter(kind=VERSION_START, repository=repository).delete()
    if IntegrationScope.objects.filter(kind=kind, repository=repository, value=value).exists():
        done = {REPOSITORY_HIDDEN: "removed", MENU_HIDDEN: "turned off"}.get(kind, "added")
        raise serializers.ValidationError({"value": f"{value} is already {done}."})
    if kind == REPOSITORY_HIDDEN:
        _refuse_last_repository(value)
        _drop_branches(value)
    _check_exists(kind, repository, value)
    with transaction.atomic():
        row = IntegrationScope.objects.create(kind=kind, repository=repository, value=value, added_by=request.user)
        if kind == BRANCH:
            _versions_changed(request, release_generator.show_versions_of(repository, value),
                              f"shown again: branch {repository}:{value} was added")
    return _scope_changed(request, row, "added")


@api_view(["DELETE"])
@permission_classes([IsAdmin])
def scope_remove(request, scope_id):
    # Only what scope_add adds: clients' rules, hidden and archived versions have their own pages and permissions.
    row = IntegrationScope.objects.filter(pk=scope_id, kind__in=ScopeSerializer().fields["kind"].choices).first()
    _refuse_scope(request, row.kind if row else None)
    if row is None:
        return Response({"detail": "Not found."}, status=404)
    if row.kind == REPOSITORY:
        _refuse_last_repository(row.value)
        _drop_branches(row.value)
    others = release_generator.same_version_rows(products.from_request(request), row) if row.kind == BRANCH else []
    with transaction.atomic():
        for other in others:
            other.delete()
            record(request, audit.INTEGRATION_SCOPE, request.user, target=str(other),
                   details=f"removed {_scope_label(other)} (same version)")
        row.delete()
        if row.kind == BRANCH:
            _versions_changed(request, release_generator.hide_versions_of(row.repository, row.value, request.user),
                              f"hidden (notes kept): branch {row.repository}:{row.value} was removed")
    return _scope_changed(request, row, "removed")


# ---- connection settings (Jira / Bitbucket accounts and tokens) ----

URL_RE = re.compile(r"^https://[^\s/?#]+(/[^\s?#]*)?$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
SECRET_RE = re.compile(r"^\S{1,4096}$")
CREDENTIAL_RULES = {
    "JIRA_BASE_URL": (URL_RE, "Use the site address, e.g. https://your-site.atlassian.net"),
    "JIRA_EMAIL": (EMAIL_RE, "Use the email of the Atlassian account."),
    "BITBUCKET_WORKSPACE": (SLUG_RE, "Use the workspace ID from the Bitbucket URL (letters, digits, . _ -)."),
    "BITBUCKET_EMAIL": (EMAIL_RE, "Use the email of the Atlassian account."),
}


def masked(value: str) -> str | None:
    """A saved token as the screen shows it: dots, plus its last 4 characters when it is long enough that they give
    nothing away (to tell two keys apart). Never the token itself."""
    if not value:
        return None
    return "••••••••" + (value[-4:] if len(value) >= 20 else "")


def credentials_json() -> list[dict]:
    """Each setting, where its value comes from, and the value itself; a secret only masked."""
    return [{"name": name, "label": label, "secret": secret, "source": credentials.source(name),
             "value": None if secret else (credentials.get(name) or None),
             "masked": masked(credentials.get(name)) if secret else None}
            for name, label, secret in credentials.FIELDS]


class CredentialsSerializer(serializers.Serializer):
    """Each setting is optional: left out = unchanged, empty or null = remove the app value (back to .env)."""

    def get_fields(self):
        return {name.lower(): serializers.CharField(required=False, allow_blank=True, allow_null=True, max_length=4096)
                for name in credentials.NAMES}

    def validate(self, data):
        errors = {}
        for key, value in data.items():
            name = key.upper()
            if not value:
                continue
            pattern, message = CREDENTIAL_RULES.get(name, (SECRET_RE, "Paste the token without spaces."))
            if len(value) > (200 if name == "JIRA_BASE_URL" else 191 if name.endswith("EMAIL") else 4096)                     or not pattern.match(value):
                errors[key] = message
        if errors:
            raise serializers.ValidationError(errors)
        return {key.upper(): (value or "").rstrip("/") if key == "jira_base_url" else value or ""
                for key, value in data.items()}


def _refuse_token_to_new_site(changes: dict) -> None:
    """The saved Jira token is sent to the site address, so another site needs the token typed again: otherwise changing the
    address would hand the token over without the password that viewing it takes."""
    if "JIRA_BASE_URL" not in changes or changes.get("JIRA_API_TOKEN"):
        return
    old, new = credentials.get("JIRA_BASE_URL"), changes["JIRA_BASE_URL"] or settings.JIRA_BASE_URL
    if old and new and credentials.get("JIRA_API_TOKEN") and urlsplit(old).netloc.lower() != urlsplit(new).netloc.lower():
        raise serializers.ValidationError({"jira_base_url": "This is another Jira site: enter its API token too, in the same save."})


@api_view(["GET", "PUT"])
@permission_classes([IsSuperAdmin])
def credentials_settings(request):
    if request.method == "GET":
        return Response({"fields": credentials_json()})
    s = CredentialsSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    _refuse_token_to_new_site(s.validated_data)
    changed = credentials.save(s.validated_data, request.user)
    if changed:
        cache.invalidate()  # answers fetched with the old account must not be shown any more
        # Names only: values, and tokens above all, stay out of the audit log.
        record(request, audit.INTEGRATION_SETTINGS, request.user, target="integrations",
               details="changed " + ", ".join(changed))
    return Response({"fields": credentials_json(), "status": status_json(products.from_request(request))})


class GitHubAccountSerializer(serializers.Serializer):
    repository = serializers.CharField(max_length=300)
    token = serializers.CharField(max_length=4096)

    def validate_repository(self, value):
        """owner/name, or the address copied from the browser."""
        name = re.sub(r"^https?://[^/]+/", "", value.strip())
        name = "/".join(name.split("/")[:2]).removesuffix(".git")
        if not (is_github(name) and is_valid(name)):
            raise serializers.ValidationError("Use the repository's address, e.g. https://github.com/acme/icrm-mobile")
        return name

    def validate_token(self, value):
        if not SECRET_RE.match(value):
            raise serializers.ValidationError("Paste the token without spaces.")
        return value


def _github_accounts_json() -> list[dict]:
    """Every GitHub token, masked, with the repositories read with it. First the main one (GITHUB_TOKEN, saved here or in .env),
    named after the owners that have no token of their own."""
    names, own = github_client.own_repositories(), credentials.github_accounts()
    shared = [n for n in names if n.split("/")[0].lower() not in own]
    main = [{"name": "GITHUB_TOKEN", "owner": ", ".join(dict.fromkeys(n.split("/")[0] for n in shared)) or None,
             "source": credentials.source("GITHUB_TOKEN"), "masked": masked(credentials.get("GITHUB_TOKEN")),
             "repositories": shared}] if credentials.get("GITHUB_TOKEN") else []
    return main + [{"name": f"@{owner}", "owner": owner, "source": "app", "masked": masked(credentials.github_token(owner)),
             "repositories": [n for n in names if n.split("/")[0].lower() == owner]} for owner in own]


@never_cache
@api_view(["GET", "POST"])
@permission_classes([IsSuperAdmin])
@service_errors
def github_accounts(request):
    """The GitHub owners with a token of their own. POST {repository, token} connects one, or replaces its token: saved only
    after the token has read that repository."""
    if request.method == "GET":
        return Response({"accounts": _github_accounts_json()})
    s = GitHubAccountSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    name = GitHubClient(token=s.validated_data["token"]).try_repository(s.validated_data["repository"])
    owner = s.validated_data["repository"].split("/")[0].lower()
    credentials.save({f"@{owner}": s.validated_data["token"]}, request.user)
    cache.invalidate()
    record(request, audit.INTEGRATION_SETTINGS, request.user, target="integrations", details=f"connected GitHub account {owner}")
    return Response({"accounts": _github_accounts_json(), "repository": name})


@api_view(["DELETE"])
@permission_classes([IsSuperAdmin])
def github_account_remove(request, owner):
    """Forget an owner's token. Its repositories stay in the app, and are read with the main GitHub token if that may."""
    if owner.lower() not in credentials.github_accounts():
        return Response({"detail": "Not found."}, status=404)
    credentials.save({f"@{owner.lower()}": None}, request.user)
    cache.invalidate()
    record(request, audit.INTEGRATION_SETTINGS, request.user, target="integrations", details=f"removed GitHub account {owner.lower()}")
    return Response({"accounts": _github_accounts_json()})


class RevealSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=40)
    password = serializers.CharField(max_length=4096, trim_whitespace=False)

    def validate_name(self, value):
        """A secret setting, or "@<owner>": the token of a GitHub account."""
        if value not in credentials.SECRETS and value not in [f"@{owner}" for owner in credentials.github_accounts()]:
            raise serializers.ValidationError("There is no such key.")
        return value


@never_cache
@api_view(["POST"])
@permission_classes([IsSuperAdmin])
@throttle_classes([LoginThrottle])
def credential_reveal(request):
    """One saved key in full, for an admin who re-enters their own password (the eye button). Audited both ways;
    counted with the sign-in attempts, so it can't be used to guess the password."""
    s = RevealSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    name = s.validated_data["name"]
    if not request.user.check_password(s.validated_data["password"]):
        record(request, audit.INTEGRATION_SETTINGS, request.user, target="integrations",
               details=f"wrong password to view {name}")
        return Response({"detail": "That password is wrong."}, status=403)
    value = credentials.github_token(name[1:]) if name.startswith("@") else credentials.get(name)
    if not value:
        return Response({"detail": "Nothing is saved for this key."}, status=404)
    # The name only: the value stays out of the audit log.
    record(request, audit.INTEGRATION_SETTINGS, request.user, target="integrations", details=f"viewed {name}")
    return Response({"value": value})


# ---- release notes drafted from Bitbucket release branches ----

@api_view(["GET"])
@permission_classes([CanOpen("import")])
@service_errors
def release_versions(request):
    return Response(release_generator.versions(products.from_request(request)))


BRANCH_NAME_RE = r"^[A-Za-z0-9._/-]{1,200}$"


class ChosenBranchSerializer(serializers.Serializer):
    repository = serializers.CharField(max_length=100)
    branch = serializers.RegexField(BRANCH_NAME_RE)
    previousBranch = serializers.RegexField(BRANCH_NAME_RE, required=False, allow_null=True, allow_blank=True)


class GenerateSerializer(serializers.Serializer):
    """version; branches (optional): branches picked by hand, at most one per repository."""
    version = serializers.RegexField(r"^\d+(\.\d+){0,5}$", max_length=50)
    branches = ChosenBranchSerializer(many=True, required=False)

    def validate_branches(self, value):
        repositories = [b["repository"] for b in value]
        if len(set(repositories)) != len(repositories):
            raise serializers.ValidationError("Pick one branch per repository.")
        return value


@api_view(["POST"])
@permission_classes([CanOpen("import")])
@service_errors
def release_draft(request):
    s = GenerateSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    return Response(release_generator.generate(products.from_request(request), s.validated_data["version"],
                                               s.validated_data.get("branches")))


@api_view(["GET"])
@permission_classes([CanOpen("import")])
@service_errors
def release_branch_search(request):
    """?q=citi: branches of the selected product's (or client's) repositories with that in their name."""
    text = (request.query_params.get("q") or "").strip()
    if not re.match(r"^[A-Za-z0-9._/-]{2,100}$", text):
        raise BadQuery("Type at least 2 characters of the branch name (letters, digits, . _ / -).")
    return Response(release_generator.find_branches(products.from_request(request), text))


# ---- Products: which repositories each product's screens show (admins) ----

class ProductRepositorySerializer(serializers.Serializer):
    """A Bitbucket slug or a GitHub owner/name (repo_names)."""
    repository = serializers.CharField(max_length=100)

    def validate_repository(self, value):
        value = value.strip()
        if not is_valid(value):
            raise serializers.ValidationError(INVALID_TEXT)
        return value


def _product_or_404(product_id) -> Product | None:
    return Product.objects.filter(pk=product_id).first()


@api_view(["POST"])
@permission_classes([CanOpen("products", "integrations")])
@service_errors
def product_repository_add(request, product_id):
    """Link a repository to the product. One the app doesn't have yet is checked in Bitbucket or GitHub and added first."""
    product = _product_or_404(product_id)
    if product is None:
        return Response({"detail": "Product not found."}, status=404)
    s = ProductRepositorySerializer(data=request.data)
    s.is_valid(raise_exception=True)
    slug = s.validated_data["repository"]
    if slug in bitbucket_client.repositories(product):
        raise serializers.ValidationError({"repository": f"{slug} is already a repository of {product.label}."})
    if slug not in bitbucket_client.repositories():
        hidden = IntegrationScope.objects.filter(kind=REPOSITORY_HIDDEN, value=slug).first()
        if hidden is not None:  # a .env repository that was removed: back in the list
            hidden.delete()
        else:
            _check_exists(REPOSITORY, "", slug)
            IntegrationScope.objects.create(kind=REPOSITORY, value=slug, added_by=request.user)
        scope.forget()
    ProductRepository.objects.get_or_create(product=product, repository=slug)
    cache.invalidate()
    record(request, audit.PRODUCT_CHANGE, request.user, target=product.label, details=f"linked repository {slug}")
    return Response(status_json(product), status=201)


@api_view(["DELETE"])
@permission_classes([CanOpen("products", "integrations")])
def product_repository_remove(request, product_id, slug):
    """Unlink a repository from the product. It stays in the app (other products may use it); a repository no
    product uses any more just isn't shown anywhere."""
    product = _product_or_404(product_id)
    if product is None:
        return Response({"detail": "Product not found."}, status=404)
    deleted, _ = ProductRepository.objects.filter(product=product, repository=slug).delete()
    if not deleted:
        return Response({"detail": f"{slug} is not a repository of {product.label}."}, status=404)
    cache.invalidate()
    record(request, audit.PRODUCT_CHANGE, request.user, target=product.label, details=f"unlinked repository {slug}")
    return Response(status_json(product))


# ---- Clients: which Jira issues are theirs when they share the product's release branch (client_rules.py) ----

RULE_KINDS = {"project": CLIENT_PROJECT, "source": CLIENT_SOURCE, "issue": CLIENT_ISSUE}
MAX_RULES_AT_ONCE = 2000


class ClientRuleSerializer(serializers.Serializer):
    """kind: project / source / issue. values: one or many (a pasted or imported list); issue keys may be found
    anywhere in `text` too (a CSV export)."""
    kind = serializers.ChoiceField(choices=list(RULE_KINDS))
    values = serializers.ListField(child=serializers.CharField(max_length=200, allow_blank=True), required=False,
                                   default=list, max_length=MAX_RULES_AT_ONCE)
    text = serializers.CharField(required=False, allow_blank=True, max_length=2_000_000)

    def validate(self, data):
        kind = data["kind"]
        values = [v.strip() for v in data["values"] if v.strip()]
        if kind == "issue" and data.get("text"):
            values += client_rules.ISSUE_IN_TEXT.findall(data["text"].upper())
        if kind != "source":
            values = [v.upper() for v in values]
            pattern = client_rules.PROJECT_RE if kind == "project" else client_rules.ISSUE_RE
            wrong = [v for v in values if not pattern.match(v)]
            if wrong:
                what = "a Jira project key, like CT" if kind == "project" else "a Jira issue key, like ICRM-123"
                raise serializers.ValidationError({"values": f"Not {what}: {', '.join(wrong[:10])}"})
        unique = list(dict.fromkeys(values))
        if not unique:
            raise serializers.ValidationError({"values": "Nothing to add."})
        if len(unique) > MAX_RULES_AT_ONCE:
            raise serializers.ValidationError({"values": f"At most {MAX_RULES_AT_ONCE} at once."})
        return {"kind": RULE_KINDS[kind], "values": unique}


def _client_or_error(product_id):
    product = _product_or_404(product_id)
    if product is None:
        return None, Response({"detail": "Product not found."}, status=404)
    if product.parent_id is None:
        return None, Response({"detail": "Jira rules are for clients: a product keeps every issue of its branches."},
                              status=400)
    return product, None


def _rules_json(product) -> dict:
    return {**client_rules.rules_for(product), "sourceField": settings.JIRA_SOURCE_CLIENT_FIELD}


@api_view(["GET", "POST"])
@permission_classes([CanOpen("products")])
def client_rule_list(request, product_id):
    """GET: the client's rules. POST {kind, values, text}: add them (ones it has already are skipped)."""
    product, error = _client_or_error(product_id)
    if error:
        return error
    if request.method == "GET":
        return Response(_rules_json(product))
    s = ClientRuleSerializer(data=request.data)
    s.is_valid(raise_exception=True)
    kind, values = s.validated_data["kind"], s.validated_data["values"]
    new = _save_rules(request, product, kind, values)
    return Response({**_rules_json(product), "added": len(new), "skipped": len(values) - len(new)}, status=201)


def _saved_values(product, kind) -> set[str]:
    return {v.upper() for v in IntegrationScope.objects.filter(kind=kind, repository=client_rules.owner(product))
            .values_list("value", flat=True)}


def _save_rules(request, product, kind, values) -> list[str]:
    """Add the values the client doesn't have yet; returns those."""
    have = _saved_values(product, kind)
    new = [v for v in values if v.upper() not in have]
    IntegrationScope.objects.bulk_create([IntegrationScope(kind=kind, repository=client_rules.owner(product), value=v,
                                                           added_by=request.user) for v in new])
    if new:
        cache.invalidate()
        shown = ", ".join(new[:30]) + (" …" if len(new) > 30 else "")
        what = {CLIENT_PROJECT: "Jira projects", CLIENT_SOURCE: "Source Client values", CLIENT_ISSUE: "Jira issues"}[kind]
        record(request, audit.PRODUCT_CHANGE, request.user, target=product.label, details=f"added {what}: {shown}")
    return new


@api_view(["POST"])
@permission_classes([CanOpen("products")])
@parser_classes([MultiPartParser])
@service_errors
def client_issue_import(request, product_id):
    """Multipart `file`: an Excel or CSV file with a column of Jira IDs (key_sheet.py). The ones Jira has become the
    client's single issues; `notAdded` lists the others with their row and the reason."""
    product, error = _client_or_error(product_id)
    if error:
        return error
    upload = request.FILES.get("file")
    if upload is None:
        raise BadQuery("Choose a file.")
    try:
        rows = key_sheet.read(upload.name, upload.read(key_sheet.MAX_BYTES + 1))
    except key_sheet.SheetError as exc:
        raise BadQuery(str(exc))
    if not rows:
        raise BadQuery("The file has no Jira IDs: put them in the Jira ID column, one per row.")
    if len(rows) > MAX_RULES_AT_ONCE:
        raise BadQuery(f"The file has {len(rows)} Jira IDs: import at most {MAX_RULES_AT_ONCE} at once.")
    keys = {text.upper() for _, text in rows if client_rules.ISSUE_RE.match(text.upper())}
    known = JiraClient().issue_statuses(keys)  # Jira not answering is an error: nothing is added unchecked
    have, chosen, not_added = _saved_values(product, CLIENT_ISSUE), [], []
    for row, text in rows:
        key = text.upper()
        reason = ("Not a Jira ID (it looks like CS-123)" if key not in keys
                  else "Not found in Jira, or the app's Jira account can't see it" if key not in known
                  else "Already added" if key in have
                  else "More than once in the file" if key in chosen else None)
        if reason:
            not_added.append({"row": row, "value": text[:100], "reason": reason})
        else:
            chosen.append(key)
    new = _save_rules(request, product, CLIENT_ISSUE, chosen)
    return Response({**_rules_json(product), "added": len(new), "notAdded": not_added}, status=201)


@api_view(["DELETE"])
@permission_classes([CanOpen("products")])
def client_rule_remove(request, product_id, rule_id):
    """Remove one rule, or with rule_id 0 and ?kind=issue every hand-added issue of the client."""
    product, error = _client_or_error(product_id)
    if error:
        return error
    rows = IntegrationScope.objects.filter(kind__in=CLIENT_KINDS, repository=client_rules.owner(product))
    if rule_id == 0 and request.query_params.get("kind") in RULE_KINDS:
        rows = rows.filter(kind=RULE_KINDS[request.query_params["kind"]])
    else:
        rows = rows.filter(pk=rule_id)
    removed = list(rows.values_list("value", flat=True))
    if not removed:
        return Response({"detail": "No such rule."}, status=404)
    rows.delete()
    cache.invalidate()
    shown = ", ".join(removed[:30]) + (" …" if len(removed) > 30 else "")
    record(request, audit.PRODUCT_CHANGE, request.user, target=product.label, details=f"removed Jira rules: {shown}")
    return Response(_rules_json(product))
