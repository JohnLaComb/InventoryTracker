from django.core.management.base import BaseCommand, CommandError
from inventory.starter_templates import STARTER_TEMPLATES, apply_starter_template


class Command(BaseCommand):
    help = "Initialize the Business Environment with an approved starter template."

    def add_arguments(self, parser):
        parser.add_argument(
            "template_name",
            choices=list(STARTER_TEMPLATES.keys()),
            help="Name of the starter template to load.",
        )
        parser.add_argument(
            "--database",
            default="default",
            help="Target database (strictly defaults to 'default').",
        )

    def handle(self, *args, **options):
        tpl_name = options["template_name"]
        db = options.get("database", "default")

        if db != "default":
            raise CommandError("Starter templates may ONLY be applied to the Business database ('default').")

        self.stdout.write(f"Applying starter template '{tpl_name}' to business database '{db}'...")
        try:
            counts = apply_starter_template(tpl_name, using=db)
            self.stdout.write(
                self.style.SUCCESS(
                    f"Successfully applied starter template '{STARTER_TEMPLATES[tpl_name]['name']}':\n"
                    f"  + Categories created: {counts['categories']}\n"
                    f"  + Locations created: {counts['locations']}\n"
                    f"  + Catalog items created: {counts['items']}"
                )
            )
        except Exception as e:
            raise CommandError(f"Failed to apply starter template: {e}")
