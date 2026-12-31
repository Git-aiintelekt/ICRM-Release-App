"""GitHub REST API (and one GraphQL query): repositories, branches, commits and pull requests.

The GitHub twin of bitbucket_client.BitbucketClient: the same methods give the same shapes, so every screen, the
release notes drafted from release branches and the dashboard counts work for a GitHub repository too (repos.py picks
the client by the repository's name). A GitHub repository is "owner/name" (repo_names.py) and must be in the app's
repository list like a Bitbucket one. The account is a token: GITHUB_TOKEN, or the one saved for
the repository's owner (credentials.github_token). It is a fine-grained personal access token
with read access to Contents, Metadata and Pull requests of those repositories, or a classic token with "repo".

Jira keys are taken from commit messages and pull request titles exactly as for Bitbucket.

Where GitHub works differently:
- Commits "on a branch but not on another" (a release branch without the previous version's commits) come from the
  compare API; when one listing needs several branches, their commits are merged by date.
- Without a branch, commits are those of the default branch (Bitbucket: every branch).
- Pull request states: open = OPEN, closed and merged = MERGED, closed without merging = DECLINED. GitHub has no
  SUPERSEDED. The list has no comment count.
"""
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings

from . import cache, credentials, diffs
from .bitbucket_client import BRANCH_RE, PR_STATES, _branch, _commit_hash, _merges_out_of, extract_jira_keys, repositories
from .http import AuthFailed, BadQuery, IntegrationError, NotConfigured, NotFoundUpstream, once_more, request_json
from .repo_names import GITHUB_REPO_RE, is_github

SERVICE = "GitHub"
PAGE_SIZE = 100
MAX_PAGE_SIZE = 50                # a screen's page
BRANCH_PAGES = 10                 # every branch name of a repository: at most 1,000
MAX_COMMIT_PAGES = 50             # one branch's commits for a version or a merged listing: at most 5,000
COMMIT_FILES = 300                # files GitHub lists for one commit
LISTING_PAGES = 3                 # one branch's commits when several are listed together: the newest 300 each


def own_repositories(product=None) -> list[str]:
    return [name for name in repositories(product) if is_github(name)]


def is_configured() -> bool:
    return bool(credentials.get("GITHUB_TOKEN") or credentials.github_accounts())


def missing_settings() -> list[str]:
    return [] if is_configured() else ["GITHUB_TOKEN"]


def _graphql_url() -> str:
    """https://api.github.com -> /graphql; GitHub Enterprise https://host/api/v3 -> https://host/api/graphql."""
    base = settings.GITHUB_API_URL
    return base[: -len("/v3")] + "/graphql" if base.endswith("/api/v3") else f"{base}/graphql"


def _user(raw) -> str | None:
    return (raw or {}).get("login")


def commit_json(raw: dict, repo: str) -> dict:
    """A GitHub commit in the shape of bitbucket_client.commit_json."""
    detail = raw.get("commit") or {}
    message = (detail.get("message") or "").strip()
    author = detail.get("author") or {}
    return {
        "hash": raw.get("sha"),
        "shortHash": (raw.get("sha") or "")[:9],
        "author": author.get("name") or _user(raw.get("author")),
        "date": author.get("date") or (detail.get("committer") or {}).get("date"),
        "message": message,
        "subject": message.splitlines()[0] if message else "",
        "url": raw.get("html_url"),
        "repository": repo,
        "jiraKeys": extract_jira_keys(message),
    }


def _pr_state(raw: dict) -> str:
    if raw.get("state") == "open":
        return "OPEN"
    return "MERGED" if raw.get("merged_at") else "DECLINED"


def pull_request_json(raw: dict, repo: str) -> dict:
    title = raw.get("title") or ""
    source = (raw.get("head") or {}).get("ref")
    return {
        "id": raw.get("number"),
        "title": title,
        "state": _pr_state(raw),
        "author": _user(raw.get("user")),
        "sourceBranch": source,
        "destinationBranch": (raw.get("base") or {}).get("ref"),
        "createdOn": raw.get("created_at"),
        "updatedOn": raw.get("updated_at"),
        "commentCount": None,
        "url": raw.get("html_url"),
        "repository": repo,
        "jiraKeys": extract_jira_keys(f"{title} {source or ''}"),
    }


