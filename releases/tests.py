"""Release notes email and download (no database: the release JSON and the audit log are mocked)."""
import io
import smtplib
import tempfile
import zipfile
from email import message_from_bytes
from pathlib import Path
from unittest import enterModuleContext, mock
from xml.etree import ElementTree

from django.core import mail
from django.core.mail import EmailMessage
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from config.mail import EmlFileBackend
from integrations.tests.fakes import FakeProduct, FakeUser

from . import api
from .models import ReleaseItem
from .sample_media import GIF, WEBM, mp4, png
from .services import code_blocks, release_docx, release_email, sensitive
from .services.docx_parser import parse_docx
from .services.release_json import public_release_json

ADMIN = FakeUser(admin=True)
HIDDEN = set()  # versions hidden because their release branch was removed (a database table)


def setUpModule():
    enterModuleContext(mock.patch("integrations.scope.hidden_versions", side_effect=lambda product_id: HIDDEN))
    enterModuleContext(mock.patch("integrations.scope.archived_versions", return_value=set()))
    enterModuleContext(mock.patch("integrations.scope.restore_version", return_value=False))
    enterModuleContext(mock.patch("releases.access.for_user", return_value=None))  # no product limits (a table)




def document_xml(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as docx:
        return docx.read("word/document.xml").decode()


VIEWER = FakeUser(jira=True)

RELEASE = {
    "id": 5, "productId": 1, "productName": "iCRM", "version": "11.1", "releaseDate": "2026-10-01", "description": "Faster <search> & exports",
    "isLatest": True, "status": "RELEASED", "plannedLabel": None,
    "highlights": ["Search is 2x faster"], "knownIssues": ["Export of >10k rows is slow"], "upgradeNotes": [],
    "images": [],
    "items": [
        {"id": 1, "category": "BUG_FIX", "title": "Fix login loop", "description": None, "jiraId": "CT-367", "approved": True, "images": []},
        {"id": 2, "category": "NEW_FEATURE", "title": "Bulk <edit>", "description": "Edit many rows", "jiraId": None, "approved": True, "images": []},
        {"id": 3, "category": "BUG_FIX", "title": "Unfinished draft", "description": None, "jiraId": "CT-900", "approved": False, "images": []},
    ],
}


@override_settings(JIRA_BASE_URL="https://jira.test", APP_BASE_URL="http://app.test",
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", DEFAULT_FROM_EMAIL="bot@app.test")
class ReleaseEmailTests(SimpleTestCase):
    factory = APIRequestFactory()

    def setUp(self):
        self.audit = mock.patch("releases.api.record").start()
        mock.patch("releases.api.one_release_json", side_effect=lambda **lookup: RELEASE if lookup == {"pk": 5} else None).start()
        mock.patch("integrations.credentials.stored", return_value={}).start()  # no connection settings saved in the app
        self.addCleanup(mock.patch.stopall)

    def call(self, view, user, *, method="get", data=None, release_id=5):
        request = getattr(self.factory, method)("/api/x", data or {}, format="json" if method != "get" else None)
        force_authenticate(request, user=user)
        return view(request, release_id=release_id)

    def test_document_is_grouped_escaped_and_has_no_links(self):
        release = {**RELEASE, "upgradeNotes": ["See https://wiki.test/x for details."], "items": [
            {**RELEASE["items"][0], "description": "Steps in [the guide|https://wiki.test/guide] (https://jira.test/browse/CT-1)\x0b"},
            RELEASE["items"][1]]}
        data = release_email.notes_docx(release)
        with zipfile.ZipFile(io.BytesIO(data)) as docx:
            files = {name: docx.read(name).decode() for name in docx.namelist()}
        for name, content in files.items():
            ElementTree.fromstring(content)  # well-formed, or Word refuses the file
        xml = files["word/document.xml"]
        self.assertIn("Faster &lt;search&gt; &amp; exports", xml)
        self.assertLess(xml.index("What's new"), xml.index("Bug fixes"))  # category order, not item order
        self.assertIn("Released on October 1, 2026 · 2 changes", xml)
        self.assertIn("CT-367", xml)  # the number stays, as plain text
        self.assertIn("Steps in the guide<", xml)
        self.assertIn("See for details.", xml)
        for link in ("jira.test", "wiki.test", "app.test", "w:hyperlink", "HYPERLINK"):
            self.assertNotIn(link, xml + files["word/_rels/document.xml.rels"])
        parsed = parse_docx(data)  # the app's own Word reader finds the same changes
        self.assertEqual(parsed.version, "11.1")

    def test_download_is_a_word_document_of_the_approved_changes(self):
        response = self.call(api.release_notes_file, ADMIN)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="iCRM-release-notes-11.1.docx"')
        self.assertEqual(response["Content-Type"], release_docx.MIME_TYPE)
        xml = document_xml(response.content)
        self.assertIn("Fix login loop", xml)
        self.assertNotIn("Unfinished draft", xml)

    def test_nothing_is_downloaded_or_sent_while_every_change_is_a_draft(self):
        drafts = {**RELEASE, "items": [{**i, "approved": False} for i in RELEASE["items"]]}
        with mock.patch("releases.api.one_release_json", return_value=drafts):
            for response in (self.call(api.release_notes_file, ADMIN),
                             self.call(api.email_release, ADMIN, method="post", data={"to": ["a@x.test"]})):
                self.assertEqual(response.status_code, 400)
                self.assertIn("approved yet", response.data["detail"])
        self.assertEqual(mail.outbox, [])

    def test_send_attaches_notes_and_audits(self):
        response = self.call(api.email_release, ADMIN, method="post",
                             data={"to": ["A@x.test", "a@x.test"], "cc": ["a@x.test", "b@x.test"], "message": "FYI", "notes": True})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["recipients"], ["a@x.test", "b@x.test"])
        sent = mail.outbox[0]
        self.assertEqual((sent.to, sent.cc), (["a@x.test"], ["b@x.test"]))
        self.assertEqual(sent.subject, "iCRM Release 11.1 - release notes")
        self.assertEqual(sent.body, "FYI\n")  # the message only: no list of changes, link, sender or attachment line
        name, content, mimetype = sent.attachments[0]
        self.assertEqual((name, mimetype), ("iCRM-release-notes-11.1.docx", release_docx.MIME_TYPE))
        self.assertIn("Fix login loop", document_xml(content))
        self.assertNotIn("Unfinished draft", document_xml(content) + sent.body)
        self.assertEqual(self.audit.call_args.args[1], "RELEASE_EMAIL")

    def test_code_changes_are_attached_only_when_asked(self):
        key = RELEASE["items"][0]["jiraId"]
        block = {"changed": True, "oldStart": 1, "newStart": 1, "before": ["was"], "after": ["now", "password = hunter22"]}
        found = [{"key": key, "commits": 1, "cut": False, "onlyMerges": False, "files": [
            {"repository": "r", "path": "src/A.java", "oldPath": None, "status": "modified", "binary": False, "added": 2, "removed": 1,
             "changes": [{"commit": {"date": "2026-10-01"}, "hunks": [[block]], "cut": False}]}]}]
        data = {"to": ["a@x.test"], "message": "FYI", "code": [key], "diff": True}
        with mock.patch("releases.api._code_changes", return_value=found) as read:
            shown = self.call(api.email_preview, ADMIN, method="post", data=data).data
            self.assertEqual((shown["code"]["hidden"], shown["code"]["issues"]), (1, [{"key": key, "files": ["src/A.java"]}]))
            self.assertEqual(mail.outbox, [])
            self.assertEqual(self.call(api.email_release, ADMIN, method="post", data=data).status_code, 200)
            name, content, _ = mail.outbox[0].attachments[0]
            self.assertEqual(name, "iCRM-code-changes-11.1.docx")
            self.assertIn("now", document_xml(content))
            self.assertNotIn("hunter22", document_xml(content))
            self.assertIn(f"code of {key}", self.audit.call_args.kwargs["details"])
            read.reset_mock()
            self.call(api.email_release, ADMIN, method="post", data={"to": ["a@x.test"], "message": "FYI"})
            read.assert_not_called()
            self.assertEqual(mail.outbox[1].attachments, [])
        with mock.patch("releases.api._code_changes", return_value=[{**found[0], "files": []}]):
            self.assertEqual(self.call(api.email_release, ADMIN, method="post", data=data).status_code, 400)

    def test_preview_shows_the_email_and_sends_nothing(self):
        data = {"to": ["A@x.test"], "cc": ["a@x.test", "b@x.test"], "message": "FYI", "notes": True}
        shown = self.call(api.email_preview, ADMIN, method="post", data=data)
        self.assertEqual(shown.status_code, 200, shown.data)
        self.assertEqual(mail.outbox, [])
        self.audit.assert_not_called()
        self.assertNotIn("Unfinished draft", str(shown.data))
        self.assertIn("Fix login loop", str(shown.data["document"]["sections"]))
        self.call(api.email_release, ADMIN, method="post", data=data)  # the same email is then sent
        sent = mail.outbox[0]
        self.assertEqual((shown.data["to"], shown.data["cc"], shown.data["subject"], shown.data["from"]),
                         (sent.to, sent.cc, sent.subject, sent.from_email))
        self.assertEqual(shown.data["body"], sent.body.strip())
        self.assertEqual(shown.data["attachment"]["name"], sent.attachments[0][0])
        self.assertEqual(self.call(api.email_preview, ADMIN, method="post", data={"to": ["nobody"]}).status_code, 400)
        self.assertEqual(self.call(api.email_preview, VIEWER, method="post", data=data).status_code, 403)

    def test_a_chosen_logo_is_inside_the_email(self):
        picture = png(480, 100)
        with tempfile.TemporaryDirectory() as folder, self.settings(IMAGE_DIR=folder), \
                mock.patch.object(api.EmailLogo.objects, "filter") as found:
            name, content_type = api.image_store.save_bytes(picture)
            found.return_value.first.return_value = api.EmailLogo(id=7, name='A "B" logo', file_name=name, content_type=content_type)
            data = {"to": ["a@x.test"], "message": "Hi <all>\nBye", "logo": 7, "align": "center", "notes": True}
            shown = self.call(api.email_preview, ADMIN, method="post", data=data)
            self.assertEqual(shown.data["logo"], {"id": 7, "name": 'A "B" logo', "url": "/api/admin/email-logos/7/image",
                                                  "width": 240, "height": 50, "align": "center"})
            self.assertEqual(self.call(api.email_preview, ADMIN, method="post", data={**data, "align": "top"}).status_code, 400)
            self.assertEqual(self.call(api.email_release, ADMIN, method="post", data=data).status_code, 200)
            found.return_value.first.return_value = None  # removed meanwhile
            self.assertEqual(self.call(api.email_release, ADMIN, method="post", data=data).status_code, 400)
        self.assertEqual(len(mail.outbox), 1)
        parts = {p.get_content_type(): p for p in message_from_bytes(mail.outbox[0].message().as_bytes()).walk()}
        html = parts["text/html"].get_payload(decode=True).decode()
        self.assertIn('src="cid:logo" alt="A &quot;B&quot; logo" width="240" height="50"', html)
        self.assertIn('<p align="center"', html)
        self.assertIn("Hi &lt;all&gt;<br>", html)
        self.assertIn("Hi <all>", parts["text/plain"].get_payload(decode=True).decode())
        self.assertEqual((parts["image/png"]["Content-ID"], parts["image/png"].get_payload(decode=True)), ("<logo>", picture))
        self.assertIn(release_docx.MIME_TYPE, parts)
        self.assertIn("logo A", self.audit.call_args.kwargs["details"])

    def test_without_a_logo_the_email_is_plain_text(self):
        self.assertIsNone(self.call(api.email_preview, ADMIN, method="post", data={"to": ["a@x.test"]}).data["logo"])
        self.call(api.email_release, ADMIN, method="post", data={"to": ["a@x.test"], "message": "Hi", "logo": None})
        self.assertEqual(mail.outbox[0].alternatives, [])

    def test_adding_a_logo_checks_the_picture_and_the_role(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        def add(user, content, name="Citi"):
            request = self.factory.post("/api/x", {"name": name, "file": SimpleUploadedFile("l.png", content)}, format="multipart")
            force_authenticate(request, user=user)
            return api.email_logos(request)
        with tempfile.TemporaryDirectory() as folder, self.settings(IMAGE_DIR=folder), \
                mock.patch.object(api.EmailLogo, "objects") as logos:
            logos.filter.return_value.exists.return_value = False
            logos.count.return_value = 0
            logos.all.return_value = []
            for content in (b"<svg/>", MP4, GIF + b"x" * api.MAX_LOGO_BYTES):
                self.assertEqual(add(ADMIN, content).status_code, 400)
            self.assertEqual(add(ADMIN, GIF, name=" ").status_code, 400)
            self.assertEqual(add(VIEWER, GIF).status_code, 403)
            logos.create.assert_not_called()
            self.assertEqual(add(ADMIN, GIF).status_code, 201)
            self.assertEqual(logos.create.call_args.kwargs["content_type"], "image/gif")
            self.assertEqual(len(list(Path(folder).iterdir())), 1)
            for user, status in ((None, 401), (VIEWER, 403)):
                with mock.patch("releases.api._signed_in_user", return_value=user):
                    self.assertEqual(api.email_logo_image(self.factory.get("/x"), logo_id=1).status_code, status)

    def test_nothing_is_attached_unless_the_sender_attaches_it(self):
        data = {"to": ["a@x.test"], "message": "Out now"}
        shown = self.call(api.email_preview, ADMIN, method="post", data=data)
        self.assertEqual((shown.data["attachment"], shown.data["document"]), (None, None))
        sent = self.call(api.email_release, ADMIN, method="post", data=data)
        self.assertIsNone(sent.data["attachment"])
        self.assertEqual(mail.outbox[0].attachments, [])
        self.assertIn("without the release notes", self.audit.call_args.kwargs["details"])
        empty = self.call(api.email_release, ADMIN, method="post", data={"to": ["a@x.test"], "message": " "})
        self.assertEqual((empty.status_code, len(mail.outbox)), (400, 1))

    def test_an_empty_message_still_sends_the_notes(self):
        self.call(api.email_release, ADMIN, method="post", data={"to": ["a@x.test"], "message": "  ", "notes": True})
        self.assertEqual(mail.outbox[0].body.strip(), "")
        self.assertEqual([a[0] for a in mail.outbox[0].attachments], ["iCRM-release-notes-11.1.docx"])

    def multipart(self, data):
        request = self.factory.post("/api/x", data, format="multipart")
        force_authenticate(request, user=ADMIN)
        return api.email_release(request, release_id=5)

    def test_files_are_attached_after_the_notes(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        response = self.multipart({"to": ["a@x.test", "b@x.test"], "message": "See attached", "notes": "true",
                                   "files": [SimpleUploadedFile("C:\\fake\\Plan.pdf", b"%PDF-1", "application/pdf"),
                                             SimpleUploadedFile("shot.png", png(), "image/png")]})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["files"], ["Plan.pdf", "shot.png"])
        sent = mail.outbox[0]
        self.assertEqual(sent.to, ["a@x.test", "b@x.test"])
        self.assertEqual([a[0] for a in sent.attachments], ["iCRM-release-notes-11.1.docx", "Plan.pdf", "shot.png"])
        self.assertIn("files Plan.pdf, shot.png", self.audit.call_args.kwargs["details"])

    def test_unsafe_or_too_many_files_are_refused(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        bad = self.multipart({"to": ["a@x.test"], "files": [SimpleUploadedFile("run.exe", b"MZ")]})
        self.assertEqual(bad.status_code, 400)
        renamed = self.multipart({"to": ["a@x.test"], "files": [SimpleUploadedFile("shot.png", b"MZ", "image/png")]})
        self.assertEqual(renamed.status_code, 400)
        many = self.multipart({"to": ["a@x.test"], "files": [SimpleUploadedFile(f"{i}.txt", b"x") for i in range(11)]})
        self.assertEqual(many.status_code, 400)
        self.assertEqual(mail.outbox, [])

    def test_invalid_recipients_are_rejected(self):
        for data in ({"to": []}, {"to": ["not-an-address"]}, {"to": [f"u{i}@x.test" for i in range(21)]}):
            self.assertEqual(self.call(api.email_release, ADMIN, method="post", data=data).status_code, 400)
        self.assertEqual(mail.outbox, [])

    def test_admin_only(self):
        self.assertEqual(self.call(api.email_release, VIEWER, method="post", data={"to": ["a@x.test"]}).status_code, 403)
        self.assertEqual(self.call(api.release_notes_file, VIEWER).status_code, 403)

    def test_unknown_release_is_404(self):
        self.assertEqual(self.call(api.release_notes_file, ADMIN, release_id=99).status_code, 404)

    def test_mail_server_failure_is_reported_not_hidden(self):
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=smtplib.SMTPAuthenticationError(535, b"bad")):
            response = self.call(api.email_release, ADMIN, method="post", data={"to": ["a@x.test"], "message": "Hi"})
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("535", response.data["detail"])
        self.assertIn("failed", self.audit.call_args.kwargs["details"])


class ApprovalTests(SimpleTestCase):
    """Changes are drafts until a super admin approves them, one by one or all at once."""

    factory = APIRequestFactory()

    def setUp(self):
        mock.patch("releases.api.transaction").start()
        self.edited = mock.patch("releases.api._edited").start()
        mock.patch("releases.api.one_release_json", return_value=RELEASE).start()
        self.item = mock.Mock(approved=False, label="CT-367", release_version_id=5, title="Fix login", description="Works now",
                              sensitive_cleared=None)
        mock.patch("releases.api._get_item", return_value=self.item).start()
        self.release = mock.Mock(pk=5)
        self.drafts = mock.MagicMock()
        self.drafts.__iter__.return_value = [mock.Mock(pk=1, title="ok", description=None, sensitive_cleared=None),
                                             mock.Mock(pk=2, title="x", description="Password: hunter2", sensitive_cleared=None)]
        self.drafts.exclude.return_value.update.return_value = 2
        self.release.items.filter.return_value = self.drafts
        mock.patch("releases.api._get_release", return_value=self.release).start()
        self.addCleanup(mock.patch.stopall)

    def call(self, view, user, data, **kwargs):
        request = self.factory.post("/api/x", data, format="json")
        force_authenticate(request, user=user)
        return view(request, **kwargs)

    def test_a_new_change_is_a_draft(self):
        self.assertIs(ReleaseItem(title="x").approved, False)

    def test_one_change_is_approved_and_moved_back(self):
        self.assertEqual(self.call(api.approve_item, ADMIN, {"approved": True}, item_id=1).status_code, 200)
        self.assertIs(self.item.approved, True)
        self.item.save.assert_called_once_with(update_fields=["approved", "updated_at"])
        self.assertEqual(self.edited.call_args.args[2], "approved change CT-367")
        self.call(api.approve_item, ADMIN, {"approved": True}, item_id=1)  # already approved: nothing to save or audit
        self.item.save.assert_called_once()
        self.call(api.approve_item, ADMIN, {"approved": False}, item_id=1)
        self.assertIs(self.item.approved, False)

    def test_an_admin_cannot_approve_or_move_back_to_draft(self):
        admin = FakeUser(admin=True, superadmin=False)
        for approved in (True, False):
            self.assertEqual(self.call(api.approve_item, admin, {"approved": approved}, item_id=1).status_code, 403)
            self.assertEqual(self.call(api.approve_release, admin, {"approved": approved}, release_id=5).status_code, 403)
        self.item.save.assert_not_called()
        self.edited.assert_not_called()

    def test_commit_messages_fill_the_width_but_keep_their_own_lines(self):
        from .services.commit_text import unwrap
        wrapped = ("Dashboard\n- Counts come from each release branch's commits in Bitbucket now (the same\n"
                   "  commits Draft from Bitbucket reads), with live Jira status.\n- Short item.\n\nNext part.")
        self.assertEqual(unwrap(wrapped), "Dashboard\n- Counts come from each release branch's commits in Bitbucket now "
                         "(the same commits Draft from Bitbucket reads), with live Jira status.\n- Short item.\n\nNext part.")
        for same in (None, "", "One line", "APIs to change\nAPI\nUse", "x" * 100 + "\nmore",
                     "Run this on the server first, then check what it says about the tables:\n"
                     "SELECT id, name FROM release_version WHERE id = 5;\nDone."):
            self.assertEqual(unwrap(same), same)

    def test_all_drafts_are_approved_at_once(self):
        self.assertEqual(self.call(api.approve_release, ADMIN, {"approved": True}, release_id=5).status_code, 200)
        self.release.items.filter.assert_called_once_with(approved=False)
        self.drafts.exclude.assert_called_once_with(pk__in=[2])  # the one with a password stays a draft
        self.assertIs(self.drafts.exclude.return_value.update.call_args.kwargs["approved"], True)
        self.assertEqual(self.edited.call_args.args[2], "approved 2 changes")

    def test_a_change_with_a_password_is_approved_only_after_it_was_checked(self):
        self.item.description = "User: root, password: hunter2"
        response = self.call(api.approve_item, ADMIN, {"approved": True}, item_id=1)
        self.assertEqual(response.status_code, 400)
        self.assertIn("sensitive", response.data["detail"])
        self.assertEqual(self.call(api.mark_item_safe, VIEWER, {"safe": True}, item_id=1).status_code, 403)
        self.assertEqual(self.call(api.mark_item_safe, ADMIN, {"safe": True}, item_id=1).status_code, 200)
        self.assertNotIn("hunter2", str(self.edited.call_args))  # the audit log names the kind, not the secret
        self.assertEqual(self.call(api.approve_item, ADMIN, {"approved": True}, item_id=1).status_code, 200)
        self.item.description += "0"  # another text: checked again
        self.assertTrue(sensitive.unchecked(self.item))

    def test_only_admins_and_a_value_is_needed(self):
        self.assertEqual(self.call(api.approve_item, VIEWER, {"approved": True}, item_id=1).status_code, 403)
        self.assertEqual(self.call(api.approve_release, VIEWER, {"approved": True}, release_id=5).status_code, 403)
        self.assertEqual(self.call(api.approve_release, ADMIN, {}, release_id=5).status_code, 400)
        self.edited.assert_not_called()


class SensitiveTests(SimpleTestCase):
    """Changes whose text holds passwords, server addresses or customers' details are hidden until an admin checks them."""

    def kinds(self, text):
        return {f["kind"] for f in sensitive.find("", text)}

    def test_what_is_found(self):
        for text, kind in {
            "IP: 10.0.0.21 / User: root": "Server address",
            "Password: s3cret!": "Password or secret key",
            '"api_key": "abcd1234"': "Password or secret key",
            "<PASSWORD>abc</PASSWORD>": "Password or secret key",
            "mysql://app:pw1@db.test/x": "Password or secret key",
            "From: Jo <jo@client.com>": "Email address",
            "Call 210 555 1234": "Phone number",
            "<PHONE_NUMBER>2105551234</PHONE_NUMBER>": "Phone number",
            "<FIRST_NAME>Mandy</FIRST_NAME>": "Customer details",
            "Card 4111 1111 1111 1111 declined": "Card number",
        }.items():
            self.assertIn(kind, self.kinds(text), text)

    def test_ordinary_text_is_left_alone(self):
        for text in ("password confirmation added", "Token expiry is longer", "Fixed in 10.9.0 and 10.8.5", "version 10.9.0.1",
                     "party_id='20003555'", "Layaway 4000123456789", "On 2026-12-23 10:31:59.712", "<FIRST_NAME/> is empty"):
            self.assertEqual(self.kinds(text), set(), text)

    def test_hidden_changes_reach_nobody_else(self):
        hidden = {**RELEASE["items"][0], "title": "Leaky", "sensitive": [{"kind": "Email address", "text": "a@b.co"}]}
        release = {**RELEASE, "items": [*RELEASE["items"], hidden]}
        self.assertNotIn("Leaky", str(public_release_json([release])))
        self.assertNotIn("sensitive", str(public_release_json([release])))
        self.assertNotIn("Leaky", str(release_email.approved_only(release)))  # though it is approved
        with mock.patch("releases.api.one_release_json", return_value=release):
            self.assertNotIn("Leaky", str(api._release_or_404(pk=5)))

    def test_only_an_admin_can_ask_for_hidden_changes(self):
        mock.patch("releases.api.products.from_request", return_value=FakeProduct()).start()
        mock.patch("releases.api.release_sync.sync_in_background").start()
        listed = mock.patch("releases.api.all_releases_json", return_value=[]).start()
        self.addCleanup(mock.patch.stopall)
        for user, url, included in ((ADMIN, "/x?hidden=1", True), (ADMIN, "/x", False), (VIEWER, "/x?hidden=1", False)):
            request = APIRequestFactory().get(url)
            force_authenticate(request, user=user)
            api.list_releases(request)
            self.assertIs(listed.call_args.kwargs["include_hidden"], included)


class CodeBlockTests(SimpleTestCase):
    def split(self, text):
        return [(p["kind"], p["text"].strip()) for p in code_blocks.parts(text)]

    def test_sql_in_a_sentence_and_over_several_lines(self):
        self.assertEqual(self.split("Use -SELECT id FROM person WHERE party_id='2'\n>> Make it N"),
                         [("text", "Use -"), ("code", "SELECT id FROM person WHERE party_id='2'"), ("text", ">> Make it N")])
        self.assertEqual(self.split("Add:\nALTER TABLE a.b\n  ADD INDEX x (y);\nThen restart."),
                         [("text", "Add:"), ("code", "ALTER TABLE a.b\n  ADD INDEX x (y);"), ("text", "Then restart.")])

    def test_xml_json_java_and_marked_code(self):
        self.assertEqual(self.split("Request:\n<A>\n  <B>1</B>\n</A>\nfails")[1], ("code", "<A>\n  <B>1</B>\n</A>"))
        self.assertEqual(self.split('Send\n{\n "a": 1\n}\nnow')[1], ("code", '{\n "a": 1\n}'))
        self.assertEqual(self.split("Was\npublic void run() {\n  int a = b.get(1);\n}\nbefore")[1],
                         ("code", "public void run() {\n  int a = b.get(1);\n}"))
        self.assertEqual(self.split("See {code:java}x y{code} there"), [("text", "See"), ("inline", "x y"), ("text", "there")])
        self.assertEqual(self.split("It is <T>Void</T> now")[1], ("inline", "<T>Void</T>"))

    def test_prose_stays_prose(self):
        for text in ("Select a store from the list (new); update it", "Existing Implementation;\nWe have a tab.",
                     "migrate runs CREATE TABLE IF NOT EXISTS with the same columns", "Fields under <CUSTOMER> in the response"):
            self.assertFalse(code_blocks.has_code(code_blocks.parts(text)), text)

    def test_word_document_shows_code_in_a_box(self):
        release = {**RELEASE, "items": [{**RELEASE["items"][0], "description": "Run\nSELECT * FROM person\nand <T>1</T> stays"}]}
        xml = document_xml(release_email.notes_docx(release))
        self.assertIn('<w:pStyle w:val="Code"/></w:pPr><w:r><w:t xml:space="preserve">SELECT * FROM person</w:t>', xml)
        self.assertIn("&lt;T&gt;1&lt;/T&gt;", xml)


class EmlFileBackendTests(SimpleTestCase):
    def test_each_message_is_saved_as_its_own_eml_file(self):
        with tempfile.TemporaryDirectory() as folder, override_settings(EMAIL_FILE_PATH=folder):
            email = EmailMessage("Hi", "Body", "bot@app.test", ["a@x.test"])
            email.attach("notes.html", "<p>x</p>", "text/html")
            self.assertEqual(EmlFileBackend().send_messages([email, EmailMessage("Two", "B", to=["b@x.test"])]), 2)
            files = sorted(Path(folder).glob("*.eml"))
            self.assertEqual(len(files), 2)
            parsed = [message_from_bytes(f.read_bytes()) for f in files]
            first = next(m for m in parsed if m["Subject"] == "Hi")
            self.assertEqual([p.get_filename() for p in first.walk() if p.get_filename()], ["notes.html"])


class PublishExistingVersionTests(SimpleTestCase):
    """An upload only ever creates a new version; it never replaces or adds to an existing one."""

    factory = APIRequestFactory()
    BODY = {"fileName": "notes.docx", "version": "11.1", "releaseDate": "2026-10-01",
            "items": [{"category": "BUG_FIX", "title": "Fix login loop"}]}

    def setUp(self):
        self.versions = mock.patch("releases.api.ReleaseVersion").start()
        self.audit = mock.patch("releases.api.record").start()
        self.product = FakeProduct()
        mock.patch("releases.api.products.from_request", return_value=self.product).start()
        self.addCleanup(mock.patch.stopall)

    def publish(self, body):
        request = self.factory.post("/api/admin/releases", body, format="json")
        force_authenticate(request, user=ADMIN)
        return api.publish(request)

    def test_existing_version_is_refused_and_left_untouched(self):
        self.versions.objects.filter.return_value.exists.return_value = True
        for mode in (None, "replace", "append"):  # an old client's mode changes nothing
            response = self.publish({**self.BODY, **({"mode": mode} if mode else {})})
            self.assertEqual(response.status_code, 409)
            self.assertIn("iCRM version 11.1 already exists", response.data["detail"])
        self.versions.objects.filter.assert_called_with(product=self.product, version="11.1")
        self.versions.objects.create.assert_not_called()
        self.audit.assert_not_called()

    def test_only_a_super_admin_may_replace_a_version_hidden_with_its_branch(self):
        self.versions.objects.filter.return_value.exists.return_value = True
        request = self.factory.post("/api/admin/releases", self.BODY, format="json")
        force_authenticate(request, user=FakeUser(admin=True, superadmin=False))
        with mock.patch.object(api.scope, "hidden_versions", return_value={"11.1"}):
            response = api.publish(request)
        self.assertEqual(response.status_code, 409)
        self.assertIn("super admin", response.data["detail"])
        self.versions.objects.filter.return_value.first.assert_not_called()

    def test_nobody_replaces_an_archived_version(self):
        self.versions.objects.filter.return_value.exists.return_value = True
        with mock.patch.object(api.scope, "hidden_versions", return_value={"11.1"}), \
                mock.patch.object(api.scope, "archived_versions", return_value={"11.1"}):
            response = self.publish(self.BODY)
        self.assertEqual(response.status_code, 409)
        self.assertIn("is archived", response.data["detail"])
        self.versions.objects.create.assert_not_called()


class ArchiveTests(SimpleTestCase):
    factory = APIRequestFactory()

    def setUp(self):
        self.release = mock.Mock(product_id=1, version="11.1", __str__=lambda s: "iCRM 11.1")
        mock.patch("releases.api._get_release", return_value=self.release).start()
        mock.patch("releases.api._versions_json", return_value=[]).start()
        mock.patch("releases.api.transaction").start()
        self.audit = mock.patch("releases.api.record").start()
        self.latest = mock.patch("releases.api.refresh_latest").start()
        self.archive = mock.patch.object(api.scope, "archive_version", return_value=True).start()
        self.restore = mock.patch.object(api.scope, "restore_version", return_value=True).start()
        self.addCleanup(mock.patch.stopall)

    def call(self, data, user=ADMIN):
        request = self.factory.post("/api/admin/releases/5/archive", data, format="json")
        force_authenticate(request, user=user)
        return api.archive_release(request, release_id=5).status_code

    def test_archive_and_restore_move_latest_and_are_audited(self):
        self.assertEqual(self.call({"archived": True}), 200)
        self.archive.assert_called_once_with(1, "11.1", ADMIN)
        self.assertEqual(self.audit.call_args.kwargs["details"], "archived")
        self.assertEqual(self.call({"archived": False}), 200)
        self.restore.assert_called_once_with(1, "11.1")
        self.assertEqual(self.audit.call_args.kwargs["details"], "restored from the archive")
        self.assertEqual(self.latest.call_count, 2)

    def test_twice_changes_nothing(self):
        self.archive.return_value = False
        self.assertEqual(self.call({"archived": True}), 200)
        self.audit.assert_not_called()

    def test_only_with_the_integrations_setting(self):
        self.assertEqual(self.call({"archived": True}, VIEWER), 403)
        self.assertEqual(self.call({}), 400)
        self.archive.assert_not_called()


class CsvParserTests(SimpleTestCase):
    def test_reads_the_export_columns(self):
        from .services.csv_parser import parse_csv
        doc = parse_csv(
            b'\xef\xbb\xbf"Version","Release date","Status","Latest","Category","Jira ID","Title","Description"\r\n'
            b'"11.2","2026-11-15","UPCOMING","","BUG_FIX","CT-377","Fix login loop","Was looping"\r\n'
            b'"11.2","2026-11-15","UPCOMING","","New","","\'=Totals row","" \r\n'
            b'"11.1","2026-10-01","RELEASED","yes","Security","","Other version",""\r\n'
        )
        self.assertEqual((doc.version, str(doc.release_date), doc.status), ("11.2", "2026-11-15", "UPCOMING"))
        self.assertEqual([(i["category"], i["jira_id"], i["title"]) for i in doc.items],
                         [("BUG_FIX", "CT-377", "Fix login loop"), ("NEW_FEATURE", None, "=Totals row")])
        self.assertIn("11.1", doc.warnings[0])

    def test_title_only_semicolon_file(self):
        from .services.csv_parser import parse_csv
        doc = parse_csv(b"Title;Type\nCT-9: Fix the crash on save;\n")
        self.assertEqual(doc.items[0]["jira_id"], "CT-9")
        self.assertEqual(doc.items[0]["category"], "BUG_FIX")
        self.assertIsNone(doc.version)

    def test_needs_a_title_column(self):
        from .services.csv_parser import CsvParseError, parse_csv
        with self.assertRaises(CsvParseError):
            parse_csv(b"Version,Jira\n11.2,CT-1\n")


class SignedInReadTests(SimpleTestCase):
    """Release notes and their screenshots are for signed-in users only."""

    factory = APIRequestFactory()

    def test_release_list_needs_a_signed_in_user(self):
        from releases import api
        mock.patch("releases.api.all_releases_json", return_value=[]).start()
        mock.patch("releases.api.products.from_request", return_value=FakeProduct()).start()
        sync = mock.patch("releases.api.release_sync.sync_in_background").start()
        self.addCleanup(mock.patch.stopall)
        self.assertEqual(api.list_releases(self.factory.get("/api/releases")).status_code, 401)
        request = self.factory.get("/api/releases")
        force_authenticate(request, user=FakeUser())
        self.assertEqual(api.list_releases(request).status_code, 200)
        sync.assert_called_once()  # reading the releases starts the sync from their release branches

    def test_screenshot_needs_a_session_or_a_token(self):
        from django.contrib.auth.models import AnonymousUser
        from django.http import Http404
        from releases import api
        request = self.factory.get("/api/release-images/1")
        request.user = AnonymousUser()
        self.assertEqual(api.release_image(request, 1).status_code, 401)
        request.user = mock.Mock(is_authenticated=True, must_change_password=True)
        self.assertEqual(api.release_image(request, 1).status_code, 401)
        request.user = mock.Mock(is_authenticated=True, must_change_password=False)
        with mock.patch("releases.api.ReleaseImage.objects.filter") as images, self.assertRaises(Http404):
            images.return_value.first.return_value = None
            api.release_image(request, 1)


class RemovedChangeTests(SimpleTestCase):
    """A change an admin deletes or renames is remembered, so the branch sync doesn't add its commit again."""

    def setUp(self):
        self.item = mock.MagicMock(jira_id=None, title="Page headings", category="BUG_FIX")
        mock.patch("releases.api.transaction.atomic").start()
        mock.patch("releases.api._edited").start()
        mock.patch("releases.api.one_release_json", return_value={}).start()
        mock.patch("releases.api.ReleaseItem.objects").start().select_related.return_value.filter.return_value \
            .first.return_value = self.item
        self.remember = mock.patch("releases.api.release_sync.remember_removed").start()
        self.addCleanup(mock.patch.stopall)

    def send(self, method, **data):
        request = getattr(APIRequestFactory(), method)("/x", data, format="json")
        force_authenticate(request, user=FakeUser(admin=True))
        self.assertEqual(api.item_detail(request, 1).status_code, 200)
        return [c.args[1:] for c in self.remember.call_args_list]

    def test_deleted(self):
        self.assertEqual(self.send("delete"), [(None, "Page headings")])

    def test_renamed(self):
        self.assertIn((None, "Page headings"), self.send("patch", category="BUG_FIX", title="Headings show whole letters"))

    def test_given_a_jira_id(self):
        self.assertIn((None, "Page headings"), self.send("patch", category="BUG_FIX", title="Page headings", jiraId="CT-1"))

    def test_same_title_is_not_remembered(self):
        self.assertEqual(self.send("patch", category="BUG_FIX", title="Page headings", description="More"), [])


class PublicReadTests(SimpleTestCase):
    """The public release notes: anyone may read them while PUBLIC_RELEASE_NOTES=true, without Jira numbers."""

    factory = APIRequestFactory()

    def setUp(self):
        product = FakeProduct()
        self.public_product = mock.patch("releases.api.products.from_public_request", return_value=product).start()
        mock.patch("releases.api.release_sync.sync_in_background").start()
        mock.patch("releases.api.all_releases_json", return_value=[RELEASE]).start()
        mock.patch("releases.api.one_release_json",
                   side_effect=lambda **lookup: RELEASE if lookup == {"version": "11.1", "product": product} else None).start()
        self.addCleanup(mock.patch.stopall)

    @override_settings(PUBLIC_RELEASE_NOTES=True)
    def test_list_is_public_without_jira_numbers(self):
        response = api.public_releases(self.factory.get("/api/public/releases"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["title"] for item in response.data[0]["items"]], ["Fix login loop", "Bulk <edit>"])
        self.assertNotIn("CT-367", str(response.data))
        self.assertNotIn("approved", str(response.data))
        self.assertEqual(RELEASE["items"][0]["jiraId"], "CT-367")  # the signed-in JSON is left as it was

    def ask(self, question):
        return api.public_assistant_ask(self.factory.post("/api/public/assistant/ask?key=k", {"question": question}, format="json"))

    def test_the_robot_answers_without_jira(self):
        hidden = mock.patch("releases.api.scope.hidden_menus", return_value=[]).start()
        mock.patch("releases.services.app_assistant.all_releases_json", return_value=[RELEASE]).start()
        counts = mock.patch("integrations.api.release_counts").start()
        with override_settings(PUBLIC_RELEASE_NOTES=False):
            self.assertEqual(self.ask("latest").status_code, 404)
        with override_settings(PUBLIC_RELEASE_NOTES=True):
            for question in ("latest", "bug fixes", "find login", "CT-367", "open tickets", "bugs", "help", "compare 11.1 and 11.1"):
                body = self.ask(question).data
                self.assertNotIn("CT-", str(body), question)
                self.assertNotIn("/jira", str(body), question)
                self.assertNotIn("Open tickets", str(body), question)
            self.assertIn("Fix login loop", self.ask("find login").data["text"])
            counts.assert_not_called()
            hidden.return_value = ["robot"]
            self.assertEqual(self.ask("latest").status_code, 404)

    @override_settings(PUBLIC_RELEASE_NOTES=True)
    def test_the_header_gets_the_name_latest_version_and_robot(self):
        mock.patch("releases.api.scope.hidden_menus", return_value=["robot"]).start()
        rows = mock.patch("releases.api.ReleaseVersion.objects.filter").start()
        rows.return_value.values_list.return_value.first.return_value = "11.1"
        self.assertEqual(api.public_product(self.factory.get("/api/public/product")).data,
                         {"label": "iCRM", "latestVersion": "11.1", "robot": False})

    @override_settings(PUBLIC_RELEASE_NOTES=True)
    def test_one_version_and_unknown_version(self):
        response = api.public_release_by_version(self.factory.get("/api/public/releases/version/11.1"), version="11.1")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("jiraId", response.data["items"][0])
        response = api.public_release_by_version(self.factory.get("/api/public/releases/version/9"), version="9")
        self.assertEqual(response.status_code, 404)
        with mock.patch.object(api.scope, "hidden_versions", return_value={"11.1"}):  # its release branch was removed
            response = api.public_release_by_version(self.factory.get("/api/public/releases/version/11.1"), version="11.1")
        self.assertEqual(response.status_code, 404)

    def test_screenshots_use_the_public_url(self):
        from .services.release_json import public_release_json
        release = {**RELEASE, "images": [{"id": 7, "url": "/api/release-images/7", "caption": None}],
                   "items": [{**RELEASE["items"][0], "images": [{"id": 8, "url": "/api/release-images/8", "caption": "x"}]}]}
        public = public_release_json([release])[0]
        self.assertEqual(public["images"][0]["url"], "/api/public/release-images/7")
        self.assertEqual(public["items"][0]["images"][0]["url"], "/api/public/release-images/8")

    @override_settings(PUBLIC_RELEASE_NOTES=False)
    def test_switched_off_is_404(self):
        from django.http import Http404
        self.assertEqual(api.public_releases(self.factory.get("/api/public/releases")).status_code, 404)
        self.assertEqual(api.public_release_by_version(self.factory.get("/x"), version="11.1").status_code, 404)
        with self.assertRaises(Http404):
            api.public_release_image(self.factory.get("/api/public/release-images/1"), 1)

    @override_settings(PUBLIC_RELEASE_NOTES=True)
    def test_a_version_with_drafts_only_is_not_public(self):
        drafts = {**RELEASE, "items": [{**i, "approved": False} for i in RELEASE["items"]]}
        self.assertEqual(public_release_json([drafts]), [])
        with mock.patch("releases.api.one_release_json", return_value=drafts):
            response = api.public_release_by_version(self.factory.get("/x"), version="11.1")
        self.assertEqual(response.status_code, 404)

    @override_settings(PUBLIC_RELEASE_NOTES=True)
    def test_screenshots_of_drafts_are_not_public(self):
        from django.http import Http404
        served = mock.patch("releases.api._image_response", return_value="served").start()
        rows = mock.patch("releases.api.ReleaseImage.objects.filter").start().return_value.select_related.return_value
        gallery = mock.patch("releases.api.ReleaseItem.objects.filter").start().return_value.exists

        def item(approved, title="Fix"):
            return mock.Mock(release_item_id=1, release_item=ReleaseItem(title=title, approved=approved))
        for image, approved_in_version, shown in (
                (item(True), True, True), (item(False), True, False), (item(True, "Mail a.person@bank.com"), True, False),
                (mock.Mock(release_item_id=None), True, True), (mock.Mock(release_item_id=None), False, False)):
            rows.first.return_value, gallery.return_value = image, approved_in_version
            if shown:
                self.assertEqual(api.public_release_image(self.factory.get("/x"), 1), "served")
            else:
                with self.assertRaises(Http404):
                    api.public_release_image(self.factory.get("/x"), 1)
        self.assertEqual(served.call_count, 2)

    @override_settings(PUBLIC_RELEASE_NOTES=True)
    def test_public_screenshot_needs_no_sign_in(self):
        from django.contrib.auth.models import AnonymousUser
        from django.http import Http404
        request = self.factory.get("/api/public/release-images/1")
        request.user = AnonymousUser()
        with mock.patch("releases.api.ReleaseImage.objects.filter") as images, self.assertRaises(Http404):
            images.return_value.select_related.return_value.first.return_value = None  # reaches the lookup: no 401
            api.public_release_image(request, 1)

    @override_settings(PUBLIC_RELEASE_NOTES=True)
    def test_a_screenshot_of_another_product_is_not_served(self):
        from django.http import Http404
        with mock.patch("releases.api.ReleaseImage.objects.filter") as images, self.assertRaises(Http404):
            images.return_value.select_related.return_value.first.return_value = None
            api.public_release_image(self.factory.get("/api/public/release-images/1?key=abc"), 1)
        images.assert_called_with(pk=1, release_version__product_id=1)

    def test_public_json_hides_the_product_id_and_keeps_the_key_on_screenshots(self):
        release = {**RELEASE, "images": [{"id": 7, "url": "/api/release-images/7", "caption": None}]}
        from .services.release_json import public_release_json
        public = public_release_json([release], "k3yK3yK3y")[0]
        self.assertNotIn("productId", public)
        self.assertEqual(public["images"][0]["url"], "/api/public/release-images/7?key=k3yK3yK3y")

    @override_settings(PUBLIC_RELEASE_NOTES=True)
    def test_signed_in_endpoints_still_need_sign_in(self):
        self.assertEqual(api.list_releases(self.factory.get("/api/releases")).status_code, 401)


MP4 = mp4()


class VideoTests(SimpleTestCase):
    """Short MP4 / WebM videos are uploaded and shown like screenshots, up to 25 MB."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        override = override_settings(IMAGE_DIR=Path(self.tmp.name))
        override.enable()
        self.addCleanup(override.disable)

    def test_mp4_and_webm_are_recognised_from_the_bytes(self):
        from .services import image_store
        self.assertEqual(image_store.sniff(MP4), "video/mp4")
        self.assertEqual(image_store.sniff(WEBM), "video/webm")
        name, content_type = image_store.save_bytes(MP4)
        self.assertTrue(name.endswith(".mp4"))
        self.assertEqual(content_type, "video/mp4")
        self.assertIsNotNone(image_store.path_for(name))

    def test_size_limits_are_25_mb_for_videos_and_10_mb_for_images(self):
        from .services import image_store
        image_store.save_bytes(mp4(11 * 1024 * 1024))  # over the image limit, fine for a video
        with self.assertRaisesMessage(image_store.ImageError, "larger than 25 MB"):
            image_store.save_bytes(mp4(25 * 1024 * 1024))
        with self.assertRaisesMessage(image_store.ImageError, "larger than 10 MB"):
            image_store.save_bytes(GIF + b"\x00" * (10 * 1024 * 1024))
        image_store.save_bytes(GIF + b"\x00" * (9 * 1024 * 1024))

    def test_word_documents_cannot_carry_videos(self):
        import base64
        from .services import image_store
        with self.assertRaises(image_store.ImageError):
            image_store.to_data_url(MP4)
        with self.assertRaises(image_store.ImageError):
            image_store.save_data_url(f"data:image/png;base64,{base64.b64encode(MP4).decode()}")

    def test_range_requests_get_that_part_only(self):
        from .services import image_store
        name, _ = image_store.save_bytes(MP4)
        image = mock.Mock(file_name=name, content_type="video/mp4")
        factory = APIRequestFactory()
        with mock.patch("releases.api.ReleaseImage.objects.filter") as images:
            images.return_value.first.return_value = image
            whole = api._image_response(factory.get("/x"), 1, "private")
            self.assertEqual(whole.status_code, 200)
            self.assertEqual(whole["Accept-Ranges"], "bytes")
            whole.close()
            part = api._image_response(factory.get("/x", HTTP_RANGE="bytes=4-11"), 1, "private")
            self.assertEqual(part.status_code, 206)
            self.assertEqual(part["Content-Range"], f"bytes 4-11/{len(MP4)}")
            self.assertEqual(b"".join(part.streaming_content), b"ftypmp42")

    def test_byte_ranges(self):
        self.assertEqual(api._byte_range("bytes=0-", 100), (0, 99))
        self.assertEqual(api._byte_range("bytes=10-2000", 100), (10, 99))
        self.assertEqual(api._byte_range("bytes=-10", 100), (90, 99))
        self.assertIsNone(api._byte_range("bytes=200-", 100))
        self.assertIsNone(api._byte_range("bytes=0-1,5-6", 100))  # several ranges: the whole file instead
        self.assertIsNone(api._byte_range("", 100))


class LatestVersionTests(SimpleTestCase):
    """Latest is the released version with the highest number, compared part by part as numbers."""

    def test_version_numbers_compare_as_numbers(self):
        from .services.latest import version_key
        ordered = ["10.8.5", "10.9", "10.9.0", "10.10.0", "11.1"]
        self.assertEqual(sorted(reversed(ordered), key=version_key), ordered)
        self.assertGreater(version_key("10.9.0"), version_key("10.8.5"))
        self.assertGreater(version_key("2.0"), version_key("1.99.99"))


class ProductTests(SimpleTestCase):
    """The product of a request, and products added and removed by admins (database mocked)."""

    factory = APIRequestFactory()

    def setUp(self):
        self.audit = mock.patch("releases.api.record").start()
        self.objects = mock.patch("releases.products.Product.objects").start()
        self.addCleanup(mock.patch.stopall)

    def test_the_header_or_query_picks_the_product_and_none_means_the_first(self):
        from rest_framework.request import Request
        from rest_framework.exceptions import ValidationError
        from . import products
        iuc = FakeProduct(2, "IUC")
        lookup = self.objects.select_related.return_value.filter
        lookup.return_value.first.return_value = iuc
        self.assertIs(products.from_request(Request(self.factory.get("/api/x", HTTP_X_PRODUCT="2"))), iuc)
        lookup.assert_called_with(pk="2")
        self.assertIs(products.from_request(Request(self.factory.get("/api/x?product=2"))), iuc)
        self.objects.filter.return_value.first.return_value = FakeProduct()
        self.assertEqual(products.from_request(Request(self.factory.get("/api/x"))).name, "iCRM")
        self.objects.filter.assert_called_with(parent__isnull=True)  # none picked: the first product, not a client
        for bad in ("abc", "2; DROP"):
            with self.assertRaises(ValidationError):
                products.from_request(Request(self.factory.get("/api/x", HTTP_X_PRODUCT=bad)))
        lookup.return_value.first.return_value = None  # removed meanwhile
        with self.assertRaises(ValidationError):
            products.from_request(Request(self.factory.get("/api/x", HTTP_X_PRODUCT="9")))

    def call(self, view, user, method="post", data=None, **kwargs):
        request = getattr(self.factory, method)("/api/x", data or {}, format="json")
        force_authenticate(request, user=user)
        return view(request, **kwargs)

    def test_only_admins_add_and_remove(self):
        self.assertEqual(self.call(api.add_product, VIEWER, data={"name": "New"}).status_code, 403)
        self.assertEqual(self.call(api.remove_product, VIEWER, method="delete", product_id=2).status_code, 403)

    def test_one_with_releases_or_clients_and_the_last_product_stay(self):
        with mock.patch("releases.api.Product.objects") as objects:
            product = mock.Mock(parent_id=None, releases=mock.Mock(count=mock.Mock(return_value=2)),
                                clients=mock.Mock(count=mock.Mock(return_value=0)))
            product.name = product.label = "IUC"
            objects.select_related.return_value.filter.return_value.first.return_value = product
            remove = lambda: self.call(api.remove_product, ADMIN, method="delete", product_id=2)  # noqa: E731
            response = remove()
            self.assertEqual(response.status_code, 400)
            self.assertIn("2 release version(s)", response.data["detail"])
            product.releases.count.return_value = 0
            product.clients.count.return_value = 3
            self.assertIn("3 client(s)", remove().data["detail"])
            product.clients.count.return_value = 0
            objects.filter.return_value.count.return_value = 1
            self.assertEqual(remove().status_code, 400)
            product.delete.assert_not_called()
            objects.filter.return_value.count.return_value = 3
            self.assertEqual(remove().status_code, 204)
            product.delete.assert_called_once()
            self.assertEqual(self.audit.call_args.kwargs["target"], "IUC")

    def test_a_client_can_be_the_last_of_its_product(self):
        with mock.patch("releases.api.Product.objects") as objects:
            client = mock.Mock(parent_id=1, releases=mock.Mock(count=mock.Mock(return_value=0)),
                               clients=mock.Mock(count=mock.Mock(return_value=0)), label="IUC – Client A")
            objects.select_related.return_value.filter.return_value.first.return_value = client
            objects.filter.return_value.count.return_value = 1  # only one product: doesn't matter for a client
            self.assertEqual(self.call(api.remove_product, ADMIN, method="delete", product_id=5).status_code, 204)

    def test_names_are_trimmed_and_unique_within_their_product(self):
        with mock.patch("releases.api.Product.objects") as objects:
            objects.filter.return_value.exists.return_value = True
            response = self.call(api.add_product, ADMIN, data={"name": "  icrm "})
            self.assertEqual(response.status_code, 400)
            objects.filter.assert_called_with(parent=None, name__iexact="icrm")
            objects.filter.return_value.exists.return_value = False
            objects.aggregate.return_value = {"m": 3}
            objects.create.return_value = FakeProduct(4, "Sales   Audit 2")
            self.assertEqual(self.call(api.add_product, ADMIN, data={"name": "Sales   Audit 2"}).status_code, 201)
            objects.create.assert_called_with(name="Sales Audit 2", parent=None, display_order=4)

    def test_a_client_is_added_to_a_product_never_to_a_client(self):
        with mock.patch("releases.api.Product.objects") as objects:
            iuc = FakeProduct(2, "IUC")
            objects.filter.return_value.first.return_value = iuc
            objects.filter.return_value.exists.return_value = False
            objects.aggregate.return_value = {"m": 3}
            created = FakeProduct(7, "Client A")
            created.label = "IUC – Client A"
            objects.create.return_value = created
            response = self.call(api.add_product, ADMIN, data={"name": "Client A", "parentId": 2})
            self.assertEqual(response.status_code, 201, response.data)
            objects.filter.assert_any_call(pk=2, parent__isnull=True)
            objects.create.assert_called_with(name="Client A", parent=iuc, display_order=4)
            self.assertEqual(self.audit.call_args.kwargs["target"], "IUC – Client A")
            objects.filter.return_value.first.return_value = None  # 7 is a client, not a product
            self.assertEqual(self.call(api.add_product, ADMIN, data={"name": "Sub", "parentId": 7}).status_code, 400)

    def test_release_files_and_emails_carry_the_product_name(self):
        mock.patch("integrations.credentials.stored", return_value={}).start()
        iuc = {**RELEASE, "productName": "IUC"}
        self.assertEqual(release_email.file_name(iuc), "IUC-release-notes-11.1.docx")
        self.assertEqual(release_email.file_name({**RELEASE, "productName": "iCRM – Citi Trends"}), "Citi_Trends-release-notes-11.1.docx")
        self.assertIn("IUC Release 11.1", document_xml(release_email.notes_docx(iuc)))


class PublicKeyTests(SimpleTestCase):
    """The public page names its product by a key that can't be guessed, never by its id."""

    factory = APIRequestFactory()

    def setUp(self):
        self.objects = mock.patch("releases.products.Product.objects").start()
        self.addCleanup(mock.patch.stopall)

    def pick(self, url):
        from rest_framework.request import Request
        from . import products
        return products.from_public_request(Request(self.factory.get(url)))

    def test_the_key_picks_the_product_and_no_key_the_first(self):
        client = FakeProduct(4, "Client A")
        self.objects.select_related.return_value.filter.return_value.first.return_value = client
        self.assertIs(self.pick("/api/public/releases?key=Ab3_-xYz9QwErTy1"), client)
        self.objects.select_related.return_value.filter.assert_called_with(public_key="Ab3_-xYz9QwErTy1")
        self.objects.filter.return_value.first.return_value = FakeProduct()
        self.assertEqual(self.pick("/api/public/releases").name, "iCRM")

    def test_ids_headers_and_unknown_keys_are_404(self):
        from rest_framework.exceptions import NotFound
        self.objects.select_related.return_value.filter.return_value.first.return_value = None
        self.objects.filter.return_value.first.return_value = FakeProduct()
        for url in ("/api/public/releases?key=Ab3_-xYz9QwErTy1", "/api/public/releases?key=2",
                    "/api/public/releases?key=%27%3B--"):
            with self.assertRaises(NotFound):
                self.pick(url)
        # An id in the header or ?product= is ignored: the first product, not product 2.
        from rest_framework.request import Request
        from . import products
        request = Request(self.factory.get("/api/public/releases?product=2", HTTP_X_PRODUCT="2"))
        self.assertEqual(products.from_public_request(request).name, "iCRM")

    def test_only_admins_see_the_keys(self):
        from . import products
        product = FakeProduct()
        product.public_key = "Ab3_-xYz9QwErTy1"
        self.assertNotIn("publicKey", products.product_json(product))
        self.assertIsNone(products.product_json(product)["parentName"])
        self.assertEqual(products.product_json(product, admin=True)["publicKey"], "Ab3_-xYz9QwErTy1")

    def test_product_list_needs_sign_in_and_new_link_needs_admin(self):
        self.assertEqual(api.list_products(self.factory.get("/api/products")).status_code, 401)
        request = self.factory.post("/api/admin/products/2/public-key")
        force_authenticate(request, user=VIEWER)
        self.assertEqual(api.new_public_key(request, product_id=2).status_code, 403)


class EmailSettingsTests(SimpleTestCase):
    """Saved To / Cc addresses per product or client, and saved messages (the database is mocked)."""
    factory = APIRequestFactory()

    def setUp(self):
        self.audit = mock.patch("releases.api.record").start()
        self.product = FakeProduct(id=9, name="iCRM – Citi")
        mock.patch("releases.api.products.from_request", return_value=self.product).start()
        self.contacts = mock.patch("releases.api.EmailContact").start()
        self.contacts.TO, self.contacts.CC = "TO", "CC"
        self.contacts.objects.filter.return_value.__iter__.side_effect = lambda: iter([])  # no saved addresses
        self.templates = mock.patch("releases.api.EmailTemplate").start()
        self.templates.objects.all.return_value = []
        mock.patch("releases.api._logos_json", return_value=[]).start()
        self.addCleanup(mock.patch.stopall)

    def call(self, view, user=ADMIN, *, method="post", data=None, **kwargs):
        request = getattr(self.factory, method)("/api/x", data or {}, format="json" if method != "get" else None)
        force_authenticate(request, user=user)
        return view(request, **kwargs)

    def test_typed_addresses_are_saved_for_the_selected_client_once(self):
        self.contacts.objects.filter.return_value.values_list.return_value = ["ops@citi.test"]
        response = self.call(api.email_contact_add, data={"kind": "cc", "emails": ["OPS@citi.test", "lead@citi.test", "lead@citi.test"]})
        self.assertEqual(response.status_code, 201)
        saved = self.contacts.objects.bulk_create.call_args.args[0]
        self.assertEqual(len(saved), 1)
        self.assertEqual(self.contacts.call_args.kwargs, {"product": self.product, "kind": "CC", "email": "lead@citi.test"})
        self.assertEqual(self.call(api.email_contact_add, data={"kind": "to", "emails": ["not-an-address"]}).status_code, 400)
        self.assertEqual(self.call(api.email_contact_add, data={"kind": "bcc", "emails": ["a@b.test"]}).status_code, 400)

    def test_an_address_of_another_client_cannot_be_removed(self):
        self.contacts.objects.filter.return_value.first.return_value = None
        self.assertEqual(self.call(api.email_contact_remove, method="delete", contact_id=3).status_code, 404)
        self.contacts.objects.filter.assert_any_call(pk=3, product=self.product)

    def test_messages_have_unique_names(self):
        self.templates.objects.filter.return_value.exists.return_value = True
        self.assertEqual(self.call(api.email_template_add, data={"name": "Monthly", "message": "Hi"}).status_code, 400)
        self.templates.objects.filter.return_value.exists.return_value = False
        self.assertEqual(self.call(api.email_template_add, data={"name": " Monthly ", "message": "Hi"}).status_code, 201)
        self.assertEqual(self.templates.objects.create.call_args.kwargs["name"], "Monthly")
        self.assertEqual(self.call(api.email_template_add, data={"name": "x", "message": "y" * 2001}).status_code, 400)

    def test_only_admins(self):
        for view, kwargs in ((api.email_contact_add, {}), (api.email_template_add, {})):
            self.assertEqual(self.call(view, VIEWER, data={}, **kwargs).status_code, 403)
        self.assertEqual(self.call(api.email_settings, VIEWER, method="get").status_code, 403)


def _reply(text, stop_reason="end_turn"):
    usage = mock.Mock(input_tokens=10, cache_read_input_tokens=0, output_tokens=5)
    return mock.Mock(content=[mock.Mock(type="text", text=text)], stop_reason=stop_reason, usage=usage, model="claude-opus-5-5")


@override_settings(ANTHROPIC_API_KEY="sk-test", AI_MODEL="claude-opus-5-5", AI_USE_LOCAL_SIGN_IN=False)
class AiAssistantTests(SimpleTestCase):
    """Claude calls (the SDK client is mocked: nothing leaves the machine)."""
    factory = APIRequestFactory()

    def setUp(self):
        mock.patch("integrations.credentials.stored", return_value={}).start()
        self.client_ = mock.patch("releases.services.ai_assistant.anthropic.Anthropic").start().return_value
        self.stream = self.client_.beta.messages.stream
        self.stream.return_value.__enter__.return_value.get_final_message.return_value = _reply("**11.1** fixed it [CT-367].")
        mock.patch("releases.api.products.from_request", return_value=FakeProduct()).start()
        mock.patch("releases.api.all_releases_json", return_value=[RELEASE]).start()
        self.addCleanup(mock.patch.stopall)

    def call(self, view, user=ADMIN, data=None):
        request = self.factory.post("/api/x", data or {}, format="json")
        force_authenticate(request, user=user)
        return view(request)

    def test_chat_answers_from_the_release_notes_with_them_cached(self):
        history = [{"role": "assistant", "content": "Hi!"}, {"role": "user", "content": "And 11.0?"},
                   {"role": "assistant", "content": "Nothing."}]
        response = self.call(api.ai_chat, VIEWER, {"question": "Which version fixed the login loop?", "history": history})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["answer"], "**11.1** fixed it [CT-367].")
        kwargs = self.stream.call_args.kwargs
        self.assertEqual(kwargs["model"], "claude-opus-5-5")
        self.assertEqual(kwargs["fallbacks"], "default")
        context = kwargs["system"][1]
        self.assertEqual(context["cache_control"], {"type": "ephemeral"})
        self.assertIn("[CT-367] Fix login loop", context["text"])
        roles = [m["role"] for m in kwargs["messages"]]
        self.assertEqual(roles, ["user", "assistant", "user"])  # the greeting before the first question is dropped
        self.assertEqual(kwargs["messages"][-1]["content"], "Which version fixed the login loop?")

    def test_refusals_and_a_wrong_key_are_explained(self):
        self.stream.return_value.__enter__.return_value.get_final_message.return_value = _reply("", "refusal")
        response = self.call(api.ai_chat, VIEWER, {"question": "x"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("declined", response.data["detail"])
        self.stream.side_effect = __import__("anthropic").AuthenticationError(
            "bad key", response=mock.Mock(status_code=401, headers={}), body=None)
        self.assertIn("API key was refused", self.call(api.ai_chat, VIEWER, {"question": "x"}).data["detail"])

    @override_settings(ANTHROPIC_API_KEY="")
    def test_without_a_key_nothing_is_sent(self):
        response = self.call(api.ai_chat, VIEWER, {"question": "x"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("not set up", response.data["detail"])
        self.stream.assert_not_called()

    def test_summary_of_a_draft_is_structured(self):
        self.stream.return_value.__enter__.return_value.get_final_message.return_value = _reply(
            '{"summary": "Faster exports.", "highlights": ["Bulk edit", " "]}')
        draft = {"version": "12.0", "items": [{"category": "NEW_FEATURE", "title": "Bulk edit", "description": ""}]}
        response = self.call(api.ai_release_summary, ADMIN, draft)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"summary": "Faster exports.", "highlights": ["Bulk edit"]})
        self.assertEqual(self.stream.call_args.kwargs["output_config"]["format"]["type"], "json_schema")
        self.assertNotIn("CT-367", self.stream.call_args.kwargs["messages"][0]["content"])
        self.assertEqual(self.call(api.ai_release_summary, VIEWER, draft).status_code, 403)
        self.assertEqual(self.call(api.ai_release_summary, ADMIN, {"version": "12.0"}).status_code, 400)

    def test_email_message_for_a_release(self):
        mock.patch("releases.api.one_release_json", return_value=RELEASE).start()
        self.stream.return_value.__enter__.return_value.get_final_message.return_value = _reply("Hello team, 11.1 is out.")
        response = self.call(api.ai_email_message, ADMIN, {"releaseId": 5, "instructions": "Mention the webinar"})
        self.assertEqual(response.data, {"message": "Hello team, 11.1 is out."})
        prompt = self.stream.call_args.kwargs["messages"][0]["content"]
        self.assertIn("Mention the webinar", prompt)
        self.assertNotIn("Unfinished draft", prompt)

    def test_very_long_notes_leave_old_versions_out_and_say_so(self):
        from releases.services import ai_assistant
        old = {**RELEASE, "version": "1.0", "description": "x" * 2000}
        with mock.patch.object(ai_assistant, "MAX_CONTEXT_CHARS", 1000):
            text, left_out = ai_assistant._context("iCRM", [RELEASE, old])
        self.assertEqual(left_out, ["1.0"])
        self.assertIn("Not included (too long to send): versions 1.0", text)


class DocxPictureTests(SimpleTestCase):
    """Screenshots go into the Word document as pictures."""
    PNG = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + (2000).to_bytes(4, "big") + (500).to_bytes(4, "big") + b"\x08\x06\0\0\0"
    JPEG = (b"\xff\xd8\xff\xe0\x00\x04ab" + b"\xff\xc0\x00\x0b\x08" + (30).to_bytes(2, "big") + (40).to_bytes(2, "big") + b"\x01\x01\x11\0")
    GIF = b"GIF89a" + (7).to_bytes(2, "little") + (9).to_bytes(2, "little")

    def build(self, pictures, images=()):
        import io
        import zipfile
        from releases.services import release_docx
        data = release_docx.build(title="T", when="W", summary=None, highlights=[], known_issues=[], upgrade_notes=[], images=images,
                                  sections=[("New", [{"title": "A", "description": "d", "jiraId": "CT-1", "pictures": pictures}])])
        return zipfile.ZipFile(io.BytesIO(data))

    def test_sizes(self):
        from releases.services.release_docx import image_size
        self.assertEqual(image_size(self.PNG, "image/png"), (2000, 500))
        self.assertEqual(image_size(self.JPEG, "image/jpeg"), (40, 30))
        self.assertEqual(image_size(self.GIF, "image/gif"), (7, 9))
        for broken in (b"", b"\xff\xd8", b"\xff\xd8\xff\xff\xff", self.JPEG[:12]):
            self.assertIsNone(image_size(broken, "image/jpeg"))

    def test_pictures_are_in_the_document(self):
        import xml.etree.ElementTree as ET
        docx = self.build([{"data": self.PNG, "contentType": "image/png", "caption": 'The "new" <screen>'},
                           {"data": b"RIFF", "contentType": "image/webp", "caption": None}],
                          images=[{"data": self.JPEG, "contentType": "image/jpeg", "caption": None}])
        self.assertEqual([n for n in docx.namelist() if "media" in n], ["word/media/image1.jpg", "word/media/image2.png"])
        self.assertEqual(docx.read("word/media/image2.png"), self.PNG)
        for name in ("word/document.xml", "word/_rels/document.xml.rels", "[Content_Types].xml"):
            ET.fromstring(docx.read(name))
        document = docx.read("word/document.xml").decode()
        self.assertIn('r:embed="rIdImage2"', document)
        self.assertIn('cx="5800000" cy="1450000"', document)  # shrunk to the text width, same shape
        self.assertIn('Id="rIdImage2"', docx.read("word/_rels/document.xml.rels").decode())

    def test_files_are_read_for_the_releases_pictures(self):
        import tempfile
        from pathlib import Path
        from releases.services import release_email
        name = "a" * 32 + ".png"
        with tempfile.TemporaryDirectory() as folder, self.settings(IMAGE_DIR=folder), \
                mock.patch.object(release_email, "ReleaseImage") as model:
            Path(folder, name).write_bytes(self.PNG)
            model.objects.filter.return_value.values_list.return_value = [(5, name), (6, "b" * 32 + ".png")]
            image = {"contentType": "image/png", "caption": None}
            release = release_email._with_pictures({"images": [], "items": [{"images": [{"id": 5, **image}, {"id": 6, **image}]}]})
        self.assertEqual([p["data"] for p in release["items"][0]["pictures"]], [self.PNG])


class CutDescriptionTests(SimpleTestCase):
    def test_only_a_long_jira_text_ending_in_dots(self):
        from releases.models import ReleaseItem
        from releases.services.release_json import is_cut
        long = "x" * 1990
        for description, jira, cut in [(long + "…", "CT-1", True), (long, "CT-1", False), (long + "…", None, False),
                                       ("short…", "CT-1", False), (None, "CT-1", False)]:
            self.assertIs(is_cut(ReleaseItem(description=description, jira_id=jira)), cut)


class AssignedProductTests(SimpleTestCase):
    """Users and Jira viewers see only the products assigned to them, and only the chosen Jira projects of each."""
    factory = APIRequestFactory()
    USER = FakeUser()

    def setUp(self):
        self.allowed = mock.patch("releases.access.for_user", return_value={1: ["CT"]}).start()
        mock.patch("releases.api.release_sync.sync_in_background").start()
        self.addCleanup(mock.patch.stopall)

    def get(self, view, **kwargs):
        request = self.factory.get("/api/x", headers={"X-Product": "2"})
        force_authenticate(request, user=self.USER)
        return view(request, **kwargs)

    def test_only_the_projects_changes_are_left(self):
        from releases import access
        shared = access.limit_release(RELEASE, ["CT"])
        self.assertEqual([i["jiraId"] for i in shared["items"]], ["CT-367", "CT-900"])
        self.assertEqual((shared["description"], shared["highlights"], shared["knownIssues"]), ("", [], []))
        self.assertEqual(access.limit_release({**RELEASE, "isClient": True}, ["CT"])["highlights"], RELEASE["highlights"])
        self.assertEqual(access.limit_releases([RELEASE], ["IBP"]), [])
        self.assertEqual(access.limit_releases([RELEASE], []), [RELEASE])

    def test_a_release_of_another_product_is_not_found(self):
        with mock.patch("releases.api.one_release_json", return_value=RELEASE):
            self.assertEqual(len(self.get(api.release_by_id, release_id=5).data["items"]), 2)
            for allowed in ({2: []}, {}, {1: ["IBP"]}):
                self.allowed.return_value = allowed
                self.assertEqual(self.get(api.release_by_id, release_id=5).status_code, 404, allowed)

    def test_another_product_is_refused_and_nothing_assigned_says_so(self):
        with mock.patch("releases.products.Product.objects") as rows:
            rows.select_related.return_value.filter.return_value.first.return_value = FakeProduct(2, "IUC")
            self.assertEqual(self.get(api.list_releases).status_code, 400)
        self.allowed.return_value = {}
        response = self.get(api.list_releases)
        self.assertEqual(response.status_code, 403)
        self.assertIn("No product or client is assigned", response.data["detail"])

    def test_the_picker_lists_only_assigned_products(self):
        with mock.patch("releases.products.products", return_value=[FakeProduct(1), FakeProduct(2, "IUC")]):
            self.assertEqual([p["id"] for p in self.get(api.list_products).data], [1])

    def test_screenshots_follow_the_notes(self):
        def image(product_id, key, parent=None):
            item = mock.Mock(jira_id=key) if key else None
            return mock.Mock(release_item=item, release_item_id=key and 1,
                             release_version=mock.Mock(product_id=product_id, product=mock.Mock(parent_id=parent)))
        for found, seen in ((image(1, "CT-1"), True), (image(1, "IBP-1"), False), (image(2, "CT-1"), False),
                            (image(1, None), False), (image(1, None, parent=9), True), (None, False)):
            with mock.patch("releases.api.ReleaseImage.objects") as rows:
                rows.select_related.return_value.filter.return_value.first.return_value = found
                self.assertEqual(api._may_see_image(self.USER, 1), seen)
