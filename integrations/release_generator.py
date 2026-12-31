"""Release notes drafted from release branches (Bitbucket or GitHub, through repos.Client) and Jira.

A version is a branch named release/<project>_release_<version>_<date>, e.g. release/icrm_release_10_9_0_18122025 is
version 10.9.0 started on 18 Dec 2025 (DDMMYYYY; older branches use DDMMYY). Its changes are the commits on that
branch that aren't on the previous version's branch in the same repository (git's include/exclude): the work that
came into this version. Jira keys are taken from those commit messages, and each issue's summary, description and
type come from Jira. In GitHub repositories a commit without a Jira key is a change itself (commit_change).

The result has the same shape as an uploaded Word document (releases.api.parse_upload), so the same review screen
shows it and nothing is saved until an admin publishes it.
"""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from django.conf import settings

from releases.models import Category, Product, ReleaseItem, ReleaseVersion
from releases.services.latest import refresh_latest
from releases.services.release_categorizer import categorize

from . import bitbucket_client, cache, client_rules, repos, scope
from .bitbucket_client import MAX_COMMIT_PAGES, extract_jira_keys
from .http import BadQuery
from .jira_client import ISSUE_KEY_RE, JiraClient
from .models import BRANCH, IntegrationScope
from .repo_names import is_github

RELEASE_PREFIX = "release/"
# release/cstore_release_1_0_0_30122026: any project name (letters, digits, "-"). Without release/ in front only
# icrm_release_..., from before that folder was used: other names there are test and personal branches. Copies with anything
# before or after (backups, citi_icrm_release_..., hotfix/...) don't match.
BRANCH_RE = re.compile(r"^(?:(?P<prefix>release/)[A-Za-z][A-Za-z0-9-]*|icrm)_release_(?P<version>\d+(?:_\d+)*)_(?P<date>\d{8}|\d{6})$")
# The release tables are MySQL utf8 (3 bytes): characters outside it, such as emoji, can't be stored.
OUTSIDE_UTF8MB3 = re.compile("[\U00010000-\U0010FFFF]")
TITLE_MAX, DESCRIPTION_MAX = 500, ReleaseItem.DESCRIPTION_MAX

NEW_FEATURE_TYPES = {"story", "new feature", "feature", "epic"}
BUG_TYPES = {"bug", "defect"}
SECURITY_TYPES = {"security", "vulnerability"}


def parse_branch(name: str) -> dict | None:
    """'release/icrm_release_10_9_0_18122025' -> {version: '10.9.0', date: 2025-12-18, release: True, ...}."""
    match = BRANCH_RE.match(name)
    if not match:
        return None
    parts = tuple(int(p) for p in match["version"].split("_"))
    text = match["date"]
    try:
        day, month = int(text[:2]), int(text[2:4])
        year = int(text[4:]) if len(text) == 8 else 2000 + int(text[4:])
        started = date(year, month, day)
    except ValueError:
        started = None
    return {"branch": name, "version": ".".join(map(str, parts)), "parts": parts, "date": started,
            "release": bool(match["prefix"])}


# The version and start date anywhere in a branch name (citi_icrm_release_10_9_0_18122025_jan826): a guess for
# branches picked by hand, which don't follow the naming exactly.
VERSION_IN_NAME = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9-]*_release_(?P<version>\d+(?:_\d+)*)_(?P<date>\d{8}|\d{6})(?!\d)")


def guess_branch(name: str) -> dict | None:
    """The version (and start date) in a client's or hotfix branch's name, like parse_branch, or None."""
    match = VERSION_IN_NAME.search(name)
    return parse_branch(f"icrm_release_{match['version']}_{match['date']}") if match else None


def find_branches(product, text: str) -> list[dict]:
    """Branches of the product's repositories whose name contains `text` (for drafting from any branch, e.g. a
    client's citi_icrm_release_…): [{repository, branch, version, date, previousBranch}], each with a guess of its
    version and the previous version's release branch to compare it with."""
    client = repos.Client()
    found = []
    for slug in release_repositories(product):
        by_version = None
        for name in sorted(client.release_branch_names(slug, text))[:100]:
            guess = guess_branch(name)
            previous = None
            if guess:
                by_version = by_version if by_version is not None else _by_version(_release_branches(client, slug))
                older = [p for p in by_version if p < guess["parts"]]
                previous = by_version[max(older)]["branch"] if older else None
            found.append({"repository": slug, "branch": name, "version": guess["version"] if guess else None,
                          "date": guess["date"].isoformat() if guess and guess["date"] else None,
                          "previousBranch": previous})
    return found


