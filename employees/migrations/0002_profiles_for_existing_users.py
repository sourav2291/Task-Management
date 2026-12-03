from django.conf import settings
from django.db import migrations
from django.utils import timezone


def create_profiles(apps, schema_editor):
    User = apps.get_model(settings.AUTH_USER_MODEL)
    Employee = apps.get_model("employees", "Employee")
    for user in User.objects.filter(employee=None):
        Employee.objects.create(user=user, approved_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("employees", "0001_initial")]
    operations = [migrations.RunPython(create_profiles, migrations.RunPython.noop)]
