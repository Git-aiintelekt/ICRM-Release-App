"""The files changed for a Jira issue (MOCKED Bitbucket and GitHub): finding its commits, reading diffs, the document."""
import io
import zipfile
from unittest import mock
from xml.etree import ElementTree

from django.test import SimpleTestCase, override_settings

from integrations import code_changes, diffs
from integrations.http import IntegrationError
from releases import api
from releases.services import code_changes_docx, sensitive

from .base import IntegrationTestCase
from .fakes import FakeHttp, FakeProduct, FakeUser, bb_commit

SLUG = "icrm-base-framework-master"
REPO = f"/repositories/acme/{SLUG}"
ADMIN = FakeUser(admin=True)
DIFF = """diff --git a/src/A.java b/src/A.java
index 1..2 100644
--- a/src/A.java
+++ b/src/A.java
@@ -10,4 +10,5 @@ class A {
 keep
-old line
--- looks like a header
+new line
+password = "hunter22"
+third
 end
diff --git a/new file.txt b/new file.txt
new file mode 100644
--- /dev/null
+++ b/new file.txt\t
@@ -0,0 +1 @@
+hello
\\ No newline at end of file
diff --git a/old.txt b/moved.txt
similarity index 100%
rename from old.txt
rename to moved.txt
diff --git a/logo.png b/logo.png
index 1..2 100644
Binary files a/logo.png and b/logo.png differ
diff --git "a/caf\\303\\251.txt" "b/caf\\303\\251.txt"
deleted file mode 100644
--- "a/caf\\303\\251.txt"
+++ /dev/null
@@ -1 +0,0 @@
-gone
"""


class DiffTests(SimpleTestCase):
    def test_files_and_their_lines(self):
        files = {f["path"]: f for f in diffs.parse_diff(DIFF)}
        self.assertEqual(list(files), ["src/A.java", "new file.txt", "moved.txt", "logo.png", "café.txt"])
        a = files["src/A.java"]
        self.assertEqual((a["added"], a["removed"], a["status"]), (3, 2, "modified"))
        same, change, end = a["hunks"][0]
        self.assertEqual((same["before"], same["after"], same["oldStart"]), (["keep"], ["keep"], 10))
        self.assertEqual(change["before"], ["old line", "-- looks like a header"])
        self.assertEqual(change["after"], ["new line", 'password = "hunter22"', "third"])
        self.assertEqual((end["oldStart"], end["newStart"]), (13, 14))
        self.assertEqual([files[n]["status"] for n in ("new file.txt", "moved.txt", "café.txt")], ["added", "renamed", "deleted"])
        self.assertEqual(files["moved.txt"]["oldPath"], "old.txt")
        self.assertTrue(files["logo.png"]["binary"])

    def test_a_long_file_is_cut_and_still_counted(self):
        text = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -0,0 +1,2000 @@\n" + "+line\n" * 2000
        file = diffs.parse_diff(text)[0]
        self.assertEqual((file["added"], file["cut"], len(file["hunks"][0][0]["after"])), (2000, True, diffs.MAX_FILE_LINES))

    def test_github_files(self):
        file = diffs.from_github({"filename": "a.py", "status": "modified", "additions": 1, "deletions": 1, "changes": 2,
                                  "patch": "@@ -1 +1 @@\n-a\n+b"})
        self.assertEqual((file["hunks"][0][0]["before"], file["hunks"][0][0]["after"]), (["a"], ["b"]))
        self.assertTrue(diffs.from_github({"filename": "a.png", "status": "added", "changes": 0})["binary"])
        self.assertTrue(diffs.from_github({"filename": "big.js", "status": "modified", "changes": 9000, "additions": 9000})["cut"])


def commit(hash_, message, parents=1):
    return {**bb_commit(hash_, message), "parents": [{"hash": "p"}] * parents}


