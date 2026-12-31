"""Sign-in tokens, revocation, rate limits, lockout and sign-up rules (no database: queries are mocked)."""
import re
import time
from unittest import mock

from django.core import mail
from django.core.cache import caches
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from integrations.tests.fakes import FakeUser

from . import api, areas, signup_codes, tokens
from .models import AdminAreas, AppUser

# Through accounts.api: importing config.api first would load it before DRF's views (a circular import).
LoginThrottle, RegisterThrottle = api.LoginThrottle, api.RegisterThrottle


@override_settings(APP_SECRET_KEY="test-secret", TOKEN_TTL_SECONDS=3600)
class TokenTests(SimpleTestCase):
    def setUp(self):
        self.cutoff = mock.patch("accounts.tokens.token_cutoff", return_value=0.0).start()
        self.revoked = mock.patch("accounts.tokens._jti_revoked", return_value=False).start()
        self.addCleanup(mock.patch.stopall)

    def test_round_trip(self):
        self.assertEqual(tokens.read_token(tokens.create_token(42)), 42)

    def test_tampered_token_is_refused(self):
        body, signature = tokens.create_token(42).split(".")
        forged = tokens._b64(b'{"sub": 1, "exp": 9999999999}')
        self.assertIsNone(tokens.read_token(f"{forged}.{signature}"))
        self.assertIsNone(tokens.read_token("not-a-token"))

    @override_settings(TOKEN_TTL_SECONDS=-10)
    def test_expired_token_is_refused(self):
        self.assertIsNone(tokens.read_token(tokens.create_token(42)))

    def test_signed_out_token_is_refused(self):
        token = tokens.create_token(42)
        self.revoked.return_value = True
        self.assertIsNone(tokens.read_token(token))

    def test_token_issued_before_cutoff_is_refused(self):
        token = tokens.create_token(42)
        self.cutoff.return_value = time.time() + 1
        self.assertIsNone(tokens.read_token(token))
        self.cutoff.return_value = time.time() - 60
        self.assertEqual(tokens.read_token(token), 42)

    def test_python_backend_token_counts_as_issued_at_zero(self):
        legacy = tokens._sign({"sub": 42, "exp": int(time.time()) + 60}, tokens._session_key())
        self.assertEqual(tokens.read_token(legacy), 42)
        self.cutoff.return_value = 1.0
        self.assertIsNone(tokens.read_token(legacy))

    def test_signing_out_everywhere_ends_the_session_cookie(self):
        user = AppUser(pk=42, username="a@b.test", password="pbkdf2$hash")
        before = user.get_session_auth_hash()
        self.assertEqual(before, user.get_session_auth_hash())
        self.cutoff.return_value = time.time()
        self.assertNotEqual(before, user.get_session_auth_hash())

    def test_reset_token_is_not_a_sign_in_token(self):
        user = AppUser(pk=42, username="a@b.test", password="pbkdf2$hash")
        self.assertIsNone(tokens.read_token(tokens.create_reset_token(user)))

    def test_revoke_token_stores_its_jti_until_expiry(self):
        objects = mock.patch("accounts.tokens.RevokedToken.objects").start()
        token = tokens.create_token(42)
        self.assertTrue(tokens.revoke_token(token))
        kwargs = objects.update_or_create.call_args.kwargs
        self.assertEqual(len(kwargs["pk"]), 32)
        self.assertGreater(kwargs["defaults"]["expires_at"], time.time())
        self.assertFalse(tokens.revoke_token("garbage"))


class PasswordChangeRevokesTokensTests(SimpleTestCase):
    def setUp(self):
        mock.patch("django.contrib.auth.base_user.AbstractBaseUser.save").start()
        self.revoke_all = mock.patch("accounts.tokens.revoke_all_tokens").start()
        self.addCleanup(mock.patch.stopall)

    def test_changed_password_ends_earlier_sign_ins(self):
        user = AppUser(pk=5, username="a@b.test")
        user.set_password("new password 123")
        user.save()
        self.revoke_all.assert_called_once_with(5)

    def test_other_saves_and_new_users_do_not(self):
        AppUser(pk=5, username="a@b.test").save()
        new = AppUser(username="new@b.test")
        new.set_password("first password 1")
        new.save()
        self.revoke_all.assert_not_called()


