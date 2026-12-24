"""manage.py refill_descriptions: descriptions cut at 1,000 characters are read again from Jira (all mocked)."""
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.test import SimpleTestCase

from integrations import release_generator

COMMAND = "integrations.management.commands.refill_descriptions"
CUT = "word " * 190 + "…"


class RefillTests(SimpleTestCase):
    def setUp(self):
        self.release = mock.Mock(pk=5)
        self.items = [mock.Mock(pk=1, jira_id="CT-1", description=CUT, approved=True, release_version=self.release),
                      mock.Mock(pk=2, jira_id="CT-2", description=CUT, approved=False, release_version=self.release),
                      mock.Mock(pk=3, jira_id="CT-3", description="short …", approved=False, release_version=self.release)]
        self.model = mock.patch(f"{COMMAND}.ReleaseItem").start()
        self.model.objects.filter.return_value.exclude.return_value.exclude.return_value.select_related.return_value = self.items
        self.update = self.model.objects.filter.return_value.update
        for name in ("ReleaseVersion", "transaction", "record"):
            mock.patch(f"{COMMAND}.{name}").start()
        mock.patch(f"{COMMAND}.release_generator._jira_issues", return_value={"CT-1": {"description": "full " * 900}}).start()
        self.addCleanup(mock.patch.stopall)

    def run_command(self, *args):
        out = StringIO()
        call_command("refill_descriptions", *args, stdout=out)
        return out.getvalue()

    def test_only_shows_what_would_change(self):
        self.assertIn("Would refill 1 of 2", self.run_command())
        self.update.assert_not_called()

    def test_apply_saves_the_full_text_and_takes_the_approval_back(self):
        out = self.run_command("--apply")
        self.assertIn("approve again: CT-1", out)
        self.assertIn("left as they are): CT-2", out)
        self.update.assert_called_once()
        self.assertEqual(self.update.call_args.kwargs["description"], "full " * 900)
        self.assertIs(self.update.call_args.kwargs["approved"], False)


class FullDescriptionTests(SimpleTestCase):
    def description(self, text):
        adf = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}]}
        return release_generator._description(adf, "Title")

    def test_up_to_2000_characters_are_kept_whole(self):
        text = ("word " * 400).strip()  # 1,999 characters
        self.assertEqual(self.description(text), text)

    def test_a_longer_one_is_cut_after_a_word(self):
        cut = self.description("word " * 500)
        self.assertLessEqual(len(cut), 2000)
        self.assertTrue(cut.endswith("word…"))
        self.assertGreater(len(cut), 1990)