def _page(items: list, page: int, limit: int) -> dict:
    """One page of a list read whole."""
    start = (page - 1) * limit
    return {"values": items[start:start + limit], "page": page, "pageLen": limit, "size": len(items),
            "hasNext": start + limit < len(items)}


def _paging(page, limit) -> tuple[int, int]:
    return max(int(page), 1), min(max(int(limit), 1), MAX_PAGE_SIZE)


def _newest_first(commits: list[dict]) -> list[dict]:
    return sorted(commits, key=lambda c: c.get("date") or "", reverse=True)


class GitHubClient:
    def __init__(self, opener=None, token=None):
        """token: use this one for everything (to try it before it is saved)."""
        self.token = token
        if not token and not is_configured():
            raise NotConfigured("GitHub is not configured. Missing: GITHUB_TOKEN (Settings → Integrations).")
        self.opener = opener

    # ---- HTTP ----

    def _auth(self, owner: str | None = None) -> str:
        token = self.token or credentials.github_token(owner)
        if not token:
            raise NotConfigured(f"GitHub is not connected for {owner}: add its token on Settings → Integrations → GitHub accounts.")
        return f"Bearer {token}"

    def _call(self, path, params=None, owner=None):
        if path.startswith("/repos/"):  # the token of the repository's owner
            owner = urllib.parse.unquote(path.split("/")[2])
        return request_json(SERVICE, "GET", f"{settings.GITHUB_API_URL}{path}", auth=self._auth(owner), params=params,
                            opener=self.opener)

    def _graphql(self, query: str, variables: dict) -> dict:
        data = request_json(SERVICE, "POST", _graphql_url(), auth=self._auth(variables["owner"]),
                            body={"query": query, "variables": variables}, opener=self.opener) or {}
        if data.get("errors"):
            message = "; ".join(str(e.get("message")) for e in data["errors"] if isinstance(e, dict))[:400]
            if any(isinstance(e, dict) and e.get("type") == "NOT_FOUND" for e in data["errors"]):
                raise NotFoundUpstream(f"{SERVICE}: not found. {message}".strip())
            raise IntegrationError(f"{SERVICE} rejected the request. {message}".strip())
        return data.get("data") or {}

    @staticmethod
    def _split(name: str) -> tuple[str, str]:
        owner, _, repo = name.partition("/")
        return owner, repo

    def _path(self, name: str) -> str:
        owner, repo = self._split(name)
        return f"/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo)}"

    def _repo(self, name: str) -> str:
        if not is_github(name) or name not in repositories():
            raise BadQuery(f"Repository {name!r} is not in this app's repository list.")
        return self._path(name)

    # ---- repositories ----

    def exists(self, name: str) -> bool:
        """Whether the token can see this repository (checked before an admin adds it to the list)."""
        if not GITHUB_REPO_RE.match(name or ""):
            return False
        try:
            self._call(self._path(name))
        except NotFoundUpstream:
            return False
        return True

    def repository(self, name: str) -> dict:
        def fetch():
            r = self._call(self._repo(name)) or {}
            return {
                "slug": name,
                "name": r.get("name"),
                "fullName": r.get("full_name") or name,
                "workspace": _user(r.get("owner")),
                "provider": "github",
                "description": r.get("description"),
                "isPrivate": r.get("private"),
                "language": r.get("language"),
                "mainBranch": r.get("default_branch"),
                "createdOn": r.get("created_at"),
                "updatedOn": r.get("pushed_at") or r.get("updated_at"),
                "size": (r.get("size") or 0) * 1024 if r.get("size") is not None else None,  # GitHub: kilobytes
                "url": r.get("html_url"),
            }
        return cache.cached(SERVICE, "repository", name, fetch)

    # ---- branches ----

    def _branch_names(self, name: str) -> list[str]:
        def fetch():
            names, page = [], 1
            while page <= BRANCH_PAGES:
                data = self._call(f"{self._repo(name)}/branches", {"per_page": PAGE_SIZE, "page": page}) or []
                names += [b.get("name") for b in data if b.get("name")]
                if len(data) < PAGE_SIZE:
                    break
                page += 1
            return names
        return cache.cached(SERVICE, "branch-names", [name], fetch)

    def _branch_detail(self, name: str, branch: str) -> dict | None:
        """{name, url, lastCommit}, or None when the repository has no such branch."""
        try:
            b = self._call(f"{self._repo(name)}/branches/{urllib.parse.quote(branch, safe='')}") or {}
        except NotFoundUpstream:
            return None
        owner, repo = self._split(name)
        commit = b.get("commit") or {}
        return {"name": b.get("name") or branch,
                "url": f"https://github.com/{owner}/{repo}/tree/{urllib.parse.quote(branch, safe='/')}",
                "lastCommit": commit_json(commit, name) if commit.get("sha") else None}

    def branches(self, name: str, *, query=None, only=(), page=1, limit=25) -> dict:
        """Newest commit first, like Bitbucket. `only`: the admin's scope for this repository."""
        page, limit = _paging(page, limit)
        if query and not BRANCH_RE.match(query):
            raise BadQuery("Branch search may only contain letters, digits, '.', '_', '-' and '/'.")
        only = [_branch(b) for b in only]

        def fetch():
            if only:
                with ThreadPoolExecutor(max_workers=8) as pool:
                    found = [b for b in pool.map(lambda b: self._branch_detail(name, b), only) if b]
                if query:
                    found = [b for b in found if query.lower() in b["name"].lower()]
                found.sort(key=lambda b: (b["lastCommit"] or {}).get("date") or "", reverse=True)
                return _page(found, page, limit)
            return self._branches_by_date(name, query, page, limit)
        return cache.cached(SERVICE, "branches", [name, query, only, page, limit], fetch)

    def _branches_by_date(self, name: str, query, page: int, limit: int) -> dict:
        """Every branch, newest commit first: GraphQL can sort branches by date, which the REST list can't."""
        owner, repo = self._split(name)
        self._repo(name)
        gql = """query($owner: String!, $name: String!, $query: String, $first: Int!, $after: String) {
          repository(owner: $owner, name: $name) {
            refs(refPrefix: "refs/heads/", query: $query, first: $first, after: $after,
                 orderBy: {field: TAG_COMMIT_DATE, direction: DESC}) {
              totalCount
              pageInfo { hasNextPage endCursor }
              nodes { name target { ... on Commit { oid url message committedDate author { name date } } } }
            }
          }
        }"""
        after, refs = None, {}
        for number in range(1, page + 1):  # GraphQL pages by cursor: walk to the page asked for
            data = self._graphql(gql, {"owner": owner, "name": repo, "query": query or None, "first": limit,
                                       "after": after})
            refs = ((data.get("repository") or {}).get("refs")) or {}
            info = refs.get("pageInfo") or {}
            if number < page:
                if not info.get("hasNextPage"):  # asked for a page past the last one
                    refs = {"nodes": [], "pageInfo": {}, "totalCount": refs.get("totalCount")}
                    break
                after = info.get("endCursor")
        items = []
        for node in refs.get("nodes") or []:
            target = node.get("target") or {}
            commit = None
            if target.get("oid"):
                author = target.get("author") or {}
                commit = commit_json({"sha": target["oid"], "html_url": target.get("url"),
                                      "commit": {"message": target.get("message"),
                                                 "author": {"name": author.get("name"),
                                                            "date": author.get("date") or target.get("committedDate")}}},
                                     name)
            items.append({"name": node.get("name"),
                          "url": f"https://github.com/{owner}/{repo}/tree/{urllib.parse.quote(node.get('name') or '', safe='/')}",
                          "lastCommit": commit})
        return {"values": items, "page": page, "pageLen": limit, "size": refs.get("totalCount"),
                "hasNext": bool((refs.get("pageInfo") or {}).get("hasNextPage"))}

    def release_branch_names(self, name: str, pattern: str) -> list[str]:
        return [b for b in self._branch_names(name) if pattern in b]

    # ---- commits ----

    def _branch_commits(self, name: str, branch: str | None, pages: int) -> tuple[list[dict], bool]:
        """The newest commits of `branch` (default branch: None), up to `pages` pages: (raw commits, cut short)."""
        def fetch():
            commits, page = [], 1
            while page <= pages:
                params = {"per_page": PAGE_SIZE, "page": page, **({"sha": branch} if branch else {})}
                try:
                    data = self._call(f"{self._repo(name)}/commits", params) or []
                except NotFoundUpstream:
                    raise BadQuery(f"Branch {branch} was not found in {name}.") if branch else NotFoundUpstream(
                        f"Repository {name} was not found.")
                commits += data
                if len(data) < PAGE_SIZE:
                    return {"commits": commits, "cut": False}
                page += 1
            return {"commits": commits, "cut": True}
        result = cache.cached(SERVICE, "branch-commits", [name, branch, pages], fetch)
        return result["commits"], result["cut"]

    def _compare(self, name: str, base: str, head: str) -> tuple[list[dict], bool]:
        """Commits on `head` that aren't on `base`, newest first: (raw commits, cut short)."""
        def fetch():
            path = f"{self._repo(name)}/compare/{urllib.parse.quote(base, safe='/')}...{urllib.parse.quote(head, safe='/')}"
            commits, page = [], 1
            while page <= MAX_COMMIT_PAGES:
                try:
                    data = self._call(path, {"per_page": PAGE_SIZE, "page": page}) or {}
                except NotFoundUpstream:
                    raise BadQuery(f"Branch {head} or {base} was not found in {name}.")
                batch = data.get("commits") or []
                commits += batch
                if len(batch) < PAGE_SIZE or len(commits) >= (data.get("total_commits") or 0):
                    return {"commits": commits[::-1], "cut": False}  # GitHub lists them oldest first
                page += 1
            return {"commits": commits[::-1], "cut": True}
        result = cache.cached(SERVICE, "compare", [name, base, head], fetch)
        return result["commits"], result["cut"]

    def _version_commits(self, name: str, branch: str, exclude, pages: int) -> tuple[list[dict], bool]:
        """Commits on `branch` that are on none of `exclude`: the commits each compare finds, on every one of them."""
        if not exclude:
            return self._branch_commits(name, branch, pages)
        lists = [self._compare(name, base, branch) for base in exclude]
        kept = set.intersection(*({c.get("sha") for c in commits} for commits, _ in lists))
        return [c for c in lists[0][0] if c.get("sha") in kept], any(cut for _, cut in lists)

    def commits(self, name: str, *, branches=(), exclude=(), page=1, limit=25) -> dict:
        """As BitbucketClient.commits: commits on any of `branches` (none: the default branch), without those on
        `exclude`, newest first; commits that only merge one of `branches` out into another branch are left out."""
        page, limit = _paging(page, limit)
        branches = [_branch(b) for b in branches]
        exclude = [_branch(b) for b in exclude] if branches else []
        if len(branches) <= 1 and not exclude:
            # One branch: GitHub pages it directly.
            params = {"per_page": limit, "page": page, **({"sha": branches[0]} if branches else {})}

            def fetch():
                try:
                    data = self._call(f"{self._repo(name)}/commits", params) or []
                except NotFoundUpstream:
                    if branches:
                        raise BadQuery(f"Branch {branches[0]} was not found in {name}.")
                    raise NotFoundUpstream(f"Repository {name} was not found.")
                values = [c for c in data if not _merges_out_of((c.get("commit") or {}).get("message") or "", branches)]
                return {"values": [commit_json(c, name) for c in values], "page": page, "pageLen": limit,
                        "size": None, "hasNext": len(data) == limit}
            return cache.cached(SERVICE, "commits", [name, params], fetch)

        def merged():
            seen, every = set(), []
            for branch in branches:
                raw, _ = self._version_commits(name, branch, exclude, MAX_COMMIT_PAGES if exclude else LISTING_PAGES)
                for c in raw:
                    if c.get("sha") not in seen and not _merges_out_of((c.get("commit") or {}).get("message") or "",
                                                                         branches):
                        seen.add(c.get("sha"))
                        every.append(commit_json(c, name))
            return _newest_first(every)
        every = cache.cached(SERVICE, "commits-merged", [name, branches, exclude], merged)
        return _page(every, page, limit)

    def version_commit_messages(self, name: str, branch: str, previous: str | None) -> dict:
        """As BitbucketClient.version_commit_messages: {messages, cut}."""
        raw, cut = self._version_commits(name, _branch(branch), [_branch(previous)] if previous else [],
                                         MAX_COMMIT_PAGES)
        return {"messages": [(c.get("commit") or {}).get("message") or "" for c in raw], "cut": cut}

    def version_commits(self, name: str, branch: str, previous: str | None) -> dict:
        """As BitbucketClient.version_commits."""
        raw, cut = self._version_commits(name, _branch(branch), [_branch(previous)] if previous else [], MAX_COMMIT_PAGES)
        return {"commits": [{**commit_json(c, name), "merge": len(c.get("parents") or []) > 1} for c in raw], "cut": cut}

    def commit_files(self, name: str, commit: str) -> dict:
        """As BitbucketClient.commit_files. GitHub gives a commit's first 300 files."""
        def fetch():
            data = once_more(lambda: self._call(f"{self._repo(name)}/commits/{_commit_hash(commit)}")) or {}
            files = data.get("files") or []
            return {"files": [diffs.from_github(f) for f in files], "cut": len(files) >= COMMIT_FILES}
        return cache.cached(SERVICE, "commit-files", [name, commit], fetch)

    # ---- pull requests ----

    def pull_requests(self, name: str, *, state=None, branches=(), page=1, limit=25) -> dict:
        """Pull requests into any of `branches`, or all of them; most recently updated first."""
        page, limit = _paging(page, limit)
        if state and state not in PR_STATES:
            raise BadQuery("state must be one of " + ", ".join(PR_STATES) + ".")
        if state == "SUPERSEDED":  # GitHub has no such state
            return _page([], page, limit)
        api_state = {"OPEN": "open", "MERGED": "closed", "DECLINED": "closed"}.get(state, "all")
        bases = [_branch(b) for b in branches] or [None]

        def read(base):
            params = {"state": api_state, "sort": "updated", "direction": "desc", "per_page": PAGE_SIZE,
                      **({"base": base} if base else {})}
            items, number = [], 1
            while number <= LISTING_PAGES:  # the newest 300 per branch
                data = self._call(f"{self._repo(name)}/pulls", {**params, "page": number}) or []
                items += data
                if len(data) < PAGE_SIZE:
                    break
                number += 1
            return items

        def fetch():
            seen, every = set(), []
            for base in bases:
                for raw in read(base):
                    pr = pull_request_json(raw, name)
                    if pr["id"] not in seen and (state is None or pr["state"] == state):
                        seen.add(pr["id"])
                        every.append(pr)
            every.sort(key=lambda p: p.get("updatedOn") or "", reverse=True)
            return every
        return _page(cache.cached(SERVICE, "pullrequests", [name, api_state, bases, state], fetch), page, limit)

    def try_repository(self, name: str) -> str:
        """Read everything the app reads of a repository once; its full name. Raises IntegrationError with what is missing."""
        try:
            full_name = (self._call(self._path(name)) or {}).get("full_name") or name
        except NotFoundUpstream as exc:
            raise NotFoundUpstream(f"This token can't see {name}. Check the address, that the token's resource owner is "
                                   f"{self._split(name)[0]} and includes this repository, and that the owner has approved the token.") from exc
        for part, permission in (("branches", "Contents"), ("commits", "Contents"), ("pulls", "Pull requests")):
            try:
                self._call(f"{self._path(name)}/{part}", {"per_page": 1})
            except (AuthFailed, NotFoundUpstream) as exc:
                raise AuthFailed(f"The token sees {name} but can't read its {part}: give it the repository permission "
                                 f"“{permission}: Read-only”.") from exc
            except IntegrationError as exc:
                if exc.upstream_status != 409:  # 409: a repository without commits yet
                    raise
        return full_name

    def check(self) -> dict:
        """Every token: the accounts they belong to, and one repository read with each owner's own token."""
        names, owners = own_repositories(), credentials.github_accounts()
        tokens = ([None] if credentials.get("GITHUB_TOKEN") else []) + owners
        logins, failed = [], []
        for owner in tokens:
            try:
                login = (self._call("/user", owner=owner) or {}).get("login")
                mine = [n for n in names if (n.split("/")[0].lower() == owner if owner else n.split("/")[0].lower() not in owners)]
                if mine:
                    self.repository(mine[0])
                logins.append(login if owner in (None, (login or "").lower()) else f"{login} for {owner}")
            except IntegrationError as exc:
                if len(tokens) == 1:
                    raise
                failed.append(f"{owner or 'GitHub token'}: {exc}")
        if failed:
            raise IntegrationError(" ".join(failed))
        body = {"account": ", ".join(filter(None, logins)) or None}
        if names:
            body["repository"] = self.repository(names[0])["fullName"]
        return body
