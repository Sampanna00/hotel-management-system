from django.db import migrations


def tick_staff_status(apps, schema_editor):
    """Existing staff accounts get Staff status, so they can open the admin."""
    User = apps.get_model("accounts", "CustomUser")
    User.objects.exclude(role="CUSTOMER").update(is_staff=True)


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0003_customuser_email_verified"),
    ]

    operations = [
        migrations.RunPython(tick_staff_status, migrations.RunPython.noop),
    ]
