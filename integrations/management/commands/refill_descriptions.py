"""Descriptions that were cut at 1,000 characters (before releases/0008) are read again from Jira, up to
today's limit of 2,000.

    .venv\\Scripts\\python manage.py refill_descriptions            shows what would change
    .venv\\Scripts\\python manage.py refill_descriptions --apply    changes it

Only changes with a Jira ID whose text ends in the "…" the cut left and that nobody edited in the app. One that was
approved goes back to draft: the text that was approved is not the text it has now.
"""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from audit import models as audit
from audit.service import record
from integrations import release_generator
from releases.models import ReleaseItem, ReleaseVersion

CUT_FROM = 800  # the cut went back to the last space before 1,000 characters


class Command(BaseCommand):
    help = "Read descriptions that were cut at 1,000 characters again from Jira."

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true", help="save the longer descriptions")

    def handle(self, *args, **options):
        cut = [i for i in ReleaseItem.objects.filter(edited_at__isnull=True, description__endswith="…")
               .exclude(jira_id__isnull=True).exclude(jira_id="").select_related("release_version__product")
               if CUT_FROM <= len(i.description) <= 1000]
        if not cut:
            self.stdout.write("No cut descriptions found.")
            return
        issues = release_generator._jira_issues(sorted({i.jira_id.upper() for i in cut}))
        changed, drafts, missing = {}, [], []
        for item in cut:
            full = (issues.get(item.jira_id.upper()) or {}).get("description")
            if not full or len(full) < len(item.description):
                missing.append(item.jira_id)
                continue
            changed.setdefault(item.release_version, []).append((item, full))
            if item.approved:
                drafts.append(item.jira_id)
        if options["apply"]:
            for release, items in changed.items():
                with transaction.atomic():
                    now = timezone.now()
                    for item, full in items:
                        # Not if someone changed it since it was read above.
                        ReleaseItem.objects.filter(pk=item.pk, description=item.description, edited_at__isnull=True).update(
                            description=full, approved=False, updated_at=now)
                    ReleaseVersion.objects.filter(pk=release.pk).update(updated_at=now)
                    record(None, audit.RELEASE_EDIT, username="refill_descriptions", target=str(release),
                           details=f"read {len(items)} cut descriptions again from Jira")
        verb = "Refilled" if options["apply"] else "Would refill"
        self.stdout.write(f"{verb} {sum(map(len, changed.values()))} of {len(cut)} cut descriptions.")
        if drafts:
            self.stdout.write(f"Back to draft, approve again: {', '.join(sorted(set(drafts)))}")
        if missing:
            self.stdout.write(f"Not found in Jira, or shorter there now (left as they are): {', '.join(sorted(set(missing)))}")
        if changed and not options["apply"]:
            self.stdout.write("Nothing is saved yet: run it again with --apply.")
