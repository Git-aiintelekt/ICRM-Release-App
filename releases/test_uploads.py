"""Uploaded files: what they really are (file_check), and pictures and videos in emails (email_links, pack). No database."""
import io
import os
import re
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from unittest import mock

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from integrations.tests.fakes import FakeUser

from . import api
from .sample_media import GIF, JPEG, WEBM, WEBP, box, mp4, png
from .services import email_links, file_check, image_store, release_email
from .tests import RELEASE

ADMIN, VIEWER = FakeUser(admin=True), FakeUser(jira=True)
MB = 1024 * 1024
SAMPLES = {"image/png": png(), "image/jpeg": JPEG, "image/gif": GIF, "image/webp": WEBP, "video/mp4": mp4(), "video/webm": WEBM}
SCRIPTS = (b"<script>alert(1)</script>", b"<?php system($_GET[0]); ?>", b'<img src=x onerror="alert(1)">', b"<ScRiPt src=//x>")


def zipped(**files) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return out.getvalue()


DOCX = zipped(**{"[Content_Types].xml": "<Types/>", "word/document.xml": "<w/>"})


class MediaCheckTests(SimpleTestCase):
    def refused(self, data, content_type, words=""):
        with self.assertRaisesMessage(file_check.FileCheckError, words):
            file_check.clean_media(data, content_type)

    def test_real_files_are_kept_as_they_are(self):
        for content_type, data in SAMPLES.items():
            with self.subTest(content_type):
                self.assertEqual(image_store.sniff(data), content_type)
                self.assertEqual(file_check.clean_media(data, content_type), data)

    def test_a_script_behind_the_first_bytes_is_refused(self):
        heads = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/gif": b"GIF89a",
                 "image/webp": b"RIFF\0\0\0\0WEBP", "video/mp4": b"\0\0\0\x18ftypmp42", "video/webm": b"\x1a\x45\xdf\xa3"}
        for content_type, head in heads.items():
            for rest in (*SCRIPTS, b"MZ\x90\0 a program", b"=1;alert(1)//", b""):
                with self.subTest(content_type, rest=rest):
                    self.refused(head + rest, content_type)

    def test_a_script_in_a_real_file_is_refused(self):
        for content_type, data in SAMPLES.items():
            for script in SCRIPTS:
                with self.subTest(content_type, script=script):
                    self.refused(data + script, content_type, "script code")
        self.refused(png(1, 1, (b"tEXt", b"Comment\0" + SCRIPTS[0])), "image/png", "script code")
        self.refused(mp4() + box(b"free", SCRIPTS[1]), "video/mp4", "script code")

    def test_what_follows_a_pictures_end_is_cut_off(self):
        for content_type in ("image/png", "image/jpeg", "image/gif", "image/webp"):
            with self.subTest(content_type):
                self.assertEqual(file_check.clean_media(SAMPLES[content_type] + zipped(a="x"), content_type), SAMPLES[content_type])

    def test_damaged_and_unfinished_files_are_refused(self):
        for content_type, data in SAMPLES.items():
            for cut in range(12, len(data) - 1):
                if content_type == "image/gif" and cut == len(data) - 1:
                    continue  # only the end mark is missing: allowed
                with self.subTest(content_type, cut=cut):
                    self.refused(data[:cut], content_type)
        self.refused(png().replace(b"IDAT", b"IDAX"), "image/png")
        self.refused(mp4().replace(b"vide", b"soun"), "video/mp4")  # no picture in it
        self.refused(WEBM.replace(b"webm", b"xxxx"), "video/webm")

    def test_a_small_file_that_unpacks_to_a_huge_picture_is_refused(self):
        self.refused(png(60_000, 60_000), "image/png", "too large to show")
        self.refused(png(11_000, 11_000), "image/png", "megapixels")

    def test_nothing_refused_is_stored(self):
        with tempfile.TemporaryDirectory() as folder, self.settings(IMAGE_DIR=folder):
            for data in (b"<svg onload='x()'/>", b"MZ", b"", png() + SCRIPTS[0], b"%PDF-1.7"):
                with self.assertRaises(image_store.ImageError):
                    image_store.save_bytes(data)
            self.assertEqual(list(Path(folder).iterdir()), [])