class AuthApiTestCase(SimpleTestCase):
    factory = APIRequestFactory()

    def setUp(self):
        caches["security"].clear()
        self.audit = mock.patch("accounts.api.record").start()
        mock.patch("accounts.api._find_user", return_value=None).start()
        self.addCleanup(mock.patch.stopall)

    def post(self, view, data=None, user=None, token=None, ip="10.0.0.1"):
        request = self.factory.post("/api/x", data or {}, format="json", REMOTE_ADDR=ip)
        if user is not None:
            force_authenticate(request, user=user, token=token)
        return view(request)


@override_settings(LOGIN_LOCKOUT_ATTEMPTS=3, LOGIN_LOCKOUT_SECONDS=900)
class LoginLimitTests(AuthApiTestCase):
    def setUp(self):
        super().setUp()
        self.authenticate = mock.patch("accounts.api.EmailBackend.authenticate", return_value=None).start()
        mock.patch.object(LoginThrottle, "THROTTLE_RATES", {"login": "1000/min"}).start()

    def login(self, email="victim@aiintelekt.com", ip="10.0.0.1"):
        return self.post(api.login, {"email": email, "password": "guess"}, ip=ip)

    def test_account_locks_after_repeated_failures_from_any_ip(self):
        for n in range(3):
            self.assertEqual(self.login(ip=f"10.0.0.{n}").status_code, 401)
        self.assertEqual(self.login(ip="10.9.9.9").status_code, 429)
        self.assertEqual(self.authenticate.call_count, 3)  # the locked attempt never checks the password
        self.assertIn("locked", self.audit.call_args.kwargs["details"])

    def test_lock_is_per_account(self):
        for _ in range(3):
            self.login()
        self.assertEqual(self.login(email="someone-else@aiintelekt.com").status_code, 401)

    def test_successful_sign_in_clears_the_failures(self):
        self.login()
        self.login()
        user = mock.Mock()
        self.authenticate.return_value = user
        with mock.patch("accounts.api._start_session", return_value={"token": "t"}):
            self.assertEqual(self.login().status_code, 200)
        self.authenticate.return_value = None
        self.login()
        self.login()
        self.assertEqual(self.login().status_code, 401)  # counting started again

    def test_ip_rate_limit(self):
        mock.patch.object(LoginThrottle, "THROTTLE_RATES", {"login": "2/min"}).start()
        statuses = [self.login(email=f"user{n}@aiintelekt.com").status_code for n in range(3)]
        self.assertEqual(statuses, [401, 401, 429])
        self.assertEqual(self.login(email="other@aiintelekt.com", ip="10.0.0.2").status_code, 401)

    def test_forwarded_for_header_is_ignored_without_proxies(self):
        mock.patch.object(LoginThrottle, "THROTTLE_RATES", {"login": "1/min"}).start()
        self.login()
        request = self.factory.post("/api/x", {"email": "x@y.test", "password": "p"}, format="json",
                                    REMOTE_ADDR="10.0.0.1", HTTP_X_FORWARDED_FOR="1.2.3.4")
        self.assertEqual(api.login(request).status_code, 429)


