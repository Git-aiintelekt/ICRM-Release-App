"""Audit log CSV export and the health check (no database)."""
from unittest import mock

from django.db import DatabaseError
from django.test import SimpleTestCase
from rest_framework.test import APIRequestFactory, force_authenticate

from audit.api import _csv_cell, audit_log, audit_log_csv
from config.health import health
from integrations.tests.fakes import FakeUser


class CsvCellTests(SimpleTestCase):
    def test_formula_cells_are_neutralised(self):
        for value in ("=HYPERLINK(\"x\")", "+1", "-1", "@SUM(A1)", "\tx"):
            self.assertTrue(_csv_cell(value).startswith("'"), value)

    def test_plain_values_are_unchanged(self):
        self.assertEqual(_csv_cell("Mozilla/5.0"), "Mozilla/5.0")
        self.assertEqual(_csv_cell(None), "")
        self.assertEqual(_csv_cell(42), "42")


class AuditAccessTests(SimpleTestCase):
    def test_admins_read_the_log_and_others_do_not(self):
        rows = mock.MagicMock()
        rows.__getitem__.return_value = []
        rows.count.return_value = 0
        with mock.patch("audit.api._filtered", return_value=(rows, {"offset": 0, "limit": 50})), \
                mock.patch("config.api.record", create=True):
            for user, status in ((FakeUser(admin=True, superadmin=False), 200), (FakeUser(admin=True), 200),
                                 (FakeUser(jira=True), 403), (FakeUser(), 403)):
                for view in (audit_log, audit_log_csv):
                    request = APIRequestFactory().get("/api/admin/audit-log")
                    force_authenticate(request, user=user)
                    self.assertEqual(view(request).status_code, status, view.__name__)


class HealthTests(SimpleTestCase):
    factory = APIRequestFactory()

    def test_ok(self):
        with mock.patch("config.health.connection") as connection:
            response = health(self.factory.get("/api/health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"status": "ok", "database": "ok"})
        connection.cursor.return_value.__enter__.return_value.execute.assert_called_once_with("SELECT 1")

    def test_database_down_is_503_without_details(self):
        with mock.patch("config.health.connection") as connection:
            connection.cursor.side_effect = DatabaseError("Access denied for user 'root'")
            with self.assertLogs("config.health", "ERROR"):
                response = health(self.factory.get("/api/health"))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("root", str(response.data))
