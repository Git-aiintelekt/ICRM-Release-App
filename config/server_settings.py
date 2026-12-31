"""Settings → Server settings: the values in use on this server, for admins and super admins, read only.

Only the settings listed here are shown. Passwords, tokens and secrets are never returned, only whether they are set."""
import os

from django.conf import settings
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .api import CanOpen


def _duration(seconds) -> str:
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size and seconds % size == 0:
            count = seconds // size
            return f"{count} {unit}{'' if count == 1 else 's'}"
    return f"{seconds} seconds"


def _text(value) -> str:
    if isinstance(value, bool):
        return "On" if value else "Off"
    if isinstance(value, (list, tuple)):
        return ", ".join(value)
    return str(value or "")


def _rate(scope):
    return lambda: settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"][scope]


def _seconds(name):
    return lambda: _duration(getattr(settings, name))


# (.env name, what it does, how to read the value in use: None = the Django setting of the same name)
GROUPS = [
    ("Jira", [
        ("JIRA_PROJECT_KEYS", "Jira projects the app always reads. Add more in Integrations → Jira projects.", None),
        ("JIRA_BUG_ISSUE_TYPES", "Issue types counted as bugs.", None),
        ("JIRA_RESOLVED_STATUSES", "Jira statuses counted as resolved.", None),
        ("JIRA_CLOSED_STATUSES", "Jira statuses counted as closed.", None),
        ("JIRA_SOURCE_CLIENT_FIELD", "The Jira field that names a ticket's client, for clients' Jira rules.", None),
        ("JIRA_FIX_VERSION_MAP", "App version = Jira fix version names. Optional: no screen uses it now.", None),
    ]),
    ("Repositories and release notes", [
        ("BITBUCKET_REPOSITORIES", "The starting list of repositories. Add more on the Repositories page.", None),
        ("GITHUB_API_URL", "GitHub's address. Change it only for GitHub Enterprise Server.", None),
        ("RELEASE_BRANCH_SYNC", "Adds Jira issues committed to a published release's branch by itself.", None),
        ("INTEGRATION_CACHE_SECONDS", "How long Jira, Bitbucket and GitHub answers are reused.", _seconds("INTEGRATION_CACHE_SECONDS")),
        ("INTEGRATION_TIMEOUT_SECONDS", "How long to wait for one answer from them.", _seconds("INTEGRATION_TIMEOUT_SECONDS")),
        ("UPLOAD_DIR", "Folder of the screenshots and videos. Back it up with the database.", None),
    ]),
    ("Public page", [
        ("PUBLIC_RELEASE_NOTES", "Whether public links open without sign-in.", None),
        ("THROTTLE_PUBLIC", "Public page requests allowed per visitor.", _rate("public_read")),
        ("APP_BASE_URL", "The app's address, used in email links.", None),
    ]),
    ("Sign-in", [
        ("ALLOW_REGISTRATION", "Whether people can create their own account.", None),
        ("REGISTRATION_EMAIL_DOMAINS", "Email domains that may sign up. Empty: any.", None),
        ("TOKEN_TTL_SECONDS", "How long a sign-in lasts.", _seconds("TOKEN_TTL_SECONDS")),
        ("PASSWORD_RESET_TTL_SECONDS", "How long a password reset link works.", _seconds("PASSWORD_RESET_TTL_SECONDS")),
        ("LOGIN_LOCKOUT_ATTEMPTS", "Wrong passwords before an account is locked.", None),
        ("LOGIN_LOCKOUT_SECONDS", "How long it stays locked.", _seconds("LOGIN_LOCKOUT_SECONDS")),
        ("ENABLE_DJANGO_ADMIN", "The technical admin site at /admin/.", None),
    ]),
    ("Email", [
        ("EMAIL_MODE", "smtp sends emails; file only saves them on the server; console prints them.", None),
        ("MAIL_FROM", "The sender of the emails.", lambda: settings.DEFAULT_FROM_EMAIL),
        ("EMAIL_LINK_DAYS", "How many days links to pictures and videos in emails work.", None),
        ("SMTP_HOST", "The mail server (EMAIL_MODE smtp).", lambda: os.environ.get("SMTP_HOST", "")),
    ]),
    ("Assistant and AI", [
        ("AI_MODEL", "The Claude model of the AI features.", None),
        ("THROTTLE_AI", "AI requests allowed per user.", _rate("ai")),
        ("THROTTLE_ASSISTANT", "Robot questions allowed per user.", _rate("assistant")),
        ("THROTTLE_CACHE_CLEAR", "Clear cache & refresh clicks allowed per user.", _rate("cache_clear")),
    ]),
]
SECRETS = [
    ("DJANGO_SECRET_KEY", "Django's own secret."),
    ("APP_SECRET_KEY", "Signs sign-ins and encrypts the saved tokens. Never change it once set."),
    ("DB_PASSWORD", "The database password."),
    ("SMTP_PASSWORD", "The mail server password."),
]


def _row(name, purpose, read) -> dict:
    value = _text(read() if read else getattr(settings, name))
    return {"name": name, "purpose": purpose, "value": value or "Empty", "fromEnv": name in os.environ}


def server_settings_json() -> list[dict]:
    groups = [{"title": title, "rows": [_row(*row) for row in rows]} for title, rows in GROUPS]
    secrets = [{"name": name, "purpose": purpose, "value": "Set (hidden)" if os.environ.get(name) else "Not set",
                "fromEnv": name in os.environ} for name, purpose in SECRETS]
    return groups + [{"title": "Secrets (values are never shown)", "rows": secrets}]


@api_view(["GET"])
@permission_classes([CanOpen("server")])
def server_settings(request):
    return Response(server_settings_json())
