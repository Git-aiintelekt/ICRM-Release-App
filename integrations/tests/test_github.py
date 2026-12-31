"""GitHub (MOCKED responses): repositories next to Bitbucket ones, branches, commits, pull requests, release branches."""
from unittest import mock

from django.test import override_settings

from integrations import api, release_generator, repos
from integrations.github_client import GitHubClient
from integrations.http import IntegrationError
from integrations.repo_names import is_valid

from .base import IntegrationTestCase
from .fakes import FakeHttp, FakeUser, jira_issue, jira_server

VIEWER = FakeUser(jira=True)
ADMIN = FakeUser(admin=True)
NAME = "acme/icrm-mobile"
REPO = "/repos/acme/icrm-mobile"
TOKEN = "gh-secret-token-789"
GITHUB = {"GITHUB_API_URL": "https://gh.test", "GITHUB_TOKEN": TOKEN,
          "BITBUCKET_REPOSITORIES": ["icrm-base-framework-master", NAME]}


def gh_commit(sha, message, *, date="2026-10-06T09:00:00Z", author="Sharmila K"):
    return {"sha": sha, "html_url": f"https://github.test/acme/icrm-mobile/commit/{sha}",
            "commit": {"message": message, "author": {"name": author, "date": date}}, "author": {"login": "sharmi"}}


def gh_pull(number, title, *, state="open", merged=False, base="main", updated="2026-10-02T00:00:00Z"):
    return {"number": number, "title": title, "state": state, "merged_at": "2026-10-02T00:00:00Z" if merged else None,
            "user": {"login": "dev"}, "head": {"ref": "feature/CT-1"}, "base": {"ref": base},
            "created_at": "2026-10-01T00:00:00Z", "updated_at": updated, "html_url": f"https://github.test/pull/{number}"}


def github_and_jira(http=None):
    http = http or jira_server(bulk=lambda call: {"issues": [jira_issue("CT-367", status="Closed", category="done")]})
    http.on("GET", REPO, {"name": "icrm-mobile", "full_name": NAME, "owner": {"login": "acme"}, "private": True,
                          "language": "Kotlin", "default_branch": "main", "size": 2, "html_url": "https://github.test/acme/icrm-mobile"})
    http.on("GET", "/user", {"login": "release-bot"})
    return http


