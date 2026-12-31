"""The files changed for a Jira issue in a version: read live from the commits on the version's release branch that name
the issue (the previous version's branch left out, as for the drafted notes), from Bitbucket and GitHub.

Merge commits are left out: a merge repeats everything it brings in, most of it other issues' work. The same change
committed twice (copied to another branch) is shown once. Nothing is saved: diffs stay in the cache like other answers.
"""
from concurrent.futures import ThreadPoolExecutor

from . import release_generator as generator
from . import repos
from .bitbucket_client import extract_jira_keys
from .http import IntegrationError
from .repo_names import is_github

MAX_COMMITS = 40         # read for one issue, the newest
MAX_COMMITS_AT_ONCE = 150  # for all the issues of one document
PARALLEL = 6


class TooMany(ValueError):
    pass


def _branches(client: repos.Client, product, version: str) -> list[dict]:
    """[{repository, branch, previousBranch}] of the version, in the repositories that have a branch of it."""
    def find(slug):
        by_version = generator._by_version(generator._release_branches(client, slug))
        parts = next((p for p, b in by_version.items() if b["version"] == version), None)
        if parts is None:
            return None
        older = [p for p in by_version if p < parts]
        return {"repository": slug, "branch": by_version[parts]["branch"],
                "previousBranch": by_version[max(older)]["branch"] if older else None}
    with ThreadPoolExecutor(max_workers=4) as pool:
        return [found for found in pool.map(find, generator.release_repositories(product)) if found]


def for_issues(product, version: str, keys: list[str]) -> list[dict]:
    """For each key, in order: {key, commits, cut, onlyMerges, files}. A file: {repository, path, oldPath, status, binary,
    added, removed, changes: [{commit, hunks, cut, added, removed}]}, its changes oldest first.
    Raises IntegrationError if anything can't be read: a list with silent gaps would look complete."""
    client = repos.Client()
    branches = _branches(client, product, version)
    if not branches:
        raise IntegrationError(f"No release branch of version {version} was found in the repositories of {product.label}, "
                               "so its files can't be listed.")
    with ThreadPoolExecutor(max_workers=4) as pool:
        read = list(pool.map(lambda b: client.version_commits(b["repository"], b["branch"], b["previousBranch"]), branches))
    found = {key: {"key": key, "commits": [], "cut": False, "onlyMerges": False} for key in keys}
    for branch, result in zip(branches, read):
        slug = branch["repository"]
        for commit in result["commits"]:  # newest first
            named = extract_jira_keys(generator.message_keys_text(commit["message"], is_github(slug)))
            for key in found.keys() & set(named):
                issue = found[key]
                if commit["merge"]:
                    issue["onlyMerges"] = True
                elif len(issue["commits"]) < MAX_COMMITS:
                    issue["commits"].append({**{k: commit[k] for k in ("hash", "shortHash", "author", "date", "subject", "url")},
                                             "repository": slug, "otherKeys": [k for k in named if k != key]})
                else:
                    issue["cut"] = True
        for issue in found.values():
            issue["cut"] = issue["cut"] or result["cut"]
    wanted = list({(c["repository"], c["hash"]) for issue in found.values() for c in issue["commits"]})
    if len(wanted) > MAX_COMMITS_AT_ONCE:
        raise TooMany(f"These Jira issues have {len(wanted)} commits together; at most {MAX_COMMITS_AT_ONCE} can go in one document. Choose fewer.")
    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        diffs = dict(zip(wanted, pool.map(lambda w: client.commit_files(*w), wanted)))
    return [_issue(issue, diffs) for issue in found.values()]


def _issue(issue: dict, diffs: dict) -> dict:
    files, cut = {}, issue["cut"]
    for commit in reversed(issue["commits"]):
        diff = diffs[commit["repository"], commit["hash"]]
        cut = cut or diff["cut"]
        for f in diff["files"]:
            entry = files.setdefault((commit["repository"], f["path"]), {
                "repository": commit["repository"], "path": f["path"], "oldPath": None, "status": f["status"], "binary": False,
                "added": 0, "removed": 0, "changes": []})
            same = [[(b["before"], b["after"]) for b in hunk if b["changed"]] for hunk in f["hunks"]]
            if f["hunks"] and any(same == c["same"] for c in entry["changes"]):
                continue  # the same change, committed to another branch too
            entry["changes"].append({"commit": commit, "hunks": f["hunks"], "cut": f["cut"], "added": f["added"],
                                     "removed": f["removed"], "same": same})
            entry["oldPath"] = entry["oldPath"] or f["oldPath"]
            entry["binary"] = entry["binary"] or f["binary"]
            entry["added"] += f["added"]
            entry["removed"] += f["removed"]
            if len(entry["changes"]) > 1:  # added, then changed: still a new file. Changed, then deleted: deleted.
                entry["status"] = f["status"] if f["status"] == "deleted" else entry["status"]
    for entry in files.values():
        for change in entry["changes"]:
            del change["same"]
    return {"key": issue["key"], "commits": len(issue["commits"]), "cut": cut,
            "onlyMerges": issue["onlyMerges"] and not issue["commits"],
            "files": sorted(files.values(), key=lambda f: (f["repository"], f["path"]))}
