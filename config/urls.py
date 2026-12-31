from django.conf import settings
from django.contrib import admin
from django.urls import include, path, re_path

from accounts import api as accounts_api
from config.health import health
from config.server_settings import server_settings
from audit import api as audit_api
from frontend_app.views import spa
from integrations import api as integrations_api
from jira import api as jira_api
from releases import api as releases_api

admin.site.site_header = "Release Manager administration"
admin.site.site_title = "Release Manager"
admin.site.index_title = "Manage release notes"

# Same paths as python-backend (no trailing slashes), so the React app needs no changes.
api = [
    path("releases", releases_api.list_releases),
    path("releases/version/<str:version>", releases_api.release_by_version),
    path("releases/<int:release_id>", releases_api.release_by_id),
    path("release-images/<int:image_id>", releases_api.release_image),
    path("public/releases", releases_api.public_releases),
    path("public/releases/version/<str:version>", releases_api.public_release_by_version),
    path("public/release-images/<int:image_id>", releases_api.public_release_image),
    path("public/email-files/<str:token>", releases_api.email_linked_file),
    path("products", releases_api.list_products),
    path("public/product", releases_api.public_product),
    path("public/assistant/ask", releases_api.public_assistant_ask),
    path("admin/products/<int:product_id>/public-key", releases_api.new_public_key),
    path("admin/products", releases_api.add_product),
    path("admin/products/<int:product_id>", releases_api.remove_product),
    path("integrations/products/<int:product_id>/repositories", integrations_api.product_repository_add),
    # <path:slug>: a GitHub repository is owner/name.
    path("integrations/products/<int:product_id>/repositories/<path:slug>", integrations_api.product_repository_remove),
    path("integrations/products/<int:product_id>/jira-rules", integrations_api.client_rule_list),
    path("integrations/products/<int:product_id>/jira-rules/import", integrations_api.client_issue_import),
    path("integrations/products/<int:product_id>/jira-rules/<int:rule_id>", integrations_api.client_rule_remove),
    path("health", health),
    path("auth/options", accounts_api.auth_options),
    path("auth/register/code", accounts_api.register_code),
    path("auth/register/verify", accounts_api.register_verify),
    path("auth/register", accounts_api.register),
    path("auth/login", accounts_api.login),
    path("auth/logout", accounts_api.logout),
    path("auth/logout-all", accounts_api.logout_everywhere),
    path("auth/me", accounts_api.me),
    path("auth/forgot-password", accounts_api.forgot_password),
    path("auth/reset-password", accounts_api.reset_password),
    path("auth/change-password", accounts_api.change_password),
    path("jira-issues", jira_api.list_issues),
    path("jira-issues/<str:jira_id>", jira_api.issue_detail),
    path("admin/releases/parse", releases_api.parse_upload),
    path("admin/releases", releases_api.publish),
    path("admin/releases/<int:release_id>", releases_api.release_detail),
    path("admin/releases/<int:release_id>/items", releases_api.add_item),
    path("admin/releases/<int:release_id>/items/import", releases_api.import_items),
    path("admin/releases/<int:release_id>/approval", releases_api.approve_release),
    path("admin/releases/<int:release_id>/images", releases_api.add_image),
    path("admin/releases/<int:release_id>/archive", releases_api.archive_release),
    path("admin/release-versions", releases_api.release_versions),
    path("admin/releases/<int:release_id>/notes-file", releases_api.release_notes_file),
    path("admin/releases/<int:release_id>/code-changes", releases_api.release_code_changes),
    path("admin/releases/<int:release_id>/code-changes/file", releases_api.release_code_changes_file),
    path("admin/releases/<int:release_id>/email", releases_api.email_release),
    path("admin/releases/<int:release_id>/email/preview", releases_api.email_preview),
    path("admin/email-files", releases_api.email_file_add),
    path("admin/email-settings", releases_api.email_settings),
    path("ai/chat", releases_api.ai_chat),
    path("assistant/ask", releases_api.assistant_ask),
    path("admin/ai/release-summary", releases_api.ai_release_summary),
    path("admin/ai/email-message", releases_api.ai_email_message),
    path("admin/email-contacts", releases_api.email_contact_add),
    path("admin/email-contacts/<int:contact_id>", releases_api.email_contact_remove),
    path("admin/email-logos", releases_api.email_logos),
    path("admin/email-logos/<int:logo_id>", releases_api.email_logo_remove),
    path("admin/email-logos/<int:logo_id>/image", releases_api.email_logo_image),
    path("admin/email-templates", releases_api.email_template_add),
    path("admin/email-templates/<int:template_id>", releases_api.email_template_change),
    path("admin/release-items/<int:item_id>", releases_api.item_detail),
    path("admin/release-items/<int:item_id>/approval", releases_api.approve_item),
    path("admin/release-items/<int:item_id>/safe", releases_api.mark_item_safe),
    path("admin/release-images/<int:image_id>", releases_api.image_detail),
    path("admin/server-settings", server_settings),
    path("admin/users", accounts_api.list_users),
    path("admin/users/<int:user_id>", accounts_api.update_user),
    path("admin/users/<int:user_id>/products", accounts_api.update_user_products),
    path("admin/users/<int:user_id>/areas", accounts_api.update_admin_areas),
    path("admin/audit-log", audit_api.audit_log),
    path("admin/audit-log.csv", audit_api.audit_log_csv),
    # Live Jira Cloud / Bitbucket Cloud data (integrations/api.py).
    path("integrations/status", integrations_api.status),
    path("integrations/refresh", integrations_api.refresh),
    path("integrations/cache/clear", integrations_api.clear_cache),
    path("integrations/credentials", integrations_api.credentials_settings),
    path("integrations/github-accounts", integrations_api.github_accounts),
    path("integrations/github-accounts/<slug:owner>", integrations_api.github_account_remove),
    path("integrations/credentials/reveal", integrations_api.credential_reveal),
    path("integrations/release-notes/refresh", integrations_api.refresh_release_notes),
    path("integrations/release-notes/versions", integrations_api.release_versions),
    path("integrations/release-notes/draft", integrations_api.release_draft),
    path("integrations/release-notes/branches", integrations_api.release_branch_search),
    path("integrations/scope", integrations_api.scope_add),
    path("integrations/scope/<int:scope_id>", integrations_api.scope_remove),
    path("integrations/dashboard", integrations_api.dashboard),
    path("integrations/jira/filters", integrations_api.jira_filters),
    path("integrations/jira/summary", integrations_api.jira_summary),
    path("integrations/jira/issues", integrations_api.jira_issues),
    path("integrations/jira/releases", integrations_api.jira_releases),
    path("integrations/bitbucket/repositories", integrations_api.bitbucket_repositories),
    # Bitbucket and GitHub repositories alike (repos.Client); <path:slug> because a GitHub one is owner/name.
    path("integrations/bitbucket/repositories/<path:slug>/branches", integrations_api.bitbucket_branches),
    path("integrations/bitbucket/repositories/<path:slug>/commits", integrations_api.bitbucket_commits),
    path("integrations/bitbucket/repositories/<path:slug>/pullrequests", integrations_api.bitbucket_pull_requests),
]

urlpatterns = [
    # Off unless ENABLE_DJANGO_ADMIN=true; /admin/... then returns 404 (the React catch-all below skips admin/).
    *([path("admin/", admin.site.urls)] if settings.ENABLE_DJANGO_ADMIN else []),
    path("api/", include(api)),
    # Everything else is a React page (files such as /assets/... are served by WhiteNoise first).
    re_path(r"^(?!api/|admin/|static/)(?P<path>.*)$", spa),
]
