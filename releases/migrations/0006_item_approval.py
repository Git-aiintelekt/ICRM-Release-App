from django.db import migrations

# Each change of a release is a draft until an admin approves it; only approved changes go into the Word document that
# is downloaded or emailed. release_item is unmanaged (Django never alters it on its own), so the column is added here,
# as plain SQL (MySQL 5.5) that checks first. Existing changes start as drafts too.


def _has_column(cursor) -> bool:
    cursor.execute("SHOW COLUMNS FROM `release_item`")
    return "approved" in {row[0] for row in cursor.fetchall()}


def forward(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        if not _has_column(cursor):
            cursor.execute("ALTER TABLE `release_item` ADD COLUMN `approved` tinyint(1) NOT NULL DEFAULT 0")


def backward(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        if _has_column(cursor):
            cursor.execute("ALTER TABLE `release_item` DROP COLUMN `approved`")


class Migration(migrations.Migration):

    dependencies = [
        ('releases', '0005_email_contacts_and_templates'),
    ]

    operations = [migrations.RunPython(forward, backward)]
