from django.core.management.base import BaseCommand

from core.exporting import write_export


class Command(BaseCommand):
    help = "Export all records (CSV) and files to a ZIP."

    def add_arguments(self, parser):
        parser.add_argument("target")

    def handle(self, target, **options):
        write_export(target)
        self.stdout.write(f"Exported to {target}")
