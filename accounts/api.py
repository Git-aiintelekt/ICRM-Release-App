"""/api/auth/* (sign in, sign up, password reset and change) and /api/admin/users (who is admin / may see Jira)."""
import logging
import threading

from django.conf import settings
from django.contrib.auth import login as django_login
from django.contrib.auth import logout as django_logout
from django.contrib.auth.password_validation import validate_password
from django.core.cache import caches
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Count, Max
from django.utils import timezone
from rest_framework import exceptions, serializers, status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.response import Response

from audit import models as audit
from audit.models import AuditLog
from audit.service import record
from config.api import (CanOpen, IsSignedIn, IsSuperAdmin, LoginThrottle, PasswordResetThrottle, RegisterCheckThrottle,
                        RegisterThrottle, bad_request, not_found)
from config.mail import delivery_mode

from . import areas, signup_codes
from .backends import EmailBackend
from .models import ROLE_GROUPS, SUPER_ADMIN_GROUP_ID, AdminAreas, AppUser, AppUserSecurityGroup, PasswordChangeRequired, role_of
from .tokens import (create_reset_token, create_signup_token, create_token, read_reset_token, read_signup_token,
                     revoke_all_tokens, revoke_token)

log = logging.getLogger(__name__)
cache = caches["security"]  # failed sign-ins per account

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _role_json(user: AppUser) -> dict:
    """isAdmin: works on the release notes (an admin or a super admin)."""
    role = role_of(user.active_groups())
    return {"role": role, "isSuperAdmin": role == "superadmin", "isAdmin": role in ("superadmin", "admin"),
            "canViewJira": role != "user",
            "areas": list({"superadmin": lambda: areas.AREAS, "admin": lambda: user.admin_areas}.get(role, tuple)())}


def user_json(user: AppUser) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "displayName": user.display_name,
        **_role_json(user),
        # True for a default login until its password is changed: the app shows only the change form.
        "mustChangePassword": user.must_change_password,
        # Left-menu pages an admin turned off for everyone (Settings → Menu).
        "hiddenMenus": _hidden_menus() + [m for m in _limited_menus(user) if m not in _hidden_menus()],
        # The Release assistant and AI writing help show only once Claude is set up (releases/services/ai_assistant.py).
        "aiEnabled": _ai_enabled(),
    }


def _limited_menus(user: AppUser) -> list[str]:
    """The repository pages, for a person whose every product is limited to some Jira projects (releases/access.py)."""
    from releases import access
    allowed = access.for_user(user)
    return ["/bitbucket", "/commits"] if allowed and all(allowed.values()) else []


def _ai_enabled() -> bool:
    from releases.services import ai_assistant  # releases imports accounts: imported here, not at the top
    return ai_assistant.is_configured()


def _hidden_menus() -> list[str]:
    from integrations import scope  # integrations imports accounts: imported here, not at the top
    return scope.hidden_menus()


def _start_session(request, user: AppUser) -> dict:
    # The Django session lets the same person open Django Admin without signing in again.
    django_login(request._request, user, backend="accounts.backends.EmailBackend")
    return {"token": create_token(user.id), "user": user_json(user)}


class CredentialsSerializer(serializers.Serializer):
    # Every account signs in with its email address.
    email = serializers.CharField(min_length=1, max_length=191, trim_whitespace=False)
    password = serializers.CharField(min_length=1, max_length=200, trim_whitespace=False)


class RegisterCodeSerializer(serializers.Serializer):
    email = serializers.RegexField(EMAIL_PATTERN, max_length=191)


class RegisterVerifySerializer(serializers.Serializer):
    email = serializers.RegexField(EMAIL_PATTERN, max_length=191)
    code = serializers.RegexField(r"^[0-9]{6}$", error_messages={"invalid": "Enter the 6 digits from the email."})


class NewPasswordField(serializers.CharField):
    """At least 8 characters, and not one of the passwords guessed first (AUTH_PASSWORD_VALIDATORS)."""

    def __init__(self):
        super().__init__(min_length=8, max_length=200, trim_whitespace=False, validators=[validate_password])


class RegisterSerializer(serializers.Serializer):
    signup_token = serializers.CharField(max_length=1000)
    password = NewPasswordField()
    display_name = serializers.CharField(max_length=150, required=False, allow_null=True, allow_blank=True)


class ForgotPasswordSerializer(serializers.Serializer):
    email = serializers.CharField(min_length=1, max_length=191)


