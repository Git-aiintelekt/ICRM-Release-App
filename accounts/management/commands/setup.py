"""Make a fresh checkout ready to run: create the database if it doesn't exist, create every table, and add the two
default logins when there are no users yet. Safe to run any number of times; `runserver` runs it first (manage.py).

    .venv\\Scripts\\python manage.py setup

The default logins are the super admin, DEFAULT_SUPERADMIN_EMAIL (superadmin@aiintelekt.com) / superadmin, who may do
everything, and the admin, DEFAULT_ADMIN_EMAIL (admin@aiintelekt.com) / admin, who works on the release notes only.
Signing in with one shows only a password change form until a new password is chosen. A database that has users already
is left alone: `manage.py default_logins` gives it the two logins. An older database's
default account "releasemanager" is renamed to "admin" with that email; it keeps its password and history.
"""
import re

import MySQLdb
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, connection, transaction

from accounts.models import AppUser, PasswordChangeRequired
from releases.services.latest import refresh_latest

DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin"
DEFAULT_SUPERADMIN_USERNAME = "superadmin"
DEFAULT_SUPERADMIN_PASSWORD = "superadmin"
OLD_DEFAULT_ADMIN_USERNAME = "releasemanager"
UNKNOWN_DATABASE = 1049
DATABASE_NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")



def create_login(command, role: str) -> AppUser:
    """The default login of the role, which must choose a new password at its first sign-in."""
    username, password, email = {
        "superadmin": (DEFAULT_SUPERADMIN_USERNAME, DEFAULT_SUPERADMIN_PASSWORD, settings.DEFAULT_SUPERADMIN_EMAIL),
        "admin": (DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD, settings.DEFAULT_ADMIN_EMAIL),
    }[role]
    user = AppUser.objects.create_user(username, password, email=email, role=role)
    PasswordChangeRequired.objects.create(user=user)
    command.stdout.write(command.style.WARNING(
        f"Created the default {role}: {email} / {password}. "
        "Sign in and choose a new password; nothing else works for this account until you do."))
    return user


class Command(BaseCommand):
    help = "Create the database, its tables and the default logins (superadmin and admin) where they are missing."
    # The system checks connect to the database, which may not exist yet; migrate runs them afterwards.
    requires_system_checks = []

    def handle(self, *args, **options):
        self.create_database()
        call_command("migrate", interactive=False, verbosity=0)
        self.stdout.write("Tables are up to date.")
        refresh_latest()  # Latest = the highest released version number, also for data saved before that rule
        self.rename_old_default_admin()
        self.create_default_logins()
        self.warn_accounts_without_email()
        if not (settings.BASE_DIR / "frontend" / "dist" / "index.html").exists():
            self.stdout.write(self.style.WARNING(
                "The React app isn't built yet: run  cd frontend; npm ci; npm run build  before opening the site."))

    def create_database(self):
        db = settings.DATABASES["default"]
        try:
            connection.ensure_connection()
            return
        except OperationalError as exc:
            if not exc.args or exc.args[0] != UNKNOWN_DATABASE:
                raise CommandError(f"Can't connect to MySQL with the DB_* settings in .env: {exc}") from exc
        name = db["NAME"]
        if not DATABASE_NAME_RE.match(name):
            raise CommandError(f"DB_NAME {name!r} may only contain letters, digits and underscores.")
        server = MySQLdb.connect(host=db["HOST"] or "localhost", port=int(db["PORT"] or 3306), user=db["USER"],
                                 password=db["PASSWORD"])
        try:
            server.cursor().execute(f"CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8")
        finally:
            server.close()
        connection.close()
        self.stdout.write(self.style.SUCCESS(f"Created the database {name}."))

    def rename_old_default_admin(self):
        """The default account used to be "releasemanager" with no email; sign-in now takes only an email."""
        old = AppUser.objects.filter(username=OLD_DEFAULT_ADMIN_USERNAME).first()
        if old is None or AppUser.objects.filter(username=DEFAULT_ADMIN_USERNAME).exists():
            return
        email = settings.DEFAULT_ADMIN_EMAIL
        if old.email is None and AppUser.objects.filter(email=email).exists():
            self.stdout.write(self.style.WARNING(
                f"Can't rename {OLD_DEFAULT_ADMIN_USERNAME}: another account already uses {email}. "
                "Set DEFAULT_ADMIN_EMAIL in .env to a free address and run setup again."))
            return
        old.username = DEFAULT_ADMIN_USERNAME
        old.email = old.email or email
        old.save(update_fields=["username", "email"])
        self.stdout.write(self.style.SUCCESS(
            f"Renamed the account {OLD_DEFAULT_ADMIN_USERNAME} to {DEFAULT_ADMIN_USERNAME}: sign in as {old.email} "
            "with its current password."))

    def create_default_logins(self):
        if AppUser.objects.exists():
            return
        with transaction.atomic():
            create_login(self, "superadmin")
            create_login(self, "admin")

    def warn_accounts_without_email(self):
        names = list(AppUser.objects.filter(email__isnull=True).values_list("username", flat=True))
        if names:
            self.stdout.write(self.style.WARNING(
                f"These accounts have no email and can't sign in until one is added (Django Admin): {', '.join(names)}"))