class CodeChangesTests(IntegrationTestCase):
    def serve_commits(self, commits, diff=DIFF):
        http = FakeHttp()
        http.on("GET", f"{REPO}/refs/branches", {"values": [{"name": "release/icrm_release_11_1_01102026"}, {"name": "icrm_release_11_0_01092026"}]})
        http.on("GET", f"{REPO}/commits", {"values": commits})
        http.on("GET", f"{REPO}/diff/[0-9a-f]+", diff if callable(diff) else lambda call: diff.encode())
        return self.serve(http)

    def test_only_ordinary_commits_that_name_the_issue(self):
        http = self.serve_commits([commit("aaaaaaa1", "CT-367 and CS-9 second"), commit("aaaaaaa2", "Merged in x: CT-367", 2),
                                   commit("aaaaaaa3", "CS-9 other"), commit("aaaaaaa4", "ct-367 first")])
        issue, = code_changes.for_issues(FakeProduct(), "11.1", ["CT-367"])
        read = [c["path"].rsplit("/", 1)[1] for c in http.calls if "/diff/" in c["path"]]
        self.assertEqual(sorted(read), ["aaaaaaa1", "aaaaaaa4"])
        listed = next(c for c in http.calls if c["path"].endswith("/commits"))
        self.assertEqual(listed["query"]["exclude"], ["icrm_release_11_0_01092026"])
        a = next(f for f in issue["files"] if f["path"] == "src/A.java")
        self.assertEqual((issue["commits"], len(a["changes"]), a["added"]), (2, 1, 3))  # the same change twice: once
        self.assertEqual(a["changes"][0]["commit"]["shortHash"], "aaaaaaa4")

    def test_only_merges(self):
        self.serve_commits([commit("aaaaaaa2", "Merged in CT-367", 2)])
        issue, = code_changes.for_issues(FakeProduct(), "11.1", ["CT-367"])
        self.assertEqual((issue["files"], issue["onlyMerges"]), ([], True))

    def test_an_unreadable_commit_or_a_missing_branch_is_an_error(self):
        self.serve_commits([commit("aaaaaaa1", "CT-367 x")], lambda call: (500, {}))
        with self.assertRaises(IntegrationError):
            code_changes.for_issues(FakeProduct(), "11.1", ["CT-367"])
        with self.assertRaisesMessage(IntegrationError, "No release branch of version 9.9"):
            code_changes.for_issues(FakeProduct(), "9.9", ["CT-367"])

    def test_a_stalled_read_is_tried_once_more(self):
        answers = [TimeoutError(), DIFF.encode()]
        self.serve_commits([commit("aaaaaaa1", "CT-367 x")], lambda call: answers.pop(0))
        issue, = code_changes.for_issues(FakeProduct(), "11.1", ["CT-367"])
        self.assertEqual((len(issue["files"]), answers), (5, []))

    def test_endpoint_is_for_admins_and_this_versions_issues(self):
        self.serve_commits([commit("aaaaaaa1", "CT-367 x")])
        release = {"productId": 1, "productName": "iCRM", "version": "11.1", "items": [{"jiraId": "CT-367", "title": "T"}]}
        mock.patch("releases.api._release_or_404", return_value=release).start()
        mock.patch("releases.api.Product").start().objects.select_related.return_value.get.return_value = FakeProduct()

        def get(user, key):
            return self.call(api.release_code_changes, user, data={"key": key}, release_id=5)
        self.assertEqual(get(ADMIN, "ct-367").data["key"], "CT-367")
        self.assertEqual(get(ADMIN, "CT-1").status_code, 400)
        self.assertEqual(get(FakeUser(jira=True), "CT-367").status_code, 403)
        limited = FakeUser(admin=True, superadmin=False)
        limited.admin_areas = ("jira",)
        self.assertEqual(get(limited, "CT-367").status_code, 403)
        file = self.call(api.release_code_changes_file, ADMIN, data={"key": "CT-367", "lines": "1"}, release_id=5)
        self.assertIn('filename="iCRM-code-changes-11.1.docx"', file["Content-Disposition"])

    @override_settings(GITHUB_TOKEN="t", BITBUCKET_REPOSITORIES=["acme/app"])
    def test_github(self):
        def c(sha, message, parents=1):
            return {"sha": sha, "parents": [{}] * parents, "commit": {"message": message, "author": {"date": "2026-10-01"}}}
        http = FakeHttp()
        http.on("GET", "/repos/acme/app/branches", [{"name": "release/app_release_1_0_0_01102026"}])
        http.on("GET", "/repos/acme/app/commits", [c("bbbbbbb1", "CT-367 x"), c("bbbbbbb2", "Other\n\nlike CT-367")])
        http.on("GET", "/repos/acme/app/commits/bbbbbbb1", {"files": [{"filename": "a.py", "status": "modified", "additions": 1,
                                                                      "deletions": 1, "changes": 2, "patch": "@@ -1 +1 @@\n-a\n+b"}]})
        self.serve(http)
        issue, = code_changes.for_issues(FakeProduct(), "1.0.0", ["CT-367"])
        self.assertEqual([(f["repository"], f["path"], f["added"]) for f in issue["files"]], [("acme/app", "a.py", 1)])


def adf(text):
    return {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": line}]} for line in text.split("\n")]}


class DocumentTests(SimpleTestCase):
    def build(self, lines, files=None):
        commit_ = {"date": "2026-10-01", "hash": "a", "shortHash": "a", "subject": "secret subject", "author": "Someone"}
        entries = [{**f, "repository": "r", "changes": [{"commit": commit_, "hunks": f["hunks"], "cut": f["cut"]}]}
                   for f in files or diffs.parse_diff(DIFF)]
        data, hidden = code_changes_docx.build(product="iCRM", version="11.1", titles={"CT-1": "Fix <it>"}, lines=lines,
                                               issues=[{"key": "CT-1", "files": entries, "cut": False}])
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode()
        ElementTree.fromstring(xml)  # well-formed, or Word refuses the file
        return xml, hidden

    def test_with_lines_hides_secrets_and_leaves_authors_out(self):
        xml, hidden = self.build(True)
        self.assertIn("old line", xml)
        self.assertIn("new line", xml)
        self.assertEqual(hidden, 1)
        for text in ("hunter22", "secret subject", "Someone"):
            self.assertNotIn(text, xml)

    def test_list_only_has_no_code(self):
        xml, _ = self.build(False)
        self.assertIn("src/A.java", xml)
        self.assertNotIn("new line", xml)

    def test_key_files_are_named_without_content(self):
        xml, _ = self.build(True, diffs.parse_diff("diff --git a/x/.env b/x/.env\n--- a/x/.env\n+++ b/x/.env\n@@ -1 +1 @@\n-A\n+ZZTOP\n"))
        self.assertIn("x/.env", xml)
        self.assertNotIn("ZZTOP", xml)

    def test_mask(self):
        lines, count = sensitive.mask(["token: abcdef1", "int x = 1;", "<password>pw1</password>", "url=mysql://root:pw2@db/x",
                                       "-----BEGIN RSA PRIVATE KEY-----", "MIIE", "-----END RSA PRIVATE KEY-----", "after"])
        text = "\n".join(lines)
        for secret in ("abcdef1", "pw1", "pw2", "MIIE"):
            self.assertNotIn(secret, text)
        self.assertEqual((lines[0], lines[1], lines[-1], count), ("token: [hidden]", "int x = 1;", "after", 6))
