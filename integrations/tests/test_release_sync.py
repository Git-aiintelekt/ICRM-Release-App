"""Published releases add the Jira issues committed to their release branch afterwards (MOCKED: no database, no network)."""
from contextlib import nullcontext
from unittest import mock

from django.test import override_settings

from integrations import release_sync

from .base import IntegrationTestCase
from integrations.http import IntegrationError

from .fakes import FakeProduct, FakeUser

ENTRY = {"version": "10.9.0", "branches": [{"repository": "icrm-b2b-master",
                                            "branch": "release/icrm_release_10_9_0_18122025"}]}


NO_RULES = {"projects": [], "sources": [], "issues": [], "elsewhere": []}


def commit(title, category="NEW_FEATURE"):
    return {"category": category, "title": title, "description": None, "jiraId": None, "images": []}


def issue(key, summary, issue_type="Task"):
    return {"summary": summary, "description": None, "issueType": issue_type, "labels": [], "done": True}


class SyncReleaseTests(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.release = mock.Mock(pk=5, product_id=1, version="10.9.0")
        self.release.__str__ = lambda r: "iCRM 10.9.0"
        self.release.items.exclude.return_value.exclude.return_value.values_list.return_value = ["CS-1", "CT-92"]
        self.release.items.filter.return_value.aggregate.return_value = {"m": 4}
        mock.patch("integrations.release_sync.ReleaseVersion.objects").start().filter.return_value.first.return_value = self.release
        scope_rows = mock.patch("integrations.release_sync.IntegrationScope.objects").start()
        scope_rows.filter.return_value.values_list.return_value = ["CS-8"]  # an admin removed CS-8
        mock.patch("integrations.release_sync.repos.Client").start()
        mock.patch("integrations.release_sync.release_generator.branch_repositories").start()
        mock.patch("integrations.release_sync.release_generator.commit_keys", return_value=(
            ["CS-1", "CS-2", "CS-3", "IBP-7", "CS-8", "CS-404"], 6, [])).start()
        self.commits = mock.patch("integrations.release_sync.release_generator.commit_changes", return_value=[]).start()
        self.rules = mock.patch("integrations.release_sync.client_rules.rules_for", return_value=NO_RULES).start()
        self.release.items.values_list.return_value = ["Dark mode"]
        self.scope_rows = scope_rows
        jira = mock.patch("integrations.release_sync.JiraClient").start()
        jira.return_value.issue_statuses.return_value = {
            "CS-1": {"key": "CS-1"}, "CT-92": {"key": "CT-92"},
            "CS-2": {"key": "CS-2"}, "CS-3": {"key": "CS-3"},
            "IBP-7": {"key": "CT-92"},  # moved: already in the release as CT-92
        }  # CS-404: not in Jira (a typo)
        mock.patch("integrations.release_sync.release_generator._jira_issues", return_value={
            "CS-2": issue("CS-2", "Export fails", "Bug"), "CS-3": issue("CS-3", "New report", "Story")}).start()
        self.create = mock.patch("integrations.release_sync.ReleaseItem.objects.create").start()
        mock.patch("integrations.release_sync.transaction.atomic", return_value=nullcontext()).start()
        self.audit = mock.patch("integrations.release_sync.record").start()

    def test_adds_only_the_new_issues_on_the_branch_together(self):
        added = release_sync.sync_release(FakeProduct(), ENTRY)
        self.assertEqual(added, ["CS-2", "CS-3"])  # not CS-1 (there), IBP-7 (there as CT-92), CS-8 (removed), CS-404
        rows = [c.kwargs for c in self.create.call_args_list]
        self.assertEqual([(r["jira_id"], r["category"], r["title"]) for r in rows],
                         [("CS-2", "BUG_FIX", "Export fails"), ("CS-3", "NEW_FEATURE", "New report")])
        self.assertEqual(len({r["created_at"] for r in rows}), 1)  # one time: they show together, on top
        self.assertIn("added 2 Jira issues", self.audit.call_args.kwargs["details"])
        self.assertEqual(self.audit.call_args.kwargs["username"], "Branch sync")

    def test_nothing_new_changes_nothing(self):
        mock.patch("integrations.release_sync.release_generator.commit_keys", return_value=(["CS-1", "CS-8"], 2, [])).start()
        self.assertEqual(release_sync.sync_release(FakeProduct(), ENTRY), [])
        self.create.assert_not_called()
        self.audit.assert_not_called()


    def test_github_commits_without_a_jira_key_are_added_as_drafts(self):
        mock.patch("integrations.release_sync.release_generator.commit_keys", return_value=([], 4, [])).start()
        self.scope_rows.filter.return_value.values_list.return_value = [release_sync.commit_mark("Removed one")]
        self.commits.return_value = [commit("Sign-up code"), commit("dark MODE"), commit("removed ONE"),
                                     commit("Page headings", "BUG_FIX")]
        with mock.patch("integrations.release_sync.jira_client.is_configured", return_value=False):  # GitHub only
            self.assertEqual(release_sync.sync_release(FakeProduct(), ENTRY), ["Sign-up code", "Page headings"])
        rows = [c.kwargs for c in self.create.call_args_list]
        self.assertEqual([(r["jira_id"], r["category"], r["title"]) for r in rows],
                         [(None, "NEW_FEATURE", "Sign-up code"), (None, "BUG_FIX", "Page headings")])
        self.assertFalse(any(r.get("approved") for r in rows))
        self.assertIn("added 2 GitHub commits", self.audit.call_args.kwargs["details"])

    def test_a_client_with_jira_rules_gets_no_commits_without_a_key(self):
        mock.patch("integrations.release_sync.release_generator.commit_keys", return_value=([], 1, [])).start()
        self.commits.return_value = [commit("Sign-up code")]
        self.rules.return_value = {**NO_RULES, "projects": [{"id": 1, "value": "CT"}]}
        self.assertEqual(release_sync.sync_release(FakeProduct(), ENTRY), [])
        self.create.assert_not_called()


class SyncTriggerTests(IntegrationTestCase):
    def refresh(self, user):
        from integrations import api
        return self.call(api.refresh_release_notes, user, method="post")

    def test_refresh_button_syncs_now(self):
        invalidate = mock.patch("integrations.release_sync.cache.invalidate").start()
        sync = mock.patch("integrations.release_sync.sync_product", return_value={"1.0.0": ["A", "CS-2"]}).start()
        response = self.refresh(FakeUser(admin=True, superadmin=False))
        self.assertEqual((response.status_code, response.data), (200, {"added": 2, "versions": {"1.0.0": 2}}))
        invalidate.assert_called_once_with()
        thread = mock.patch("integrations.release_sync.threading.Thread").start()
        self.assertFalse(release_sync.sync_in_background(self.product))  # it has just run
        thread.assert_not_called()
        self.assertEqual(self.refresh(FakeUser(jira=True)).status_code, 403)
        self.assertEqual(sync.call_count, 1)

    def test_refresh_says_when_a_service_fails(self):
        mock.patch("integrations.release_sync.sync_product", side_effect=IntegrationError("Could not reach GitHub")).start()
        response = self.refresh(FakeUser(admin=True))
        self.assertGreaterEqual(response.status_code, 500)
        self.assertIn("Could not reach GitHub", response.data["detail"])

    def test_runs_at_most_once_per_cache_period_per_product(self):
        thread = mock.patch("integrations.release_sync.threading.Thread").start()
        self.assertTrue(release_sync.sync_in_background(FakeProduct(1)))
        self.assertFalse(release_sync.sync_in_background(FakeProduct(1)))  # synced within INTEGRATION_CACHE_SECONDS
        self.assertTrue(release_sync.sync_in_background(FakeProduct(2)))
        self.assertEqual(thread.call_count, 2)

    def test_can_be_turned_off(self):
        thread = mock.patch("integrations.release_sync.threading.Thread").start()
        with override_settings(RELEASE_BRANCH_SYNC=False):
            self.assertFalse(release_sync.sync_in_background(FakeProduct(1)))
        thread.assert_not_called()

    def test_removed_issue_is_remembered_per_release(self):
        rows = mock.patch("integrations.release_sync.IntegrationScope.objects").start()
        release = mock.Mock(product_id=1, version="10.9.0")
        release_sync.remember_removed(release, " cs-8 ")
        rows.get_or_create.assert_called_once_with(kind="REMOVED_ISSUE", repository="1:10.9.0", value="CS-8")
        release_sync.remember_removed(release, None)  # an item without a Jira ID: nothing to remember
        rows.get_or_create.assert_called_once()
        release_sync.remember_removed(release, None, "Page headings")  # one made from a commit: by its title
        self.assertEqual(rows.get_or_create.call_args.kwargs["value"], release_sync.commit_mark(" page HEADINGS "))
