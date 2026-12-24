"""A client's own Jira issues on a shared release branch: rules, drafts, the release sync and the API (MOCKED)."""
import io
import zipfile
from contextlib import nullcontext
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from integrations import api, client_rules, key_sheet
from integrations import release_generator as g
from integrations import release_sync

from .base import IntegrationTestCase
from .fakes import FakeHttp, FakeProduct, FakeUser

ADMIN = FakeUser(admin=True)
VIEWER = FakeUser(jira=True)


def rules(projects=(), sources=(), issues=()):
    make = lambda values: [{"id": i, "value": v} for i, v in enumerate(values, 1)]  # noqa: E731
    return {"projects": make(projects), "sources": make(sources), "issues": make(issues)}


def client(id=12, name="Rona"):
    product = FakeProduct(id=id, name=name)
    product.parent_id = 1
    product.label = f"iCRM – {name}"
    return product


class MatchTests(SimpleTestCase):
    def test_a_project_a_source_client_or_a_hand_added_issue_is_enough(self):
        r = rules(projects=["CT"], sources=["TT-Citi"], issues=["CS-7"])
        self.assertTrue(client_rules.matches("ct-1", None, r))
        self.assertTrue(client_rules.matches("CS-7", None, r))
        self.assertTrue(client_rules.matches("CS-8", {"sourceClients": ["tt-citi "]}, r))
        self.assertFalse(client_rules.matches("CS-8", {"sourceClients": ["TT-Rona"]}, r))
        self.assertFalse(client_rules.matches("CTX-1", None, r))  # another project that starts the same
        self.assertFalse(client_rules.is_active(rules()))

    def test_field_values_of_every_shape(self):
        self.assertEqual(client_rules.field_texts({"value": "TT-Citi"}), ["TT-Citi"])
        self.assertEqual(client_rules.field_texts([{"value": "A"}, {"value": "B"}]), ["A", "B"])
        self.assertEqual(client_rules.field_texts({"value": "Citi", "child": {"value": "TT-Citi"}}), ["Citi", "TT-Citi"])
        self.assertEqual(client_rules.field_texts("TT-Citi"), ["TT-Citi"])
        self.assertEqual(client_rules.field_texts(None), [])

    def test_an_issue_added_by_hand_to_another_client_is_not_this_ones(self):
        citi = mock.Mock(id=9)
        citi.name = "Citi"
        row = lambda kind, value, repository, id=1: mock.Mock(id=id, kind=kind, value=value, repository=repository)

        def rows(**where):
            found = ([row("CLIENT_ISSUE", "CS-9", "9"), row("CLIENT_ISSUE", "CS-10", "9")] if "repository__in" in where
                     else [row("CLIENT_PROJECT", "CS", "7"), row("CLIENT_ISSUE", "CS-10", "7")])
            return mock.Mock(order_by=lambda field: found)
        with mock.patch("integrations.client_rules.IntegrationScope.objects.filter", side_effect=rows), \
                mock.patch("integrations.client_rules.Product.objects") as clients:
            clients.filter.return_value.exclude.return_value = [citi]
            pb = client_rules.rules_for(mock.Mock(id=7, parent_id=1))
            clients.filter.assert_called_once_with(parent_id=1)
        self.assertEqual(pb["elsewhere"], [{"value": "CS-9", "client": "Citi"}])
        self.assertEqual([k for k in ("CS-1", "CS-9", "CS-10") if client_rules.matches(k, None, pb)], ["CS-1", "CS-10"])
        with mock.patch("integrations.client_rules.JiraClient") as jira:
            jira.return_value.issue_statuses.return_value = {"CS-9": "Done", "CS-10": "Done"}
            clause = client_rules.jql_clause(pb)
        self.assertIn("AND key not in ", clause)
        self.assertLess(clause.index("CS-9"), clause.index(" OR key in "))
        self.assertIn("without 1 issue(s)", client_rules.describe(pb))

    def test_products_have_no_rules(self):
        with mock.patch("integrations.client_rules.IntegrationScope.objects") as rows:
            self.assertFalse(client_rules.is_active(client_rules.rules_for(FakeProduct())))
            rows.filter.assert_not_called()