class ResetPasswordSerializer(serializers.Serializer):
    token = serializers.CharField(min_length=1, max_length=1000)
    password = NewPasswordField()


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(min_length=1, max_length=200, trim_whitespace=False)
    new_password = NewPasswordField()


def _valid(serializer_class, request):
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def _registration_domains_text() -> str:
    return ", ".join(f"@{d}" for d in settings.REGISTRATION_EMAIL_DOMAINS)


@api_view(["GET"])
def auth_options(request):
    """What the sign-in page offers: whether self sign-up is open, and for which email domains; and whether the
    public release notes page is switched on (the Release Notes page then offers its link)."""
    return Response({"registrationOpen": settings.ALLOW_REGISTRATION,
                     "registrationDomains": settings.REGISTRATION_EMAIL_DOMAINS,
                     "publicReleaseNotes": settings.PUBLIC_RELEASE_NOTES})


def _signup_closed():
    if settings.ALLOW_REGISTRATION:
        return None
    return Response({"detail": "Sign-up is closed. Ask an administrator for an account."},
                    status=status.HTTP_403_FORBIDDEN)


def _signup_email_problem(email: str):
    """Why this address can't get an account (its domain, or it has one already), as the answer; None when it can."""
    domains = settings.REGISTRATION_EMAIL_DOMAINS
    if domains and email.rpartition("@")[2] not in domains:
        raise bad_request(f"Sign-up is limited to {_registration_domains_text()} email addresses.")
    if AppUser.objects.filter(email=email).exists() or AppUser.objects.filter(username=email).exists():
        return Response({"detail": "An account with that email already exists."}, status=status.HTTP_409_CONFLICT)
    return None


@api_view(["POST"])
@throttle_classes([RegisterThrottle])
def register_code(request):
    """Sign-up, step 1: emails a code to the address. The answer never holds the code."""
    if closed := _signup_closed():
        return closed
    email = _valid(RegisterCodeSerializer, request)["email"].strip().lower()
    if problem := _signup_email_problem(email):
        return problem
    try:
        code = signup_codes.create(email)
    except signup_codes.TooManyCodes as exc:
        return Response({"detail": str(exc)}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    minutes = signup_codes.TTL_SECONDS // 60
    text = (
        "Hello,\n\n"
        f"Your Release Manager sign-up code is: {code}\n\n"
        f"Enter it on the sign-up page to confirm this email address. It works once, for {minutes} minutes.\n\n"
        "If you didn't ask for an account, ignore this email; no account is created without the code.\n"
    )
    # Not in the background: the person waits for this email, so they must be told when it can't be sent.
    try:
        send_mail("Your Release Manager sign-up code", text, None, [email], fail_silently=False)
    except Exception as exc:  # noqa: BLE001 - any mail failure gets the same answer; the reason is for the log
        signup_codes.cancel(email)
        log.error("Sign-up code email could not be sent: %s: %s", type(exc).__name__, exc)
        return Response({"detail": "The code could not be emailed. Try again later, or ask an administrator."},
                        status=status.HTTP_502_BAD_GATEWAY)
    log.info("Sign-up code email handed to the %s mail backend.", delivery_mode())
    return Response({"message": f"We sent a 6-digit code to {email}. It works for {minutes} minutes.",
                     "resendSeconds": signup_codes.RESEND_SECONDS}, status=status.HTTP_202_ACCEPTED)


@api_view(["POST"])
@throttle_classes([RegisterCheckThrottle])
def register_verify(request):
    """Sign-up, step 2: the right code gives the token that step 3 needs."""
    if closed := _signup_closed():
        return closed
    body = _valid(RegisterVerifySerializer, request)
    email = body["email"].strip().lower()
    if not signup_codes.check(email, body["code"]):
        raise bad_request("That code is wrong, expired or already used. Check the email, or ask for a new code.")
    return Response({"signupToken": create_signup_token(email)})


@api_view(["POST"])
@throttle_classes([RegisterCheckThrottle])
def register(request):
    """Sign-up, step 3: creates the account. The address comes from the token, never from the request."""
    if closed := _signup_closed():
        return closed
    body = _valid(RegisterSerializer, request)
    email = read_signup_token(body["signup_token"])
    if email is None:
        raise bad_request("Your email confirmation has expired. Ask for a new code.")
    if problem := _signup_email_problem(email):
        return problem
    # New accounts use their email as the username and get no admin or Jira access; an admin grants it.
    with transaction.atomic():
        user = AppUser.objects.create_user(email, body["password"], email=email,
                                           display_name=(body.get("display_name") or "").strip() or None)
        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])
        record(request, audit.REGISTER, user)
    return Response(_start_session(request, user), status=status.HTTP_201_CREATED)