@override_settings(**GITHUB)
class GitHubTests(IntegrationTestCase):
    def test_names(self):
        self.assertTrue(is_valid("acme/icrm-mobile"))
        self.assertTrue(is_valid("icrm-b2b-master"))
        for bad in ("acme/x/y", "-acme/x", "acme/", "a b", "acme/x y"):
            self.assertFalse(is_valid(bad), bad)
        self.assertIs(repos.module_for(NAME).SERVICE, "GitHub")
        self.assertIs(repos.module_for("icrm-b2b-master").SERVICE, "Bitbucket")

    def test_repository_is_listed_with_bitbucket_ones(self):
        http = github_and_jira()
        http.on("GET", r"/repositories/acme/icrm-base-framework-master", {"slug": "icrm-base-framework-master",
                                                                         "full_name": "acme/icrm-base-framework-master"})
        self.serve(http)
        body = self.call(api.bitbucket_repositories, VIEWER).data
        by_slug = {r["slug"]: r for r in body["repositories"]}
        self.assertEqual(by_slug[NAME]["provider"], "github")
        self.assertEqual(by_slug[NAME]["mainBranch"], "main")
        self.assertEqual(by_slug[NAME]["size"], 2048)
        self.assertEqual(by_slug["icrm-base-framework-master"]["provider"], "bitbucket")
        github_call = next(c for c in http.calls if c["path"] == REPO)
        self.assertEqual(github_call["auth"], f"Bearer {TOKEN}")

    def test_commits_of_one_branch_with_jira_status(self):
        http = github_and_jira()
        http.on("GET", REPO + "/commits", [gh_commit("a" * 40, "CT-367 add survey\n\ndetails"),
                                           gh_commit("b" * 40, "Merge branch 'main' into dev")])
        self.serve(http)
        body = self.call(api.bitbucket_commits, VIEWER, data={"branch": "main"}, slug=NAME).data
        self.assertEqual([c["subject"] for c in body["values"]], ["CT-367 add survey"])  # main merged out: left out
        self.assertEqual(body["values"][0]["jiraIssues"][0]["status"], "Closed")
        call = next(c for c in http.calls if c["path"] == REPO + "/commits")
        self.assertEqual(call["query"]["sha"], ["main"])

    def test_a_release_branch_shows_only_commits_not_on_the_previous_version(self):
        http = github_and_jira()
        http.on("GET", REPO + "/branches", [{"name": "release/icrm_release_10_9_0_18122025"},
                                            {"name": "release/icrm_release_10_8_5_08102025"}, {"name": "main"}])
        http.on("GET", REPO + r"/compare/.+", lambda call: {"total_commits": 2, "commits": [
            gh_commit("1" * 40, "CT-1 older", date="2026-10-01T00:00:00Z"),
            gh_commit("2" * 40, "CT-2 newer", date="2026-10-05T00:00:00Z")]})
        self.serve(http)
        self.scope["branches"] = {NAME: ["release/icrm_release_10_9_0_18122025"]}
        body = self.call(api.bitbucket_commits, VIEWER, slug=NAME).data
        self.assertEqual([c["subject"] for c in body["values"]], ["CT-2 newer", "CT-1 older"])
        compare = next(c for c in http.calls if "/compare/" in c["path"])
        self.assertEqual(compare["path"], REPO + "/compare/release/icrm_release_10_8_5_08102025...release/icrm_release_10_9_0_18122025")

    def test_version_commit_messages_feed_release_notes(self):
        http = github_and_jira()
        http.on("GET", REPO + r"/compare/.+", {"total_commits": 1, "commits": [gh_commit("1" * 40, "CT-367 fix")]})
        self.serve(http)
        client = repos.Client()
        keys, count, cut = release_generator.commit_keys(client, [
            {"repository": NAME, "branch": "release/icrm_release_10_9_0_18122025",
             "previousBranch": "release/icrm_release_10_8_5_08102025"}])
        self.assertEqual((keys, count, cut), (["CT-367"], 1, []))

    def test_commits_without_jira_keys_become_changes(self):
        http = github_and_jira()
        http.on("GET", REPO + r"/compare/.+", {"total_commits": 6, "commits": [
            gh_commit("1" * 40, "feat(export): orders to Excel\n\nAdds an Export button.\n\nCo-Authored-By: X <x@y>"),
            gh_commit("2" * 40, "Fix login timeout on slow networks"),
            gh_commit("3" * 40, "Merge pull request #6 from org/branch"),
            gh_commit("4" * 40, "chore: bump packages"),
            gh_commit("5" * 40, "CT-367 survey"),
            gh_commit("6" * 40, "fix login timeout on slow networks"),
            gh_commit("7" * 40, "Jira list by branch\n\nDates pulled in tickets such as CT-999.")]})
        self.serve(http)
        changes = release_generator.commit_changes(repos.Client(), [
            {"repository": NAME, "branch": "release/icrm_release_10_9_0_18122025",
             "previousBranch": "release/icrm_release_10_8_5_08102025"}])
        self.assertEqual([(c["category"], c["title"], c["description"]) for c in changes], [
            ("IMPROVEMENT", "Jira list by branch", "Dates pulled in tickets such as CT-999."),
            ("BUG_FIX", "Fix login timeout on slow networks", None),
            ("NEW_FEATURE", "Orders to Excel", "Adds an Export button.")])
        keys, _, _ = release_generator.commit_keys(repos.Client(), [
            {"repository": NAME, "branch": "release/icrm_release_10_9_0_18122025",
             "previousBranch": "release/icrm_release_10_8_5_08102025"}])
        self.assertEqual(keys, ["CT-367"])  # CT-999 is only mentioned in a description
        self.assertEqual(release_generator.commit_changes(repos.Client(), [
            {"repository": "icrm-b2b-master", "branch": "x", "previousBranch": None}]), [])

    def test_pull_request_states(self):
        http = github_and_jira()
        http.on("GET", REPO + "/pulls", lambda call: [
            gh_pull(1, "CT-367 survey", state="closed", merged=True),
            gh_pull(2, "No ticket", state="closed"),
            gh_pull(3, "CS-10 open one", updated="2026-10-03T00:00:00Z")])
        self.serve(http)
        every = self.call(api.bitbucket_pull_requests, VIEWER, slug=NAME).data["values"]
        self.assertEqual([(p["id"], p["state"]) for p in every], [(3, "OPEN"), (1, "MERGED"), (2, "DECLINED")])
        merged = self.call(api.bitbucket_pull_requests, VIEWER, data={"state": "MERGED"}, slug=NAME).data["values"]
        self.assertEqual([p["id"] for p in merged], [1])
        self.assertEqual([c for c in http.calls if c["path"] == REPO + "/pulls"][-1]["query"]["state"], ["closed"])
        superseded = self.call(api.bitbucket_pull_requests, VIEWER, data={"state": "SUPERSEDED"}, slug=NAME)
        self.assertEqual(superseded.data["values"], [])

    def test_branches_in_scope_are_read_one_by_one(self):
        http = github_and_jira()
        http.on("GET", REPO + r"/branches/.+", lambda call: {
            "name": "release/a", "commit": gh_commit("c" * 40, "CT-367 last")}
            if call["path"].endswith("release%2Fa") else (404, {"message": "Branch not found"}))
        self.serve(http)
        self.scope["branches"] = {NAME: ["release/a", "release/gone"]}
        body = self.call(api.bitbucket_branches, VIEWER, slug=NAME).data
        self.assertEqual([b["name"] for b in body["values"]], ["release/a"])
        self.assertEqual(body["values"][0]["lastCommit"]["jiraKeys"], ["CT-367"])

    def test_every_branch_comes_newest_first_from_graphql(self):
        http = github_and_jira()
        http.on("POST", r"/graphql", {"data": {"repository": {"refs": {
            "totalCount": 1, "pageInfo": {"hasNextPage": False, "endCursor": None},
            "nodes": [{"name": "main", "target": {"oid": "d" * 40, "url": "https://github.test/c/d", "message": "CS-10 x",
                                                  "committedDate": "2026-10-06T00:00:00Z",
                                                  "author": {"name": "Dev", "date": "2026-10-06T00:00:00Z"}}}]}}}})
        self.serve(http)
        body = self.call(api.bitbucket_branches, VIEWER, slug=NAME).data
        self.assertEqual(body["values"][0]["name"], "main")
        self.assertEqual(body["values"][0]["lastCommit"]["jiraKeys"], ["CS-10"])
        query = http.bodies("/graphql")[0]
        self.assertIn("TAG_COMMIT_DATE", query["query"])
        self.assertEqual(query["variables"]["owner"], "acme")

    @override_settings(GITHUB_TOKEN="")
    def test_a_github_repository_without_a_token(self):
        self.serve(FakeHttp())
        response = self.call(api.bitbucket_commits, VIEWER, slug=NAME)
        self.assertEqual(response.status_code, 503)
        self.assertIn("GITHUB_TOKEN", response.data["detail"])

    def test_each_owner_is_read_with_its_own_token(self):
        self.saved_credentials["@other"] = "gh-other-token-000000"
        http = github_and_jira()
        http.on("GET", "/repos/Other/app/commits", [])
        http.on("GET", REPO + "/commits", [])
        http.on("POST", "/graphql", {"data": {"repository": {"refs": {"nodes": []}}}})
        self.serve(http)
        with override_settings(BITBUCKET_REPOSITORIES=[NAME, "Other/app"]):
            for name in (NAME, "Other/app"):
                self.assertEqual(self.call(api.bitbucket_commits, VIEWER, slug=name).status_code, 200)
                self.assertEqual(self.call(api.bitbucket_branches, VIEWER, slug=name).status_code, 200)
        used = {(c["path"], (c["body"] or {}).get("variables", {}).get("owner")): c["auth"] for c in http.calls}
        self.assertEqual(used[(REPO + "/commits", None)], f"Bearer {TOKEN}")
        self.assertEqual(used[("/repos/Other/app/commits", None)], "Bearer gh-other-token-000000")
        self.assertEqual(used[("/graphql", "acme")], f"Bearer {TOKEN}")
        self.assertEqual(used[("/graphql", "Other")], "Bearer gh-other-token-000000")

    @override_settings(GITHUB_TOKEN="")
    def test_an_owner_without_any_token_is_named(self):
        self.saved_credentials["@other"] = "gh-other-token-000000"
        self.serve(FakeHttp())
        response = self.call(api.bitbucket_commits, VIEWER, slug=NAME)
        self.assertEqual(response.status_code, 503)
        self.assertIn("not connected for acme", response.data["detail"])

    def test_an_account_is_connected_only_with_a_token_that_works(self):
        save = mock.patch("integrations.credentials.save", side_effect=lambda changes, user: self.saved_credentials.update(changes)).start()
        body = {"repository": "https://github.com/Other/app.git", "token": "gh-other-token-000000"}
        connect = lambda user=ADMIN, **extra: self.call(api.github_accounts, user, method="post", data={**body, **extra})
        self.assertEqual(connect(VIEWER).status_code, 403)
        self.assertEqual(connect(repository="https://github.com/Other").status_code, 400)
        http = FakeHttp().on("GET", "/repos/Other/app", (404, {"message": "Not Found"}))
        self.serve(http)
        self.assertIn("can't see Other/app", connect().data["detail"])
        http = FakeHttp().on("GET", "/repos/Other/app", {"full_name": "Other/app"}).on("GET", "/repos/Other/app/branches", [])
        http.on("GET", "/repos/Other/app/commits", (409, {"message": "Git Repository is empty."}))
        http.on("GET", "/repos/Other/app/pulls", (403, {"message": "no"}))
        self.serve(http)
        self.assertIn("Pull requests: Read-only", connect().data["detail"])
        save.assert_not_called()
        http.routes.pop()
        http.on("GET", "/repos/Other/app/pulls", [])
        response = connect()
        self.assertEqual((response.status_code, response.data["repository"]), (200, "Other/app"))
        self.assertEqual(response.data["accounts"], [
            {"name": "GITHUB_TOKEN", "owner": "acme", "source": "env", "masked": self.call(api.credentials_settings, ADMIN).data["fields"][7]["masked"],
             "repositories": [NAME]},
            {"name": "@other", "owner": "other", "source": "app", "masked": "••••••••0000", "repositories": []}])
        self.assertNotIn(TOKEN, str(response.data))
        self.assertEqual({c["auth"] for c in http.calls}, {"Bearer gh-other-token-000000"})
        self.assertNotIn("gh-other-token", str(self.audit.call_args) + str(response.data))
        self.assertEqual(self.call(api.github_account_remove, VIEWER, method="delete", owner="Other").status_code, 403)
        self.assertEqual(self.call(api.github_account_remove, ADMIN, method="delete", owner="Other").data["accounts"][1:], [])
        self.assertEqual(self.call(api.github_account_remove, ADMIN, method="delete", owner="Other").status_code, 404)

    def test_the_connection_test_names_the_account_that_fails(self):
        self.saved_credentials["@other"] = "gh-other-token-000000"
        http = github_and_jira()
        http.on("GET", "/user", lambda call: {"login": "bot"} if TOKEN in call["auth"] else (401, {"message": "Bad credentials"}))
        http.routes = [r for r in http.routes if r[1].pattern != "/user$" or callable(r[2])]
        self.serve(http)
        with self.assertRaisesMessage(IntegrationError, "other: GitHub rejected the credentials"):
            GitHubClient().check()

    def test_token_never_reaches_a_response(self):
        http = github_and_jira()
        http.on("GET", REPO + "/commits", (401, {"message": "Bad credentials"}))
        self.serve(http)
        response = self.call(api.bitbucket_commits, VIEWER, slug=NAME)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn(TOKEN, str(response.data))
        self.assertIn("GitHub rejected the credentials", response.data["detail"])

    def test_status_reports_github(self):
        self.serve(github_and_jira())
        github = self.call(api.status, VIEWER).data["github"]
        self.assertTrue(github["configured"])
        self.assertEqual(github["repositories"], [NAME])
