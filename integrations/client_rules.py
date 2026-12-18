"""Which Jira issues belong to a client that shares its product's repository and release branches.

iCRM's clients (Rona, PB, Citi, ...) build from the same release/ branch as iCRM, so a branch mentions every client's
issues. A client's rules pick its own (each one is enough):

- a Jira project: every issue of it ("CT" is all Citi's);
- a "Source Client" value: issues whose Jira field JIRA_SOURCE_CLIENT_FIELD has it ("TT-Citi");
- a single issue, added or imported by hand ("ICRM-123").

A client without rules keeps everything on the branch, as before. Drafting (release_generator.generate) and the
release sync (release_sync.sync_release) apply the rules; issues already in a release stay until an admin removes them.
Rules are IntegrationScope rows (CLIENT_* kinds) whose repository is the client's product id.
"""
import re

from django.conf import settings

from . import cache
from .jira_client import JiraClient
from .models import CLIENT_ISSUE, CLIENT_PROJECT, CLIENT_SOURCE, IntegrationScope

PROJECT_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,49}$")
ISSUE_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,49}-[1-9][0-9]{0,9}$")
# Jira keys in pasted or imported text (a CSV export, a list from an email ...).
ISSUE_IN_TEXT = re.compile(r"\b[A-Z][A-Z0-9_]{0,49}-[1-9][0-9]{0,9}\b")

NAMES = {CLIENT_PROJECT: "projects", CLIENT_SOURCE: "sources", CLIENT_ISSUE: "issues"}


def owner(product) -> str:
    return str(product.id)


def rules_for(product) -> dict:
    """{"projects": [...], "sources": [...], "issues": [...]} of the client, each as {id, value}."""
    found = {name: [] for name in NAMES.values()}
    if product is None or getattr(product, "parent_id", None) is None:  # only clients have rules
        return found
    for row in IntegrationScope.objects.filter(kind__in=NAMES, repository=owner(product)).order_by("value"):
        found[NAMES[row.kind]].append({"id": row.id, "value": row.value})
    return found


def is_active(rules: dict) -> bool:
    return any(rules[name] for name in NAMES.values())


def _values(rules, name) -> set[str]:
    return {entry["value"].strip().upper() for entry in rules[name]}


def matches(key: str, issue: dict | None, rules: dict) -> bool:
    """Whether the issue (key, and release_generator._jira_issues' entry with sourceClients) is the client's."""
    key = key.upper()
    if key in _values(rules, "issues") or key.split("-")[0] in _values(rules, "projects"):
        return True
    sources = _values(rules, "sources")
    return bool(sources) and any(text.strip().upper() in sources for text in (issue or {}).get("sourceClients", []))


def needs_source_field(rules: dict) -> bool:
    return bool(rules["sources"])


def source_field_id() -> str | None:
    """The Jira id of the Source Client field (customfield_…), looked up by name once per cache period; None if Jira
    has no such field."""
    name = settings.JIRA_SOURCE_CLIENT_FIELD
    if not name:
        return None
    if name.startswith("customfield_"):
        return name

    def fetch():
        fields = JiraClient()._call("GET", "/rest/api/3/field") or []
        return next((f.get("id") for f in fields if (f.get("name") or "").strip().lower() == name.lower()), None)
    return cache.cached("Jira", "source-client-field", [name], fetch)


def field_texts(value) -> list[str]:
    """The text(s) of a Jira field value: a text, a select option ({"value": ...}), a cascading select (with
    "child"), a user or version ({"name"/"displayName"}), or a list of those."""
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [text for item in value for text in field_texts(item)]
    if isinstance(value, dict):
        own = value.get("value") or value.get("name") or value.get("displayName")
        return ([str(own)] if own else []) + field_texts(value.get("child"))
    return [str(value)]


def describe(rules: dict) -> str:
    parts = []
    if rules["projects"]:
        parts.append("Jira projects " + ", ".join(e["value"] for e in rules["projects"]))
    if rules["sources"]:
        parts.append(f"{settings.JIRA_SOURCE_CLIENT_FIELD} " + ", ".join(e["value"] for e in rules["sources"]))
    if rules["issues"]:
        parts.append(f"{len(rules['issues'])} issue(s) added by hand")
    return "; ".join(parts)