def _release_branches(client: repos.Client, slug: str) -> list[dict]:
    """Every release branch of the repository that follows the naming exactly, plain or under release/."""
    found = [parse_branch(n or "") for n in client.release_branch_names(slug, "_release_")]
    return [b for b in found if b]


def _by_version(branches: list[dict]) -> dict[tuple, dict]:
    """One branch per version: the release/ one when both exist."""
    chosen = {}
    for b in sorted(branches, key=lambda b: b["release"]):
        chosen[b["parts"]] = b
    return chosen


def previous_branches(client: repos.Client, slug: str, branches) -> list[str]:
    """For the release branches among `branches`: the previous version's branch of each, except those listed too.
    Excluding them leaves only the commits of these versions (10.9.0 and 10.8.5 together: everything since 10.8.4)."""
    parsed = [b for b in map(parse_branch, branches) if b]
    if not parsed:
        return []
    by_version = _by_version(_release_branches(client, slug))
    previous = []
    for branch in parsed:
        older = [p for p in by_version if p < branch["parts"]]
        name = by_version[max(older)]["branch"] if older else None
        if name and name not in branches and name not in previous:
            previous.append(name)
    return previous


def release_repositories(product) -> list[str]:
    """The repositories whose release/ branches are the product's versions. A client without repositories of its own
    builds from its product's (iCRM's clients share iCRM's repository and branches; client_rules.py picks its issues)."""
    own = bitbucket_client.repositories(product)
    if own or getattr(product, "parent_id", None) is None:
        return own
    return bitbucket_client.repositories(product.parent)


def published_branches(product, scope_branches: dict[str, list[str]]) -> list[dict]:
    """The product's published releases whose release/ branch, in one of its repositories, is in the scope, without
    archived ones: [{version, branches: [{repository, branch}]}]."""
    found: dict[str, list[dict]] = {}
    slugs = release_repositories(product)
    for slug, names in scope_branches.items():
        if slug not in slugs:
            continue
        for name in names:
            branch = parse_branch(name)
            if branch and branch["release"]:
                found.setdefault(branch["version"], []).append({"repository": slug, "branch": name})
    published = set(ReleaseVersion.objects.filter(product_id=product.id, version__in=found).values_list("version", flat=True))
    if published:
        published -= scope.archived_versions(product.id)
    return [{"version": v, "branches": b} for v, b in found.items() if v in published]


def link_branches(product, version: str, branches: list[dict], user) -> list[str]:
    """After a drafted version is published: limit the Repositories, Commits & Pull Requests and Dashboard screens to its
    release branches (scope entries, as if an admin had added them). Returns "repository:branch" of those added."""
    added = []
    for entry in branches:
        slug, name = entry.get("repository"), entry.get("branch")
        branch = parse_branch(name or "")
        if slug not in release_repositories(product) or not branch or not branch["release"]                 or branch["version"] != version:
            continue
        _, created = IntegrationScope.objects.get_or_create(kind=BRANCH, repository=slug, value=name,
                                                            defaults={"added_by": user})
        if created:
            added.append(f"{slug}:{name}")
            show_versions_of(slug, name)  # the branch is back for every product that shares the repository
    if added:
        cache.invalidate()
    return added


def unlink_version(product, version: str) -> list[str]:
    """When a release is deleted, its release branches (in the product's repositories) leave the scope again, unless
    another product or client with the same repository (iCRM and its clients share one) still has that version."""
    others = Product.objects.select_related("parent").filter(releases__version=version).exclude(pk=product.id)
    shared = {slug for other in others for slug in release_repositories(other)}
    slugs = [s for s in release_repositories(product) if s not in shared]
    rows = [r for r in IntegrationScope.objects.filter(kind=BRANCH, repository__in=slugs)
            if (b := parse_branch(r.value)) and b["release"] and b["version"] == version]
    for row in rows:
        row.delete()
    if rows:
        cache.invalidate()
    return [f"{r.repository}:{r.value}" for r in rows]