class RegistrationRuleTests(AuthApiTestCase):
    def setUp(self):
        super().setUp()
        mock.patch.object(RegisterThrottle, "THROTTLE_RATES", {"register": "1000/hour"}).start()
        mock.patch.object(api.RegisterCheckThrottle, "THROTTLE_RATES", {"register_check": "1000/hour"}).start()
        self.exists = mock.patch("accounts.api.AppUser.objects").start()

    def register(self, email):
        return self.post(api.register_code, {"email": email})

    @override_settings(ALLOW_REGISTRATION=False)
    def test_closed_sign_up(self):
        self.assertEqual(self.register("new@aiintelekt.com").status_code, 403)
        self.exists.filter.assert_not_called()

    @override_settings(ALLOW_REGISTRATION=True, REGISTRATION_EMAIL_DOMAINS=["aiintelekt.com"])
    def test_other_domains_are_refused(self):
        response = self.register("someone@gmail.com")
        self.assertEqual(response.status_code, 400)
        self.assertIn("@aiintelekt.com", response.data["detail"])
        self.assertEqual(self.register("someone@evil-aiintelekt.com").status_code, 400)

    @override_settings(ALLOW_REGISTRATION=True, REGISTRATION_EMAIL_DOMAINS=["aiintelekt.com"], PUBLIC_RELEASE_NOTES=False)
    def test_options_tell_the_sign_in_page(self):
        response = api.auth_options(self.factory.get("/api/auth/options"))
        self.assertEqual(response.data, {"registrationOpen": True, "registrationDomains": ["aiintelekt.com"],
                                         "publicReleaseNotes": False})


