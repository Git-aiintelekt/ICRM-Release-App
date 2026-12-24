"""The in-app assistant (the robot): answers a fixed set of questions from this app's own data, with no AI service.

answer(text, product=, user=) recognises what is asked (a Jira key, a version, "open tickets", "what's new", "compare
10.8.5 and 10.9.0", a search ...) and replies with text (**bold** and "- " bullets, as the chat renders them), links to
the pages that show more, and suggestions to click next. Everything is about the product or client selected in the
header, and Jira data only for users with Jira access, as on the pages themselves. Questions it doesn't recognise get
understood=False and the list of what it can do (the chat may then ask Claude, when AI is set up).
"""
import re

from accounts.areas import can_open
from releases import access
from releases.services.release_json import all_releases_json, public_release_json

CATEGORY_NAMES = {"NEW_FEATURE": "New", "IMPROVEMENT": "Improved", "BUG_FIX": "Fixed", "SECURITY": "Security"}
CATEGORY_WORDS = [  # (category, words that ask for it), checked in this order
    ("SECURITY", ("security", "vulnerab", "secure")),
    ("BUG_FIX", ("bug fix", "bugfix", "fixed", "fixes", "fix ")),
    ("IMPROVEMENT", ("improvement", "improved", "enhancement")),
    ("NEW_FEATURE", ("new feature", "features", "feature")),
]
KEY_RE = re.compile(r"\b([A-Za-z][A-Za-z0-9_]{1,9}-\d{1,7})\b")
VERSION_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+){1,4})(?![\w.])")
STOP_WORDS = set("""a an the and or of in on for to is are was were be been it its this that these those what which who
when where how why do does did can could would should will i me my we our you your please show tell find search give list
about with from by at as all any some much many there here have has had get got release releases version versions note
notes change changes ticket tickets issue issues jira mention mentioned mentioning latest""".split())
LIST_MAX = 8

HELP = """I answer from this app's data for **{who}**. Try:
- **CT-532**: a Jira ticket's status and where it is in the release notes
- **What's new in 10.9.0?** (or just **latest**)
- **Open tickets** / **bugs** in a version
- **Security fixes** / **new features** / **improvements** in a version
- **Compare 10.8.5 and 10.9.0**
- **Versions**: every published version
- **Find export**: changes that mention a word"""

# The public page: release notes only, no Jira numbers or ticket counts.
PUBLIC_HELP = """I answer from the release notes of **{who}**. Try:
- **What's new in 10.9.0?** (or just **latest**)
- **Security fixes** / **new features** / **improvements** in a version
- **Compare 10.8.5 and 10.9.0**
- **Versions**: every published version
- **Find export**: changes that mention a word"""
PUBLIC_NO_JIRA = "Jira tickets aren't shown on this page. Ask about a version, or type a word to find changes that mention it."

SUGGESTIONS = ["What's new in the latest version?", "Open tickets", "Security fixes", "Versions"]


def _reply(text, *, links=(), suggestions=None, understood=True) -> dict:
    return {"text": text, "links": list(links), "suggestions": SUGGESTIONS if suggestions is None else suggestions,
            "understood": understood}


def _sorted(releases: list[dict]) -> list[dict]:
    def parts(version):
        return tuple(int(p) if p.isdigit() else 0 for p in version.split("."))
    return sorted(releases, key=lambda r: parts(r["version"]), reverse=True)


def _anchor(version: str) -> str:
    """The id of a version on the Release Notes page (frontend lib/releaseFormat.js versionAnchor)."""
    return "icrm-v" + re.sub(r"[^0-9A-Za-z]", "", version)


def _counts(release: dict) -> str:
    found = {}
    for item in release["items"]:
        found[item["category"]] = found.get(item["category"], 0) + 1
    return ", ".join(f"{found[c]} {CATEGORY_NAMES[c].lower()}" for c in CATEGORY_NAMES if found.get(c)) or "no changes"


def _line(item: dict, with_key: bool) -> str:
    key = f"**{item['jiraId']}** " if with_key and item.get("jiraId") else ""
    return f"- {key}{item['title']}"


def _items(items: list[dict], with_key: bool) -> str:
    lines = [_line(i, with_key) for i in items[:LIST_MAX]]
    if len(items) > LIST_MAX:
        lines.append(f"- … and {len(items) - LIST_MAX} more")
    return "\n".join(lines)


