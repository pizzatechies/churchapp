"""
Brings each church's events in line with its website's events page (Admin → Events).

    python manage.py sync_website_events [--church <web address name>]

deploy/install.sh runs this every hour. A church without a website events page is skipped.
"""

from django.core.management.base import BaseCommand
from django_tenants.utils import get_public_schema_name, tenant_context

from members.website_events import sync_church_events
from tenants.models import Church


class Command(BaseCommand):
    help = "Sync churches' events from their websites' events pages."

    def add_arguments(self, parser):
        parser.add_argument("--church", help="Only this church (its web address name).")

    def handle(self, *args, **options):
        churches = Church.objects.exclude(schema_name=get_public_schema_name()).exclude(status=Church.CANCELLED)
        if options["church"]:
            churches = churches.filter(slug=options["church"])
        for church in churches:
            with tenant_context(church):
                result, error = sync_church_events()
            if error:
                self.stderr.write(f"{church.slug}: {error}")
            elif result:
                self.stdout.write(f"{church.slug}: {result}")
