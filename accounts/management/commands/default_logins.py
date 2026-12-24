"""Give a database that has users already the two default logins (a new database gets them from `manage.py setup`).

    .venv\\Scripts\\python manage.py default_logins

- superadmin, who may do everything, is created unless it exists: DEFAULT_SUPERADMIN_EMAIL / superadmin. It must choose a
  new password at its first sign-in: sign in with it right away.
- admin becomes the limited admin (release notes only); it keeps its password. Other users keep their role.
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import AppUser
from audit import models as audit
from audit.service import record

from .setup import DEFAULT_ADMIN_USERNAME, DEFAULT_SUPERADMIN_USERNAME, create_login


class Command(BaseCommand):
    help = "Create the superadmin login and make the admin login a limited admin, in a database that has users already."

    def handle(self, *args, **options):
        admin = AppUser.objects.filter(username=DEFAULT_ADMIN_USERNAME).first()
        superadmin = AppUser.objects.filter(username=DEFAULT_SUPERADMIN_USERNAME).first()
        with transaction.atomic():
            if superadmin is None:
                if AppUser.objects.filter(email=settings.DEFAULT_SUPERADMIN_EMAIL).exists():
                    raise CommandError(f"Another account already uses {settings.DEFAULT_SUPERADMIN_EMAIL}: set "
                                       "DEFAULT_SUPERADMIN_EMAIL in .env to a free address.")
                superadmin = create_login(self, "superadmin")
                record(None, audit.ACCESS_CHANGE, username="default_logins", target=superadmin.username,
                       details="created account, role: superadmin")
            if not (superadmin.is_active and superadmin.is_super_admin):
                raise CommandError("The account superadmin exists but is disabled or not a super admin: nothing was changed.")
            if admin is not None and admin.is_super_admin:
                admin.set_role("admin")
                record(None, audit.ACCESS_CHANGE, username="default_logins", target=admin.username, details="role: admin")
                self.stdout.write(f"{admin.email or admin.username} is now a limited admin, with the same password.")
        self.stdout.write("Both logins are ready.")
