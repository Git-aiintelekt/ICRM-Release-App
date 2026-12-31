"""Release notes drafted from release/ branches: branch naming, version pairing, Jira text and categories (MOCKED)."""
from datetime import date
from unittest import mock

from integrations import release_generator as g

from .base import IntegrationTestCase
from .fakes import FakeHttp, FakeProduct, FakeUser

ADMIN = FakeUser(admin=True)
VIEWER = FakeUser(jira=True)

BRANCHES = {
    "icrm-b2b-master": ["release/icrm_release_10_9_0_18122025", "icrm_release_10_9_0_18122025",
                        "icrm_release_10_9_0_18122025_bkp", "citi_icrm_release_10_9_0_18122025_jan826",
                        "icrm_release_10_8_5_08102025", "hotfix/pb_icrm_release_10_7_27022025",
                        "icrm_release_10_3_4_281024"],
    "icrm-base-framework-master": ["icrm_release_10_9_0_18122025"],
}


class BranchNameTests(IntegrationTestCase):
    def test_version_and_date_come_from_the_name(self):
        b = g.parse_branch("release/icrm_release_10_9_0_18122025")
        self.assertEqual((b["version"], b["date"], b["release"]), ("10.9.0", date(2025, 12, 18), True))
        self.assertEqual(g.parse_branch("icrm_release_10_3_4_281024")["date"], date(2024, 10, 28))
        self.assertEqual(g.parse_branch("icrm_release_10_7_3_2_04072025")["version"], "10.7.3.2")
        self.assertEqual(g.parse_branch("icrm_release_10_8_01082025")["version"], "10.8")
        self.assertIsNone(g.parse_branch("icrm_release_10_9_0_99999999")["date"])

    def test_any_project_name_under_release(self):
        for name in ("release/cstore_release_1_0_0_30122026", "release/sales-audit_release_1_0_0_30122026"):
            b = g.parse_branch(name)
            self.assertEqual((b["branch"], b["version"], b["date"], b["release"]), (name, "1.0.0", date(2026, 12, 30), True))
        for name in ("test_release_10_1_06072023", "release/citi_icrm_release_10_9_0_18122025", "release/_release_1_0_30122026"):
            self.assertIsNone(g.parse_branch(name), name)
        self.assertEqual(g.guess_branch("hotfix/cstore_release_1_2_30122026_fix")["version"], "1.2")

    def test_copies_and_other_branches_are_not_versions(self):
        for name in ("icrm_release_10_9_0_18122025_bkp", "citi_icrm_release_10_9_0_18122025_jan826",
                     "hotfix/pb_icrm_release_10_7_27022025", "dev_release_18072023", "release/other"):
            self.assertIsNone(g.parse_branch(name), name)


class CategoryAndTextTests(IntegrationTestCase):
    def test_category_from_issue_type_then_wording(self):
        self.assertEqual(g.category_for("Bug", [], "Anything"), "BUG_FIX")
        self.assertEqual(g.category_for("Story", [], "Anything"), "NEW_FEATURE")
        self.assertEqual(g.category_for("Task", ["Security"], "Anything"), "SECURITY")
        self.assertEqual(g.category_for("Task", [], "Fix the export"), "BUG_FIX")
        self.assertEqual(g.category_for("Task", [], "Tidy the layout"), "IMPROVEMENT")

    def test_description_is_plain_text_and_skips_a_repeat_of_the_summary(self):
        adf = {"type": "doc", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "Line one"}, {"type": "hardBreak"},
                                              {"type": "text", "text": "line two"}]},
            {"type": "paragraph", "content": [{"type": "text", "text": "Second paragraph"}]}]}
        self.assertEqual(g._description(adf, "Summary"), "Line one\nline two\nSecond paragraph")
        same = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Summary"}]}]}
        self.assertIsNone(g._description(same, "Summary"))
        self.assertIsNone(g._description(None, "Summary"))

    def test_characters_mysql_utf8_cannot_store_are_dropped(self):
        adf = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Done \U0001F600 ✓"}]}]}
        self.assertEqual(g._description(adf, "Summary"), "Done  ✓")


