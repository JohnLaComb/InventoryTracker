from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from inventory.db_router import set_active_environment, reset_active_environment


class Command(BaseCommand):
    help = "Create the inventory application roles and assign permissions."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default="default",
            help="Nominates a database to synchronize roles and permissions into (default: 'default').",
        )

    def handle(self, *args, **options):
        db = options.get("database", "default")
        token = set_active_environment(db)

        try:
            # Permissions that all three roles need to view inventory and equipment data.
            view_permissions = Permission.objects.using(db).filter(
                content_type__app_label="inventory",
                codename__in=[
                    "view_category",
                    "view_inventoryitem",
                    "view_location",
                    "view_stocklevel",
                    "view_stocktransaction",
                    "view_physicalcountsession",
                    "view_physicalcountline",
                    "view_equipmentasset",
                    "view_equipmenthistory",
                ],
            )

            # Operational permissions for Staff and Administrators.
            operational_permissions = Permission.objects.using(db).filter(
                content_type__app_label="inventory",
                codename__in=[
                    "can_receive_stock",
                    "can_issue_stock",
                    "can_transfer_stock",
                    "can_return_stock",
                    "can_correct_stock",
                    "add_physicalcountsession",
                    "change_physicalcountsession",
                    "add_physicalcountline",
                    "change_physicalcountline",
                    "can_assign_equipment",
                    "can_transfer_equipment",
                    "can_return_equipment",
                    "can_maintain_equipment",
                ],
            )

            # Viewer: can only view inventory and equipment information.
            viewer_group, _ = Group.objects.using(db).get_or_create(name="Viewer")
            viewer_group.permissions.set(view_permissions)

            # Staff: can view information and perform stock and equipment operations.
            staff_group, _ = Group.objects.using(db).get_or_create(name="Staff")
            staff_group.permissions.set(
                list(view_permissions) + list(operational_permissions)
            )

            # Administrator: full operational capabilities plus administrative catalog, equipment, and user management.
            admin_group, _ = Group.objects.using(db).get_or_create(
                name="Administrator"
            )

            admin_management_permissions = Permission.objects.using(db).filter(
                content_type__app_label="inventory",
                codename__in=[
                    "add_category",
                    "change_category",
                    "delete_category",
                    "add_inventoryitem",
                    "change_inventoryitem",
                    "delete_inventoryitem",
                    "add_location",
                    "change_location",
                    "delete_location",
                    "can_reconcile_count",
                    "can_register_equipment",
                    "can_retire_equipment",
                    "can_reactivate_equipment",
                    "can_edit_equipment",
                ],
            )

            auth_management_permissions = Permission.objects.using(db).filter(
                content_type__app_label="auth",
                codename__in=[
                    "add_user",
                    "change_user",
                    "view_user",
                ],
            )

            admin_group.permissions.set(
                list(view_permissions)
                + list(operational_permissions)
                + list(admin_management_permissions)
                + list(auth_management_permissions)
            )

            if options.get("verbosity", 1) > 0:
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Created or updated Viewer, Staff, and Administrator groups on database '{db}'."
                    )
                )
        finally:
            reset_active_environment(token)
