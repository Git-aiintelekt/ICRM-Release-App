from django.db import migrations

# The product iCRM is now called C360. Only its name changes: its clients, versions, repositories and public link stay.
# Repositories and release/icrm_release_... branches keep their names.


def rename(old, new):
    def run(apps, schema_editor):
        products = apps.get_model("releases", "Product").objects.filter(parent__isnull=True)
        if not products.filter(name=new).exists():
            products.filter(name=old).update(name=new)
    return run


class Migration(migrations.Migration):

    dependencies = [
        ('releases', '0008_item_full_description'),
    ]

    operations = [migrations.RunPython(rename("iCRM", "C360"), rename("C360", "iCRM"))]