def _releases_of(slug: str, name: str) -> list[ReleaseVersion]:
    """The published releases built from this release/ branch: that version, in the products with this repository."""
    branch = parse_branch(name)
    if not branch or not branch["release"]:
        return []
    found = ReleaseVersion.objects.filter(version=branch["version"]).select_related("product__parent")
    return [r for r in found if slug in release_repositories(r.product)]


def same_version_rows(product, row) -> list[IntegrationScope]:
    """The other linked release/ branches of the version of `row` (a BRANCH row) in the product's repositories: a version
    built from several repositories is removed from all of them at once."""
    branch, slugs = parse_branch(row.value), release_repositories(product)
    if not branch or not branch["release"] or row.repository not in slugs:
        return []
    return [r for r in IntegrationScope.objects.filter(kind=BRANCH, repository__in=slugs)
            if r.pk != row.pk and (b := parse_branch(r.value)) and b["release"] and b["version"] == branch["version"]]


def hide_versions_of(slug: str, name: str, user) -> list[str]:
    """An admin removed this branch: hide its version (the notes are kept) in every product that has no other
    release/ branch of that version linked. Returns the releases hidden."""
    linked = scope.current()["branches"]
    hidden = []
    for release in _releases_of(slug, name):
        if any((b := parse_branch(other)) and b["release"] and b["version"] == release.version
               for repository in release_repositories(release.product) for other in linked.get(repository, [])):
            continue
        scope.hide_version(release.product_id, release.version, f"{slug}:{name}", user)
        refresh_latest(release.product)
        hidden.append(str(release))
    return hidden


def show_versions_of(slug: str, name: str) -> list[str]:
    """The branch is linked (again): show the versions hidden when it was removed. Returns the releases shown."""
    shown = []
    for release in _releases_of(slug, name):
        if scope.show_version(release.product_id, release.version):
            refresh_latest(release.product)
            shown.append(str(release))
    return shown


def versions(product) -> list[dict]:
    """The versions that have a release/ branch in the product's repositories, newest first, with what each one is
    compared against."""
    client = repos.Client()
    found: dict[tuple, dict] = {}
    for slug in release_repositories(product):
        by_version = _by_version(_release_branches(client, slug))
        for parts, branch in by_version.items():
            if not branch["release"]:
                continue
            older = [p for p in by_version if p < parts]
            previous = by_version[max(older)] if older else None
            entry = found.setdefault(parts, {"version": branch["version"], "date": branch["date"], "repositories": []})
            entry["repositories"].append({"repository": slug, "branch": branch["branch"],
                                          "previousBranch": previous["branch"] if previous else None,
                                          "previousVersion": previous["version"] if previous else None})
    existing = set(ReleaseVersion.objects.filter(product_id=product.id).values_list("version", flat=True))
    hidden = scope.replaceable_versions(product.id) & existing
    return [{**v, "date": v["date"].isoformat() if v["date"] else None,
             "published": v["version"] in existing - hidden, "hidden": v["version"] in hidden}
            for _, v in sorted(found.items(), reverse=True)]


def _commits(client: repos.Client, slug: str, branch: str, previous: str | None) -> tuple[list[str], bool]:
    """Messages of the commits on `branch` that aren't on `previous` (newest first), and whether the page limit cut
    the list short."""
    result = client.version_commit_messages(slug, branch, previous)
    return result["messages"], result["cut"]


def message_keys_text(message: str, github: bool) -> str:
    """Where a commit names its Jira issues: in a GitHub repository only the first line (a key further down is an
    example or a reference, e.g. "pulled in tickets such as CS-4701"); in Bitbucket the whole message, as before."""
    return (message or "").strip().split("\n", 1)[0] if github else message


def commit_keys(client: repos.Client, repositories: list[dict]) -> tuple[list[str], int, list[str]]:
    """The Jira keys mentioned in each repository's version commits ({repository, branch, previousBranch}), in the
    order first seen: (keys, number of commits read, repositories whose commit list was cut short)."""
    keys, seen, count, cut_repos = [], set(), 0, []
    with ThreadPoolExecutor(max_workers=4) as pool:  # the repositories are read at the same time
        read = list(pool.map(lambda r: _commits(client, r["repository"], r["branch"], r["previousBranch"]), repositories))
    for repo, (messages, cut) in zip(repositories, read):
        count += len(messages)
        if cut:
            cut_repos.append(repo["repository"])
        own_line = is_github(repo["repository"])
        for message in messages:
            for key in extract_jira_keys(message_keys_text(message, own_line)):
                if ISSUE_KEY_RE.match(key) and key not in seen:
                    seen.add(key)
                    keys.append(key)
    return keys, count, cut_repos