class AttachmentCheckTests(SimpleTestCase):
    def check(self, name, data):
        file_check.check_attachment(name, Path(name).suffix, data)

    def refused(self, name, data, words=""):
        with self.subTest(name, words=words), self.assertRaisesMessage(file_check.FileCheckError, words):
            self.check(name, data)

    def test_real_documents_pass(self):
        self.check("a.pdf", b"%PDF-1.7\n1 0 obj <</Type/Catalog/OpenAction[2 0 R/Fit]>> stream\n\x00/JS \xff\nendstream")
        self.check("a.docx", DOCX)
        self.check("a.zip", zipped(**{"notes/a.txt": "x", "a.docx": DOCX}))
        self.check("a.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "Macros are off".encode("utf-16-le"))
        self.check("a.csv", "Título;x\n".encode("cp1252"))
        self.check("a.txt", "Unicode".encode("utf-16"))

    def test_a_file_must_be_what_its_name_says(self):
        for suffix in ("pdf", "docx", "xlsx", "pptx", "doc", "xls", "ppt", "zip", "txt", "csv"):
            self.refused(f"a.{suffix}", b"MZ\x90\0\x03 a program", "isn't really")
        self.refused("a.xlsx", DOCX, "isn't really")

    def test_files_that_run_something_are_refused(self):
        self.refused("a.pdf", b"%PDF-1.7 <</S/JavaScript/JS(app.alert(1))>>", "script")
        self.refused("a.pdf", b"%PDF-1.7 <</S/J#61vaScript>>", "script")
        self.refused("a.pdf", b"%PDF-1.7 <</Type/ObjStm/Filter/FlateDecode>>stream\n" + zlib.compress(b"<</S/Launch>>") + b"\nendstream", "script")
        self.refused("a.pdf", b"%PDF-1.7 trailer<</Encrypt 5 0 R>>", "password")
        macros = zipped(**{"[Content_Types].xml": "", "word/document.xml": "", "word/vbaProject.bin": "x"})
        self.refused("a.docx", macros, "macros")
        self.refused("a.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "_VBA_PROJECT".encode("utf-16-le"), "macros")
        for inside in ("setup.exe", "docs/run.JS", "page.html", "more.zip", "x.docm", "invoice.pdf.scr"):
            self.refused("a.zip", zipped(**{inside: "x"}), "can't be sent")
        self.refused("a.zip", zipped(**{"a.docx": macros}), "macros")

    def test_a_zip_bomb_is_refused(self):
        with mock.patch.object(file_check, "MAX_UNZIPPED_BYTES", MB):
            self.refused("a.zip", zipped(**{"a.txt": b"\0" * (MB + 1)}), "unpacks to too much")


@override_settings(APP_BASE_URL="https://notes.test", EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
                   DEFAULT_FROM_EMAIL="bot@app.test", EMAIL_LINK_DAYS=90)
class EmailMediaTests(SimpleTestCase):
    """Many or large pictures and videos: the email stays under what mail servers take, and the rest are links."""
    factory = APIRequestFactory()

    def setUp(self):
        self.release = RELEASE
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        override = override_settings(EMAIL_FILE_DIR=self.folder / "email-files", IMAGE_DIR=self.folder / "release-images")
        override.enable()
        self.addCleanup(override.disable)
        self.audit = mock.patch("releases.api.record").start()
        mock.patch("releases.api.one_release_json", side_effect=lambda **lookup: self.release).start()
        mock.patch("integrations.scope.hidden_versions", return_value=set()).start()
        mock.patch("integrations.scope.archived_versions", return_value=set()).start()
        self.addCleanup(mock.patch.stopall)

    def post(self, view, data, user=ADMIN, format="json", **kwargs):
        request = self.factory.post("/api/x", data, format=format)
        force_authenticate(request, user=user)
        return view(request, **kwargs)

    def upload(self, name, content, user=ADMIN):
        return self.post(api.email_file_add, {"file": SimpleUploadedFile(name, content)}, user, "multipart")

    def send(self, view=api.email_release, **data):
        return self.post(view, {"to": ["a@x.test"], "message": "Out now", **data}, release_id=5)

    def open(self, url, **headers):
        self.assertTrue(url.startswith("https://notes.test/api/public/email-files/"))
        return api.email_linked_file(self.factory.get("/x", **headers), url.rsplit("/", 1)[1])

    def test_large_videos_and_many_pictures_are_sent_and_the_email_stays_small(self):
        media = [self.upload(f"clip{i}.mp4", mp4(24 * MB)).data["token"] for i in range(2)]
        media += [self.upload(f"shot{i}.png", png(1, 1, (b"teXt", bytes([i]) * (4 * MB)))).data["token"] for i in range(5)]
        shown = self.send(api.email_preview, media=media, notes=True)
        self.assertEqual(shown.status_code, 200, shown.data)
        self.assertEqual(mail.outbox, [])
        sent = self.send(media=media, notes=True)
        self.assertEqual(sent.status_code, 200, sent.data)
        self.assertEqual(sent.data["files"], ["shot0.png", "shot1.png"])
        self.assertEqual(sent.data["links"], ["clip0.mp4", "clip1.mp4", "shot2.png", "shot3.png", "shot4.png"])
        self.assertEqual([f["name"] for f in shown.data["files"]], sent.data["files"])
        self.assertLess(len(mail.outbox[0].message().as_bytes()), 25 * MB)  # 68 MB of files; Gmail takes 25 MB
        html = mail.outbox[0].alternatives[0][0]
        for link in shown.data["links"]:
            self.assertIn(link["url"], mail.outbox[0].body)
            self.assertIn(f'<a href="{link["url"]}">{link["name"]}</a>', html)
            response = self.open(link["url"], HTTP_RANGE="bytes=0-7")
            self.assertEqual((response.status_code, len(b"".join(response.streaming_content))), (206, 8))
            self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("links clip0.mp4", self.audit.call_args.kwargs["details"])

    def test_small_pictures_are_attached_and_a_video_alone_is_an_email(self):
        shot, clip = self.upload("shot.png", png()).data["token"], self.upload("clip.mp4", mp4()).data["token"]
        self.assertEqual(self.send(media=[shot]).data["links"], [])
        self.assertEqual(mail.outbox[0].attachments[0][0], "shot.png")
        self.assertEqual(mail.outbox[0].alternatives, [])  # still plain text
        self.assertEqual(self.send(media=[clip], message="").data["links"], ["clip.mp4"])
        self.assertTrue(mail.outbox[1].body.startswith("Images and videos:"))

    def test_too_many_screenshots_for_the_document_become_links(self):
        shots = [{"id": i, "contentType": "image/png", "caption": None} for i in range(1, 6)]
        clip = {"id": 9, "contentType": "video/mp4", "caption": "The new <search>"}
        first, *others = RELEASE["items"]
        self.release = {**RELEASE, "items": [{**first, "images": [*shots, clip]}, *others]}
        names = {i["id"]: image_store.save_bytes(png(1, 1, (b"teXt", os.urandom(4 * MB))))[0] for i in shots}
        names[9] = image_store.save_bytes(mp4())[0]
        with mock.patch.object(release_email, "ReleaseImage") as model:
            model.objects.filter.side_effect = lambda pk__in: mock.Mock(
                values_list=lambda *_: [(pk, names[pk]) for pk in pk__in])
            shown = self.send(api.email_preview, notes=True)
            self.assertTrue(shown.data["picturesLinked"])
            self.assertEqual([link["name"] for link in shown.data["links"]],
                             ["Screenshot: Fix login loop"] * 5 + ["Video: The new <search>"])
            self.assertLess(shown.data["attachment"]["size"], MB)
            self.release["items"][0]["images"] = [shots[0], clip]  # these fit: only the video is a link
            sent = self.send(notes=True)
        self.assertEqual(sent.data["links"], ["Video: The new <search>"])
        self.assertIn("Video: The new &lt;search&gt;</a>", mail.outbox[0].alternatives[0][0])

    def test_the_downloaded_document_links_to_its_videos(self):
        first, *others = RELEASE["items"]
        media = [{"id": 1, "contentType": "video/mp4", "caption": "The new <search>"}, {"id": 2, "contentType": "image/png", "caption": None},
                 {"id": 3, "contentType": "video/mp4", "caption": None}]
        self.release = {**RELEASE, "items": [{**first, "images": media}, *others]}
        names = {1: image_store.save_bytes(mp4())[0], 2: image_store.save_bytes(png())[0], 3: "0" * 32 + ".mp4"}  # 3: file gone
        with mock.patch.object(release_email, "ReleaseImage") as model:
            model.objects.filter.side_effect = lambda pk__in: mock.Mock(values_list=lambda *_: [(pk, names[pk]) for pk in pk__in])
            for pictures in (True, False):
                with zipfile.ZipFile(io.BytesIO(release_email.notes_docx(self.release, pictures=pictures))) as docx:
                    text, rels = (docx.read(f"word/{n}").decode() for n in ("document.xml", "_rels/document.xml.rels"))
                self.assertEqual(text.count("▶ Watch the video"), 1)
                self.assertIn("▶ Watch the video: The new &lt;search&gt;", text)
                self.assertIn('<w:hyperlink r:id="rIdLink1">', text)
                self.assertEqual("rIdImage1" in rels, pictures)
                url = re.search(r'Id="rIdLink1"[^>]*Target="([^"]+)" TargetMode="External"', rels)[1]
                self.assertEqual(email_links.read(url.rsplit("/", 1)[1]), {"r": 1})

    def test_a_link_to_a_screenshot_ends_when_its_change_is_no_longer_approved(self):
        name, content_type = image_store.save_bytes(png())
        url = email_links.url(email_links.for_release_image(3))
        image = mock.Mock(file_name=name, content_type=content_type)
        with mock.patch.object(api.ReleaseImage.objects, "select_related") as images, \
                mock.patch.object(api, "_is_approved", side_effect=[True, False]):
            images.return_value.filter.return_value.first.return_value = image
            shown = self.open(url)
            self.assertEqual(b"".join(shown.streaming_content), png())
            self.assertEqual(self.open(url).status_code, 404)

    def test_links_cannot_be_made_up_changed_or_used_for_ever(self):
        token = self.upload("shot.png", png()).data["token"]
        for bad in ("x", token + "x", token[1:], "..%2f.env", email_links.signing.dumps({"r": 1}, salt="other")):
            self.assertEqual(self.open(email_links.url(bad)).status_code, 404)
            self.assertEqual(self.send(media=[bad]).status_code, 400)
        self.assertEqual(self.send(media=[email_links.for_release_image(1)]).status_code, 400)
        with mock.patch("django.core.signing.time.time", return_value=time.time() + 91 * 86400):
            self.assertEqual(self.open(email_links.url(token)).status_code, 404)
        self.assertEqual(mail.outbox, [])

    def test_old_files_are_deleted_and_others_kept(self):
        self.upload("a.png", png())
        old = next(email_links.folder().iterdir())
        stranger = email_links.folder() / "notes.txt"
        stranger.write_text("not ours")
        for path in (old, stranger):
            os.utime(path, (time.time() - 92 * 86400,) * 2)
        self.upload("b.png", png())
        self.assertFalse(old.exists())
        self.assertTrue(stranger.exists())
        self.assertEqual(len(list(email_links.folder().iterdir())), 2)

    def test_wrong_files_are_refused_when_they_are_added(self):
        for name, content in (("a.png", b"<script>alert(1)</script>"), ("a.mp4", b"MZ"), ("a.svg", b"<svg onload='x()'/>"),
                              ("a.mp4", mp4(25 * MB)), ("a.png", png(1, 1, (b"teXt", b"\0" * (10 * MB))))):
            self.assertEqual(self.upload(name, content).status_code, 400, name)
        self.assertFalse(email_links.folder().exists() and list(email_links.folder().iterdir()))
        self.assertEqual(self.upload("a.png", png(), VIEWER).status_code, 403)
        self.assertEqual(self.upload("page.html", png()).data["name"], "page.png")  # named after what it is
        self.assertEqual(email_links.clean_name("..\\..\\x\"\r\n<b>.html", "0.png"), "x____b_.png")

    def test_documents_over_the_limit_are_refused_with_a_reason(self):
        document = SimpleUploadedFile("big.txt", b"x" * (10 * MB))
        refused = self.post(api.email_release, {"to": ["a@x.test"], "notes": "true", "files": [document]}, format="multipart", release_id=5)
        self.assertEqual(refused.status_code, 400)
        self.assertIn("larger than 10 MB", refused.data["detail"])

    def test_a_mail_server_with_a_smaller_limit_is_named_as_the_reason(self):
        import smtplib
        with mock.patch("django.core.mail.EmailMessage.send", side_effect=smtplib.SMTPDataError(552, b"too big")):
            self.assertIn("too large", self.send().data["detail"])
