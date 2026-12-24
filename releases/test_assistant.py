from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from releases.services.app_assistant import Assistant

RELEASES = [
    {"version": "10.9.0", "releaseDate": "2025-12-18", "status": "RELEASED", "description": "", "highlights": [],
     "items": [{"category": "NEW_FEATURE", "title": "Export to Excel", "description": "", "jiraId": "CT-1"},
               {"category": "SECURITY", "title": "Safer sign-in", "description": "", "jiraId": "CS-2"},
               {"category": "BUG_FIX", "title": "Fixed export dates", "description": "", "jiraId": None}]},
    {"version": "10.8.5", "releaseDate": "2025-10-01", "status": "RELEASED", "description": "", "highlights": [],
     "items": [{"category": "IMPROVEMENT", "title": "Faster search", "description": "", "jiraId": "CT-3"}]},
]
COUNTS = [{"version": "10.9.0", "issues": {"total": 20, "open": 7, "done": 13}, "bugs": {"total": 4, "open": 1, "done": 3},
           "openIssues": [{"key": f"CT-{n}", "summary": f"Ticket {n}", "status": "In Progress"} for n in range(10, 15)]}]
JIRA = {"CT-1": {"key": "CT-1", "summary": "Export to Excel", "status": "Done", "statusCategory": "done", "issueType": "Story"},
        "CS-6809": {"key": "CS-6809", "summary": "Docs", "status": "In Progress", "statusCategory": "indeterminate",
                    "issueType": "Task"}}


def bot(jira_access=True):
    user = SimpleNamespace(is_admin=False, id=7, can_view_jira=jira_access)
    return Assistant(SimpleNamespace(label="iCRM – Citi"), user, releases=RELEASES, counts=COUNTS, jira=JIRA.get)


class AppAssistantTests(SimpleTestCase):
    def setUp(self):
        self.access = mock.patch("releases.access.for_user", return_value=None).start()
        self.addCleanup(mock.patch.stopall)

    def test_a_ticket_outside_the_assigned_notes_is_not_looked_up(self):
        self.access.return_value = {1: []}
        self.assertIn("isn't in the release notes", bot().answer("IBP-999")["text"])

    def test_help(self):
        reply = bot().answer("help")
        self.assertIn("iCRM – Citi", reply["text"])
        self.assertTrue(reply["understood"])

    def test_whats_new_latest_and_by_version(self):
        self.assertIn("10.9.0", bot().answer("what's new?")["text"])
        text = bot().answer("what is new in 10.8.5")["text"]
        self.assertIn("10.8.5", text)
        self.assertIn("1 improved", text)

    def test_unknown_version(self):
        self.assertIn("has no version 9.0.0", bot().answer("what's new in 9.0.0")["text"])

    def test_category(self):
        text = bot().answer("security fixes in 10.9.0")["text"]
        self.assertIn("Safer sign-in", text)
        self.assertNotIn("Export", text)

    def test_jira_keys_only_with_jira_access(self):
        self.assertIn("**CS-2**", bot().answer("security fixes")["text"])
        self.assertNotIn("CS-2", bot(jira_access=False).answer("security fixes")["text"])

    def test_open_tickets_lists_five_and_links_the_rest(self):
        reply = bot().answer("open tickets in 10.9.0")
        self.assertIn("**7 open**", reply["text"])
        self.assertIn("CT-14", reply["text"])
        self.assertIn("… and 2 more", reply["text"])
        self.assertEqual(reply["links"][0]["to"], "/jira?release=10.9.0&state=open")

    def test_bugs(self):
        self.assertIn("**1 open**", bot().answer("bugs")["text"])

    def test_tickets_need_jira_access(self):
        self.assertIn("Jira viewers only", bot(jira_access=False).answer("open tickets")["text"])

    def test_ticket_in_notes_and_jira(self):
        text = bot().answer("status of ct-1?")["text"]
        self.assertIn("**Done**", text)
        self.assertIn("**10.9.0**", text)

    def test_ticket_open_but_not_in_notes(self):
        text = bot().answer("CS-6809")["text"]
        self.assertIn("In Progress", text)
        self.assertIn("Not in the release notes", text)

    def test_compare(self):
        text = bot().answer("compare 10.8.5 and 10.9.0")["text"]
        self.assertIn("2 more changes", text)
        self.assertIn("20 tickets, 7 open", text)

    def test_versions(self):
        self.assertIn("2 version(s)", bot().answer("versions")["text"])

    def test_search(self):
        reply = bot().answer("find export")
        self.assertIn("2 change(s)", reply["text"])
        self.assertTrue(reply["understood"])

    def test_off_topic_not_understood(self):
        reply = bot().answer("weather in Chennai today")
        self.assertFalse(reply["understood"])
        self.assertIn("I answer from this app's data", reply["text"])
