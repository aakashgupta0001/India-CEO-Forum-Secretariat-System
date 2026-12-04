from django.conf import settings
from django.core.management.base import BaseCommand

from core.exporting import write_backup


class Command(BaseCommand):
    help = "Back up the database and files. Schedule daily; keep a copy on another disk."

    def add_arguments(self, parser):
        parser.add_argument("--to", default=str(settings.DATA_DIR.parent / "backups"))
        parser.add_argument("--keep", type=int, default=30, help="number of backups to retain (0 = all)")

    def handle(self, **options):
        target = write_backup(options["to"])
        if options["keep"] > 0:
            for old in sorted(target.parent.glob("forum-backup-*.zip"))[:-options["keep"]]:
                old.unlink()
        self.stdout.write(f"Backup written to {target}")
