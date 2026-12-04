from django.db import migrations

from core.seed import seed


def run(apps, schema_editor):
    seed(apps.get_model, apps.get_model("auth", "Group"))


class Migration(migrations.Migration):
    dependencies = [("core", "0004_deliverable_depends_on_document_archived_and_more"), ("auth", "0001_initial")]
    operations = [migrations.RunPython(run, migrations.RunPython.noop)]