# GitHub repositories often have no Jira: there a commit without a Jira key is a change itself, its subject the title.
# Conventional prefixes ("feat:", "fix(ui):") give the category; ones that aren't about the product are left out.
CONVENTIONAL_RE = re.compile(r"^(?P<type>[a-z]+)(\([^)]*\))?!?:\s*", re.I)
CONVENTIONAL_CATEGORY = {"feat": Category.NEW_FEATURE, "feature": Category.NEW_FEATURE, "fix": Category.BUG_FIX,
                         "bugfix": Category.BUG_FIX, "hotfix": Category.BUG_FIX, "security": Category.SECURITY,
                         "sec": Category.SECURITY, "perf": Category.IMPROVEMENT, "refactor": Category.IMPROVEMENT,
                         "improve": Category.IMPROVEMENT, "docs": Category.IMPROVEMENT}
CONVENTIONAL_SKIP = {"chore", "ci", "test", "tests", "build", "style", "wip"}
MERGE_RE = re.compile(r"^Merge (pull request|branch|remote-tracking branch|tag)\b", re.I)
TRAILER_RE = re.compile(r"^(co-authored-by|signed-off-by|reviewed-by|change-id):", re.I)


def commit_change(message: str) -> dict | None:
    """A GitHub commit message without a Jira key -> a change {category, title, description}, or None for merges,
    chores and empty messages."""
    lines = OUTSIDE_UTF8MB3.sub("", message or "").strip().splitlines()
    if not lines or MERGE_RE.match(lines[0]):
        return None
    subject = lines[0].strip()
    category = None
    prefix = CONVENTIONAL_RE.match(subject)
    if prefix and (prefix["type"].lower() in CONVENTIONAL_CATEGORY or prefix["type"].lower() in CONVENTIONAL_SKIP):
        kind = prefix["type"].lower()
        if kind in CONVENTIONAL_SKIP:
            return None
        category = CONVENTIONAL_CATEGORY[kind]
        subject = subject[prefix.end():].strip()
    if not subject:
        return None
    title = subject[0].upper() + subject[1:]
    body = "\n".join(line for line in lines[1:] if not TRAILER_RE.match(line.strip())).strip()
    return {"category": category or categorize(title), "title": title[:TITLE_MAX],
            "description": clip_description(body) or None, "jiraId": None, "images": []}


def commit_changes(client: repos.Client, repositories: list[dict]) -> list[dict]:
    """The changes written in the GitHub repositories' version commits that have no Jira key (newest first, one per
    title). Bitbucket repositories are left out: there the Jira keys are the changes."""
    github = [r for r in repositories if is_github(r["repository"])]
    changes, seen = [], set()
    for repo in github:
        messages, _ = _commits(client, repo["repository"], repo["branch"], repo["previousBranch"])  # cached read
        for message in messages:
            if extract_jira_keys(message_keys_text(message, True)):
                continue
            change = commit_change(message)
            if change and change["title"].lower() not in seen:
                seen.add(change["title"].lower())
                changes.append(change)
    return changes


def branch_repositories(client: repos.Client, branches: list[dict]) -> list[dict]:
    """[{repository, branch}] of release branches -> the same with previousBranch, the previous version's branch in
    that repository (as versions() pairs them), so commit_keys reads only this version's commits."""
    def pair(b):
        return {**b, "previousBranch": next(iter(previous_branches(client, b["repository"], [b["branch"]])), None)}
    with ThreadPoolExecutor(max_workers=4) as pool:  # each repository's branch list is one read
        return list(pool.map(pair, branches))


def adf_text(node) -> str:
    """Plain text of a Jira (Atlassian Document Format) description: paragraphs and line breaks kept."""
    if not isinstance(node, dict):
        return ""
    kind = node.get("type")
    if kind == "text":
        return node.get("text") or ""
    if kind == "hardBreak":
        return "\n"
    inner = "".join(adf_text(child) for child in node.get("content") or [])
    if kind in ("paragraph", "heading", "listItem", "codeBlock", "blockquote"):
        return inner.strip() + "\n"
    return inner