class DraftTests(IntegrationTestCase):
    """Rona shares iCRM's release branch: its draft keeps only its own issues."""

    def setUp(self):
        super().setUp()
        self.serve(FakeHttp().on("GET", r"/rest/api/3/field", [{"id": "customfield_10050", "name": "Source Client"}]))
        self.product = client()
        mock.patch("integrations.release_generator.versions", return_value=[{
            "version": "9.0.0", "date": "2025-12-18", "published": False,
            "repositories": [{"repository": "icrm-b2b-master", "branch": "release/icrm_release_9_0_0_18122025",
                              "previousBranch": "icrm_release_8_5_0_08102025", "previousVersion": "8.5.0"}]}]).start()
        mock.patch("integrations.release_generator.commit_keys", return_value=(["CS-1", "CS-2", "CT-3", "IBP-4"], 9, [])).start()
        issues = {
            "CS-1": {"summary": "For Rona", "description": None, "issueType": "Bug", "labels": [], "done": True,
                     "sourceClients": ["TT-Rona"]},
            "CS-2": {"summary": "For PB", "description": None, "issueType": "Bug", "labels": [], "done": True,
                     "sourceClients": ["TT-PB"]},
            "CT-3": {"summary": "Rona project", "description": None, "issueType": "Story", "labels": [], "done": True,
                     "sourceClients": []},
            "IBP-4": {"summary": "Picked by hand", "description": None, "issueType": "Task", "labels": [], "done": True,
                      "sourceClients": []},
        }
        # Jira answers with the Source Client values only when the field is asked for.
        self.jira = mock.patch("integrations.release_generator._jira_issues", side_effect=lambda keys, field=None: {
            k: {**v, "sourceClients": v["sourceClients"] if field else []} for k, v in issues.items()}).start()

    def draft(self, client_rules_):
        with mock.patch("integrations.release_generator.client_rules.rules_for", return_value=client_rules_):
            return g.generate(self.product, "9.0.0")

    def test_only_the_clients_issues_are_drafted(self):
        draft = self.draft(rules(projects=["CT"], sources=["TT-Rona"], issues=["IBP-4"]))
        self.assertEqual(sorted(i["jiraId"] for i in draft["items"]), ["CS-1", "CT-3", "IBP-4"])
        self.assertIn("3 of 4", " ".join(draft["warnings"]))
        self.assertEqual(self.jira.call_args.args[1], "customfield_10050")  # the Source Client field was read
        self.assertEqual(draft["source"]["clientIssues"], 3)

    def test_without_rules_everything_on_the_branch_is_drafted(self):
        draft = self.draft(rules())
        self.assertEqual(len(draft["items"]), 4)
        self.assertIsNone(self.jira.call_args.args[1])  # the field isn't even looked up

    @override_settings(JIRA_SOURCE_CLIENT_FIELD="Client of the issue")
    def test_a_missing_source_client_field_is_reported(self):
        draft = self.draft(rules(sources=["TT-Rona"]))
        self.assertEqual(draft["items"], [])
        self.assertIn('no field named "Client of the issue"', " ".join(draft["warnings"]))


class SyncTests(IntegrationTestCase):
    def test_the_sync_adds_only_the_clients_new_issues(self):
        release = mock.Mock(pk=5, product_id=12, version="9.0.0")
        release.items.exclude.return_value.exclude.return_value.values_list.return_value = []
        release.items.filter.return_value.aggregate.return_value = {"m": 0}
        mock.patch("integrations.release_sync.ReleaseVersion.objects").start().filter.return_value.first.return_value = release
        mock.patch("integrations.release_sync.IntegrationScope.objects").start().filter.return_value.values_list.return_value = []
        mock.patch("integrations.release_sync.repos.Client").start()
        mock.patch("integrations.release_sync.release_generator.branch_repositories").start()
        mock.patch("integrations.release_sync.release_generator.commit_keys", return_value=(["CS-1", "CT-3"], 2, [])).start()
        mock.patch("integrations.release_sync.JiraClient").start().return_value.issue_statuses.return_value = {
            "CS-1": {"key": "CS-1"}, "CT-3": {"key": "CT-3"}}
        mock.patch("integrations.release_generator._jira_issues", return_value={
            "CS-1": {"summary": "For PB", "description": None, "issueType": "Bug", "labels": [], "done": True},
            "CT-3": {"summary": "Rona's", "description": None, "issueType": "Bug", "labels": [], "done": True}}).start()
        mock.patch("integrations.release_generator.client_rules.rules_for", return_value=rules(projects=["CT"])).start()
        create = mock.patch("integrations.release_sync.ReleaseItem.objects.create").start()
        mock.patch("integrations.release_sync.transaction.atomic", return_value=nullcontext()).start()
        mock.patch("integrations.release_sync.record").start()
        entry = {"version": "9.0.0", "branches": [{"repository": "icrm-b2b-master", "branch": "release/icrm_release_9_0_0_x"}]}
        self.assertEqual(release_sync.sync_release(client(), entry), ["CT-3"])
        self.assertEqual([c.kwargs["jira_id"] for c in create.call_args_list], ["CT-3"])


