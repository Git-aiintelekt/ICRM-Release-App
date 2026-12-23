from django.db import migrations

# A change whose text looks sensitive is hidden until an admin edits it or marks it as safe (services/sensitive.py).
# This column holds a fingerprint of the text that was marked safe, so changing the text has it checked again.
# release_item is unmanaged: plain SQL (MySQL 5.5) that checks first, as in 0006.


def _has_column(cursor) -> bool:
    cursor.execute("SHOW COLUMNS FROM `release_item`")
    return "sensitive_cleared" in {row[0] for row in cursor.fetchall()}


def forward(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        if not _has_column(cursor):
            cursor.execute("ALTER TABLE `release_item` ADD COLUMN `sensitive_cleared` varchar(64) DEFAULT NULL")


def backward(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        if _has_column(cursor):
            cursor.execute("ALTER TABLE `release_item` DROP COLUMN `sensitive_cleared`")


class Migration(migrations.Migration):

    dependencies = [
        ('releases', '0006_item_approval'),
    ]

    operations = [migrations.RunPython(forward, backward)]