def _failures_key(identifier: str) -> str:
    return f"login-failures:{identifier}"


def _find_user(identifier: str) -> AppUser | None:
    return AppUser.objects.filter(email=identifier).first()


@api_view(["POST"])
@throttle_classes([LoginThrottle])
def login(request):
    body = _valid(CredentialsSerializer, request)
    identifier = body["email"].strip().lower()
    failures_key = _failures_key(identifier)
    if cache.get(failures_key, 0) >= settings.LOGIN_LOCKOUT_ATTEMPTS:
        record(request, audit.LOGIN_FAILED, _find_user(identifier), username=identifier,
               details="locked: too many failed sign-ins")
        minutes = max(1, settings.LOGIN_LOCKOUT_SECONDS // 60)
        return Response({"detail": f"Too many failed sign-ins. Try again in {minutes} minutes, or reset your password."},
                        status=status.HTTP_429_TOO_MANY_REQUESTS)
    user = EmailBackend().authenticate(request._request, username=identifier, password=body["password"])
    if user is None:
        # The window starts at the first failure; later failures don't extend it.
        if not cache.add(failures_key, 1, settings.LOGIN_LOCKOUT_SECONDS):
            try:
                cache.incr(failures_key)
            except ValueError:  # expired between add() and incr()
                cache.add(failures_key, 1, settings.LOGIN_LOCKOUT_SECONDS)
        found = _find_user(identifier)
        reason = "unknown user" if found is None else "account disabled" if not found.is_active else "wrong password"
        record(request, audit.LOGIN_FAILED, found, username=identifier, details=reason)
        return Response({"detail": "Incorrect email or password."}, status=status.HTTP_401_UNAUTHORIZED)
    cache.delete(failures_key)
    user.last_login = timezone.now()
    user.save(update_fields=["last_login"])
    record(request, audit.LOGIN, user)
    return Response(_start_session(request, user))


@api_view(["POST"])
def logout(request):
    """Signs out this device: its token stops working at once, not only when it expires."""
    if isinstance(request.auth, str):
        revoke_token(request.auth)
    django_logout(request._request)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["POST"])
@permission_classes([IsSignedIn])
def logout_everywhere(request):
    """Ends every sign-in of this user, on every device (e.g. after a lost laptop)."""
    revoke_all_tokens(request.user.id)
    record(request, audit.LOGOUT_EVERYWHERE, request.user)
    django_logout(request._request)
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET"])
@permission_classes([IsSignedIn])
def me(request):
    return Response(user_json(request.user))


def _send_reset_mail(address: str, text: str) -> None:
    """Runs in a background thread: a failure can't reach the user, so it goes to the server log."""
    try:
        send_mail("Reset your Release Manager password", text, None, [address], fail_silently=False)
        log.info("Password reset email handed to the %s mail backend.", delivery_mode())
    except Exception as exc:  # noqa: BLE001 - any failure here would otherwise vanish with the thread
        log.error("Password reset email could not be sent: %s: %s", type(exc).__name__, exc)


@api_view(["POST"])
@throttle_classes([PasswordResetThrottle])
def forgot_password(request):
    email = _valid(ForgotPasswordSerializer, request)["email"].strip().lower()
    user = AppUser.objects.filter(email=email).first()
    if user is not None and user.is_active:
        link = f"{settings.APP_BASE_URL}/reset-password?token={create_reset_token(user)}"
        minutes = settings.PASSWORD_RESET_TTL_SECONDS // 60
        text = (
            f"Hello {user.display_name or user.email},\n\n"
            "Someone asked to reset the password for your Release Manager account.\n"
            f"Choose a new password here (the link works once, for {minutes} minutes):\n\n"
            f"{link}\n\n"
            "If you didn't ask for this, ignore this email; your password stays the same.\n"
        )
        # In the background, so a slow mail server doesn't delay the reply or reveal that the account exists.
        threading.Thread(target=_send_reset_mail, daemon=True, args=(user.email, text)).start()
    record(request, audit.PASSWORD_RESET_REQUEST, user, username=email,
           details=None if user is not None and user.is_active else "no enabled account with that email")
    # Same answer whether or not the account exists, so this can't be used to find out who has one.
    return Response({"message": "If an account uses that email, we've sent it a link to reset the password."},
                    status=status.HTTP_202_ACCEPTED)


