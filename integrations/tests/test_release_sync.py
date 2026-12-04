"""Published releases add the Jira issues committed to their release branch afterwards (MOCKED: no database, no network)."""
from contextlib import nullcontext
from unittest import mock

from django.test import override_settings

from integrations import release_sync

from .base import IntegrationTestCase
from .fakes import FakeProduct

ENTRY = {"version": "10.9.0", "branches": [{"repository": "icrm-b2b-master",
                                            "branch": "release/icrm_release_10_9_0_18122025"}]}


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
        mock.patch("integrations.release_sync.BitbucketClient").start()
        mock.patch("integrations.release_sync.release_generator.branch_repositories").start()
        mock.patch("integrations.release_sync.release_generator.commit_keys", return_value=(
            ["CS-1", "CS-2", "CS-3", "IBP-7", "CS-8", "CS-404"], 6, [])).start()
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
        self.assertEqual(self.audit.call_args.kwargs["username"], "Bitbucket sync")

    def test_nothing_new_changes_nothing(self):
        mock.patch("integrations.release_sync.release_generator.commit_keys", return_value=(["CS-1", "CS-8"], 2, [])).start()
        self.assertEqual(release_sync.sync_release(FakeProduct(), ENTRY), [])
        self.create.assert_not_called()
        self.audit.assert_not_called()


class SyncTriggerTests(IntegrationTestCase):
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
