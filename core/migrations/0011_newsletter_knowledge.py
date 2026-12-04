from django.db import migrations

OLD = "## New knowledge products\n[files]"
NEW = "## New knowledge products\n[knowledge]"


def run(apps, schema_editor):
    """Only the untouched section is changed, so an edited layout stays as the Secretariat left it."""
    for template in apps.get_model("core", "ReportTemplate").objects.all():
        body = template.body.replace("\r\n", "\n")
        if OLD in body:
            template.body = body.replace(OLD, NEW)
            template.save(update_fields=["body"])


class Migration(migrations.Migration):
    dependencies = [("core", "0010_contribution_filters")]
    operations = [migrations.RunPython(run, migrations.RunPython.noop)]
