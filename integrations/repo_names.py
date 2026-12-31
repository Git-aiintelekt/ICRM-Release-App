"""Repository names, and which service hosts each one.

A Bitbucket repository is its slug in the workspace ("icrm-b2b-master"). A GitHub repository is "owner/name"
("acme/icrm-mobile"): a slug never contains "/", so the name alone says where a repository lives, and the same lists
(BITBUCKET_REPOSITORIES, repositories added in the app, the repositories linked to a product, branch scope) hold both.
"""
import re

SLUG_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
# GitHub: an owner of up to 39 letters, digits and "-" (not first), then the repository name. At most 100 characters
# in all, the size of the columns that store repository names.
GITHUB_REPO_RE = re.compile(r"^(?=.{3,100}$)[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")

INVALID_TEXT = ("Use a Bitbucket repository slug (letters, digits, '.', '_' and '-', the last part of its URL) or a "
                "GitHub repository as owner/name (e.g. acme/icrm-mobile).")


def is_github(name: str) -> bool:
    return "/" in (name or "")


def is_valid(name: str) -> bool:
    if (name or "").rsplit("/", 1)[-1] in (".", ".."):  # would be another address of the API
        return False
    return bool(GITHUB_REPO_RE.match(name or "") if is_github(name) else SLUG_RE.match(name or ""))