@override_settings(APP_SECRET_KEY="test-secret", ALLOW_REGISTRATION=True, REGISTRATION_EMAIL_DOMAINS=[],
                   EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class SignUpCodeTests(AuthApiTestCase):
    EMAIL = "new@aiintelekt.com"

    def setUp(self):
        super().setUp()
        mock.patch.object(RegisterThrottle, "THROTTLE_RATES", {"register": "1000/hour"}).start()
        mock.patch.object(api.RegisterCheckThrottle, "THROTTLE_RATES", {"register_check": "1000/hour"}).start()
        mock.patch("accounts.api.transaction.atomic").start()
        mock.patch("accounts.api._start_session", return_value={"token": "t"}).start()
        self.users = mock.patch("accounts.api.AppUser.objects").start()
        self.users.filter.return_value.exists.return_value = False

    def send(self, email=EMAIL):
        return self.post(api.register_code, {"email": email})

    def verify(self, code, email=EMAIL):
        return self.post(api.register_verify, {"email": email, "code": code})

    def emailed_code(self):
        return re.search(r"code is: ([0-9]{6})", mail.outbox[-1].body).group(1)

    def wrong(self, code):
        return "000000" if code != "000000" else "111111"

    def test_code_then_password_creates_the_account(self):
        response = self.send(" New@aiintelekt.com ".strip())
        self.assertEqual(response.status_code, 202)
        self.assertEqual(mail.outbox[-1].to, [self.EMAIL])
        code = self.emailed_code()
        self.assertNotIn(code, str(response.data))
        token = self.verify(code).data["signupToken"]
        self.users.create_user.assert_not_called()
        done = self.post(api.register, {"signupToken": token, "email": "other@x.test", "password": "long enough 1"})
        self.assertEqual(done.status_code, 201)
        self.assertEqual(self.users.create_user.call_args.args, (self.EMAIL, "long enough 1"))

    def test_no_account_without_the_code(self):
        self.assertEqual(self.post(api.register, {"email": self.EMAIL, "password": "long enough 1"}).status_code, 400)
        for token in ("a.b", tokens.create_token(1)):
            self.assertEqual(self.post(api.register, {"signupToken": token, "password": "long enough 1"}).status_code, 400)
        self.users.create_user.assert_not_called()

    def test_sign_up_token_is_no_sign_in_token(self):
        self.assertIsNone(tokens.read_token(tokens.create_signup_token(self.EMAIL)))

    def test_expired_confirmation_is_refused(self):
        with mock.patch("accounts.tokens.SIGNUP_TTL_SECONDS", -10):
            self.assertIsNone(tokens.read_signup_token(tokens.create_signup_token(self.EMAIL)))

    def test_code_works_once_and_for_its_address_only(self):
        self.send()
        code = self.emailed_code()
        self.assertEqual(self.verify(code, email="someone@aiintelekt.com").status_code, 400)
        self.assertEqual(self.verify(code).status_code, 200)
        self.assertEqual(self.verify(code).status_code, 400)

    def test_five_wrong_codes_end_it(self):
        self.send()
        code = self.emailed_code()
        for _ in range(5):
            self.assertEqual(self.verify(self.wrong(code)).status_code, 400)
        self.assertEqual(self.verify(code).status_code, 400)

    def test_expired_code_is_refused(self):
        with mock.patch("accounts.signup_codes.TTL_SECONDS", 0):
            self.send()
        self.assertEqual(self.verify(self.emailed_code()).status_code, 400)

    def test_emails_to_one_address_are_limited(self):
        self.assertEqual(self.send().status_code, 202)
        self.assertEqual(self.send().status_code, 429)  # within the minute
        with mock.patch("accounts.signup_codes.RESEND_SECONDS", 0):
            caches["security"].delete(signup_codes._key("wait", self.EMAIL))
            statuses = [self.send().status_code for _ in range(5)]
        self.assertEqual(statuses, [202, 202, 202, 202, 429])

    def test_new_code_replaces_the_old_one(self):
        self.send()
        old = self.emailed_code()
        caches["security"].delete(signup_codes._key("wait", self.EMAIL))
        with mock.patch("accounts.signup_codes.secrets.randbelow", return_value=int(self.wrong(old))):
            self.send()
        self.assertEqual(self.verify(old).status_code, 400)
        self.assertEqual(self.verify(self.emailed_code()).status_code, 200)

    def test_failed_email_is_told_and_can_be_retried(self):
        with mock.patch("accounts.api.send_mail", side_effect=OSError("smtp.internal refused")), \
                self.assertLogs("accounts.api", "ERROR"):
            response = self.send()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("smtp.internal", str(response.data))
        self.assertEqual(self.send().status_code, 202)

    def test_existing_account_gets_no_code(self):
        self.users.filter.return_value.exists.return_value = True
        self.assertEqual(self.send().status_code, 409)
        self.assertEqual(mail.outbox, [])

    @override_settings(ALLOW_REGISTRATION=False)
    def test_closed_sign_up_refuses_every_step(self):
        self.assertEqual(self.send().status_code, 403)
        self.assertEqual(self.verify("123456").status_code, 403)
        self.assertEqual(self.post(api.register, {}).status_code, 403)


class LogoutTests(AuthApiTestCase):
    def setUp(self):
        super().setUp()
        mock.patch("accounts.api.django_logout").start()
        self.revoke = mock.patch("accounts.api.revoke_token").start()
        self.revoke_all = mock.patch("accounts.api.revoke_all_tokens").start()

    def test_logout_revokes_this_token(self):
        self.assertEqual(self.post(api.logout, user=FakeUser(), token="this-token").status_code, 204)
        self.revoke.assert_called_once_with("this-token")

    def test_logout_without_a_token_still_succeeds(self):
        self.assertEqual(self.post(api.logout).status_code, 204)
        self.revoke.assert_not_called()

    def test_logout_everywhere(self):
        self.assertEqual(self.post(api.logout_everywhere, user=FakeUser(id=9), token="t").status_code, 204)
        self.revoke_all.assert_called_once_with(9)
        self.assertEqual(self.post(api.logout_everywhere).status_code, 401)


class ChangePasswordTests(AuthApiTestCase):
    def setUp(self):
        super().setUp()
        mock.patch.object(api.PasswordResetThrottle, "THROTTLE_RATES", {"password_reset": "1000/hour"}).start()
        self.required = mock.patch("accounts.api.PasswordChangeRequired.objects").start()
        mock.patch("accounts.api._start_session", return_value={"token": "new"}).start()
        mock.patch("accounts.api.transaction.atomic").start()
        self.user = mock.Mock(id=3, is_authenticated=True, check_password=lambda raw: raw == "admin")

    def change(self, current, new):
        return self.post(api.change_password, {"currentPassword": current, "newPassword": new}, user=self.user)

    def test_wrong_current_password_or_short_new_one_is_refused(self):
        self.assertEqual(self.change("guess", "a new password").status_code, 400)
        self.assertEqual(self.change("admin", "short").status_code, 400)
        self.assertEqual(self.change("admin", "password123").status_code, 400)  # among the first ones guessed
        self.assertEqual(self.change("admin", "4839201756").status_code, 400)
        self.user.set_password.assert_not_called()

    def test_change_clears_the_requirement_and_signs_in_again(self):
        response = self.change("admin", "a new password")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"token": "new"})
        self.user.set_password.assert_called_once_with("a new password")
        self.required.filter.assert_called_once_with(user_id=3)
        self.assertEqual(self.audit.call_args.args[1], "PASSWORD_CHANGE")

    def test_signed_out_gets_401(self):
        self.assertEqual(self.post(api.change_password, {"currentPassword": "a", "newPassword": "b" * 8}).status_code, 401)