def clip_description(text: str) -> str:
    """At most DESCRIPTION_MAX characters, cut after a word, with "…"."""
    if len(text) <= DESCRIPTION_MAX:
        return text
    cut = text[:DESCRIPTION_MAX - 1]
    return (re.match(r"(?s).*\s", cut) or [cut])[0].rstrip() + "…"


def _description(raw, summary: str) -> str | None:
    text = re.sub(r"\n{2,}", "\n", OUTSIDE_UTF8MB3.sub("", adf_text(raw))).strip()
    if not text or text.strip().lower() == (summary or "").strip().lower():
        return None
    return clip_description(text)


def category_for(issue_type: str, labels, summary: str) -> str:
    kind = (issue_type or "").strip().lower()
    if kind in SECURITY_TYPES or any(label.lower() == "security" for label in labels or []):
        return Category.SECURITY
    if kind in BUG_TYPES:
        return Category.BUG_FIX
    if kind in NEW_FEATURE_TYPES:
        return Category.NEW_FEATURE
    # Tasks, sub-tasks, improvements: by their wording ("Fix ..." is a bug fix, "Add new ..." a feature).
    return categorize(summary or "")


def _jira_issues(keys: list[str], source_field: str | None = None) -> dict[str, dict]:
    """{key: issue} from Jira. source_field (the Source Client field's id): also read it, as sourceClients."""
    client = JiraClient()
    fields = ["summary", "description", "issuetype", "labels", "status"] + ([source_field] if source_field else [])

    def fetch():
        found = {}
        for start in range(0, len(keys), 100):
            data = client._call("POST", "/rest/api/3/issue/bulkfetch", body={
                "issueIdsOrKeys": keys[start:start + 100], "fields": fields,
            }) or {}
            for raw in data.get("issues") or []:
                f = raw.get("fields") or {}
                status = f.get("status") or {}
                found[raw.get("key")] = {
                    "summary": OUTSIDE_UTF8MB3.sub("", f.get("summary") or "").strip(),
                    "description": _description(f.get("description"), f.get("summary")),
                    "issueType": (f.get("issuetype") or {}).get("name"),
                    "labels": f.get("labels") or [],
                    "done": (status.get("statusCategory") or {}).get("key") == "done",
                    "sourceClients": client_rules.field_texts(f.get(source_field)) if source_field else [],
                }
        return found
    return cache.cached("Jira", "release-issues", [source_field, *keys], fetch)


def client_issues(product, keys: list[str], rules: dict | None = None) -> tuple[dict, dict, list[str], list[str]]:
    """Jira's details of the keys, filtered by the client's rules (client_rules.py), if it has any:
    (issues, rules, the keys kept, warnings). `rules`: already read (from a worker thread, which mustn't query)."""
    rules = client_rules.rules_for(product) if rules is None else rules
    active = client_rules.is_active(rules)
    field = None
    warnings = []
    if active and client_rules.needs_source_field(rules):
        field = client_rules.source_field_id()
        if field is None:
            warnings.append(f"Jira has no field named \"{settings.JIRA_SOURCE_CLIENT_FIELD}\", so the "
                            f"{settings.JIRA_SOURCE_CLIENT_FIELD} rules of {product.label} matched nothing "
                            "(set JIRA_SOURCE_CLIENT_FIELD to the field's name or id).")
    issues = _jira_issues(sorted(keys), field) if keys else {}
    if not active:
        return issues, rules, keys, warnings
    kept = [k for k in keys if client_rules.matches(k, issues.get(k), rules)]
    return issues, rules, kept, warnings


def chosen_entry(product, version: str, chosen: list[dict]) -> dict:
    """A version entry (as versions() gives) for branches an admin picked: [{repository, branch, previousBranch}]."""
    slugs = release_repositories(product)
    wrong = [c["repository"] for c in chosen if c["repository"] not in slugs]
    if wrong:
        raise BadQuery(f"{', '.join(wrong)} is not a repository of {product.label}.")
    guess = next((g for g in (guess_branch(c["branch"]) for c in chosen) if g), None)
    published = ReleaseVersion.objects.filter(product_id=product.id, version=version).exists() \
        and version not in scope.replaceable_versions(product.id)
    return {"version": version, "date": guess["date"].isoformat() if guess and guess["date"] else None,
            "published": published,
            "repositories": [{"repository": c["repository"], "branch": c["branch"],
                              "previousBranch": c.get("previousBranch") or None, "previousVersion": None} for c in chosen]}


