"""Settings shared by every environment. dev.py and prod.py import this and adjust it.

All secrets and per-server values come from the environment (.env locally); see .env.example.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
FRONTEND_DIR = BASE_DIR / "frontend"


def env(name, default=None):
    return os.environ.get(name, default)


def env_list(name, default=""):
    return [value.strip() for value in env(name, default).split(",") if value.strip()]


SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "accounts",
    "audit",
    "releases",
    "jira",
    "frontend_app",
    "integrations",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "config.middleware.BodySizeLimitMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# ---- Content Security Policy: only this site's own scripts, styles, images and API ----
# Enforced unless CSP_ENFORCE=false: then browsers only log what it would block (developer tools console).
from django.utils.csp import CSP  # noqa: E402

_CSP_POLICY = {
    "default-src": [CSP.SELF],
    "script-src": [CSP.SELF],
    "style-src": [CSP.SELF, CSP.UNSAFE_INLINE],  # React style={{…}} attributes
    "img-src": [CSP.SELF, "data:", "blob:"],
    "font-src": [CSP.SELF, "data:"],
    "connect-src": [CSP.SELF],
    "object-src": [CSP.NONE],
    "base-uri": [CSP.SELF],
    "frame-ancestors": [CSP.NONE],
    "form-action": [CSP.SELF],
}
if env("CSP_ENFORCE", "true").lower() == "true":
    SECURE_CSP = _CSP_POLICY
else:
    SECURE_CSP_REPORT_ONLY = _CSP_POLICY

# ---- Database: the existing react_database, on MySQL 5.5 (see config/db_backends/mysql55) ----

DATABASES = {
    "default": {
        "ENGINE": "config.db_backends.mysql55",
        "NAME": env("DB_NAME", "react_database"),
        "USER": env("DB_USER", "root"),
        "PASSWORD": env("DB_PASSWORD", ""),
        "HOST": env("DB_HOST", "localhost"),
        "PORT": env("DB_PORT", "3306"),
        # The tables are utf8 (3-byte); utf8mb4 would not fit 5.5's index length limit.
        "OPTIONS": {"charset": "utf8"},
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

# ---- Users: the existing app_user table ----

AUTH_USER_MODEL = "accounts.AppUser"
AUTHENTICATION_BACKENDS = ["accounts.backends.EmailBackend"]
# Same PBKDF2 format as python-backend, so existing passwords keep working in both.
PASSWORD_HASHERS = ["accounts.hashers.LegacyPBKDF2Hasher"]
LOGIN_URL = "admin:login"
# Checked when a password is chosen (accounts/api.py and Django Admin); existing passwords keep working.
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in ("MinimumLengthValidator", "CommonPasswordValidator", "NumericPasswordValidator")
]

APP_SECRET_KEY = env("APP_SECRET_KEY") or SECRET_KEY
TOKEN_TTL_SECONDS = int(env("TOKEN_TTL_SECONDS", str(8 * 60 * 60)))
SESSION_COOKIE_AGE = TOKEN_TTL_SECONDS  # the cookie that shows screenshots and opens Django Admin ends with the sign-in
PASSWORD_RESET_TTL_SECONDS = int(env("PASSWORD_RESET_TTL_SECONDS", str(30 * 60)))
APP_BASE_URL = env("APP_BASE_URL", "http://localhost:8000").rstrip("/")
# The email the default admin account signs in with (manage.py setup creates it when there are no users).
DEFAULT_ADMIN_EMAIL = env("DEFAULT_ADMIN_EMAIL", "admin@aiintelekt.com").strip().lower()
DEFAULT_SUPERADMIN_EMAIL = env("DEFAULT_SUPERADMIN_EMAIL", "superadmin@aiintelekt.com").strip().lower()

# ---- API ----

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["accounts.authentication.BearerTokenAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_PARSER_CLASSES": [
        "config.api.CamelCaseJSONParser",
        "rest_framework.parsers.MultiPartParser",
        "rest_framework.parsers.FormParser",
    ],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "EXCEPTION_HANDLER": "config.api.exception_handler",
    "UNAUTHENTICATED_USER": None,
    # Per client IP, on the sign-in and public release notes endpoints only (config/api.py). Counted in the default cache.
    "DEFAULT_THROTTLE_RATES": {
        "login": env("THROTTLE_LOGIN", "10/min"),
        "register": env("THROTTLE_REGISTER", "5/hour"),
        "register_check": env("THROTTLE_REGISTER_CHECK", "30/hour"),
        "password_reset": env("THROTTLE_PASSWORD_RESET", "5/hour"),
        "public_read": env("THROTTLE_PUBLIC", "60/min"),
        "assistant": env("THROTTLE_ASSISTANT", "30/min"),  # per user: the in-app assistant (robot), no AI
        "ai": env("THROTTLE_AI", "60/hour"),  # per signed-in user: AI answers cost money
        "cache_clear": env("THROTTLE_CACHE_CLEAR", "6/min"),  # per user: each clear makes the next pages ask Jira again
    },
    # 0 = use the connection's address and ignore X-Forwarded-For (which a client can fake). Behind one
    # proxy (IIS / nginx) set NUM_PROXIES=1 so the real client address is used.
    "NUM_PROXIES": int(env("NUM_PROXIES", "0")),
}
# Failed sign-ins per account: after LOGIN_LOCKOUT_ATTEMPTS failures within LOGIN_LOCKOUT_SECONDS,
# that account's sign-in is refused until the window passes (whatever the IP).
LOGIN_LOCKOUT_ATTEMPTS = int(env("LOGIN_LOCKOUT_ATTEMPTS", "5"))
LOGIN_LOCKOUT_SECONDS = int(env("LOGIN_LOCKOUT_SECONDS", str(15 * 60)))
# Self sign-up: off with ALLOW_REGISTRATION=false. REGISTRATION_EMAIL_DOMAINS limits it to these email
# domains (comma-separated); set it empty to allow any domain. Existing accounts are not affected.
ALLOW_REGISTRATION = env("ALLOW_REGISTRATION", "true").lower() == "true"
REGISTRATION_EMAIL_DOMAINS = [d.lower().lstrip("@") for d in env_list("REGISTRATION_EMAIL_DOMAINS", "aiintelekt.com")]
# The public release notes page (/public/release-notes and /api/public/...): off unless PUBLIC_RELEASE_NOTES=true.
PUBLIC_RELEASE_NOTES = env("PUBLIC_RELEASE_NOTES", "false").lower() == "true"
# The .docx upload carries screenshots as data: URLs inside JSON.
DATA_UPLOAD_MAX_MEMORY_SIZE = 60 * 1024 * 1024

# ---- Files ----

UPLOAD_DIR = Path(env("UPLOAD_DIR", BASE_DIR / "media"))
IMAGE_DIR = UPLOAD_DIR / "release-images"
# Pictures and videos sent as links in release notes emails (releases/services/email_links.py), and for how many days.
EMAIL_FILE_DIR = UPLOAD_DIR / "email-files"
EMAIL_LINK_DAYS = max(1, int(env("EMAIL_LINK_DAYS", "90")))

# Django Admin (/admin/) is switched off unless ENABLE_DJANGO_ADMIN=true.
# The React app's own /api/admin/... endpoints are not affected.
ENABLE_DJANGO_ADMIN = env("ENABLE_DJANGO_ADMIN", "false").lower() == "true"

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# The React build (npm run build in frontend/) is served from the site root.
WHITENOISE_ROOT = FRONTEND_DIR / "dist"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

# ---- Email (password reset, release notes): EMAIL_MODE = file | smtp | console, see config/email_config.py. ----
# Each server's own .env decides; production's is owned by the infrastructure team (README: "Email").

from django.core.exceptions import ImproperlyConfigured  # noqa: E402

from config.email_config import EmailConfigError, email_settings  # noqa: E402

try:
    globals().update(email_settings(os.environ, BASE_DIR))  # EMAIL_MODE, EMAIL_BACKEND, EMAIL_HOST, ...
except EmailConfigError as exc:
    raise ImproperlyConfigured(str(exc)) from None

# ---- Live Jira Cloud and Bitbucket Cloud (integrations/). Credentials stay on the server: ----
# ---- no endpoint returns them, and an integration with missing values reports "not configured". ----

JIRA_BASE_URL = env("JIRA_BASE_URL", "").rstrip("/")
# A token made with "Create API token with scopes" is only accepted through the Atlassian API gateway
# (https://api.atlassian.com/ex/jira/<cloud id>); on the site URL Jira treats it as anonymous. The cloud ID is at
# https://<site>.atlassian.net/_edge/tenant_info. Leave it empty for a classic (unscoped) API token.
JIRA_CLOUD_ID = env("JIRA_CLOUD_ID", "").strip()
JIRA_EMAIL = env("JIRA_EMAIL", "")
JIRA_API_TOKEN = env("JIRA_API_TOKEN", "")
JIRA_PROJECT_KEYS = [key.upper() for key in env_list("JIRA_PROJECT_KEYS", "CS,IBP,CT,CP")]
JIRA_BUG_ISSUE_TYPES = env_list("JIRA_BUG_ISSUE_TYPES", "Bug")
# Both are in Jira's "Done" status category; they are counted separately because the workflows differ.
JIRA_RESOLVED_STATUSES = env_list("JIRA_RESOLVED_STATUSES", "Resolved")
JIRA_CLOSED_STATUSES = env_list("JIRA_CLOSED_STATUSES", "Closed,Done")
# Optional "app version=Jira fix version|another fix version;..." pairs for release-wise summaries.
# Without it, summaries are listed by the fix version names Jira actually has.
JIRA_FIX_VERSION_MAP = env("JIRA_FIX_VERSION_MAP", "")
# The Jira field that names an issue's client (a client's "Source Client" rules match its value): its name, or its
# id (customfield_10050).
JIRA_SOURCE_CLIENT_FIELD = env("JIRA_SOURCE_CLIENT_FIELD", "Source Client").strip()

BITBUCKET_API_URL = env("BITBUCKET_API_URL", "https://api.bitbucket.org/2.0").rstrip("/")
BITBUCKET_WORKSPACE = env("BITBUCKET_WORKSPACE", "")
BITBUCKET_REPOSITORIES = env_list("BITBUCKET_REPOSITORIES", "icrm-base-framework-master,icrm-b2b-master")
# Either an Atlassian API token with Bitbucket read scopes (BITBUCKET_EMAIL + BITBUCKET_API_TOKEN),
# or a repository/workspace access token (BITBUCKET_ACCESS_TOKEN).
BITBUCKET_EMAIL = env("BITBUCKET_EMAIL", "")
BITBUCKET_API_TOKEN = env("BITBUCKET_API_TOKEN", "")
BITBUCKET_ACCESS_TOKEN = env("BITBUCKET_ACCESS_TOKEN", "")
# GitHub repositories (owner/name) are added in the app, or listed in BITBUCKET_REPOSITORIES. GITHUB_TOKEN: a
# fine-grained token with read access to Contents, Metadata and Pull requests (or a classic token with "repo").
# GITHUB_API_URL: https://<host>/api/v3 for GitHub Enterprise Server.
GITHUB_API_URL = env("GITHUB_API_URL", "https://api.github.com").rstrip("/")
GITHUB_TOKEN = env("GITHUB_TOKEN", "")

# ---- AI (Claude, releases/services/ai_assistant.py): the Release assistant and writing help ----
# The key can also be entered in Settings → Integrations (saved encrypted). Without one, AI features are hidden.
ANTHROPIC_API_KEY = env("ANTHROPIC_API_KEY", "")
AI_MODEL = env("AI_MODEL", "claude-opus-5-5").strip()
# Local development only: use the SDK's own sign-in (`ant auth login`) when no key is set.
AI_USE_LOCAL_SIGN_IN = env("AI_USE_LOCAL_SIGN_IN", "false").strip().lower() == "true"

INTEGRATION_TIMEOUT_SECONDS = int(env("INTEGRATION_TIMEOUT_SECONDS", "15"))
INTEGRATION_CACHE_SECONDS = int(env("INTEGRATION_CACHE_SECONDS", "300"))
# Published releases add the Jira issues committed to their release branch afterwards, by themselves
# (integrations/release_sync.py). false: a release keeps only what was published or added by hand.
RELEASE_BRANCH_SYNC = env("RELEASE_BRANCH_SYNC", "true").lower() == "true"
# Every product is synced this often without anyone opening a page. 0 = only when a page is opened.
AUTO_SYNC_MINUTES = int(env("AUTO_SYNC_MINUTES", "60"))

# In-process cache for Jira/Bitbucket responses (waitress runs one process, so every thread shares it).
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "release-notes"},
    # Failed sign-ins, sign-up codes and rate limits. Apart and large: Django drops entries of a full cache at random (300
    # by default), which would forget a lockout.
    "security": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "security",
                 "OPTIONS": {"MAX_ENTRIES": 100_000}},
}

# ---- Locale: the database stores local times, like python-backend ----

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = False

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
}
