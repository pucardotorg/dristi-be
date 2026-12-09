"""Give ``hearings.mark_attendance`` to every role that fills order data (spec 0029 #3.4).

Marking the roll was the order data filler's placeholder group before hearings
read court roles. Roles already configured with ``orders.fill_data`` get the new
action with the same scope, so the people who marked attendance still can.
"""

from django.db import migrations

from apps.organizations.migration_ops import add_action_to_roles_with


def forwards(apps, schema_editor):
    add_action_to_roles_with(apps, "hearings.mark_attendance", like="orders.fill_data")


class Migration(migrations.Migration):
    dependencies = [
        ("hearings", "0002_initial"),
        ("organizations", "0003_court_roles"),
    ]

    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