class PasswordChangeGateTests(SimpleTestCase):
    """A user who must change their password reaches only the endpoints needed to do it."""

    def setUp(self):
        from .authentication import BearerTokenAuthentication
        self.auth = BearerTokenAuthentication()
        mock.patch("accounts.authentication.read_token", return_value=3).start()
        self.user = mock.Mock(is_active=True, must_change_password=True)
        mock.patch("accounts.authentication.AppUser.objects.filter").start().return_value.first.return_value = self.user
        self.addCleanup(mock.patch.stopall)

    def authenticate(self, path):
        return self.auth.authenticate(APIRequestFactory().get(path, HTTP_AUTHORIZATION="Bearer t"))

    def test_only_the_password_change_endpoints_are_open(self):
        for path in ("/api/auth/me", "/api/auth/change-password", "/api/auth/logout"):
            self.assertEqual(self.authenticate(path), (self.user, "t"))
        from rest_framework.exceptions import PermissionDenied
        for path in ("/api/releases", "/api/admin/users", "/api/integrations/credentials"):
            with self.assertRaises(PermissionDenied):
                self.authenticate(path)

    def test_everything_is_open_after_the_change(self):
        self.user.must_change_password = False
        self.assertEqual(self.authenticate("/api/admin/users"), (self.user, "t"))


class HiddenMenuTests(SimpleTestCase):
    def test_every_user_gets_the_turned_off_menus(self):
        from accounts.api import user_json
        user = mock.Mock(id=3, username="a@b.test", email="a@b.test", display_name=None, must_change_password=False)
        user.active_groups.return_value = set()
        with mock.patch("integrations.scope.hidden_menus", return_value=["/jira", "/audit"]), \
                mock.patch("releases.access.for_user", return_value={1: ["CT"], 2: []}), \
                mock.patch("releases.services.ai_assistant.is_configured", return_value=True):
            self.assertEqual(user_json(user)["hiddenMenus"], ["/jira", "/audit"])

    def test_repository_pages_are_hidden_when_every_product_is_limited_to_jira_projects(self):
        from accounts.api import _limited_menus
        for allowed, hidden in ((None, []), ({}, []), ({1: ["CT"], 2: []}, []), ({1: ["CT"]}, ["/bitbucket", "/commits"])):
            with self.subTest(allowed=allowed), mock.patch("releases.access.for_user", return_value=allowed):
                self.assertEqual(_limited_menus(mock.Mock()), hidden)


