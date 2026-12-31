"""What the Jira / Bitbucket screens are limited to. New table integration_scope (created by Django's migration).

Admins add these on Settings → Integrations. With none added for a repository, its screens show every branch; with
no fix version added, Jira counts and lists cover every fix version.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone

BRANCH = "BRANCH"
FIX_VERSION = "FIX_VERSION"
# Jira projects added on top of JIRA_PROJECT_KEYS (.env), e.g. a new project started after deployment.
JIRA_PROJECT = "JIRA_PROJECT"
# Bitbucket repositories added on top of BITBUCKET_REPOSITORIES (.env), and .env ones an admin removed.
REPOSITORY = "REPOSITORY"
REPOSITORY_HIDDEN = "REPOSITORY_HIDDEN"
# When work on a release version started (repository = the version, value = YYYY-MM-DD), for the Jira ticket period.
VERSION_START = "VERSION_START"
# A Jira issue an admin took out of a published release (repository = "<product id>:<version>", value = the key), so
# the automatic sync from its release branch doesn't add it back (integrations/release_sync.py).
REMOVED_ISSUE = "REMOVED_ISSUE"
# A published version whose last linked release branch an admin removed (repository = "<product id>:<version>", value =
# "<repository>:<branch>"): hidden from every screen, its notes kept, until the branch is added back (release_generator.py).
HIDDEN_VERSION = "HIDDEN_VERSION"
# A published version an admin archived (repository = "<product id>:<version>"): hidden from every screen, its notes kept,
# until it is restored on Settings → Archive versions. Unlike a hidden version, a new publish never replaces it.
ARCHIVED_VERSION = "ARCHIVED_VERSION"
# A left-menu page an admin turned off for everyone (value = its path, e.g. "/jira"; repository empty).
MENU_HIDDEN = "MENU_HIDDEN"
# A client's own Jira issues, when it shares its product's repository and release branches (repository = the client's
# product id): every issue of a Jira project (value "CT"), issues whose "Source Client" field has a value ("TT-Citi"),
# or single issues added or imported by hand ("ICRM-123"). Drafts and the release sync keep only those.
CLIENT_PROJECT = "CLIENT_PROJECT"
CLIENT_SOURCE = "CLIENT_SOURCE"
CLIENT_ISSUE = "CLIENT_ISSUE"
CLIENT_KINDS = (CLIENT_PROJECT, CLIENT_SOURCE, CLIENT_ISSUE)
# The pages that can be turned off: Release Notes (the home page) and Settings (where they're turned back on) can't.
# "robot": the in-app assistant that walks along the bottom of every page (Settings → Menu turns it off too).
ROBOT_MENU = "robot"
HIDEABLE_MENUS = ("/dashboard", "/jira", "/bitbucket", "/commits", "/audit", "/upload", ROBOT_MENU)


class IntegrationScope(models.Model):
    kind = models.CharField(max_length=20, choices=[(BRANCH, "Bitbucket branch"), (FIX_VERSION, "Jira fix version"),
                                                    (JIRA_PROJECT, "Jira project"), (REPOSITORY, "Bitbucket repository"),
                                                    (REPOSITORY_HIDDEN, "Removed .env repository"),
                                                    (VERSION_START, "Version start date"),
                                                    (REMOVED_ISSUE, "Issue removed from a release"),
                                                    (HIDDEN_VERSION, "Version hidden with its branch"),
                                                    (ARCHIVED_VERSION, "Archived version"),
                                                    (MENU_HIDDEN, "Menu turned off"),
                                                    (CLIENT_PROJECT, "Client's Jira project"),
                                                    (CLIENT_SOURCE, "Client's Source Client value"),
                                                    (CLIENT_ISSUE, "Client's Jira issue")])
    # Repository slug for a branch, the release version for a start date, "<product id>:<version>" for a removed
    # issue, a hidden or an archived version; empty otherwise.
    repository = models.CharField(max_length=100, blank=True, default="")
    value = models.CharField(max_length=200)
    # No database constraint: app_user is an existing table Django doesn't manage.
    added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 db_constraint=False, related_name="+")
    added_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "integration_scope"
        ordering = ["kind", "repository", "value"]
        constraints = [models.UniqueConstraint(fields=["kind", "repository", "value"], name="integration_scope_unique")]

    def __str__(self):
        return f"{self.repository}:{self.value}" if self.repository else self.value


class IntegrationCredential(models.Model):
    """A Jira / Bitbucket connection setting entered on Settings → Integrations (new table integration_credential).
    It takes the place of the .env value of the same name. Every value is encrypted (integrations/credentials.py)."""
    name = models.CharField(max_length=40, primary_key=True)
    encrypted_value = models.TextField()
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   db_constraint=False, related_name="+")
    updated_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "integration_credential"

    def __str__(self):
        return self.name