def generate(product, version: str, chosen: list[dict] | None = None) -> dict:
    """A draft release of the product's `version`, in the upload preview's shape: from its release/ branches, or
    from `chosen` branches ([{repository, branch, previousBranch}]) an admin picked."""
    if chosen:
        entry = chosen_entry(product, version, chosen)
    else:
        entry = next((v for v in versions(product) if v["version"] == version), None)
    if entry is None:
        raise BadQuery(f"No release/ branch for version {version} was found in the repositories of {product.label}.")
    client = repos.Client()
    keys, commit_count, cut_repos = commit_keys(client, entry["repositories"])
    from_commits = commit_changes(client, entry["repositories"])
    warnings = [f"{slug}: only the newest {MAX_COMMIT_PAGES * 100} commits were read." for slug in cut_repos]
    for repo in entry["repositories"]:
        if not repo["previousBranch"]:
            warnings.append(f"{repo['repository']}: no earlier version branch to compare with, so every commit on "
                            f"{repo['branch']} was read.")

    issues, rules, kept, rule_warnings = client_issues(product, keys)
    warnings += rule_warnings
    missing = [k for k in keys if k not in issues]
    if missing:
        warnings.append(f"{len(missing)} Jira issue(s) mentioned in commits were not found or aren't visible to the "
                        f"Jira account: {', '.join(missing[:20])}{' …' if len(missing) > 20 else ''}")
    open_keys = [k for k in keys if k in issues and not issues[k]["done"]]
    if open_keys:
        warnings.append(f"{len(open_keys)} issue(s) are not done in Jira yet: {', '.join(open_keys[:20])}"
                        f"{' …' if len(open_keys) > 20 else ''}. Remove them before publishing if they aren't in "
                        "this release.")
    if client_rules.is_active(rules):
        warnings.insert(0, f"Only {product.label}'s issues are kept: {len(kept)} of {len(keys)} "
                           f"({client_rules.describe(rules)}).")
        if from_commits:  # the rules name Jira issues; a commit without one can't be shown to be this client's
            warnings.append(f"{len(from_commits)} GitHub commit(s) without a Jira key were left out: "
                            f"{product.label} keeps only its own Jira issues.")
            from_commits = []
    if not keys and not from_commits:
        warnings.append("No Jira keys were found in the commit messages.")

    items = []
    for key in kept:
        issue = issues.get(key)
        if issue is None:
            continue
        items.append({"category": category_for(issue["issueType"], issue["labels"], issue["summary"]),
                      "title": (issue["summary"] or key)[:TITLE_MAX], "description": issue["description"],
                      "jiraId": key, "images": []})
    items += from_commits
    order = {c: i for i, c in enumerate(Category.values)}
    items.sort(key=lambda i: (order[i["category"]], i["jiraId"] or "~"))  # stable: commits keep newest-first

    branches = ", ".join(f"{r['repository']}:{r['branch']}" for r in entry["repositories"])
    compared = ", ".join(f"{r['previousBranch']}" for r in entry["repositories"] if r["previousBranch"]) or "nothing"
    return {
        "fileName": "Release branch " + ", ".join(sorted({r["branch"] for r in entry["repositories"]}))[:240],
        "version": version,
        "releaseDate": entry["date"],
        "status": "RELEASED",
        "plannedLabel": None,
        "summary": "",
        "highlights": [],
        "knownIssues": [],
        "upgradeNotes": [],
        "images": [],
        "items": items,
        "warnings": [f"Read {commit_count} commits on {branches} that aren't on {compared}; "
                     f"{len(keys)} Jira issue(s) mentioned"
                     + (f", {len(from_commits)} change(s) from GitHub commit messages." if from_commits else ".")]
                    + warnings,
        "existingVersion": entry["published"],
        "source": {"repositories": entry["repositories"], "commits": commit_count, "jiraIssues": len(keys),
                   "commitChanges": len(from_commits),
                   "clientIssues": len(kept) if client_rules.is_active(rules) else None},
    }
