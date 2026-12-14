from django.db import migrations


def set_group_capacity(apps, schema_editor):
    Meeting = apps.get_model("meetings", "Meeting")
    Meeting.objects.filter(
        meeting_type="group",
        max_participants__isnull=True,
    ).update(max_participants=200)


class Migration(migrations.Migration):
    dependencies = [
        ("meetings", "0002_initial"),
    ]

    operations = [
        migrations.RunPython(set_group_capacity, migrations.RunPython.noop),
    ]