class RoleTests(SimpleTestCase):
    """superadmin may do everything; admin works on the release notes only."""
    factory = APIRequestFactory()

    def user(self, groups):
        user = AppUser(id=3, username="a@b.test", email="a@b.test")
        patcher = mock.patch.object(AppUser, "active_groups", return_value=set(groups))
        patcher.start()
        self.addCleanup(patcher.stop)
        return user

    def status(self, view, user, method="post", **kwargs):
        request = getattr(self.factory, method)("/api/x", {}, format="json")
        force_authenticate(request, user=user)
        return view(request, **kwargs).status_code

    def test_roles_from_groups(self):
        for groups, role, admin, superadmin, jira in [
            (["FULLADMIN", "RELEASE_ADMIN"], "superadmin", True, True, True),
            (["RELEASE_ADMIN"], "admin", True, False, True),
            (["JIRA_VIEWER"], "jira", False, False, True),
            ([], "user", False, False, False),
        ]:
            with self.subTest(role=role), mock.patch.object(AppUser, "active_groups", return_value=set(groups)):
                user = AppUser(id=3)
                self.assertEqual((user.role, user.is_admin, user.is_super_admin, user.can_view_jira),
                                 (role, admin, superadmin, jira))

    def test_the_menus_and_tabs_chosen_for_an_admin_decide_what_opens(self):
        from audit import api as audit_api
        from config import server_settings
        from integrations import api as integrations_api
        from releases import api as releases_api
        mock.patch("jira.api.record").start()
        self.addCleanup(mock.patch.stopall)
        endpoints = [
            ("audit", audit_api.audit_log, "get", {}), ("server", server_settings.server_settings, "get", {}),
            ("users", api.list_users, "get", {}), ("users", api.update_user_products, "put", {"user_id": 1}),
            ("products", releases_api.add_product, "post", {}), ("products", integrations_api.client_rule_list, "post", {"product_id": 1}),
            ("logos", releases_api.email_logos, "post", {}), ("import", releases_api.publish, "post", {}),
            ("import", integrations_api.release_draft, "post", {}), ("integrations", integrations_api.scope_add, "post", {}),
            ("integrations", releases_api.release_versions, "get", {}), ("integrations", releases_api.archive_release, "post", {"release_id": 1}),
            ("dashboard", integrations_api.dashboard, "get", {}), ("jira", integrations_api.jira_issues, "get", {}),
            ("repositories", integrations_api.bitbucket_repositories, "get", {}),
            ("commits", integrations_api.bitbucket_commits, "get", {"slug": "x"}),
        ]
        admin = self.user(["RELEASE_ADMIN"])
        for area, view, method, kwargs in endpoints:
            others = tuple(a for a in areas.AREAS if a != area)
            with self.subTest(area=area, view=view.__name__), mock.patch.object(AppUser, "admin_areas", others):
                self.assertEqual(self.status(view, admin, method, **kwargs), 403)
            request = mock.Mock(user=admin)
            with self.subTest(allowed=area, view=view.__name__), mock.patch.object(AppUser, "admin_areas", (area,)):
                self.assertTrue(all(p().has_permission(request, None) for p in view.cls.permission_classes))

    def test_the_usual_areas_and_chosen_ones(self):
        with mock.patch.object(AdminAreas.objects, "filter") as rows:
            rows.return_value.first.return_value = None
            self.assertEqual(AppUser(id=3).admin_areas, areas.DEFAULT)
            self.assertFalse({"users", "products", "integrations"} & set(areas.DEFAULT))
            rows.return_value.first.return_value = AdminAreas(areas="logos,products,gone")
            self.assertEqual(AppUser(id=3).admin_areas, ("products", "logos"))
            rows.return_value.first.return_value = AdminAreas(areas="")
            self.assertEqual(AppUser(id=3).admin_areas, ())

    def put_areas(self, by, target_role, chosen):
        request = self.factory.put("/api/x", {"areas": chosen}, format="json")
        force_authenticate(request, user=by)
        target = mock.Mock(id=9, role=target_role, username="other")
        with mock.patch.object(api.AppUser.objects, "filter") as found, mock.patch("accounts.api.transaction"), \
                mock.patch.object(AdminAreas.objects, "update_or_create") as save, mock.patch("accounts.api.record") as record, \
                mock.patch("accounts.api.admin_user_json", return_value={}), mock.patch("accounts.api._jira_view_stats"):
            found.return_value.first.return_value = target
            return api.update_admin_areas(request, user_id=9).status_code, save, record

    def test_only_a_super_admin_chooses_them_and_only_for_admins(self):
        boss = FakeUser(admin=True)
        status, save, record = self.put_areas(boss, "admin", ["products", "dashboard"])
        self.assertEqual(status, 200)
        save.assert_called_once_with(user_id=9, defaults={"areas": "dashboard,products"})
        self.assertIn("dashboard, products", record.call_args.kwargs["details"])
        self.assertEqual(self.put_areas(boss, "admin", [])[0], 200)
        for by, role, chosen, expected in ((boss, "user", ["jira"], 400), (boss, "superadmin", ["jira"], 400), (boss, "admin", ["nope"], 400)):
            status, save, _ = self.put_areas(by, role, chosen)
            self.assertEqual(status, expected)
            save.assert_not_called()
        helper = FakeUser(admin=True, superadmin=False)
        helper.admin_areas = areas.AREAS  # even with every tab, an admin can't give themselves or others more
        self.assertEqual(self.put_areas(helper, "admin", ["users"])[0], 403)

    def test_an_admin_with_the_users_tab_cannot_touch_or_make_admins(self):
        helper = FakeUser(admin=True, superadmin=False)
        helper.admin_areas = ("users",)
        for target_admin, body in ((True, {"isEnabled": False}), (True, {"role": "user"}), (False, {"role": "admin"}), (False, {"role": "superadmin"})):
            target = mock.Mock(id=9, is_admin=target_admin, is_super_admin=False)
            request = self.factory.patch("/api/x", body, format="json")
            force_authenticate(request, user=helper)
            with self.subTest(target_admin=target_admin, body=body), mock.patch.object(api.AppUser.objects, "filter") as found:
                found.return_value.first.return_value = target
                self.assertEqual(api.update_user(request, user_id=9).status_code, 403)
                target.set_role.assert_not_called()
                target.save.assert_not_called()

    def test_admin_is_kept_out_of_super_admin_endpoints(self):
        from integrations import api as integrations_api
        from releases import api as releases_api
        from accounts import api as accounts_api
        admin = self.user(["RELEASE_ADMIN"])
        mock.patch.object(AppUser, "admin_areas", areas.DEFAULT).start()
        self.addCleanup(mock.patch.stopall)
        for view, method, kwargs in [
            (accounts_api.list_users, "get", {}), (accounts_api.update_user, "patch", {"user_id": 1}),
            (releases_api.approve_item, "post", {"item_id": 1}), (releases_api.approve_release, "post", {"release_id": 1}),
            (integrations_api.credentials_settings, "get", {}), (integrations_api.credentials_settings, "put", {}),
            (integrations_api.credential_reveal, "post", {}),
            (integrations_api.scope_add, "post", {}),  # but the menu switches: integrations.tests.test_api
            (integrations_api.product_repository_add, "post", {"product_id": 1}),
            (integrations_api.product_repository_remove, "delete", {"product_id": 1, "slug": "x"}),
            (integrations_api.client_rule_list, "post", {"product_id": 1}),
            (integrations_api.client_rule_remove, "delete", {"product_id": 1, "rule_id": 1}),
            (releases_api.add_product, "post", {}), (releases_api.remove_product, "delete", {"product_id": 1}),
            (releases_api.new_public_key, "post", {"product_id": 1}),
        ]:
            with self.subTest(view=view.__name__, method=method):
                self.assertEqual(self.status(view, admin, method, **kwargs), 403)

    def test_only_a_super_admin_deletes_a_version(self):
        from releases import api as releases_api
        with mock.patch.object(releases_api, "_get_release"), \
                mock.patch.object(releases_api, "_delete_release", return_value=releases_api.Response(status=204)) as delete:
            self.assertEqual(self.status(releases_api.release_detail, self.user(["RELEASE_ADMIN"]), "delete", release_id=1), 403)
            delete.assert_not_called()
            self.assertEqual(self.status(releases_api.release_detail, self.user(["FULLADMIN"]), "delete", release_id=1), 204)

    def test_django_admin_is_for_super_admins(self):
        with mock.patch.object(AppUser, "must_change_password", False):
            self.assertFalse(self.user(["RELEASE_ADMIN"]).is_staff)
            self.assertTrue(self.user(["FULLADMIN"]).is_staff)
