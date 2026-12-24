import os
from unittest import mock

from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from config import server_settings as s
from integrations.tests.fakes import FakeUser

SUPER_ADMIN = FakeUser(admin=True)
ADMIN = FakeUser(admin=True, superadmin=False)
VIEWER = FakeUser(jira=True)
PLAIN = FakeUser()


class ServerSettingsTests(SimpleTestCase):
    def get(self, user):
        request = APIRequestFactory().get("/api/admin/server-settings")
        if user:
            force_authenticate(request, user=user)
        return s.server_settings(request)

    def test_only_admins_and_super_admins(self):
        self.assertEqual(self.get(None).status_code, 401)
        self.assertEqual(self.get(PLAIN).status_code, 403)
        self.assertEqual(self.get(VIEWER).status_code, 403)
        self.assertEqual(self.get(SUPER_ADMIN).status_code, 200)
        self.assertEqual(self.get(ADMIN).status_code, 200)

    @override_settings(JIRA_RESOLVED_STATUSES=[], JIRA_CLOSED_STATUSES=["Closed", "Done"], TOKEN_TTL_SECONDS=28800, PUBLIC_RELEASE_NOTES=True)
    def test_values_in_use_and_never_a_secret(self):
        hidden = {name: f"hidden-{name}" for name, _ in s.SECRETS}
        tokens = {n: f"hidden-{n}" for n in ("JIRA_API_TOKEN", "BITBUCKET_API_TOKEN", "GITHUB_TOKEN", "ANTHROPIC_API_KEY")}
        with mock.patch.dict("os.environ", {**hidden, **tokens, "PUBLIC_RELEASE_NOTES": "true", "JIRA_RESOLVED_STATUSES": ""}):
            os.environ.pop("TOKEN_TTL_SECONDS", None)
            data = self.get(ADMIN).data
        rows = {r["name"]: r for g in data for r in g["rows"]}
        self.assertEqual(rows["JIRA_CLOSED_STATUSES"]["value"], "Closed, Done")
        # Left empty in .env on purpose is not the default.
        self.assertEqual((rows["JIRA_RESOLVED_STATUSES"]["value"], rows["JIRA_RESOLVED_STATUSES"]["fromEnv"]), ("Empty", True))
        self.assertEqual((rows["TOKEN_TTL_SECONDS"]["value"], rows["TOKEN_TTL_SECONDS"]["fromEnv"]), ("8 hours", False))
        self.assertEqual((rows["PUBLIC_RELEASE_NOTES"]["value"], rows["PUBLIC_RELEASE_NOTES"]["fromEnv"]), ("On", True))
        self.assertEqual(rows["APP_SECRET_KEY"]["value"], "Set (hidden)")
        self.assertNotIn("hidden-", str(data))