class ApiTests(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.serve(FakeHttp())
        self.client_product = client()
        mock.patch("integrations.api._product_or_404",
                   side_effect=lambda pid: {12: self.client_product, 1: FakeProduct()}.get(int(pid))).start()
        self.rows = mock.patch("integrations.api.IntegrationScope").start()
        self.rows.objects.filter.return_value.values_list.return_value = ["CT"]  # Rona has CT already
        mock.patch("integrations.api.client_rules.rules_for", return_value=rules()).start()

    def add(self, user=ADMIN, product_id=12, **data):
        return self.call(api.client_rule_list, user, method="post", data=data, product_id=product_id)

    def test_keys_are_checked_and_ones_it_has_are_skipped(self):
        response = self.add(kind="project", values=["ct", "cs", "CS"])
        self.assertEqual(response.status_code, 201)
        self.assertEqual((response.data["added"], response.data["skipped"]), (1, 1))
        self.assertEqual([c.kwargs["value"] for c in self.rows.call_args_list], ["CS"])
        self.assertEqual(self.add(kind="project", values=["C T"]).status_code, 400)
        self.assertEqual(self.add(kind="issue", values=["ICRM"]).status_code, 400)
        self.assertEqual(self.add(kind="project", values=[]).status_code, 400)

    def import_file(self, name, content, user=ADMIN, known=("CS-1", "CS-2")):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.rows.objects.filter.return_value.values_list.return_value = ["CS-2"]  # added earlier
        with mock.patch("integrations.api.JiraClient") as jira:
            jira.return_value.issue_statuses.side_effect = lambda keys: {k: {} for k in known if k in keys}
            request = APIRequestFactory().post("/x", {"file": SimpleUploadedFile(name, content)}, format="multipart")
            force_authenticate(request, user=user)
            return api.client_issue_import(request, product_id=12)

    def test_an_imported_file_adds_the_issues_jira_has_and_lists_the_others(self):
        response = self.import_file("ids.csv", b"Title,Jira ID\nx,cs-1\nx,CS-2\n,\nx,CS-999\nx,hello\nx,CS-1\n")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual([c.kwargs["value"] for c in self.rows.call_args_list], ["CS-1"])
        self.assertEqual(response.data["added"], 1)
        self.assertEqual([(r["row"], r["value"], r["reason"].split()[0]) for r in response.data["notAdded"]],
                         [(3, "CS-2", "Already"), (5, "CS-999", "Not"), (6, "hello", "Not"), (7, "CS-1", "More")])
        self.assertEqual(self.import_file("ids.csv", b"Jira ID\nCS-1\n", user=VIEWER).status_code, 403)
        for name, content in (("ids.xls", b"x"), ("ids.xlsx", b"not a zip"), ("ids.csv", b"Jira ID\n")):
            self.assertEqual(self.import_file(name, content).status_code, 400)

    def test_the_sample_excel_is_read_once_filled_in(self):
        sample = (Path(__file__).resolve().parents[2] / "frontend/public/samples/jira-ids-sample.xlsx").read_bytes()
        self.assertEqual(key_sheet.read("s.xlsx", sample), [])
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(sample)) as book, zipfile.ZipFile(out, "w") as filled:
            for name in book.namelist():
                filled.writestr(name, book.read(name).replace(b"</sheetData>", b'<row r="2"><c r="A2" t="s"><v>1</v></c></row>'
                                                              b'<row r="4"><c r="A4" t="str"><v> CS-2 </v></c></row></sheetData>'))
            filled.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                                                    "<si><t>no</t></si><si><r><t>CS</t></r><r><t>-1</t></r></si></sst>")
        self.assertEqual(key_sheet.read("s.xlsx", out.getvalue()), [(2, "CS-1"), (4, "CS-2")])
        self.assertEqual(key_sheet.read("s.csv", b"CS-1\nCS-2"), [(1, "CS-1"), (2, "CS-2")])  # no heading

    def test_issue_keys_are_imported_from_any_text(self):
        response = self.add(kind="issue", text="Key,Summary\nicrm-12,Fix\nCT-3,Report\nICRM-12,dup\n")
        self.assertEqual(response.status_code, 201)
        self.assertEqual([c.kwargs["value"] for c in self.rows.call_args_list], ["ICRM-12", "CT-3"])

    def test_source_client_values_keep_their_case(self):
        self.add(kind="source", values=[" TT-Citi "])
        self.assertEqual(self.rows.call_args.kwargs["value"], "TT-Citi")

    def test_only_admins_and_only_clients(self):
        self.assertEqual(self.add(user=VIEWER, kind="project", values=["CT"]).status_code, 403)
        self.assertEqual(self.add(product_id=1, kind="project", values=["CT"]).status_code, 400)
        self.assertEqual(self.add(product_id=99, kind="project", values=["CT"]).status_code, 404)


