"""Request limits, client addresses and redirects of outgoing calls. No database, no network."""
import urllib.error
import urllib.request

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase
from django.test.utils import override_settings
from rest_framework.settings import api_settings
from unittest import mock

from config.client_ip import client_ip
from config.middleware import OPEN_MAX_BYTES, BodySizeLimitMiddleware
from integrations import http, repo_names


class ClientAddressTests(SimpleTestCase):
    def address(self, forwarded, proxies):
        headers = {"HTTP_X_FORWARDED_FOR": forwarded} if forwarded else {}
        with mock.patch.object(api_settings, "NUM_PROXIES", proxies):
            return client_ip(RequestFactory().get("/", REMOTE_ADDR="10.0.0.1", **headers))

    def test_a_made_up_address_is_not_believed(self):
        self.assertEqual(self.address("1.2.3.4", 0), "10.0.0.1")
        self.assertEqual(self.address("1.2.3.4, 5.6.7.8", 1), "5.6.7.8")  # the proxy adds the last one
        self.assertEqual(self.address(None, 1), "10.0.0.1")

    def test_the_port_is_left_out(self):
        self.assertEqual(self.address("5.6.7.8:51234", 1), "5.6.7.8")
        self.assertEqual(self.address("[2001:db8::1]:51234", 1), "2001:db8::1")
        self.assertEqual(self.address("2001:db8::1", 1), "2001:db8::1")


class BodySizeTests(SimpleTestCase):
    def status(self, path, size):
        app = BodySizeLimitMiddleware(lambda request: HttpResponse())
        return app(RequestFactory().post(path, CONTENT_LENGTH=str(size))).status_code

    @override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=1_000_000)
    def test_large_bodies_are_refused(self):
        for path in ("/api/auth/login", "/api/public/assistant/ask"):
            self.assertEqual(self.status(path, OPEN_MAX_BYTES), 200)
            self.assertEqual(self.status(path, OPEN_MAX_BYTES + 1), 413)
        self.assertEqual(self.status("/api/admin/releases", 1_000_000), 200)
        self.assertEqual(self.status("/api/admin/releases", 1_000_001), 413)


class OutgoingCallTests(SimpleTestCase):
    def redirected(self, to):
        request = urllib.request.Request("https://api.test/a", headers={"Authorization": "Bearer x"})
        return http._SafeRedirects().redirect_request(request, None, 302, "Found", {}, to)

    def test_the_token_stays_with_its_host(self):
        self.assertTrue(self.redirected("https://api.test/b").has_header("Authorization"))
        self.assertFalse(self.redirected("https://other.test/b").has_header("Authorization"))
        self.assertFalse(self.redirected("https://api.test:8443/b").has_header("Authorization"))
        with self.assertRaises(urllib.error.URLError):
            self.redirected("http://api.test/b")

    def test_a_repository_name_cannot_be_a_path(self):
        for name in ("..", ".", "acme/.."):
            self.assertFalse(repo_names.is_valid(name))
        self.assertTrue(repo_names.is_valid("acme/icrm.mobile"))
