"""One client for every repository, Bitbucket or GitHub: each call goes to the service that hosts the repository
named in it (repo_names.is_github). The screens, release_generator and release_sync use this, never a service's
client directly, so a product can mix Bitbucket and GitHub repositories.
"""
from . import bitbucket_client, github_client
from .bitbucket_client import BitbucketClient
from .github_client import GitHubClient
from .http import NotConfigured
from .repo_names import is_github


def module_for(name: str):
    return github_client if is_github(name) else bitbucket_client


def service(name: str) -> str:
    return module_for(name).SERVICE


def any_configured() -> bool:
    return bitbucket_client.is_configured() or github_client.is_configured()


class Client:
    """Raises NotConfigured when neither service is set up; a call about a repository of a service that isn't set up
    raises that service's NotConfigured."""

    def __init__(self, opener=None):
        if not any_configured():
            raise NotConfigured("No code repository service is configured. Bitbucket is missing: "
                                + ", ".join(bitbucket_client.missing_settings())
                                + ". For GitHub repositories, add a GitHub token. Both are on Settings → Integrations.")
        self.opener = opener
        self._clients = {}

    def for_repository(self, name: str):
        module = module_for(name)
        if module not in self._clients:
            self._clients[module] = (GitHubClient if module is github_client else BitbucketClient)(self.opener)
        return self._clients[module]

    @property
    def workspace(self) -> str | None:
        return bitbucket_client.credentials.get("BITBUCKET_WORKSPACE") or None

    def exists(self, name: str) -> bool:
        return self.for_repository(name).exists(name)

    def repository(self, name: str) -> dict:
        repo = self.for_repository(name).repository(name)
        return repo if repo.get("provider") else {**repo, "provider": "bitbucket"}

    def branches(self, name: str, **kwargs) -> dict:
        return self.for_repository(name).branches(name, **kwargs)

    def commits(self, name: str, **kwargs) -> dict:
        return self.for_repository(name).commits(name, **kwargs)

    def pull_requests(self, name: str, **kwargs) -> dict:
        return self.for_repository(name).pull_requests(name, **kwargs)

    def release_branch_names(self, name: str, pattern: str) -> list[str]:
        return self.for_repository(name).release_branch_names(name, pattern)

    def version_commit_messages(self, name: str, branch: str, previous: str | None) -> dict:
        return self.for_repository(name).version_commit_messages(name, branch, previous)

    def version_commits(self, name: str, branch: str, previous: str | None) -> dict:
        return self.for_repository(name).version_commits(name, branch, previous)

    def commit_files(self, name: str, commit: str) -> dict:
        return self.for_repository(name).commit_files(name, commit)
