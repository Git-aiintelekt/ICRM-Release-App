from django.db import migrations

# release_item.description was varchar(1000), so longer Jira descriptions were cut. mediumtext holds any of them (Jira
# allows 32,767 characters, which can be more bytes than a text column takes). release_item is unmanaged: plain SQL
# (MySQL 5.5) that checks first, as in 0006. Descriptions that were cut are read again from Jira by
# `manage.py refill_descriptions`.


def forward(apps, schema_editor):
    with schema_editor.connection.cursor() as cursor:
        cursor.execute("SHOW COLUMNS FROM `release_item` LIKE 'description'")
        if cursor.fetchone()[1].lower() != "mediumtext":
            cursor.execute("ALTER TABLE `release_item` MODIFY COLUMN `description` mediumtext NULL")


class Migration(migrations.Migration):

    dependencies = [
        ('releases', '0007_item_sensitive_cleared'),
    ]

    # Undoing it keeps the wide column: the old code works with it, and narrowing would cut the text.
    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
