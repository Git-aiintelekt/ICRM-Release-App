"""Which Jira issues belong to a client that shares its product's repository and release branches.

iCRM's clients (Rona, PB, Citi, ...) build from the same release/ branch as iCRM, so a branch mentions every client's
issues. A client's rules pick its own (each one is enough):

- a Jira project: every issue of it ("CT" is all Citi's);
- a "Source Client" value: issues whose Jira field JIRA_SOURCE_CLIENT_FIELD has it ("TT-Citi");
- a single issue, added or imported by hand ("ICRM-123").

An issue added by hand to one client is not another client's of the same product: with the whole project CS on PB and
CS-9 added to Citi, PB gets every CS issue but CS-9 ("elsewhere" in the rules). Added by hand to both, both have it.

A client without rules keeps everything on the branch, as before. Drafting (release_generator.generate) and the
release sync (release_sync.sync_release) apply the rules; issues already in a release stay until an admin removes them.
Rules are IntegrationScope rows (CLIENT_* kinds) whose repository is the client's product id.
"""
import re

from django.conf import settings

from releases.models import Product

from . import cache
from .jira_client import JiraClient, jql_list, quote
from .models import CLIENT_ISSUE, CLIENT_PROJECT, CLIENT_SOURCE, IntegrationScope

PROJECT_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,49}$")
ISSUE_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,49}-[1-9][0-9]{0,9}$")
# Jira keys in pasted or imported text (a CSV export, a list from an email ...).
ISSUE_IN_TEXT = re.compile(r"\b[A-Z][A-Z0-9_]{0,49}-[1-9][0-9]{0,9}\b")

NAMES = {CLIENT_PROJECT: "projects", CLIENT_SOURCE: "sources", CLIENT_ISSUE: "issues"}


def owner(product) -> str:
    return str(product.id)


def rules_for(product) -> dict:
    """{"projects": [...], "sources": [...], "issues": [...]} of the client, each as {id, value}, and "elsewhere":
    the issues added by hand to the product's other clients and not to this one, as {value, client}."""
    found = {**{name: [] for name in NAMES.values()}, "elsewhere": []}
    if product is None or getattr(product, "parent_id", None) is None:  # only clients have rules
        return found
    for row in IntegrationScope.objects.filter(kind__in=NAMES, repository=owner(product)).order_by("value"):
        found[NAMES[row.kind]].append({"id": row.id, "value": row.value})
    others = {owner(p): p.name for p in Product.objects.filter(parent_id=product.parent_id).exclude(pk=product.id)}
    own = _values(found, "issues")
    for row in IntegrationScope.objects.filter(kind=CLIENT_ISSUE, repository__in=others).order_by("value"):
        if row.value.upper() not in own:
            found["elsewhere"].append({"value": row.value, "client": others[row.repository]})
    return found


def is_active(rules: dict) -> bool:
    return any(rules[name] for name in NAMES.values())


def _values(rules, name) -> set[str]:
    return {entry["value"].strip().upper() for entry in rules.get(name, [])}


def matches(key: str, issue: dict | None, rules: dict) -> bool:
    """Whether the issue (key, and release_generator._jira_issues' entry with sourceClients) is the client's."""
    key = key.upper()
    if key in _values(rules, "issues"):
        return True
    if key in _values(rules, "elsewhere"):
        return False
    if key.split("-")[0] in _values(rules, "projects"):
        return True
    sources = _values(rules, "sources")
    return bool(sources) and any(text.strip().upper() in sources for text in (issue or {}).get("sourceClients", []))


def needs_source_field(rules: dict) -> bool:
    return bool(rules["sources"])


def source_field() -> dict | None:
    """The Source Client field: {id: customfield_…, type: its schema type ("option" for a dropdown, "string", …)},
    looked up by name (or id) once per cache period; None if Jira has no such field."""
    name = settings.JIRA_SOURCE_CLIENT_FIELD
    if not name:
        return None

    def fetch():
        fields = JiraClient()._call("GET", "/rest/api/3/field") or []
        found = next((f for f in fields if (f.get("name") or "").strip().lower() == name.lower() or f.get("id") == name),
                     None)
        return {"id": found.get("id"), "type": (found.get("schema") or {}).get("type")} if found else {}
    return cache.cached("Jira", "source-client-field-info", [name], fetch) or None


def source_field_id() -> str | None:
    """The Jira id of the Source Client field (customfield_…); None if Jira has no such field."""
    name = settings.JIRA_SOURCE_CLIENT_FIELD
    if name and name.startswith("customfield_"):
        return name
    field = source_field()
    return field["id"] if field else None


def jql_clause(rules: dict) -> str | None:
    """The client's rules as one JQL condition, for listing its tickets straight from Jira (no release):
    (project in (CT) OR cf[10163] in ("TT-Citi") OR key in (CS-1)). None when the client has no rules; a condition
    matching nothing when none of its rules can be searched (e.g. no Source Client field in Jira)."""
    if not is_active(rules):
        return None
    parts = []
    projects = sorted(_values(rules, "projects"))
    if projects:
        parts.append(f"project in {jql_list(projects)}")
    sources = sorted({entry["value"].strip() for entry in rules["sources"]})
    field = source_field() if sources else None
    if sources and field and str(field.get("id", "")).startswith("customfield_"):
        cf = f"cf[{field['id'].split('_', 1)[1]}]"
        if field.get("type") in ("option", "array", "option-with-child"):
            parts.append(f"{cf} in {jql_list(sources)}")
        else:
            parts += [f"{cf} ~ {quote(value)}" for value in sources]
    keys, elsewhere = sorted(_values(rules, "issues")), sorted(_values(rules, "elsewhere"))
    if keys or elsewhere:  # JQL naming an issue Jira doesn't know is an error: only the ones it shows
        known = JiraClient().issue_statuses(keys + elsewhere)
        keys, elsewhere = [k for k in keys if k in known], [k for k in elsewhere if k in known]
        if parts and elsewhere:
            parts = [f"(({' OR '.join(parts)}) AND key not in {jql_list(elsewhere)})"]
        if keys:
            parts.append(f"key in {jql_list(keys)}")
    return "(" + " OR ".join(parts) + ")" if parts else "key is EMPTY"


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
    if rules.get("elsewhere"):
        parts.append(f"without {len(rules['elsewhere'])} issue(s) added by hand to other clients")
    return "; ".join(parts)