class VersionsTests(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.serve(FakeHttp())
        self.repository_changes = (["icrm-b2b-master"], [])
        mock.patch("integrations.release_generator._release_branches",
                   side_effect=lambda client, slug: [b for b in map(g.parse_branch, BRANCHES.get(slug, [])) if b]).start()
        mock.patch("integrations.release_generator.ReleaseVersion.objects.filter").start()             .return_value.values_list.return_value = ["10.9.0"]

    def test_only_release_branches_are_versions_compared_with_the_previous_version(self):
        found = g.versions(self.product)
        self.assertEqual([v["version"] for v in found], ["10.9.0"])
        self.assertTrue(found[0]["published"])
        self.assertEqual(found[0]["repositories"], [{
            "repository": "icrm-b2b-master", "branch": "release/icrm_release_10_9_0_18122025",
            "previousBranch": "icrm_release_10_8_5_08102025", "previousVersion": "10.8.5"}])

    def test_a_version_hidden_with_its_branch_is_not_published(self):
        self.assertFalse(g.versions(self.product)[0]["hidden"])
        self.hidden_versions = {"10.9.0"}
        found = g.versions(self.product)[0]
        self.assertEqual((found["published"], found["hidden"]), (False, True))

    def test_an_archived_version_stays_published_so_it_is_not_replaced(self):
        self.archived_versions = {"10.9.0"}
        found = g.versions(self.product)[0]
        self.assertEqual((found["published"], found["hidden"]), (True, False))

    def test_an_archived_version_leaves_the_dashboard_and_the_sync(self):
        linked = {"icrm-b2b-master": ["release/icrm_release_10_9_0_18122025"]}
        self.assertEqual([v["version"] for v in g.published_branches(self.product, linked)], ["10.9.0"])
        self.archived_versions = {"10.9.0"}
        self.assertEqual(g.published_branches(self.product, linked), [])

    def test_draft_lists_jira_issues_from_the_version_commits(self):
        commits = mock.patch("integrations.release_generator._commits", return_value=(
            ["CS-2 fix export", "Merged in feature/CS-1 (pull request #4)", "no key here", "CS-2 again", "CS-9 gone"],
            False)).start()
        mock.patch("integrations.release_generator._jira_issues", return_value={
            "CS-1": {"summary": "New report", "description": "Details", "issueType": "Story", "labels": [], "done": True},
            "CS-2": {"summary": "Export fails", "description": None, "issueType": "Bug", "labels": [], "done": False},
        }).start()
        draft = g.generate(self.product, "10.9.0")
        commits.assert_called_once_with(mock.ANY, "icrm-b2b-master", "release/icrm_release_10_9_0_18122025",
                                        "icrm_release_10_8_5_08102025")
        self.assertEqual([(i["category"], i["jiraId"], i["title"]) for i in draft["items"]],
                         [("NEW_FEATURE", "CS-1", "New report"), ("BUG_FIX", "CS-2", "Export fails")])
        self.assertEqual((draft["version"], draft["releaseDate"], draft["existingVersion"]), ("10.9.0", "2025-12-18", True))
        warnings = " ".join(draft["warnings"])
        self.assertIn("CS-9", warnings)       # not found in Jira
        self.assertIn("not done", warnings)   # CS-2 is still open

    def test_unknown_version_and_access(self):
        from integrations import api
        self.assertEqual(self.call(api.release_draft, ADMIN, method="post", data={"version": "9.9"}).status_code, 400)
        self.assertEqual(self.call(api.release_draft, ADMIN, method="post", data={"version": "x;y"}).status_code, 400)
        self.assertEqual(self.call(api.release_versions, VIEWER).status_code, 403)
        self.assertEqual(self.call(api.release_draft, VIEWER, method="post", data={"version": "10.9.0"}).status_code, 403)


class PublishedBranchTests(IntegrationTestCase):
    """After publishing: the release branches limit the screens, commits are the version's own, the dashboard counts."""

    def setUp(self):
        super().setUp()
        self.serve(FakeHttp())
        self.repository_changes = (["icrm-b2b-master"], [])
        mock.patch("integrations.release_generator._release_branches",
                   side_effect=lambda client, slug: [b for b in map(g.parse_branch, BRANCHES.get(slug, [])) if b]).start()

    def test_previous_version_branch_is_excluded_unless_also_shown(self):
        client = mock.Mock()
        self.assertEqual(g.previous_branches(client, "icrm-b2b-master", ["release/icrm_release_10_9_0_18122025"]),
                         ["icrm_release_10_8_5_08102025"])
        both = ["release/icrm_release_10_9_0_18122025", "icrm_release_10_8_5_08102025"]
        self.assertEqual(g.previous_branches(client, "icrm-b2b-master", both), ["icrm_release_10_3_4_281024"])
        self.assertEqual(g.previous_branches(client, "icrm-b2b-master", ["dev_release_18072023"]), [])

    def test_link_adds_only_this_versions_release_branches(self):
        objects = mock.patch("integrations.release_generator.IntegrationScope.objects").start()
        objects.get_or_create.return_value = (mock.Mock(), True)
        show = mock.patch("integrations.release_generator.show_versions_of").start()
        added = g.link_branches(self.product, "10.9.0", [
            {"repository": "icrm-b2b-master", "branch": "release/icrm_release_10_9_0_18122025"},
            {"repository": "icrm-b2b-master", "branch": "release/icrm_release_10_8_5_08102025"},  # another version
            {"repository": "icrm-b2b-master", "branch": "icrm_release_10_9_0_18122025"},          # not under release/
            {"repository": "unknown-repo", "branch": "release/icrm_release_10_9_0_18122025"},
        ], ADMIN)
        self.assertEqual(added, ["icrm-b2b-master:release/icrm_release_10_9_0_18122025"])
        objects.get_or_create.assert_called_once()
        show.assert_called_once_with("icrm-b2b-master", "release/icrm_release_10_9_0_18122025")

    def test_removing_a_version_finds_its_branches_in_the_products_other_repositories(self):
        def row(pk, repository, value):
            return mock.Mock(pk=pk, repository=repository, value=value)
        v = "release/icrm_release_10_8_5_08102025"
        rows = [row(1, "repo-a", v), row(2, "repo-b", v), row(3, "repo-b", "release/icrm_release_10_9_0_18122025"),
                row(4, "repo-b", "feature/x")]
        mock.patch("integrations.release_generator.IntegrationScope.objects.filter", return_value=rows).start()
        mock.patch("integrations.release_generator.release_repositories", return_value=["repo-a", "repo-b"]).start()
        self.assertEqual([r.pk for r in g.same_version_rows(self.product, rows[0])], [2])
        self.assertEqual(g.same_version_rows(self.product, rows[3]), [])
        self.assertEqual(g.same_version_rows(self.product, row(9, "other-repo", v)), [])

    def test_a_version_is_hidden_when_its_last_branch_is_removed_and_shown_when_it_is_back(self):
        name = "release/icrm_release_10_9_0_18122025"
        release = mock.MagicMock(product=self.product, product_id=1, version="10.9.0")
        release.__str__.return_value = "iCRM 10.9.0"
        mock.patch("integrations.release_generator.ReleaseVersion.objects.filter").start() \
            .return_value.select_related.return_value = [release]
        mock.patch("integrations.release_generator.release_repositories", return_value=["repo-a", "repo-b"]).start()
        latest = mock.patch("integrations.release_generator.refresh_latest").start()
        hide = mock.patch("integrations.release_generator.scope.hide_version").start()
        mock.patch("integrations.release_generator.scope.show_version", return_value=True).start()
        self.scope["branches"] = {"repo-b": [name]}  # removed from repo-a, still linked in repo-b
        self.assertEqual(g.hide_versions_of("repo-a", name, ADMIN), [])
        hide.assert_not_called()
        self.scope["branches"] = {"repo-b": ["release/icrm_release_10_8_5_08102025"], "other-repo": [name]}
        self.assertEqual(g.hide_versions_of("repo-b", name, ADMIN), ["iCRM 10.9.0"])
        hide.assert_called_once_with(1, "10.9.0", f"repo-b:{name}", ADMIN)
        self.assertEqual(g.show_versions_of("repo-a", name), ["iCRM 10.9.0"])
        self.assertEqual(latest.call_count, 2)
        self.assertEqual(g.hide_versions_of("other-repo", name, ADMIN), [])  # not this product's repository
        self.assertEqual(g.hide_versions_of("repo-b", "dev_release_18072023", ADMIN), [])  # not a release branch

    def _published_10_9_0(self):
        self.scope["branches"] = {"icrm-b2b-master": ["release/icrm_release_10_9_0_18122025", "feature/x"]}
        mock.patch("integrations.release_generator.ReleaseVersion.objects.filter").start() \
            .return_value.values_list.return_value = ["10.9.0"]
        items = mock.patch("integrations.api.ReleaseItem.objects.filter").start()
        items.return_value.exclude.return_value.exclude.return_value.values_list.return_value = ["CS-1"]
        client = mock.Mock()
        client.issue_statuses.side_effect = lambda keys: {k: v for k, v in {
            "CS-1": {"key": "CS-1", "statusCategory": "done", "status": "Resolved", "issueType": "Bug"},
            "CS-2": {"key": "CS-2", "statusCategory": "indeterminate", "status": "Open", "issueType": "Bug"},
            "IBP-7": {"key": "CT-92", "statusCategory": "done", "status": "Done", "issueType": "Task"},  # moved
            "CT-92": {"key": "CT-92", "statusCategory": "done", "status": "Done", "issueType": "Task"},
        }.items() if k in keys}
        return client

    def test_dashboard_counts_the_jira_issues_on_the_release_branch_now(self):
        from integrations import api
        client = self._published_10_9_0()
        commits = mock.patch("integrations.release_generator._commits", return_value=(
            ["CS-1 fix", "CS-2 committed after publishing", "IBP-7 moved since", "CT-92 same issue, new key", "CS-3 x"],
            False)).start()
        rows = api._release_branch_counts(client, self.product, self.scope)
        commits.assert_called_once_with(mock.ANY, "icrm-b2b-master", "release/icrm_release_10_9_0_18122025",
                                        "icrm_release_10_8_5_08102025")
        breakdown = ("byStatus", "byType", "byProject", "openIssues")  # checked in test_client_rules
        self.assertEqual([{k: v for k, v in r.items() if k not in breakdown} for r in rows], [{"version": "10.9.0",
                                 "branches": [{"repository": "icrm-b2b-master",
                                               "branch": "release/icrm_release_10_9_0_18122025"}],
                                 "source": "branch", "commitsCut": False, "bitbucketError": None,
                                 # CS-1, CS-2, CT-92 (also mentioned as IBP-7: counted once); CS-3 isn't in Jira: notFound
                                 "issues": {"total": 3, "open": 1, "done": 2, "resolved": 1, "closed": 1, "doneOther": 0},
                                 "bugs": {"total": 2, "open": 1, "done": 1, "resolved": 1, "closed": 0, "doneOther": 0},
                                 "notFound": 1, "notFoundKeys": ["CS-3"]}])

    def test_dashboard_falls_back_to_the_published_jira_ids_when_bitbucket_fails(self):
        from integrations import api
        from integrations.http import IntegrationError
        client = self._published_10_9_0()
        mock.patch("integrations.release_generator._commits", side_effect=IntegrationError("Bitbucket is down")).start()
        row = api._release_branch_counts(client, self.product, self.scope)[0]
        self.assertEqual((row["source"], row["bitbucketError"]), ("published", "Bitbucket is down"))
        self.assertEqual(row["issues"]["total"], 1)  # the saved CS-1


class ProductRepositoryTests(IntegrationTestCase):
    """Each product's screens show only its own repositories."""

    def setUp(self):
        super().setUp()
        self.serve(FakeHttp())
        self.repository_changes = (["icrm-b2b-master"], [])
        mock.patch("integrations.release_generator._release_branches",
                   side_effect=lambda client, slug: [b for b in map(g.parse_branch, BRANCHES.get(slug, [])) if b]).start()
        mock.patch("integrations.release_generator.ReleaseVersion.objects.filter").start() \
            .return_value.values_list.return_value = []

    def test_a_product_without_repositories_has_no_versions_and_links_no_branches(self):
        self.product_repositories = []
        self.assertEqual(g.versions(FakeProduct(2, "IUC")), [])
        added = g.link_branches(FakeProduct(2, "IUC"), "10.9.0", [
            {"repository": "icrm-b2b-master", "branch": "release/icrm_release_10_9_0_18122025"}], ADMIN)
        self.assertEqual(added, [])

    def test_release_branches_of_other_products_repositories_are_not_counted(self):
        self.product_repositories = ["icrm-base-framework-master"]
        scope = {"icrm-b2b-master": ["release/icrm_release_10_9_0_18122025"]}
        mock.patch("integrations.release_generator.ReleaseVersion.objects.filter").start() \
            .return_value.values_list.return_value = ["10.9.0"]
        self.assertEqual(g.published_branches(self.product, scope), [])
