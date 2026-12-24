import shutil
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand
from inventory.db_router import close_demo_connections


class Command(BaseCommand):
    help = "Reset the demonstration database to its pristine baseline snapshot."

    def handle(self, *args, **options):
        demo_db_path = Path(settings.DATABASES["demo"]["NAME"])
        baseline_path = demo_db_path.parent / "demo_baseline.sqlite3"

        if not baseline_path.exists():
            self.stdout.write(
                self.style.ERROR(
                    f"Baseline snapshot '{baseline_path}' does not exist. Run 'manage.py load_demo_data' first."
                )
            )
            return

        self.stdout.write("Closing active demonstration database connections...")
        close_demo_connections()

        self.stdout.write("Restoring demonstration database from baseline snapshot...")
        shutil.copy2(baseline_path, demo_db_path)

        self.stdout.write(
            self.style.SUCCESS("Demonstration database has been cleanly reset to baseline snapshot.")
        )