@api_view(["POST"])
@throttle_classes([PasswordResetThrottle])
def reset_password(request):
    body = _valid(ResetPasswordSerializer, request)
    user = read_reset_token(body["token"])
    if user is None:
        raise bad_request("This reset link is invalid, expired or already used. Ask for a new one.")
    user.set_password(body["password"])  # the save ends every earlier sign-in (AppUser.save)
    user.last_login = timezone.now()
    user.save(update_fields=["password", "last_login"])
    PasswordChangeRequired.objects.filter(user_id=user.id).delete()
    for identifier in {user.email, user.username} - {None}:
        cache.delete(_failures_key(identifier))
    record(request, audit.PASSWORD_RESET, user)
    return Response(_start_session(request, user))


@api_view(["POST"])
@permission_classes([IsSignedIn])
@throttle_classes([PasswordResetThrottle])
def change_password(request):
    """A signed-in user replaces their password (required first for the default admin account)."""
    body = _valid(ChangePasswordSerializer, request)
    user = request.user
    if not user.check_password(body["current_password"]):
        raise bad_request("The current password is not correct.")
    if body["new_password"] == body["current_password"]:
        raise bad_request("Choose a password different from the current one.")
    with transaction.atomic():
        user.set_password(body["new_password"])  # the save ends every earlier sign-in, this one included
        user.save(update_fields=["password"])
        PasswordChangeRequired.objects.filter(user_id=user.id).delete()
        record(request, audit.PASSWORD_CHANGE, user)
    return Response(_start_session(request, user))


# ---- Admin: users and access ----

def _jira_view_stats() -> dict[int, tuple[int, object]]:
    rows = (
        AuditLog.objects.filter(action=audit.JIRA_ISSUE_VIEW, user_id__isnull=False)
        .values("user_id").annotate(n=Count("id"), last=Max("created_at"))
    )
    return {row["user_id"]: (row["n"], row["last"]) for row in rows}


def _iso(value):
    return value.isoformat() if value else None


def _access_rows(**lookup) -> dict[int, list[dict]]:
    """{user id: [{productId, label, projects}]}: the products and clients assigned to each user."""
    from releases.models import UserProductAccess  # releases imports accounts: imported here, not at the top
    found: dict[int, list[dict]] = {}
    for row in UserProductAccess.objects.filter(**lookup).select_related("product__parent"):
        found.setdefault(row.user_id, []).append(
            {"productId": row.product_id, "label": row.product.label, "projects": row.projects})
    return found


def admin_user_json(user: AppUser, stats: dict, access: list[dict]) -> dict:
    """access: what a user or Jira viewer may see; admins and super admins see everything whatever it says."""
    count, last = stats.get(user.id, (0, None))
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "displayName": user.display_name,
        "isEnabled": user.is_active,
        **_role_json(user),
        "createdAt": _iso(user.created_at),
        "lastLoginAt": _iso(user.last_login),
        "jiraViewCount": count,
        "lastJiraViewAt": _iso(last),
        "access": access,
    }


def _other_super_admins(user_id: int) -> int:
    now = timezone.now()
    return (
        AppUserSecurityGroup.objects.filter(group_id=SUPER_ADMIN_GROUP_ID, from_date__lte=now, user__is_active=True)
        .exclude(thru_date__lte=now).exclude(user_id=user_id).values("user_id").distinct().count()
    )


class UpdateUserAccessSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=[*ROLE_GROUPS, "user"], required=False, allow_null=True)
    is_enabled = serializers.BooleanField(required=False, allow_null=True)


@api_view(["GET"])
@permission_classes([CanOpen("users")])
def list_users(request):
    stats = _jira_view_stats()
    access = _access_rows()
    return Response([admin_user_json(u, stats, access.get(u.id, [])) for u in AppUser.objects.order_by("username")])