class Assistant:
    def __init__(self, product, user, releases=None, counts=None, jira=None, public=False):
        """public: for the public page (answer_public), nothing about Jira. releases / counts / jira: for tests; read from the database, the Dashboard and Jira otherwise."""
        self.product, self.user = product, user
        self.public = public
        self.help = PUBLIC_HELP if public else HELP
        self.who = product.label
        self.jira_access = (can_open(user, "jira", "dashboard") if getattr(user, "is_admin", False)
                            else bool(getattr(user, "can_view_jira", False)))
        self._releases = releases
        self._counts = counts
        self._jira = jira

    # ---- data ----

    @property
    def releases(self) -> list[dict]:
        if self._releases is None:
            self._releases = _sorted(access.limit_releases(all_releases_json(self.product),
                                                           access.projects_for(self.user, self.product)))
        return self._releases

    def release(self, version: str | None) -> dict | None:
        if version is None:
            return next((r for r in self.releases if r["status"] == "RELEASED"), self.releases[0] if self.releases else None)
        return next((r for r in self.releases if r["version"] == version), None)

    def count_rows(self) -> list[dict]:
        if self._counts is None:
            from integrations.api import release_counts
            self._counts = release_counts(self.product, projects=access.projects_for(self.user, self.product))[0]
        return self._counts

    def jira_issue(self, key: str) -> dict | None:
        if self._jira is not None:
            return self._jira(key)
        from integrations.jira_client import JiraClient
        return JiraClient().issue_statuses([key]).get(key)

    # ---- answers ----

    def answer(self, text: str) -> dict:
        q = " ".join((text or "").split())
        low = q.lower()
        if not q or low.strip("?!. ") in ("help", "hi", "hello", "hey", "menu", "what can you do", "commands"):
            return _reply(self.help.format(who=self.who))
        versions = VERSION_RE.findall(q)
        keys = [k.upper() for k in KEY_RE.findall(q)]
        if keys:
            return self.ticket(keys[0])
        if len(versions) >= 2 or (versions and any(w in low for w in ("compare", "difference", " vs", "versus"))):
            return self.compare(versions)
        version = versions[0] if versions else None
        if any(w in low for w in ("open ticket", "open issue", "pending", "not done", "still open", "open")):
            return self.tickets(version, bugs=False)
        if "bug" in low and not any(w in low for w in ("bug fix", "bugfix")):
            return self.tickets(version, bugs=True)
        for category, words in CATEGORY_WORDS:
            if any(w in low + " " for w in words):
                return self.category(version, category)
        if any(w in low for w in ("how many version", "all version", "list version", "versions", "releases")) and not version:
            return self.versions()
        if any(w in low for w in ("latest", "newest", "current version", "last release", "what's new", "whats new",
                                  "what is new", "new in", "summary", "summarise", "summarize", "changes in")) or version:
            return self.whats_new(version)
        return self.search(q)

    def _no_version(self, version):
        known = ", ".join(r["version"] for r in self.releases[:6]) or "none yet"
        return _reply(f"**{self.who}** has no version {version}. Its versions: {known}.",
                      suggestions=[f"What's new in {r['version']}?" for r in self.releases[:3]])

    def versions(self) -> dict:
        if not self.releases:
            return _reply(f"**{self.who}** has no published release notes yet.")
        lines = [f"- **{r['version']}** ({r['releaseDate']}{', coming soon' if r['status'] != 'RELEASED' else ''}): "
                 f"{len(r['items'])} changes" for r in self.releases[:LIST_MAX]]
        more = f"\n- … and {len(self.releases) - LIST_MAX} older" if len(self.releases) > LIST_MAX else ""
        return _reply(f"**{self.who}** has {len(self.releases)} version(s):\n" + "\n".join(lines) + more,
                      links=[{"label": "Release Notes", "to": "/"}],
                      suggestions=[f"What's new in {r['version']}?" for r in self.releases[:3]])

    def whats_new(self, version) -> dict:
        release = self.release(version)
        if release is None:
            return self._no_version(version) if version else _reply(f"**{self.who}** has no published release notes yet.")
        text = (f"**{self.who} {release['version']}** ({release['releaseDate']}): {len(release['items'])} changes, "
                f"{_counts(release)}.")
        if release.get("description"):
            text += f"\n{release['description']}"
        if release["highlights"]:
            text += "\n**Highlights**\n" + "\n".join(f"- {h}" for h in release["highlights"][:LIST_MAX])
        else:
            new = [i for i in release["items"] if i["category"] == "NEW_FEATURE"]
            if new:
                text += "\n**New**\n" + _items(new, self.jira_access)
        v = release["version"]
        return _reply(text, links=[{"label": f"Open {v}", "to": f"/#{_anchor(v)}"}],
                      suggestions=[f"Security fixes in {v}", f"Open tickets in {v}", f"Bugs in {v}"])

    def category(self, version, category) -> dict:
        release = self.release(version)
        if release is None:
            return self._no_version(version) if version else _reply(f"**{self.who}** has no published release notes yet.")
        items = [i for i in release["items"] if i["category"] == category]
        name = CATEGORY_NAMES[category].lower()
        if not items:
            return _reply(f"**{self.who} {release['version']}** has no {name} changes.")
        return _reply(f"**{len(items)} {name}** in {self.who} {release['version']}:\n" + _items(items, self.jira_access),
                      links=[{"label": "See them on Release Notes", "to": "/"}])

    def compare(self, versions) -> dict:
        if len(versions) < 2:
            return _reply("Name two versions, e.g. **compare 10.8.5 and 10.9.0**.", understood=True)
        a, b = self.release(versions[0]), self.release(versions[1])
        missing = [v for v, r in ((versions[0], a), (versions[1], b)) if r is None]
        if missing:
            return self._no_version(missing[0])
        lines = [f"- **{r['version']}** ({r['releaseDate']}): {len(r['items'])} changes, {_counts(r)}" for r in (a, b)]
        diff = len(b["items"]) - len(a["items"])
        text = f"**{self.who}: {a['version']} and {b['version']}**\n" + "\n".join(lines)
        text += f"\n{b['version']} has {abs(diff)} {'more' if diff >= 0 else 'fewer'} changes than {a['version']}."
        if self.jira_access:
            rows = {r["version"]: r for r in self._safe_counts()}
            for r in (a, b):
                row = rows.get(r["version"])
                if row:
                    text += f"\n- Jira, {r['version']}: {row['issues']['total']} tickets, {row['issues']['open']} open"
        return _reply(text, links=[{"label": "Release Notes", "to": "/"}])

    def _safe_counts(self) -> list[dict]:
        try:
            return self.count_rows() or []
        except Exception:  # noqa: BLE001 - Jira or the repositories can't be read: answer without the counts
            return []

    def tickets(self, version, *, bugs: bool) -> dict:
        if self.public:
            return _reply(PUBLIC_NO_JIRA)
        if not self.jira_access:
            return _reply("Jira tickets are shown to admins and Jira viewers only. Ask an admin for Jira access.")
        try:
            rows = self.count_rows() or []
        except Exception as exc:  # noqa: BLE001
            return _reply(f"Jira couldn't be read just now ({exc}). Try again, or open the Dashboard.")
        if not rows:
            return _reply(f"No release branch of **{self.who}** is published yet, so there are no ticket counts.")
        row = next((r for r in rows if r["version"] == version), None) if version else rows[0]
        if row is None:
            return _reply(f"There are no Jira counts for {self.who} {version}: its release branch isn't published "
                          f"here. Counted versions: {', '.join(r['version'] for r in rows)}.")
        v = row["version"]
        if bugs:
            b = row["bugs"]
            text = (f"**Bugs in {self.who} {v}**: {b['total']} in Jira, **{b['open']} open**, {b['done']} done "
                    f"(tickets named in commits on its release branch).")
            return _reply(text, links=[{"label": "Open bugs in Jira Tickets", "to": f"/jira?release={v}&state=bug"}],
                          suggestions=[f"Open tickets in {v}", f"What's new in {v}?"])
        i = row["issues"]
        text = (f"**{self.who} {v}**: {i['total']} Jira tickets, **{i['open']} open**, {i['done']} done "
                f"(named in commits on its release branch).")
        listed = row.get("openIssues") or []
        if listed:
            text += "\n" + "\n".join(f"- **{t['key']}** {t.get('summary') or ''} ({t.get('status')})" for t in listed)
            if i["open"] > len(listed):
                text += f"\n- … and {i['open'] - len(listed)} more"
        elif i["open"] == 0:
            text += "\nEvery ticket is done."
        return _reply(text, links=[{"label": f"All {i['open']} open in Jira Tickets", "to": f"/jira?release={v}&state=open"},
                                   {"label": "Every open ticket in Jira", "to": "/jira?release=all&state=open"}],
                      suggestions=[f"Bugs in {v}", f"What's new in {v}?"])

    def ticket(self, key: str) -> dict:
        if self.public:
            return _reply(PUBLIC_NO_JIRA)
        found = [(r, i) for r in self.releases for i in r["items"] if (i.get("jiraId") or "").upper() == key]
        where = ", ".join(sorted({r["version"] for r, _ in found}, reverse=True))
        if not self.jira_access:
            if not found:
                return _reply(f"{key} isn't in the release notes of **{self.who}**.")
            r, item = found[0]
            return _reply(f"**{item['title']}** is in {self.who} **{where}** ({CATEGORY_NAMES[item['category']]}).",
                          links=[{"label": "Show it on Release Notes", "to": f"/?q={key}"}])
        if not found and access.for_user(self.user) is not None:  # any other ticket may be another client's
            return _reply(f"{key} isn't in the release notes of **{self.who}** that you can see.")
        try:
            issue = self.jira_issue(key)
        except Exception as exc:  # noqa: BLE001
            issue, error = None, str(exc)
        else:
            error = None
        lines = []
        if issue:
            lines.append(f"**{issue.get('key') or key}**: {issue.get('summary') or ''}")
            lines.append(f"- Status: **{issue.get('status')}**" + (" (done)" if issue.get("statusCategory") == "done" else ""))
            lines.append(f"- Type: {issue.get('issueType') or '—'}" + (f", assigned to {issue['assignee']}" if issue.get("assignee") else ""))
        elif error:
            lines.append(f"Jira couldn't be read just now ({error}).")
        else:
            lines.append(f"Jira doesn't show **{key}**: no such issue, or the Jira account can't see it.")
        if found:
            lines.append(f"- In the release notes of {self.who}: **{where}**")
        elif issue:
            lines.append(f"- Not in the release notes of {self.who}: no commit on a published release branch names it "
                         "yet, or it belongs to another client.")
        links = [{"label": "Show it on Release Notes", "to": f"/?q={key}"}] if found else []
        links.append({"label": "Find it in Jira Tickets", "to": f"/jira?release=all&q={key}"})
        return _reply("\n".join(lines), links=links)

    def search(self, text: str) -> dict:
        words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2 and w not in STOP_WORDS]
        if not words:
            return _reply("I didn't catch that. " + self.help.format(who=self.who), understood=False)
        hits = []
        for r in self.releases:
            for i in r["items"]:
                haystack = f"{i['title']} {i.get('description') or ''}".lower()
                if all(w in haystack for w in words):
                    hits.append((r, i))
        if not hits:
            return _reply(f"Nothing in the release notes of **{self.who}** mentions \"{' '.join(words)}\".\n"
                          + self.help.format(who=self.who), understood=False)
        lines = [f"- **{r['version']}** {_line(i, self.jira_access)[2:]}" for r, i in hits[:LIST_MAX]]
        if len(hits) > LIST_MAX:
            lines.append(f"- … and {len(hits) - LIST_MAX} more")
        return _reply(f"**{len(hits)} change(s)** mention \"{' '.join(words)}\":\n" + "\n".join(lines),
                      links=[{"label": "Search on Release Notes", "to": f"/?q={' '.join(words)}"}])


def answer(text: str, *, product, user) -> dict:
    return Assistant(product, user).answer(text)


def answer_public(text: str, *, product) -> dict:
    """For the public page: only what that page shows (public_release_json: no Jira numbers, nothing hidden), whoever asks."""
    releases = _sorted(public_release_json(all_releases_json(product)))
    reply = Assistant(product, None, releases=releases, public=True).answer(text)
    return {**reply, "suggestions": [s for s in reply["suggestions"] if not s.startswith(("Open tickets", "Bugs in"))]}
