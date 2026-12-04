from django.db import migrations

from core.seed import PUBLIC, body_for


def run(apps, schema_editor):
    name, audience, sections = PUBLIC
    apps.get_model("core", "ReportTemplate").objects.get_or_create(
        name=name, defaults={"audience": audience, "body": body_for(sections)})


class Migration(migrations.Migration):
    dependencies = [("core", "0007_activity_members_review_note")]
    operations = [migrations.RunPython(run, migrations.RunPython.noop)]