@api_view(["PATCH"])
@permission_classes([CanOpen("users")])
def update_user(request, user_id):
    body = _valid(UpdateUserAccessSerializer, request)
    user = AppUser.objects.filter(pk=user_id).first()
    if user is None:
        raise not_found("User not found.")
    role, is_enabled = body.get("role"), body.get("is_enabled")
    # An admin with the Users & access tab manages users and Jira viewers: never admins, nor who becomes one.
    if not request.user.is_super_admin and (user.is_admin or role in ("superadmin", "admin")):
        raise exceptions.PermissionDenied("Only a super admin can change an admin, or make someone an admin.")
    removing = (role is not None and role != "superadmin") or is_enabled is False
    if removing and user.is_super_admin and _other_super_admins(user.id) == 0:
        raise bad_request("At least one enabled super admin must remain.")
    if user.id == request.user.id and removing:
        raise bad_request("You can't lower your own role or disable yourself.")

    changes = []
    with transaction.atomic():
        if role is not None and user.set_role(role):
            changes.append(f"role: {role}")
            AdminAreas.objects.filter(user_id=user.id).delete()  # chosen for the old role
        if is_enabled is not None and is_enabled != user.is_active:
            user.is_active = is_enabled
            user.save(update_fields=["is_active"])
            if not is_enabled:
                revoke_all_tokens(user.id)  # stays signed out if the account is enabled again
            changes.append("enabled account" if is_enabled else "disabled account")
        if changes:
            record(request, audit.ACCESS_CHANGE, request.user, target=user.username, details=", ".join(changes))
    return Response(admin_user_json(user, _jira_view_stats(), _access_rows(user_id=user.id).get(user.id, [])))


class AdminAreasSerializer(serializers.Serializer):
    areas = serializers.MultipleChoiceField(choices=areas.AREAS, allow_empty=True)


@api_view(["PUT"])
@permission_classes([IsSuperAdmin])
def update_admin_areas(request, user_id):
    """{areas: ["dashboard", ...]}: every menu and Settings tab this admin opens; replaces what was chosen."""
    chosen = _valid(AdminAreasSerializer, request)["areas"]
    user = AppUser.objects.filter(pk=user_id).first()
    if user is None:
        raise not_found("User not found.")
    if user.role != "admin":
        raise bad_request("Menus and tabs are chosen for admins only. Super admins have all of them.")
    listed = [a for a in areas.AREAS if a in chosen]
    with transaction.atomic():
        AdminAreas.objects.update_or_create(user_id=user.id, defaults={"areas": ",".join(listed)})
        record(request, audit.ACCESS_CHANGE, request.user, target=user.username,
               details=f"menus and tabs: {', '.join(listed) or 'none'}")
    return Response(admin_user_json(user, _jira_view_stats(), []))


class ProductAccessSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    projects = serializers.ListField(child=serializers.RegexField(r"^[A-Za-z][A-Za-z0-9_]{1,9}$"), required=False,
                                     default=list, max_length=40)


class UserProductsSerializer(serializers.Serializer):
    products = ProductAccessSerializer(many=True, max_length=500)

    def validate_products(self, value):
        from releases.models import Product
        ids = [p["product_id"] for p in value]
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("Each product or client once.")
        if Product.objects.filter(pk__in=ids).count() != len(ids):
            raise serializers.ValidationError("A product or client no longer exists. Reload the page.")
        return value


@api_view(["PUT"])
@permission_classes([CanOpen("users")])
def update_user_products(request, user_id):
    """{products: [{productId, projects}]}: everything this user or Jira viewer may see; replaces what was assigned."""
    from releases.models import UserProductAccess
    body = _valid(UserProductsSerializer, request)
    user = AppUser.objects.filter(pk=user_id).first()
    if user is None:
        raise not_found("User not found.")
    if user.is_admin:
        raise bad_request("Admins and super admins see every product and client. Change the role first.")
    with transaction.atomic():
        UserProductAccess.objects.filter(user_id=user.id).delete()
        UserProductAccess.objects.bulk_create([
            UserProductAccess(user_id=user.id, product_id=p["product_id"],
                              jira_projects=",".join(sorted({k.upper() for k in p["projects"]})))
            for p in body["products"]])
        access = _access_rows(user_id=user.id).get(user.id, [])
        shown = "; ".join(a["label"] + (f" ({', '.join(a['projects'])})" if a["projects"] else "") for a in access)
        record(request, audit.ACCESS_CHANGE, request.user, target=user.username,
               details=f"may see: {shown or 'nothing'}"[:1000])
    return Response(admin_user_json(user, _jira_view_stats(), access))