class InheritedRepositoryTests(SimpleTestCase):
    def test_a_client_without_repositories_builds_from_its_products(self):
        rona = client()
        rona.parent = FakeProduct()
        own = {1: ["icrm-b2b-master"], 12: []}
        with mock.patch("integrations.release_generator.bitbucket_client.repositories",
                        side_effect=lambda product: own[product.id]):
            self.assertEqual(g.release_repositories(rona), ["icrm-b2b-master"])
            own[12] = ["rona-own"]
            self.assertEqual(g.release_repositories(rona), ["rona-own"])  # its own, once it has some
            own[1] = []
            self.assertEqual(g.release_repositories(FakeProduct()), [])  # products never borrow


class PickedBranchTests(IntegrationTestCase):
    """A client's own branch, picked by hand (citi_icrm_release_10_9_0_18122025_jan826)."""

    def setUp(self):
        super().setUp()
        self.serve(FakeHttp())
        mock.patch("integrations.release_generator.release_repositories", return_value=["icrm-b2b-master"]).start()
        names = ["citi_icrm_release_10_9_0_18122025_jan826", "release/icrm_release_10_8_5_08102025",
                 "release/icrm_release_10_9_0_18122025"]
        client_ = mock.patch("integrations.release_generator.repos.Client").start().return_value
        client_.release_branch_names.side_effect = lambda slug, text: [n for n in names if text in n]

    def test_the_version_and_the_branch_to_compare_with_are_guessed(self):
        self.assertEqual(g.guess_branch("hotfix/pb_icrm_release_10_7_27022025")["version"], "10.7")
        self.assertIsNone(g.guess_branch("anand_repo_nov23_2026"))
        self.assertEqual(g.find_branches(self.product, "citi"), [{
            "repository": "icrm-b2b-master", "branch": "citi_icrm_release_10_9_0_18122025_jan826", "version": "10.9.0",
            "date": "2025-12-18", "previousBranch": "release/icrm_release_10_8_5_08102025"}])

    def test_a_draft_reads_the_picked_branch(self):
        mock.patch("integrations.release_generator.ReleaseVersion.objects.filter").start().return_value.exists.return_value = False
        keys = mock.patch("integrations.release_generator.commit_keys", return_value=([], 0, [])).start()
        response = self.call(api.release_draft, ADMIN, method="post", data={"version": "10.9.0", "branches": [
            {"repository": "icrm-b2b-master", "branch": "citi_icrm_release_10_9_0_18122025_jan826",
             "previousBranch": "release/icrm_release_10_8_5_08102025"}]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(keys.call_args.args[1][0]["branch"], "citi_icrm_release_10_9_0_18122025_jan826")
        self.assertEqual(response.data["releaseDate"], "2025-12-18")
        bad = {"version": "10.9.0", "branches": [{"repository": "other-repo", "branch": "x"}]}
        self.assertEqual(self.call(api.release_draft, ADMIN, method="post", data=bad).status_code, 400)
        twice = {"version": "10.9.0", "branches": [{"repository": "icrm-b2b-master", "branch": "a"},
                                                   {"repository": "icrm-b2b-master", "branch": "b"}]}
        self.assertEqual(self.call(api.release_draft, ADMIN, method="post", data=twice).status_code, 400)
        self.assertEqual(self.call(api.release_branch_search, ADMIN, data=None, path="/api/x?q=c").status_code, 400)


class DashboardCountTests(SimpleTestCase):
    """A client's Dashboard counts only its own issues from the shared release branch."""

    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        mock.patch("integrations.api.release_generator.published_branches", return_value=[
            {"version": "10.9.0", "branches": [{"repository": "icrm-b2b-master", "branch": "release/icrm_release_10_9_0_18122025"}]}]).start()
        mock.patch("integrations.api._saved_keys", return_value=[]).start()
        mock.patch("integrations.api._branch_keys", side_effect=lambda entry: {
            "keys": ["CS-1", "CT-3", "CT-4"], "source": "branch", "commitsCut": False, "bitbucketError": None}).start()
        mock.patch("integrations.release_generator._jira_issues", return_value={
            k: {"project": k.split("-")[0], "sourceClients": []} for k in ("CS-1", "CT-3", "CT-4")}).start()
        self.counted = mock.patch("integrations.api._counted_row", side_effect=lambda client, entry, found, keys: {**entry,
            **found, "keys": keys}).start()

    def rows(self, rules):
        with mock.patch("integrations.api.client_rules.rules_for", return_value=rules):
            return api._release_branch_counts(None, FakeProduct(), {"branches": {}})

    def test_a_client_with_rules_counts_its_issues_only(self):
        rules = {"projects": [{"id": 1, "value": "CT"}], "sources": [], "issues": []}
        self.assertEqual(self.rows(rules)[0]["keys"], ["CT-3", "CT-4"])
        self.assertTrue(self.rows(rules)[0]["clientIssues"])

    def test_without_rules_every_issue_counts(self):
        self.assertEqual(self.rows({"projects": [], "sources": [], "issues": []})[0]["keys"], ["CS-1", "CT-3", "CT-4"])


class DashboardBreakdownTests(SimpleTestCase):
    def test_issues_by_status_type_project_and_the_open_ones(self):
        current = {
            "CT-1": {"status": "Done", "statusCategory": "done", "issueType": "Bug", "summary": "a"},
            "CT-2": {"status": "In Progress", "statusCategory": "indeterminate", "issueType": "Story", "summary": "b"},
            "CS-3": {"status": "Done", "statusCategory": "done", "issueType": "Story", "summary": "c"},
        }
        body = api._breakdown(current)
        self.assertEqual(body["byStatus"], [{"name": "Done", "count": 2, "category": "done"},
                                            {"name": "In Progress", "count": 1, "category": "indeterminate"}])
        self.assertEqual(body["byType"], [{"name": "Story", "count": 2}, {"name": "Bug", "count": 1}])
        self.assertEqual(body["byProject"], [{"name": "CT", "count": 2}, {"name": "CS", "count": 1}])
        self.assertEqual(body["openIssues"], [{"key": "CT-2", "summary": "b", "status": "In Progress", "issueType": "Story"}])


class ClientJqlTests(SimpleTestCase):
    def rules(self, projects=(), sources=(), issues=()):
        make = lambda values: [{"id": i, "value": v} for i, v in enumerate(values, 1)]  # noqa: E731
        return {"projects": make(projects), "sources": make(sources), "issues": make(issues)}

    def test_no_rules_no_condition(self):
        self.assertIsNone(client_rules.jql_clause(self.rules()))

    def test_projects_dropdown_values_and_known_issues(self):
        with mock.patch("integrations.client_rules.source_field", return_value={"id": "customfield_10163", "type": "option"}), \
             mock.patch("integrations.client_rules.JiraClient") as jira:
            jira.return_value.issue_statuses.return_value = {"CS-1": {}}
            clause = client_rules.jql_clause(self.rules(["ct"], ["TT-Citi"], ["CS-1", "CS-999"]))
        self.assertEqual(clause, '(project in ("CT") OR cf[10163] in ("TT-Citi") OR key in ("CS-1"))')

    def test_nothing_searchable_matches_nothing(self):
        with mock.patch("integrations.client_rules.source_field", return_value=None):
            self.assertEqual(client_rules.jql_clause(self.rules(sources=["TT-Citi"])), "key is EMPTY")
