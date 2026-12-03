from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from integrations.models import ApiClient


class Command(BaseCommand):
    help = "Register an external system and save its API key to connection/connection.env."

    def add_arguments(self, parser):
        parser.add_argument("name", help="Name of the system, e.g. ERP")

    def handle(self, *args, name, **options):
        path = Path(settings.BASE_DIR) / "connection" / "connection.env"
        if path.exists():
            raise CommandError(f"{path} already exists. Move it away first.")
        if ApiClient.objects.filter(name=name).exists():
            raise CommandError(f"'{name}' already exists. Replace its key in the admin instead.")
        with transaction.atomic():
            client = ApiClient(name=name)
            key = client.set_new_key()
            client.save()
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"TASK_MANAGER_URL={settings.SITE_URL}\nTASK_MANAGER_KEY={key}\n")
        self.stdout.write(f"Connection '{name}' created. Key saved to {path}")
