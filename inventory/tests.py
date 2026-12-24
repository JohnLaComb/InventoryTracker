from django.core.files.uploadedfile import SimpleUploadedFile
from datetime import datetime
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import (
    Category,
    InventoryItem,
    Location,
    StockLevel,
    StockTransaction,
    PhysicalCountSession,
    EquipmentAsset,
    EquipmentHistory,
)
from .services import (
    reconcile_physical_count,
    start_physical_count_session,
    receive_stock,
    issue_stock,
    transfer_stock,
    return_stock,
    correct_stock,
    generate_next_asset_tag,
    register_equipment,
    assign_equipment,
    transfer_equipment,
    return_equipment,
    report_equipment_damaged,
    repair_equipment,
    replace_equipment,
    add_equipment_note,
    retire_equipment,
    reactivate_equipment,
)


class StockServiceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="stocktester",
            password="temporary-test-password",
        )

        category = Category.objects.create(name="Test Supplies")

        self.item = InventoryItem.objects.create(
            name="Test Paper",
            category=category,
            unit_of_measure="roll",
        )

        self.storage = Location.objects.create(
            name="Test Storage",
            is_central_stockroom=True,
        )

        self.station = Location.objects.create(name="Test Station")

        StockLevel.objects.create(
            item=self.item,
            location=self.storage,
            quantity=100,
        )

    def test_receive_stock(self):
        receive_stock(
            self.item, 20, self.storage, self.user, "New delivery"
        )

        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.storage
            ).quantity,
            120,
        )
        self.assertEqual(StockTransaction.objects.count(), 1)

    def test_issue_stock(self):
        issue_stock(
            self.item, 15, self.storage, self.user, "Supply usage"
        )

        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.storage
            ).quantity,
            85,
        )

    def test_transfer_stock(self):
        transfer_stock(
            self.item, 10, self.storage, self.station,
            self.user, "Restock station",
        )

        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.storage
            ).quantity,
            90,
        )
        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.station
            ).quantity,
            10,
        )

    def test_issue_can_take_stock_below_zero(self):
        issue_stock(
            self.item, 101, self.storage,
            self.user, "Took more than recorded",
        )

        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.storage
            ).quantity,
            -1,
        )
        self.assertEqual(StockTransaction.objects.count(), 1)

    def test_physical_count_fixes_negative_stock(self):
        issue_stock(
            self.item, 102, self.storage,
            self.user, "Took more than recorded",
        )
        session = start_physical_count_session(self.storage, self.user)
        line = session.lines.get(item=self.item)
        self.assertEqual(line.expected_quantity, -2)

        line.counted_quantity = 3
        line.save()
        session.status = PhysicalCountSession.Status.SUBMITTED
        session.save()
        reconcile_physical_count(session, self.user)

        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.storage
            ).quantity,
            3,
        )

    def test_return_stock(self):
        StockLevel.objects.create(
            item=self.item,
            location=self.station,
            quantity=20,
        )

        return_stock(
            self.item,
            5,
            self.station,
            self.storage,
            self.user,
            "Unused paper returned",
        )

        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.station
            ).quantity,
            15,
        )
        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.storage
            ).quantity,
            105,
        )

        transaction_record = StockTransaction.objects.get()
        self.assertEqual(
            transaction_record.transaction_type,
            StockTransaction.TransactionType.RETURN,
        )

    def test_correction_increases_stock(self):
        correct_stock(
            self.item,
            3,
            self.storage,
            "IN",
            self.user,
            "Physical count found extra rolls",
        )

        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.storage
            ).quantity,
            103,
        )

    def test_correction_decreases_stock(self):
        correct_stock(
            self.item,
            4,
            self.storage,
            "OUT",
            self.user,
            "Physical count found fewer rolls",
        )

        self.assertEqual(
            StockLevel.objects.get(
                item=self.item, location=self.storage
            ).quantity,
            96,
        )


class InventoryItemPermissionTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.admin = User.objects.create_user("admin_user", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.staff = User.objects.create_user("staff_user", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))

        self.viewer = User.objects.create_user("viewer_user", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.category = Category.objects.create(name="Office Supplies")
        self.item = InventoryItem.objects.create(
            name="Stapler",
            category=self.category,
            unit_of_measure="each",
            low_stock_threshold=5,
        )
        self.add_url = reverse("inventory:create_inventory_item")
        self.edit_url = reverse("inventory:edit_inventory_item", args=[self.item.id])

    def test_unauthenticated_user_redirected_to_login(self):
        # Accessing add_url directly redirects to login
        response = self.client.get(self.add_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

        # Accessing edit_url directly redirects to login
        response = self.client.get(self.edit_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_viewer_blocked_from_creating_and_editing_items(self):
        self.client.login(username="viewer_user", password="password123")

        # Direct GET and POST to add
        get_resp = self.client.get(self.add_url)
        self.assertEqual(get_resp.status_code, 403)
        post_resp = self.client.post(self.add_url, {"name": "New Item", "category": self.category.id})
        self.assertEqual(post_resp.status_code, 403)

        # Direct GET and POST to edit
        get_resp = self.client.get(self.edit_url)
        self.assertEqual(get_resp.status_code, 403)
        post_resp = self.client.post(self.edit_url, {"name": "Updated Stapler", "category": self.category.id})
        self.assertEqual(post_resp.status_code, 403)

    def test_staff_blocked_from_creating_and_editing_items(self):
        self.client.login(username="staff_user", password="password123")

        get_resp = self.client.get(self.add_url)
        self.assertEqual(get_resp.status_code, 403)
        post_resp = self.client.post(self.add_url, {"name": "New Item", "category": self.category.id})
        self.assertEqual(post_resp.status_code, 403)

        get_resp = self.client.get(self.edit_url)
        self.assertEqual(get_resp.status_code, 403)
        post_resp = self.client.post(self.edit_url, {"name": "Updated Stapler", "category": self.category.id})
        self.assertEqual(post_resp.status_code, 403)

    def test_administrator_can_create_inventory_item(self):
        self.client.login(username="admin_user", password="password123")

        get_resp = self.client.get(self.add_url)
        self.assertEqual(get_resp.status_code, 200)

        post_resp = self.client.post(self.add_url, {
            "name": "Barcode Scanner",
            "description": "Handheld USB scanner",
            "category": self.category.id,
            "unit_of_measure": "each",
            "low_stock_threshold": 2,
        })
        self.assertRedirects(post_resp, reverse("inventory:inventory_list"))
        self.assertTrue(InventoryItem.objects.filter(name="Barcode Scanner").exists())

    def test_administrator_can_edit_inventory_item(self):
        self.client.login(username="admin_user", password="password123")

        get_resp = self.client.get(self.edit_url)
        self.assertEqual(get_resp.status_code, 200)

        post_resp = self.client.post(self.edit_url, {
            "name": "Heavy Duty Stapler",
            "description": "Upgraded metal stapler",
            "category": self.category.id,
            "unit_of_measure": "each",
            "low_stock_threshold": 3,
        })
        self.assertRedirects(post_resp, reverse("inventory:inventory_list"))
        self.item.refresh_from_db()
        self.assertEqual(self.item.name, "Heavy Duty Stapler")
        self.assertEqual(self.item.low_stock_threshold, 3)


class InventoryFilterTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.user = User.objects.create_user("viewer_user", password="password123")
        self.user.groups.add(Group.objects.get(name="Viewer"))
        self.client.login(username="viewer_user", password="password123")

        # Create categories
        self.cat_paper = Category.objects.create(name="Paper Supplies")
        self.cat_hardware = Category.objects.create(name="POS Hardware")

        # Create locations
        self.loc_warehouse = Location.objects.create(name="Warehouse")
        self.loc_pos1 = Location.objects.create(name="POS Station 01")

        # Create items
        # Item 1: Low stock at warehouse (threshold 10, stock 5)
        self.item_receipt_paper = InventoryItem.objects.create(
            name="Thermal Receipt Paper",
            description="50 roll pack for POS",
            category=self.cat_paper,
            unit_of_measure="pack",
            low_stock_threshold=10,
        )
        StockLevel.objects.create(
            item=self.item_receipt_paper,
            location=self.loc_warehouse,
            quantity=5,
        )

        # Item 2: Well-stocked at warehouse (threshold 2, stock 15)
        self.item_barcode_scanner = InventoryItem.objects.create(
            name="Barcode Scanner",
            description="USB laser scanner",
            category=self.cat_hardware,
            unit_of_measure="each",
            low_stock_threshold=2,
        )
        StockLevel.objects.create(
            item=self.item_barcode_scanner,
            location=self.loc_warehouse,
            quantity=15,
        )

        # Item 3: Hardware at POS Station 01 with low stock (threshold 1, stock 1)
        self.item_cash_drawer = InventoryItem.objects.create(
            name="Cash Drawer APG",
            description="Standard POS cash drawer",
            category=self.cat_hardware,
            unit_of_measure="each",
            low_stock_threshold=1,
        )
        StockLevel.objects.create(
            item=self.item_cash_drawer,
            location=self.loc_pos1,
            quantity=1,
        )

        self.list_url = reverse("inventory:inventory_list")

    def test_normal_inventory_listing_without_filters(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)

        items_in_context = list(response.context["items"])
        self.assertEqual(len(items_in_context), 3)
        self.assertContains(response, "Thermal Receipt Paper")
        self.assertContains(response, "Barcode Scanner")
        self.assertContains(response, "Cash Drawer APG")

        # Verify defaults in context
        self.assertIsNone(response.context["selected_category"])
        self.assertIsNone(response.context["selected_location"])
        self.assertFalse(response.context["low_stock_only"])

    def test_low_stock_filtering_with_truthy_parameters(self):
        # Test ?low_stock=1 (from checkbox value="1")
        resp_1 = self.client.get(self.list_url, {"low_stock": "1"})
        self.assertEqual(resp_1.status_code, 200)
        items_1 = list(resp_1.context["items"])
        item_names_1 = [item.name for item in items_1]
        self.assertIn("Thermal Receipt Paper", item_names_1)
        self.assertIn("Cash Drawer APG", item_names_1)
        self.assertNotIn("Barcode Scanner", item_names_1)
        self.assertTrue(resp_1.context["low_stock_only"])
        self.assertContains(resp_1, "checked")

        # Test ?low_stock=on (standard browser checkbox default)
        resp_on = self.client.get(self.list_url, {"low_stock": "on"})
        self.assertEqual(resp_on.status_code, 200)
        items_on = list(resp_on.context["items"])
        self.assertEqual(len(items_on), 2)
        self.assertTrue(resp_on.context["low_stock_only"])
        self.assertContains(resp_on, "checked")

        # Test ?low_stock=true
        resp_true = self.client.get(self.list_url, {"low_stock": "true"})
        self.assertEqual(resp_true.status_code, 200)
        items_true = list(resp_true.context["items"])
        self.assertEqual(len(items_true), 2)
        self.assertTrue(resp_true.context["low_stock_only"])
        self.assertContains(resp_true, "checked")

    def test_category_filtering(self):
        response = self.client.get(self.list_url, {"category": str(self.cat_hardware.id)})
        self.assertEqual(response.status_code, 200)

        items = list(response.context["items"])
        item_names = [item.name for item in items]
        self.assertIn("Barcode Scanner", item_names)
        self.assertIn("Cash Drawer APG", item_names)
        self.assertNotIn("Thermal Receipt Paper", item_names)

        # Verify dropdown selection persistence in HTML
        self.assertEqual(response.context["selected_category"], self.cat_hardware.id)
        expected_option = f'<option value="{self.cat_hardware.id}" selected>{self.cat_hardware.name}</option>'
        self.assertInHTML(expected_option, response.content.decode())

    def test_location_filtering(self):
        response = self.client.get(self.list_url, {"location": str(self.loc_pos1.id)})
        self.assertEqual(response.status_code, 200)

        items = list(response.context["items"])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].name, "Cash Drawer APG")

        # Verify dropdown selection persistence in HTML
        self.assertEqual(response.context["selected_location"], self.loc_pos1.id)
        expected_option = f'<option value="{self.loc_pos1.id}" selected>{self.loc_pos1.name}</option>'
        self.assertInHTML(expected_option, response.content.decode())

    def test_combining_multiple_filters(self):
        # Hardware + Warehouse location + Low stock only
        # Barcode scanner is at Warehouse and hardware, but NOT low stock
        # Receipt paper is at Warehouse and low stock, but NOT hardware
        # Cash drawer is hardware and low stock, but at POS Station 01, not Warehouse
        # Expected: 0 matching items
        resp_none = self.client.get(self.list_url, {
            "category": str(self.cat_hardware.id),
            "location": str(self.loc_warehouse.id),
            "low_stock": "1",
        })
        self.assertEqual(resp_none.status_code, 200)
        self.assertEqual(len(resp_none.context["items"]), 0)

        # Hardware + POS Station 01 + Low stock only
        # Matches Cash Drawer APG
        resp_match = self.client.get(self.list_url, {
            "category": str(self.cat_hardware.id),
            "location": str(self.loc_pos1.id),
            "low_stock": "1",
        })
        self.assertEqual(resp_match.status_code, 200)
        items = list(resp_match.context["items"])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].name, "Cash Drawer APG")

    def test_maintaining_selected_filter_values(self):
        params = {
            "q": "Thermal",
            "category": str(self.cat_paper.id),
            "location": str(self.loc_warehouse.id),
            "low_stock": "1",
        }
        response = self.client.get(self.list_url, params)
        self.assertEqual(response.status_code, 200)

        # Verify context values
        self.assertEqual(response.context["search_query"], "Thermal")
        self.assertEqual(response.context["selected_category"], self.cat_paper.id)
        self.assertEqual(response.context["selected_location"], self.loc_warehouse.id)
        self.assertTrue(response.context["low_stock_only"])

        content = response.content.decode()
        # Verify inputs and dropdowns retain their selected values
        self.assertIn('value="Thermal"', content)
        self.assertInHTML(
            f'<option value="{self.cat_paper.id}" selected>{self.cat_paper.name}</option>',
            content,
        )
        self.assertInHTML(
            f'<option value="{self.loc_warehouse.id}" selected>{self.loc_warehouse.name}</option>',
            content,
        )
        self.assertIn("checked", content)

    def test_invalid_category_and_location_parameters(self):
        # Non-numeric parameters should not cause 500 error and should gracefully default to None
        resp_invalid = self.client.get(self.list_url, {
            "category": "not-a-number",
            "location": "invalid-location",
            "low_stock": "unknown-value",
        })
        self.assertEqual(resp_invalid.status_code, 200)
        self.assertIsNone(resp_invalid.context["selected_category"])
        self.assertIsNone(resp_invalid.context["selected_location"])
        self.assertFalse(resp_invalid.context["low_stock_only"])
        # Shows all items normally
        self.assertEqual(len(resp_invalid.context["items"]), 3)

        # Non-existent numeric IDs should filter safely returning 0 items
        resp_nonexistent = self.client.get(self.list_url, {
            "category": "999999",
            "location": "888888",
        })
        self.assertEqual(resp_nonexistent.status_code, 200)
        self.assertEqual(len(resp_nonexistent.context["items"]), 0)
        self.assertContains(resp_nonexistent, "No inventory items found.")


class DeactivateInventoryItemTests(TestCase):
    """
    Tests for the toggle_inventory_item_active view covering:
    - Administrator can deactivate an active item
    - Administrator can reactivate an inactive item
    - Staff are denied (403)
    - Viewer is denied (403)
    - Unauthenticated users are redirected to login
    - Inactive items are hidden by default
    - Inactive items are visible when Administrator uses the filter
    - StockLevel quantities and StockTransaction history are unchanged after deactivation
    """

    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.admin = User.objects.create_user("admin_user", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.staff = User.objects.create_user("staff_user", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))

        self.viewer = User.objects.create_user("viewer_user", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.category = Category.objects.create(name="Test Category")
        self.location = Location.objects.create(name="Test Warehouse")

        self.item = InventoryItem.objects.create(
            name="Test Printer",
            category=self.category,
            unit_of_measure="each",
            is_active=True,
        )
        # Give the item some stock and a transaction history entry
        self.stock_level = StockLevel.objects.create(
            item=self.item,
            location=self.location,
            quantity=25,
        )
        StockTransaction.objects.create(
            item=self.item,
            transaction_type=StockTransaction.TransactionType.RECEIVE,
            quantity=25,
            destination_location=self.location,
            performed_by=self.admin,
            reason="Initial stock",
        )

        self.toggle_url = reverse(
            "inventory:toggle_inventory_item_active",
            args=[self.item.id],
        )
        self.list_url = reverse("inventory:inventory_list")

    def test_administrator_can_deactivate_item(self):
        self.client.login(username="admin_user", password="password123")

        response = self.client.post(self.toggle_url)

        self.assertRedirects(response, self.list_url)
        self.item.refresh_from_db()
        self.assertFalse(self.item.is_active)

    def test_administrator_can_reactivate_item(self):
        self.item.is_active = False
        self.item.save()

        self.client.login(username="admin_user", password="password123")
        response = self.client.post(self.toggle_url)

        self.assertRedirects(response, self.list_url)
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_active)

    def test_staff_cannot_deactivate_item(self):
        self.client.login(username="staff_user", password="password123")

        response = self.client.post(self.toggle_url)

        self.assertEqual(response.status_code, 403)
        # Item must still be active — the flag must not have changed
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_active)

    def test_viewer_cannot_deactivate_item(self):
        self.client.login(username="viewer_user", password="password123")

        response = self.client.post(self.toggle_url)

        self.assertEqual(response.status_code, 403)
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_active)

    def test_unauthenticated_user_redirected_to_login(self):
        response = self.client.post(self.toggle_url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)
        # Item must still be active
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_active)

    def test_inactive_items_hidden_by_default(self):
        # Deactivate the item first
        self.item.is_active = False
        self.item.save()

        # Both a Viewer and an Administrator should NOT see the item
        # by default (no show_inactive parameter)
        for username in ("viewer_user", "admin_user"):
            self.client.login(username=username, password="password123")
            response = self.client.get(self.list_url)
            self.assertEqual(response.status_code, 200)
            items_in_context = list(response.context["items"])
            item_names = [i.name for i in items_in_context]
            self.assertNotIn(
                "Test Printer",
                item_names,
                msg=f"{username} should not see inactive items by default",
            )

    def test_administrator_can_see_inactive_items_with_filter(self):
        # Deactivate the item
        self.item.is_active = False
        self.item.save()

        self.client.login(username="admin_user", password="password123")
        response = self.client.get(self.list_url, {"show_inactive": "1"})

        self.assertEqual(response.status_code, 200)
        items_in_context = list(response.context["items"])
        item_names = [i.name for i in items_in_context]
        self.assertIn("Test Printer", item_names)
        self.assertTrue(response.context["show_inactive"])

    def test_viewer_cannot_see_inactive_items_even_with_filter(self):
        # Deactivate the item
        self.item.is_active = False
        self.item.save()

        self.client.login(username="viewer_user", password="password123")
        # Even if a Viewer manually appends ?show_inactive=1, it must be ignored
        response = self.client.get(self.list_url, {"show_inactive": "1"})

        self.assertEqual(response.status_code, 200)
        items_in_context = list(response.context["items"])
        item_names = [i.name for i in items_in_context]
        self.assertNotIn("Test Printer", item_names)
        # The context flag must also be False
        self.assertFalse(response.context["show_inactive"])

    def test_stock_quantities_unchanged_after_deactivation(self):
        self.client.login(username="admin_user", password="password123")

        # Record the quantity before deactivation
        quantity_before = StockLevel.objects.get(
            item=self.item, location=self.location
        ).quantity

        # Deactivate the item
        self.client.post(self.toggle_url)
        self.item.refresh_from_db()
        self.assertFalse(self.item.is_active)

        # StockLevel quantity must be exactly the same
        quantity_after = StockLevel.objects.get(
            item=self.item, location=self.location
        ).quantity
        self.assertEqual(quantity_before, quantity_after)
        self.assertEqual(quantity_after, 25)

    def test_transaction_history_unchanged_after_deactivation(self):
        self.client.login(username="admin_user", password="password123")

        # Record transaction count before deactivation
        tx_count_before = StockTransaction.objects.filter(
            item=self.item
        ).count()

        # Deactivate the item
        self.client.post(self.toggle_url)
        self.item.refresh_from_db()
        self.assertFalse(self.item.is_active)

        # Transaction count must be unchanged
        tx_count_after = StockTransaction.objects.filter(
            item=self.item
        ).count()
        self.assertEqual(tx_count_before, tx_count_after)
        self.assertEqual(tx_count_after, 1)

        # The existing transaction must still have its original data
        transaction = StockTransaction.objects.get(item=self.item)
        self.assertEqual(transaction.quantity, 25)
        self.assertEqual(
            transaction.transaction_type,
            StockTransaction.TransactionType.RECEIVE,
        )
        self.assertEqual(transaction.reason, "Initial stock")


class PaginationTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.user = User.objects.create_user("viewer_user", password="password123")
        self.user.groups.add(Group.objects.get(name="Viewer"))
        self.client.login(username="viewer_user", password="password123")

        self.category = Category.objects.create(name="Bulk Items")
        # Create 30 items to exceed the 25-items-per-page limit
        for i in range(1, 31):
            InventoryItem.objects.create(
                name=f"Bulk Item {i:02d}",
                category=self.category,
                unit_of_measure="box",
            )

    def test_inventory_list_pagination_first_page(self):
        response = self.client.get(reverse("inventory:inventory_list"))
        self.assertEqual(response.status_code, 200)

        page_obj = response.context["page_obj"]
        self.assertEqual(page_obj.paginator.count, 30)
        self.assertEqual(page_obj.paginator.num_pages, 2)
        self.assertEqual(page_obj.number, 1)
        self.assertEqual(len(list(page_obj)), 25)
        self.assertTrue(page_obj.has_next())
        self.assertFalse(page_obj.has_previous())

    def test_inventory_list_pagination_second_page(self):
        response = self.client.get(reverse("inventory:inventory_list"), {"page": "2"})
        self.assertEqual(response.status_code, 200)

        page_obj = response.context["page_obj"]
        self.assertEqual(page_obj.number, 2)
        self.assertEqual(len(list(page_obj)), 5)
        self.assertFalse(page_obj.has_next())
        self.assertTrue(page_obj.has_previous())

    def test_pagination_filter_preservation(self):
        # Querying with search query and page=2 should retain filter_querystring in context
        response = self.client.get(reverse("inventory:inventory_list"), {
            "q": "Bulk",
            "page": "2",
        })
        self.assertEqual(response.status_code, 200)
        # filter_querystring must contain q=Bulk and must NOT contain page=2
        querystring = response.context["filter_querystring"]
        self.assertIn("q=Bulk", querystring)
        self.assertNotIn("page=", querystring)

    def test_invalid_page_numbers_handled_gracefully(self):
        # Non-numeric page falls back to page 1
        resp_abc = self.client.get(reverse("inventory:inventory_list"), {"page": "invalid"})
        self.assertEqual(resp_abc.status_code, 200)
        self.assertEqual(resp_abc.context["page_obj"].number, 1)

        # Out-of-bounds page falls back to last page (page 2)
        resp_high = self.client.get(reverse("inventory:inventory_list"), {"page": "99999"})
        self.assertEqual(resp_high.status_code, 200)
        self.assertEqual(resp_high.context["page_obj"].number, 2)


class DashboardAlertAndShortcutTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.staff = User.objects.create_user("staff_user", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))
        self.client.login(username="staff_user", password="password123")

        self.category = Category.objects.create(name="Parts")
        self.location = Location.objects.create(name="Main Stockroom")
        self.item = InventoryItem.objects.create(
            name="Thermal Roll",
            category=self.category,
            unit_of_measure="roll",
            low_stock_threshold=5,
        )
        # Create low stock: 2 rolls in stock, threshold is 5
        self.stock = StockLevel.objects.create(
            item=self.item,
            location=self.location,
            quantity=2,
        )

    def test_dashboard_renders_low_stock_alert_banner(self):
        response = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Low Stock Alert")
        self.assertContains(response, "+ Receive")

    def test_receive_view_prefills_from_dashboard_shortcut(self):
        receive_url = reverse("inventory:receive_stock")
        response = self.client.get(receive_url, {
            "item": str(self.item.id),
            "location": str(self.location.id),
        })
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertEqual(form.initial.get("item"), self.item.id)
        self.assertEqual(form.initial.get("location"), self.location.id)


class CategoryCrudTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("admin_cat", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.viewer = User.objects.create_user("viewer_cat", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.category = Category.objects.create(name="General Supplies")

    def test_administrator_can_create_category(self):
        self.client.login(username="admin_cat", password="password123")
        response = self.client.post(reverse("inventory:create_category"), {
            "name": "Electronics",
            "description": "Cables and adapters",
        })
        self.assertRedirects(response, reverse("inventory:category_list"))
        self.assertTrue(Category.objects.filter(name="Electronics").exists())

    def test_administrator_can_edit_category(self):
        self.client.login(username="admin_cat", password="password123")
        response = self.client.post(
            reverse("inventory:edit_category", args=[self.category.id]),
            {"name": "Office Supplies", "description": "Stationery"},
        )
        self.assertRedirects(response, reverse("inventory:category_list"))
        self.category.refresh_from_db()
        self.assertEqual(self.category.name, "Office Supplies")

    def test_viewer_cannot_create_or_edit_category(self):
        self.client.login(username="viewer_cat", password="password123")

        # Create forbidden
        create_resp = self.client.post(reverse("inventory:create_category"), {"name": "Hacking"})
        self.assertEqual(create_resp.status_code, 403)

        # Edit forbidden
        edit_resp = self.client.post(
            reverse("inventory:edit_category", args=[self.category.id]),
            {"name": "Tampered"},
        )
        self.assertEqual(edit_resp.status_code, 403)


class LocationCrudTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("admin_loc", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.viewer = User.objects.create_user("viewer_loc", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.location = Location.objects.create(name="Depot A")

    def test_administrator_can_create_location(self):
        self.client.login(username="admin_loc", password="password123")
        response = self.client.post(reverse("inventory:create_location"), {
            "name": "Depot B",
            "description": "Secondary depot",
            "is_central_stockroom": True,
        })
        self.assertRedirects(response, reverse("inventory:location_list"))
        self.assertTrue(Location.objects.filter(name="Depot B").exists())

    def test_administrator_can_edit_location(self):
        self.client.login(username="admin_loc", password="password123")
        response = self.client.post(
            reverse("inventory:edit_location", args=[self.location.id]),
            {"name": "Depot North", "description": "Updated name"},
        )
        self.assertRedirects(response, reverse("inventory:location_list"))
        self.location.refresh_from_db()
        self.assertEqual(self.location.name, "Depot North")

    def test_viewer_cannot_create_or_edit_location(self):
        self.client.login(username="viewer_loc", password="password123")

        # Create forbidden
        create_resp = self.client.post(reverse("inventory:create_location"), {"name": "Secret Lab"})
        self.assertEqual(create_resp.status_code, 403)

        # Edit forbidden
        edit_resp = self.client.post(
            reverse("inventory:edit_location", args=[self.location.id]),
            {"name": "Hacked Location"},
        )
        self.assertEqual(edit_resp.status_code, 403)


class CsvExportTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("admin_csv", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.viewer = User.objects.create_user("viewer_csv", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.category = Category.objects.create(name="Office Supplies")
        self.item = InventoryItem.objects.create(
            name="Stapler",
            category=self.category,
            unit_of_measure="box",
            low_stock_threshold=5,
        )
        self.location = Location.objects.create(name="Supply Closet")
        StockLevel.objects.create(item=self.item, location=self.location, quantity=12)

    def test_authenticated_user_can_export_inventory_csv(self):
        self.client.login(username="viewer_csv", password="password123")
        response = self.client.get(reverse("inventory:export_inventory_csv"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("attachment; filename=", response["Content-Disposition"])
        content = response.content.decode("utf-8")
        self.assertIn("Item Name,Category,Unit of Measure", content)
        self.assertIn("Stapler,Office Supplies,box", content)

    def test_inventory_csv_export_respects_filter(self):
        self.client.login(username="admin_csv", password="password123")
        response = self.client.get(reverse("inventory:export_inventory_csv") + "?q=NonexistentItem")
        self.assertEqual(response.status_code, 200)
        content = response.content.decode("utf-8")
        self.assertNotIn("Stapler", content)

    def test_unauthenticated_cannot_export_csv(self):
        response = self.client.get(reverse("inventory:export_inventory_csv"))
        self.assertEqual(response.status_code, 302)


class InventoryItemDetailTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("admin_detail", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.viewer = User.objects.create_user("viewer_detail", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.category = Category.objects.create(name="Hardware")
        self.item = InventoryItem.objects.create(
            name="Hammer",
            category=self.category,
            unit_of_measure="each",
            low_stock_threshold=3,
        )
        self.location = Location.objects.create(name="Tool Room")
        self.stock = StockLevel.objects.create(item=self.item, location=self.location, quantity=2)

    def test_viewer_can_view_active_item_detail(self):
        self.client.login(username="viewer_detail", password="password123")
        response = self.client.get(reverse("inventory:inventory_item_detail", args=[self.item.id]))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inventory/inventory_item_detail.html")
        self.assertEqual(response.context["item"], self.item)
        self.assertEqual(response.context["total_quantity"], 2)
        # Viewer should not see admin action buttons
        self.assertNotContains(response, "Edit Item")

    def test_inactive_item_hidden_from_viewer(self):
        self.item.is_active = False
        self.item.save()

        self.client.login(username="viewer_detail", password="password123")
        response = self.client.get(reverse("inventory:inventory_item_detail", args=[self.item.id]))
        self.assertEqual(response.status_code, 404)

    def test_administrator_can_view_inactive_item_detail(self):
        self.item.is_active = False
        self.item.save()

        self.client.login(username="admin_detail", password="password123")
        response = self.client.get(reverse("inventory:inventory_item_detail", args=[self.item.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Reactivate")
        self.assertContains(response, "Edit Item")

    def test_detail_page_shows_item_transactions(self):
        StockTransaction.objects.create(
            item=self.item,
            transaction_type=StockTransaction.TransactionType.RECEIVE,
            quantity=5,
            destination_location=self.location,
            performed_by=self.admin,
            reason="Initial shipment for testing",
        )
        self.client.login(username="viewer_detail", password="password123")
        response = self.client.get(reverse("inventory:inventory_item_detail", args=[self.item.id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Initial shipment for testing")
        self.assertContains(response, "Receive")


class DynamicTableSortingTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("admin_sort", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.cat_a = Category.objects.create(name="Apparel")
        self.cat_z = Category.objects.create(name="Zebras")

        self.item_a = InventoryItem.objects.create(name="Alpha Item", category=self.cat_z, unit_of_measure="box")
        self.item_z = InventoryItem.objects.create(name="Zulu Item", category=self.cat_a, unit_of_measure="kg")

        self.loc = Location.objects.create(name="Central Warehouse")
        StockLevel.objects.create(item=self.item_a, location=self.loc, quantity=5)
        StockLevel.objects.create(item=self.item_z, location=self.loc, quantity=50)

    def test_inventory_list_sorts_by_name(self):
        self.client.login(username="admin_sort", password="password123")

        # Ascending
        resp_asc = self.client.get(reverse("inventory:inventory_list") + "?sort=name&dir=asc")
        self.assertEqual(resp_asc.status_code, 200)
        items_asc = list(resp_asc.context["items"])
        self.assertEqual(items_asc[0], self.item_a)
        self.assertEqual(items_asc[1], self.item_z)

        # Descending
        resp_desc = self.client.get(reverse("inventory:inventory_list") + "?sort=name&dir=desc")
        self.assertEqual(resp_desc.status_code, 200)
        items_desc = list(resp_desc.context["items"])
        self.assertEqual(items_desc[0], self.item_z)
        self.assertEqual(items_desc[1], self.item_a)

    def test_inventory_list_sorts_by_quantity(self):
        self.client.login(username="admin_sort", password="password123")

        # Descending: Zulu (50) should appear before Alpha (5)
        resp_desc = self.client.get(reverse("inventory:inventory_list") + "?sort=quantity&dir=desc")
        self.assertEqual(resp_desc.status_code, 200)
        items_desc = list(resp_desc.context["items"])
        self.assertEqual(items_desc[0], self.item_z)
        self.assertEqual(items_desc[1], self.item_a)

        # Ascending: Alpha (5) before Zulu (50)
        resp_asc = self.client.get(reverse("inventory:inventory_list") + "?sort=quantity&dir=asc")
        self.assertEqual(resp_asc.status_code, 200)
        items_asc = list(resp_asc.context["items"])
        self.assertEqual(items_asc[0], self.item_a)
        self.assertEqual(items_asc[1], self.item_z)

    def test_inventory_list_sorts_by_category(self):
        self.client.login(username="admin_sort", password="password123")

        # Category Ascending: Apparel (Zulu Item) before Zebras (Alpha Item)
        resp_asc = self.client.get(reverse("inventory:inventory_list") + "?sort=category&dir=asc")
        self.assertEqual(resp_asc.status_code, 200)
        items_asc = list(resp_asc.context["items"])
        self.assertEqual(items_asc[0], self.item_z)
        self.assertEqual(items_asc[1], self.item_a)

    def test_transaction_history_sorts_by_quantity(self):
        t1 = StockTransaction.objects.create(
            item=self.item_a,
            transaction_type=StockTransaction.TransactionType.RECEIVE,
            quantity=10,
            destination_location=self.loc,
            performed_by=self.admin,
            reason="Small batch",
        )
        t2 = StockTransaction.objects.create(
            item=self.item_z,
            transaction_type=StockTransaction.TransactionType.RECEIVE,
            quantity=100,
            destination_location=self.loc,
            performed_by=self.admin,
            reason="Large batch",
        )
        self.client.login(username="admin_sort", password="password123")

        # Quantity Descending: t2 (100) before t1 (10)
        resp = self.client.get(reverse("inventory:transaction_history") + "?sort=quantity&dir=desc")
        self.assertEqual(resp.status_code, 200)
        txs = list(resp.context["transactions"])
        self.assertEqual(txs[0], t2)
        self.assertEqual(txs[1], t1)

    def test_fallback_on_invalid_sort_param(self):
        self.client.login(username="admin_sort", password="password123")
        response = self.client.get(reverse("inventory:inventory_list") + "?sort=hacker_input&dir=invalid_direction")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["current_sort"], "name")
        self.assertEqual(response.context["current_dir"], "asc")


from django.db import IntegrityError
from django.db.models import ProtectedError
from .forms import InventoryItemForm, ReceiveStockForm, TransferStockForm


class HardeningAndEdgeCaseTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user('admin_harden', password='password123')
        self.admin.groups.add(Group.objects.get(name='Administrator'))

        self.staff = User.objects.create_user('staff_harden', password='password123')
        self.staff.groups.add(Group.objects.get(name='Staff'))

        self.viewer = User.objects.create_user('viewer_harden', password='password123')
        self.viewer.groups.add(Group.objects.get(name='Viewer'))

        self.category = Category.objects.create(name='Hardware Harden')
        self.location = Location.objects.create(name='Main Hub')
        self.loc_dest = Location.objects.create(name='Sub Station')
        self.item = InventoryItem.objects.create(
            name='Safety Helmet',
            category=self.category,
            unit_of_measure='piece',
            low_stock_threshold=5,
        )
        self.stock = StockLevel.objects.create(item=self.item, location=self.location, quantity=10)

    def test_stock_service_rejects_boolean_and_non_int_quantity(self):
        with self.assertRaises(ValueError):
            receive_stock(self.item, True, self.location, self.admin, 'Test')
        with self.assertRaises(ValueError):
            receive_stock(self.item, '10', self.location, self.admin, 'Test')
        with self.assertRaises(ValueError):
            receive_stock(self.item, 0, self.location, self.admin, 'Test')
        with self.assertRaises(ValueError):
            receive_stock(self.item, -5, self.location, self.admin, 'Test')

    def test_stock_service_rejects_inactive_destination_location(self):
        self.loc_dest.is_active = False
        self.loc_dest.save()
        with self.assertRaises(ValueError) as ctx:
            receive_stock(self.item, 5, self.loc_dest, self.admin, 'Receiving to inactive')
        self.assertIn('This location is inactive', str(ctx.exception))

    def test_stock_service_rejects_inactive_source_location(self):
        self.location.is_active = False
        self.location.save()
        with self.assertRaises(ValueError) as ctx:
            issue_stock(self.item, 2, self.location, self.admin, 'Issuing from inactive')
        self.assertIn('This location is inactive', str(ctx.exception))

    def test_stock_service_transfer_rejects_inactive_dest_location(self):
        self.loc_dest.is_active = False
        self.loc_dest.save()
        with self.assertRaises(ValueError) as ctx:
            transfer_stock(self.item, 2, self.location, self.loc_dest, self.admin, 'Transfer to inactive')
        self.assertIn('This location is inactive', str(ctx.exception))

    def test_stock_service_return_rejects_inactive_dest_location(self):
        self.loc_dest.is_active = False
        self.loc_dest.save()
        with self.assertRaises(ValueError) as ctx:
            return_stock(self.item, 2, self.location, self.loc_dest, self.admin, 'Return to inactive')
        self.assertIn('This location is inactive', str(ctx.exception))

    def test_stock_service_correct_rejects_inactive_location(self):
        self.location.is_active = False
        self.location.save()
        with self.assertRaises(ValueError) as ctx:
            correct_stock(self.item, 2, self.location, 'IN', self.admin, 'Correction at inactive')
        self.assertIn('This location is inactive', str(ctx.exception))

    def test_database_integrity_unique_stock_level_constraint(self):
        with self.assertRaises(IntegrityError):
            StockLevel.objects.create(item=self.item, location=self.location, quantity=5)

    def test_database_integrity_protect_on_delete(self):
        # Cannot delete category with items
        with self.assertRaises(ProtectedError):
            self.category.delete()

        # Cannot delete item with stock levels
        with self.assertRaises(ProtectedError):
            self.item.delete()

        # Cannot delete location with stock levels
        with self.assertRaises(ProtectedError):
            self.location.delete()

        # Create a transaction and test protecting item from deletion
        StockTransaction.objects.create(
            item=self.item,
            transaction_type=StockTransaction.TransactionType.RECEIVE,
            quantity=5,
            destination_location=self.location,
            performed_by=self.admin,
            reason='Audit test',
        )
        self.stock.delete()  # Remove stock level
        with self.assertRaises(ProtectedError):
            self.item.delete()

    def test_unauthenticated_user_redirects_to_login(self):
        urls = [
            reverse('inventory:dashboard'),
            reverse('inventory:inventory_list'),
            reverse('inventory:receive_stock'),
            reverse('inventory:issue_stock'),
            reverse('inventory:transfer_stock'),
            reverse('inventory:return_stock'),
            reverse('inventory:correct_stock'),
            reverse('inventory:transaction_history'),
            reverse('inventory:category_list'),
            reverse('inventory:location_list'),
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, f'Expected redirect for {url}')
            self.assertIn('/accounts/login/', resp['Location'])

    def test_viewer_forbidden_from_stock_operations(self):
        self.client.login(username='viewer_harden', password='password123')
        ops = [
            ('inventory:receive_stock', {'item': self.item.id, 'location': self.location.id, 'quantity': 1, 'reason': 'Test'}),
            ('inventory:issue_stock', {'item': self.item.id, 'location': self.location.id, 'quantity': 1, 'reason': 'Test'}),
            ('inventory:transfer_stock', {'item': self.item.id, 'source_location': self.location.id, 'destination_location': self.loc_dest.id, 'quantity': 1, 'reason': 'Test'}),
            ('inventory:return_stock', {'item': self.item.id, 'source_location': self.location.id, 'destination_location': self.loc_dest.id, 'quantity': 1, 'reason': 'Test'}),
            ('inventory:correct_stock', {'item': self.item.id, 'location': self.location.id, 'direction': 'IN', 'quantity': 1, 'reason': 'Test'}),
        ]
        for url_name, data in ops:
            resp = self.client.post(reverse(url_name), data)
            self.assertEqual(resp.status_code, 403, f'Viewer should be forbidden from {url_name}')

    def test_staff_forbidden_from_admin_catalog_actions(self):
        self.client.login(username='staff_harden', password='password123')
        resp = self.client.post(reverse('inventory:create_inventory_item'), {'name': 'New Item'})
        self.assertEqual(resp.status_code, 403)

        resp = self.client.post(reverse('inventory:edit_inventory_item', args=[self.item.id]), {'name': 'Edited Item'})
        self.assertEqual(resp.status_code, 403)

        resp = self.client.post(reverse('inventory:toggle_inventory_item_active', args=[self.item.id]))
        self.assertEqual(resp.status_code, 403)

        resp = self.client.post(reverse('inventory:create_category'), {'name': 'New Cat'})
        self.assertEqual(resp.status_code, 403)

        resp = self.client.post(reverse('inventory:create_location'), {'name': 'New Loc'})
        self.assertEqual(resp.status_code, 403)

    def test_forms_exclude_inactive_options(self):
        inactive_cat = Category.objects.create(name='Archived Cat', is_active=False)
        inactive_loc = Location.objects.create(name='Closed Station', is_active=False)
        inactive_item = InventoryItem.objects.create(
            name='Retired Part',
            category=self.category,
            unit_of_measure='each',
            is_active=False,
        )

        item_form = InventoryItemForm()
        self.assertNotIn(inactive_cat, item_form.fields['category'].queryset)

        rx_form = ReceiveStockForm()
        self.assertNotIn(inactive_item, rx_form.fields['item'].queryset)
        self.assertNotIn(inactive_loc, rx_form.fields['location'].queryset)

        tf_form = TransferStockForm()
        self.assertNotIn(inactive_item, tf_form.fields['item'].queryset)
        self.assertNotIn(inactive_loc, tf_form.fields['source_location'].queryset)
        self.assertNotIn(inactive_loc, tf_form.fields['destination_location'].queryset)



class UserAccountManagementTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("admin_user_mgr", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.staff = User.objects.create_user("staff_user_mgr", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))

        self.viewer = User.objects.create_user("viewer_user_mgr", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.target_user = User.objects.create_user("regular_target", email="target@test.com", password="password123")
        self.target_user.groups.add(Group.objects.get(name="Viewer"))

    def test_viewer_forbidden_from_user_management(self):
        self.client.login(username="viewer_user_mgr", password="password123")
        self.assertEqual(self.client.get(reverse("inventory:user_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventory:create_user")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventory:edit_user", args=[self.target_user.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse("inventory:toggle_user_active", args=[self.target_user.id])).status_code, 403)

    def test_staff_forbidden_from_user_management(self):
        self.client.login(username="staff_user_mgr", password="password123")
        self.assertEqual(self.client.get(reverse("inventory:user_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventory:create_user")).status_code, 403)
        self.assertEqual(self.client.get(reverse("inventory:edit_user", args=[self.target_user.id])).status_code, 403)
        self.assertEqual(self.client.post(reverse("inventory:toggle_user_active", args=[self.target_user.id])).status_code, 403)

    def test_admin_can_view_user_list_and_search(self):
        self.client.login(username="admin_user_mgr", password="password123")
        response = self.client.get(reverse("inventory:user_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "admin_user_mgr")
        self.assertContains(response, "regular_target")
        self.assertContains(response, "Administrator")

        # Search filter
        search_resp = self.client.get(reverse("inventory:user_list") + "?q=regular_target")
        self.assertEqual(search_resp.status_code, 200)
        self.assertContains(search_resp, "regular_target")

        # Role filter
        role_resp = self.client.get(reverse("inventory:user_list") + "?role=Staff")
        self.assertEqual(role_resp.status_code, 200)
        self.assertContains(role_resp, "staff_user_mgr")
        self.assertNotContains(role_resp, "regular_target")

    def test_admin_can_create_user_with_role(self):
        self.client.login(username="admin_user_mgr", password="password123")
        data = {
            "username": "new_created_staff",
            "first_name": "Created",
            "last_name": "StaffMember",
            "email": "createdstaff@example.com",
            "role": "Staff",
            "password": "SecurePassword987!",
            "confirm_password": "SecurePassword987!",
        }
        response = self.client.post(reverse("inventory:create_user"), data)
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(response, reverse("inventory:user_list"))

        User = get_user_model()
        new_user = User.objects.get(username="new_created_staff")
        self.assertTrue(new_user.groups.filter(name="Staff").exists())
        self.assertEqual(new_user.email, "createdstaff@example.com")

    def test_create_user_validation(self):
        self.client.login(username="admin_user_mgr", password="password123")
        # Duplicate username
        data = {
            "username": "regular_target",
            "role": "Viewer",
            "password": "SecurePassword987!",
            "confirm_password": "SecurePassword987!",
        }
        response = self.client.post(reverse("inventory:create_user"), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "A user with that username already exists")

        # Password mismatch
        data["username"] = "different_user"
        data["confirm_password"] = "MismatchedPassword123!"
        response = self.client.post(reverse("inventory:create_user"), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Passwords do not match")

    def test_admin_can_edit_user_and_change_role(self):
        self.client.login(username="admin_user_mgr", password="password123")
        data = {
            "first_name": "UpdatedFirst",
            "last_name": "UpdatedLast",
            "email": "updated@example.com",
            "role": "Staff",
            "is_active": True,
        }
        response = self.client.post(reverse("inventory:edit_user", args=[self.target_user.id]), data)
        self.assertEqual(response.status_code, 302)

        self.target_user.refresh_from_db()
        self.assertEqual(self.target_user.first_name, "UpdatedFirst")
        self.assertTrue(self.target_user.groups.filter(name="Staff").exists())
        self.assertFalse(self.target_user.groups.filter(name="Viewer").exists())

    def test_admin_can_toggle_user_active(self):
        self.client.login(username="admin_user_mgr", password="password123")
        # Deactivate
        resp = self.client.post(reverse("inventory:toggle_user_active", args=[self.target_user.id]))
        self.assertEqual(resp.status_code, 302)
        self.target_user.refresh_from_db()
        self.assertFalse(self.target_user.is_active)

        # Reactivate
        resp = self.client.post(reverse("inventory:toggle_user_active", args=[self.target_user.id]))
        self.assertEqual(resp.status_code, 302)
        self.target_user.refresh_from_db()
        self.assertTrue(self.target_user.is_active)

    def test_admin_cannot_deactivate_self(self):
        self.client.login(username="admin_user_mgr", password="password123")
        resp = self.client.post(reverse("inventory:toggle_user_active", args=[self.admin.id]))
        self.assertEqual(resp.status_code, 302)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_admin_cannot_demote_self_in_edit_form(self):
        self.client.login(username="admin_user_mgr", password="password123")
        data = {
            "first_name": "Admin",
            "last_name": "Self",
            "email": "admin@example.com",
            "role": "Viewer",
            "is_active": False,
        }
        resp = self.client.post(reverse("inventory:edit_user", args=[self.admin.id]), data)
        self.assertEqual(resp.status_code, 302)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.groups.filter(name="Administrator").exists())
        self.assertTrue(self.admin.is_active)

    def test_password_change_workflow(self):
        self.client.login(username="admin_user_mgr", password="password123")
        get_resp = self.client.get(reverse("password_change"))
        self.assertEqual(get_resp.status_code, 200)

        post_resp = self.client.post(reverse("password_change"), {
            "old_password": "password123",
            "new_password1": "NewSecurePass890!",
            "new_password2": "NewSecurePass890!",
        })
        self.assertEqual(post_resp.status_code, 302)
        self.assertRedirects(post_resp, reverse("password_change_done"))

        done_resp = self.client.get(reverse("password_change_done"))
        self.assertEqual(done_resp.status_code, 200)
        self.assertContains(done_resp, "Password Updated")

    def test_password_reset_views_render(self):
        reset_resp = self.client.get(reverse("password_reset"))
        self.assertEqual(reset_resp.status_code, 200)
        self.assertContains(reset_resp, "Reset Password")

        done_resp = self.client.get(reverse("password_reset_done"))
        self.assertEqual(done_resp.status_code, 200)
        self.assertContains(done_resp, "Check Your Inbox")



class CategoryAndLocationToggleTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("admin_toggle", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.staff = User.objects.create_user("staff_toggle", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))

        self.category = Category.objects.create(name="Toggle Category")
        self.location = Location.objects.create(name="Toggle Location")

    def test_admin_can_toggle_category_active(self):
        self.client.login(username="admin_toggle", password="password123")
        # Deactivate
        resp = self.client.post(reverse("inventory:toggle_category_active", args=[self.category.id]))
        self.assertEqual(resp.status_code, 302)
        self.category.refresh_from_db()
        self.assertFalse(self.category.is_active)

        # Reactivate
        resp = self.client.post(reverse("inventory:toggle_category_active", args=[self.category.id]))
        self.assertEqual(resp.status_code, 302)
        self.category.refresh_from_db()
        self.assertTrue(self.category.is_active)

    def test_staff_forbidden_from_toggle_category_active(self):
        self.client.login(username="staff_toggle", password="password123")
        resp = self.client.post(reverse("inventory:toggle_category_active", args=[self.category.id]))
        self.assertEqual(resp.status_code, 403)
        self.category.refresh_from_db()
        self.assertTrue(self.category.is_active)

    def test_admin_can_toggle_location_active(self):
        self.client.login(username="admin_toggle", password="password123")
        # Deactivate
        resp = self.client.post(reverse("inventory:toggle_location_active", args=[self.location.id]))
        self.assertEqual(resp.status_code, 302)
        self.location.refresh_from_db()
        self.assertFalse(self.location.is_active)

        # Reactivate
        resp = self.client.post(reverse("inventory:toggle_location_active", args=[self.location.id]))
        self.assertEqual(resp.status_code, 302)
        self.location.refresh_from_db()
        self.assertTrue(self.location.is_active)

    def test_staff_forbidden_from_toggle_location_active(self):
        self.client.login(username="staff_toggle", password="password123")
        resp = self.client.post(reverse("inventory:toggle_location_active", args=[self.location.id]))
        self.assertEqual(resp.status_code, 403)
        self.location.refresh_from_db()
        self.assertTrue(self.location.is_active)


class LocationDetailViewTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.admin = User.objects.create_user("admin_loc", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.staff = User.objects.create_user("staff_loc", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))

        self.viewer = User.objects.create_user("viewer_loc", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.cat_office = Category.objects.create(name="Office Essentials")
        self.cat_tech = Category.objects.create(name="Tech Hardware")

        self.location = Location.objects.create(
            name="Main Warehouse",
            description="Primary distribution hub",
            is_central_stockroom=True,
            is_active=True,
        )

        self.item_stapler = InventoryItem.objects.create(
            name="Heavy Duty Stapler",
            description="Metal desk stapler",
            category=self.cat_office,
            unit_of_measure="each",
            low_stock_threshold=5,
        )
        # Quantity 2 <= threshold 5 (Low stock)
        self.stock_stapler = StockLevel.objects.create(
            item=self.item_stapler,
            location=self.location,
            quantity=2,
        )

        self.item_cable = InventoryItem.objects.create(
            name="Ethernet Cable 10ft",
            description="Cat6 patch cable",
            category=self.cat_tech,
            unit_of_measure="cable",
            low_stock_threshold=10,
        )
        # Quantity 30 > threshold 10 (In stock)
        self.stock_cable = StockLevel.objects.create(
            item=self.item_cable,
            location=self.location,
            quantity=30,
        )

        self.detail_url = reverse("inventory:location_detail", args=[self.location.id])

    def test_unauthenticated_user_redirected_to_login(self):
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)

    def test_viewer_can_view_location_detail_and_metrics(self):
        self.client.login(username="viewer_loc", password="password123")
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)

        # Metadata
        self.assertContains(response, "Main Warehouse")
        self.assertContains(response, "Primary distribution hub")
        self.assertContains(response, "Central Stockroom")

        # Context metrics
        self.assertEqual(response.context["total_items"], 2)
        self.assertEqual(response.context["total_units"], 32)
        self.assertEqual(response.context["low_stock_count"], 1)

        # Items rendered in table
        self.assertContains(response, "Heavy Duty Stapler")
        self.assertContains(response, "Ethernet Cable 10ft")

        # Viewer does not see write actions
        self.assertNotContains(response, "+ Receive Stock Here")
        self.assertNotContains(response, "Edit Location")

    def test_search_filter_in_location_detail(self):
        self.client.login(username="viewer_loc", password="password123")
        response = self.client.get(self.detail_url, {"q": "Stapler"})
        self.assertEqual(response.status_code, 200)

        items_in_view = [s.item.name for s in response.context["stock_levels"]]
        self.assertIn("Heavy Duty Stapler", items_in_view)
        self.assertNotIn("Ethernet Cable 10ft", items_in_view)

    def test_category_filter_in_location_detail(self):
        self.client.login(username="viewer_loc", password="password123")
        response = self.client.get(self.detail_url, {"category": str(self.cat_tech.id)})
        self.assertEqual(response.status_code, 200)

        items_in_view = [s.item.name for s in response.context["stock_levels"]]
        self.assertIn("Ethernet Cable 10ft", items_in_view)
        self.assertNotIn("Heavy Duty Stapler", items_in_view)

    def test_low_stock_filter_in_location_detail(self):
        self.client.login(username="viewer_loc", password="password123")
        response = self.client.get(self.detail_url, {"low_stock": "1"})
        self.assertEqual(response.status_code, 200)

        items_in_view = [s.item.name for s in response.context["stock_levels"]]
        self.assertIn("Heavy Duty Stapler", items_in_view)
        self.assertNotIn("Ethernet Cable 10ft", items_in_view)

    def test_sorting_in_location_detail(self):
        self.client.login(username="viewer_loc", password="password123")
        # Ascending quantity: Stapler (2) then Cable (30)
        resp_asc = self.client.get(self.detail_url, {"sort": "quantity", "dir": "asc"})
        items_asc = [s.item.name for s in resp_asc.context["stock_levels"]]
        self.assertEqual(items_asc, ["Heavy Duty Stapler", "Ethernet Cable 10ft"])

        # Descending quantity: Cable (30) then Stapler (2)
        resp_desc = self.client.get(self.detail_url, {"sort": "quantity", "dir": "desc"})
        items_desc = [s.item.name for s in resp_desc.context["stock_levels"]]
        self.assertEqual(items_desc, ["Ethernet Cable 10ft", "Heavy Duty Stapler"])

    def test_inactive_location_warning_and_protection(self):
        self.location.is_active = False
        self.location.save(update_fields=["is_active"])

        self.client.login(username="staff_loc", password="password123")
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, "Inactive Location Notice")
        self.assertNotContains(response, "+ Receive Stock Here")

        # Existing stock remains visible
        self.assertContains(response, "Heavy Duty Stapler")
        self.assertContains(response, "Ethernet Cable 10ft")

    def test_staff_prefilled_action_shortcuts(self):
        self.client.login(username="staff_loc", password="password123")

        # Receive stock prefilled
        resp_recv = self.client.get(reverse("inventory:receive_stock"), {"location": str(self.location.id)})
        self.assertEqual(resp_recv.status_code, 200)
        self.assertEqual(resp_recv.context["form"].initial.get("location"), self.location.id)

        # Issue stock prefilled
        resp_issue = self.client.get(reverse("inventory:issue_stock"), {"location": str(self.location.id)})
        self.assertEqual(resp_issue.status_code, 200)
        self.assertEqual(resp_issue.context["form"].initial.get("location"), self.location.id)

        # Transfer stock prefilled
        resp_trans = self.client.get(reverse("inventory:transfer_stock"), {"source_location": str(self.location.id)})
        self.assertEqual(resp_trans.status_code, 200)
        self.assertEqual(resp_trans.context["form"].initial.get("source_location"), self.location.id)


class EnhancedTransactionHistoryTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()

        self.admin = User.objects.create_user("admin_tx", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.staff1 = User.objects.create_user("staff_alice", password="password123")
        self.staff1.groups.add(Group.objects.get(name="Staff"))

        self.staff2 = User.objects.create_user("staff_bob", password="password123")
        self.staff2.groups.add(Group.objects.get(name="Staff"))

        self.viewer = User.objects.create_user("viewer_tx", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.cat = Category.objects.create(name="Parts")
        self.loc_a = Location.objects.create(name="Warehouse A")
        self.loc_b = Location.objects.create(name="Storage B")

        self.item1 = InventoryItem.objects.create(
            name="Widget Alpha",
            category=self.cat,
            unit_of_measure="pcs",
        )
        self.item2 = InventoryItem.objects.create(
            name="Widget Beta",
            category=self.cat,
            unit_of_measure="pcs",
        )

        # Tx 1: receive item1 at loc_a by staff1 on 2026-05-10
        self.tx1 = StockTransaction.objects.create(
            item=self.item1,
            destination_location=self.loc_a,
            quantity=50,
            transaction_type=StockTransaction.TransactionType.RECEIVE,
            performed_by=self.staff1,
            reason="Initial intake Alpha",
        )
        # Update timestamp directly
        StockTransaction.objects.filter(pk=self.tx1.pk).update(
            timestamp=timezone.make_aware(datetime(2026, 5, 10, 10, 0, 0))
        )

        # Tx 2: issue item1 from loc_a by staff2 on 2026-05-15
        self.tx2 = StockTransaction.objects.create(
            item=self.item1,
            source_location=self.loc_a,
            quantity=10,
            transaction_type=StockTransaction.TransactionType.ISSUE,
            performed_by=self.staff2,
            reason="Deploy Alpha",
        )
        StockTransaction.objects.filter(pk=self.tx2.pk).update(
            timestamp=timezone.make_aware(datetime(2026, 5, 15, 14, 0, 0))
        )

        # Tx 3: transfer item2 from loc_a to loc_b by staff1 on 2026-05-20
        self.tx3 = StockTransaction.objects.create(
            item=self.item2,
            source_location=self.loc_a,
            destination_location=self.loc_b,
            quantity=5,
            transaction_type=StockTransaction.TransactionType.TRANSFER,
            performed_by=self.staff1,
            reason="Move Beta to B",
        )
        StockTransaction.objects.filter(pk=self.tx3.pk).update(
            timestamp=timezone.make_aware(datetime(2026, 5, 20, 9, 30, 0))
        )

        self.history_url = reverse("inventory:transaction_history")
        self.export_url = reverse("inventory:export_transactions_csv")

    def test_date_range_filtering(self):
        self.client.login(username="viewer_tx", password="password123")

        # Range 2026-05-12 to 2026-05-18: should only include tx2 (May 15)
        resp = self.client.get(self.history_url, {
            "start_date": "2026-05-12",
            "end_date": "2026-05-18",
        })
        self.assertEqual(resp.status_code, 200)
        tx_pks = [t.pk for t in resp.context["transactions"]]
        self.assertEqual(tx_pks, [self.tx2.pk])
        self.assertEqual(resp.context["total_matching_count"], 1)

    def test_item_filtering(self):
        self.client.login(username="viewer_tx", password="password123")
        resp = self.client.get(self.history_url, {"item": str(self.item2.id)})
        self.assertEqual(resp.status_code, 200)
        tx_pks = [t.pk for t in resp.context["transactions"]]
        self.assertEqual(tx_pks, [self.tx3.pk])

    def test_location_filtering_matches_source_or_destination(self):
        self.client.login(username="viewer_tx", password="password123")

        # loc_b is only in tx3 (as destination)
        resp_b = self.client.get(self.history_url, {"location": str(self.loc_b.id)})
        self.assertEqual(resp_b.status_code, 200)
        self.assertEqual([t.pk for t in resp_b.context["transactions"]], [self.tx3.pk])

        # loc_a is involved in tx1 (dest), tx2 (source), tx3 (source)
        resp_a = self.client.get(self.history_url, {"location": str(self.loc_a.id)})
        self.assertEqual(resp_a.status_code, 200)
        self.assertEqual(len(resp_a.context["transactions"]), 3)

    def test_user_filtering(self):
        self.client.login(username="viewer_tx", password="password123")
        resp = self.client.get(self.history_url, {"user": str(self.staff2.id)})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([t.pk for t in resp.context["transactions"]], [self.tx2.pk])

    def test_simultaneous_multi_field_filtering(self):
        self.client.login(username="viewer_tx", password="password123")

        # Filter: item=item1 AND type=ISSUE AND user=staff2 AND location=loc_a
        resp = self.client.get(self.history_url, {
            "item": str(self.item1.id),
            "type": "ISSUE",
            "user": str(self.staff2.id),
            "location": str(self.loc_a.id),
            "start_date": "2026-05-01",
            "end_date": "2026-05-31",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([t.pk for t in resp.context["transactions"]], [self.tx2.pk])
        self.assertEqual(resp.context["total_matching_count"], 1)

    def test_csv_export_respects_all_filters(self):
        self.client.login(username="viewer_tx", password="password123")

        # Export filtered by item2
        resp = self.client.get(self.export_url, {"item": str(self.item2.id)})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "text/csv; charset=utf-8")
        content = resp.content.decode("utf-8")

        self.assertIn("Widget Beta", content)
        self.assertNotIn("Widget Alpha", content)


class PhysicalCountWorkflowTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)

        admin_group = Group.objects.get(name="Administrator")
        staff_group = Group.objects.get(name="Staff")
        viewer_group = Group.objects.get(name="Viewer")

        User = get_user_model()
        self.admin = User.objects.create_user(username="count_admin", password="password123")
        self.admin.groups.add(admin_group)

        self.staff = User.objects.create_user(username="count_staff", password="password123")
        self.staff.groups.add(staff_group)

        self.viewer = User.objects.create_user(username="count_viewer", password="password123")
        self.viewer.groups.add(viewer_group)

        self.category = Category.objects.create(name="Parts")
        self.item_a = InventoryItem.objects.create(name="Bolts", category=self.category, unit_of_measure="ea")
        self.item_b = InventoryItem.objects.create(name="Nuts", category=self.category, unit_of_measure="ea")

        self.loc1 = Location.objects.create(name="Main Warehouse", is_active=True)
        self.inactive_loc = Location.objects.create(name="Closed Shed", is_active=False)

        StockLevel.objects.create(item=self.item_a, location=self.loc1, quantity=50)
        StockLevel.objects.create(item=self.item_b, location=self.loc1, quantity=20)

    def test_start_count_session_creates_snapshots(self):
        self.client.login(username="count_staff", password="password123")
        resp = self.client.post(reverse("inventory:create_count_session"), {
            "location": self.loc1.id,
            "notes": "Q2 Full Inventory Audit",
        })
        self.assertEqual(resp.status_code, 302)

        session = PhysicalCountSession.objects.first()
        self.assertIsNotNone(session)
        self.assertEqual(session.location, self.loc1)
        self.assertEqual(session.created_by, self.staff)
        self.assertEqual(session.status, PhysicalCountSession.Status.DRAFT)
        self.assertEqual(session.notes, "Q2 Full Inventory Audit")

        lines = session.lines.all().order_by("item__name")
        self.assertEqual(lines.count(), 2)
        self.assertEqual(lines[0].item, self.item_a)
        self.assertEqual(lines[0].expected_quantity, 50)
        self.assertIsNone(lines[0].counted_quantity)
        self.assertEqual(lines[1].item, self.item_b)
        self.assertEqual(lines[1].expected_quantity, 20)

    def test_cannot_start_count_for_inactive_location(self):
        self.client.login(username="count_staff", password="password123")
        resp = self.client.post(reverse("inventory:create_count_session"), {
            "location": self.inactive_loc.id,
            "notes": "Invalid audit",
        })
        # Should stay on page with form error
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(PhysicalCountSession.objects.count(), 0)

    def test_staff_can_save_draft_and_submit(self):
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))

        # Save draft
        post_data = {
            "action": "save_draft",
            f"count_{lines[0].id}": "48",
            f"notes_{lines[0].id}": "2 units missing",
            f"count_{lines[1].id}": "22",
            f"notes_{lines[1].id}": "Found extra box",
        }
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        resp = self.client.post(detail_url, post_data)
        self.assertEqual(resp.status_code, 302)

        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.DRAFT)
        lines[0].refresh_from_db()
        lines[1].refresh_from_db()
        self.assertEqual(lines[0].counted_quantity, 48)
        self.assertEqual(lines[0].notes, "2 units missing")
        self.assertEqual(lines[1].counted_quantity, 22)
        self.assertEqual(lines[1].notes, "Found extra box")

        # Now submit for review
        post_data["action"] = "submit_for_review"
        resp = self.client.post(detail_url, post_data)
        self.assertEqual(resp.status_code, 302)

        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.SUBMITTED)
        self.assertIsNotNone(session.submitted_at)

    def test_cannot_submit_with_uncounted_lines(self):
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))

        # Only fill in line 0, line 1 left empty
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        post_data = {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "48",
            f"count_{lines[1].id}": "",
        }
        resp = self.client.post(detail_url, post_data)
        self.assertEqual(resp.status_code, 302)

        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.DRAFT)

    def test_staff_and_viewer_cannot_approve_or_reject(self):
        # Create and submit a session
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.all())
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "50",
            f"count_{lines[1].id}": "20",
        })

        approve_url = reverse("inventory:approve_count_session", kwargs={"session_id": session.id})
        reject_url = reverse("inventory:reject_count_session", kwargs={"session_id": session.id})

        # Staff cannot approve or reject
        resp_staff_app = self.client.post(approve_url, {"approval_notes": "Attempt"})
        self.assertEqual(resp_staff_app.status_code, 403)
        resp_staff_rej = self.client.post(reject_url, {"rejection_reason": "Attempt"})
        self.assertEqual(resp_staff_rej.status_code, 403)

        # Viewer cannot approve or reject
        self.client.login(username="count_viewer", password="password123")
        resp_view_app = self.client.post(approve_url, {"approval_notes": "Attempt"})
        self.assertEqual(resp_view_app.status_code, 403)
        resp_view_rej = self.client.post(reject_url, {"rejection_reason": "Attempt"})
        self.assertEqual(resp_view_rej.status_code, 403)

    def test_admin_can_approve_and_reconcile_stock(self):
        # Setup submitted session
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        # Bolts expected 50, counted 45 (-5 deficit)
        # Nuts expected 20, counted 25 (+5 surplus)
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "45",
            f"count_{lines[1].id}": "25",
        })

        # Admin approves
        self.client.login(username="count_admin", password="password123")
        approve_url = reverse("inventory:approve_count_session", kwargs={"session_id": session.id})
        resp = self.client.post(approve_url, {"approval_notes": "Count approved by inventory manager."})
        self.assertEqual(resp.status_code, 302)

        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.APPROVED)
        self.assertEqual(session.reviewed_by, self.admin)
        self.assertIn("Count approved by inventory manager.", session.notes)
        self.assertIsNotNone(session.reviewed_at)

        # Check stock levels updated
        stock_a = StockLevel.objects.get(item=self.item_a, location=self.loc1)
        stock_b = StockLevel.objects.get(item=self.item_b, location=self.loc1)
        self.assertEqual(stock_a.quantity, 45)
        self.assertEqual(stock_b.quantity, 25)

        # Check StockTransactions created
        txs = StockTransaction.objects.filter(performed_by=self.admin).order_by("timestamp")
        self.assertEqual(txs.count(), 2)

    def test_admin_can_reject_leaving_stock_untouched(self):
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "10",
            f"count_{lines[1].id}": "5",
        })

        # Admin rejects
        self.client.login(username="count_admin", password="password123")
        reject_url = reverse("inventory:reject_count_session", kwargs={"session_id": session.id})
        resp = self.client.post(reject_url, {"rejection_reason": "Shelf section was mislabelled, recount needed."})
        self.assertEqual(resp.status_code, 302)

        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.REJECTED)
        self.assertEqual(session.reviewed_by, self.admin)
        self.assertEqual(session.rejection_reason, "Shelf section was mislabelled, recount needed.")

        # Check stock unchanged
        stock_a = StockLevel.objects.get(item=self.item_a, location=self.loc1)
        stock_b = StockLevel.objects.get(item=self.item_b, location=self.loc1)
        self.assertEqual(stock_a.quantity, 50)
        self.assertEqual(stock_b.quantity, 20)


    def test_no_warning_when_live_stock_matches_snapshot(self):
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "50",
            f"count_{lines[1].id}": "20",
        })

        self.client.login(username="count_admin", password="password123")
        resp = self.client.get(detail_url)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.context["has_live_stock_changes"])
        self.assertNotContains(resp, "Live Stock Movements Detected After Count Initiation")
        self.assertNotContains(resp, "acknowledge_stock_changes")

    def test_warning_appears_when_stock_changes_after_count_begins(self):
        # 1. Snapshot: item_a=50, item_b=20
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))

        # 2. Interim stock movement: receive 10 more of item_a
        receive_stock(
            item=self.item_a,
            quantity=10,
            destination_location=self.loc1,
            user=self.staff,
            reason="Interim supplier shipment",
        )
        # Live stock is now: item_a=60, item_b=20

        # 3. Staff submits count: counted item_a=46, item_b=20
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "46",
            f"count_{lines[1].id}": "20",
        })

        # 4. Admin views submitted session
        self.client.login(username="count_admin", password="password123")
        resp = self.client.get(detail_url)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context["has_live_stock_changes"])
        self.assertContains(resp, "Live Stock Movements Detected After Count Initiation")
        self.assertContains(resp, "acknowledge_stock_changes")

        # Verify quantities displayed for line 0 (item_a):
        # Snapshot: 50, Counted: 46, Live: 60, Proposed adjustment: -4
        line0 = resp.context["lines"][0]
        self.assertEqual(line0.expected_quantity, 50)
        self.assertEqual(line0.counted_quantity, 46)
        self.assertEqual(line0.live_quantity, 60)
        self.assertEqual(line0.proposed_adjustment, -4)
        self.assertTrue(line0.stock_changed_since_snapshot)

    def test_admin_must_acknowledge_warning_before_approval(self):
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))

        # Interim receipt
        receive_stock(
            item=self.item_a,
            quantity=10,
            destination_location=self.loc1,
            user=self.staff,
            reason="Interim stock",
        )

        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "46",
            f"count_{lines[1].id}": "20",
        })

        self.client.login(username="count_admin", password="password123")
        approve_url = reverse("inventory:approve_count_session", kwargs={"session_id": session.id})

        # Attempt approval WITHOUT acknowledgment
        resp_unack = self.client.post(approve_url, {
            "approval_notes": "Approval attempt without checkbox",
        })
        self.assertEqual(resp_unack.status_code, 302)
        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.SUBMITTED)  # Remains submitted!

        # Attempt approval WITH acknowledgment
        resp_ack = self.client.post(approve_url, {
            "acknowledge_stock_changes": "1",
            "approval_notes": "Acknowledged interim receipt",
        })
        self.assertEqual(resp_ack.status_code, 302)
        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.APPROVED)

    def test_delta_reconciliation_preserves_post_count_movements(self):
        # Scenario:
        # Original snapshot: 50
        # Physical count: 46 (deficit of -4)
        # Interim received: 10 (live quantity: 60)
        # Expected final quantity after approval: 60 - 4 = 56
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))

        receive_stock(
            item=self.item_a,
            quantity=10,
            destination_location=self.loc1,
            user=self.staff,
            reason="Supplier delivery",
        )

        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "46",
            f"count_{lines[1].id}": "20",
        })

        self.client.login(username="count_admin", password="password123")
        approve_url = reverse("inventory:approve_count_session", kwargs={"session_id": session.id})
        self.client.post(approve_url, {
            "acknowledge_stock_changes": "1",
            "approval_notes": "Approved with interim shipment preserved",
        })

        stock_a = StockLevel.objects.get(item=self.item_a, location=self.loc1)
        self.assertEqual(stock_a.quantity, 56)  # 60 live - 4 deficit = 56!

    def test_duplicate_approval_cannot_create_duplicate_stock_adjustments(self):
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "45",
            f"count_{lines[1].id}": "20",
        })

        self.client.login(username="count_admin", password="password123")
        approve_url = reverse("inventory:approve_count_session", kwargs={"session_id": session.id})
        resp1 = self.client.post(approve_url, {})
        self.assertEqual(resp1.status_code, 302)

        stock_a = StockLevel.objects.get(item=self.item_a, location=self.loc1)
        self.assertEqual(stock_a.quantity, 45)

        # Second approval attempt on already approved session
        resp2 = self.client.post(approve_url, {})
        self.assertEqual(resp2.status_code, 302)
        stock_a.refresh_from_db()
        self.assertEqual(stock_a.quantity, 45)  # Unchanged!

    def test_unsafe_adjustments_fail_without_corrupting_stock(self):
        # Snapshot: 50
        # Counted: 30 (proposed deficit: -20)
        # Interim movement: 40 units issued to customers -> live stock drops to 10
        # Proposed reduction of 20 exceeds live stock of 10!
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()
        lines = list(session.lines.order_by("item__name"))

        issue_stock(
            item=self.item_a,
            quantity=40,
            source_location=self.loc1,
            user=self.staff,
            reason="Emergency customer dispatch",
        )
        # Live stock is now 10

        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "30",
            f"count_{lines[1].id}": "20",
        })

        self.client.login(username="count_admin", password="password123")
        approve_url = reverse("inventory:approve_count_session", kwargs={"session_id": session.id})

        # Admin attempts to approve with acknowledgment
        resp = self.client.post(approve_url, {
            "acknowledge_stock_changes": "1",
        })
        self.assertEqual(resp.status_code, 302)

        # Fails safely
        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.SUBMITTED)
        stock_a = StockLevel.objects.get(item=self.item_a, location=self.loc1)
        self.assertEqual(stock_a.quantity, 10)  # Preserved at 10, not negative!

    def test_administrator_can_approve_and_reject_own_count_session(self):
        # Admin creates count session directly
        self.client.login(username="count_admin", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session1 = PhysicalCountSession.objects.filter(created_by=self.admin).first()
        self.assertIsNotNone(session1)
        lines = list(session1.lines.order_by("item__name"))

        detail_url1 = reverse("inventory:count_session_detail", kwargs={"session_id": session1.id})
        self.client.post(detail_url1, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "50",
            f"count_{lines[1].id}": "20",
        })

        # Admin approves own session
        approve_url1 = reverse("inventory:approve_count_session", kwargs={"session_id": session1.id})
        resp_app = self.client.post(approve_url1, {"approval_notes": "Self-approved audit"})
        self.assertEqual(resp_app.status_code, 302)
        session1.refresh_from_db()
        self.assertEqual(session1.status, PhysicalCountSession.Status.APPROVED)
        self.assertEqual(session1.reviewed_by, self.admin)

        # Admin creates second session and rejects it
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session2 = PhysicalCountSession.objects.filter(created_by=self.admin, status=PhysicalCountSession.Status.DRAFT).first()
        lines2 = list(session2.lines.order_by("item__name"))
        detail_url2 = reverse("inventory:count_session_detail", kwargs={"session_id": session2.id})
        self.client.post(detail_url2, {
            "action": "submit_for_review",
            f"count_{lines2[0].id}": "50",
            f"count_{lines2[1].id}": "20",
        })

        reject_url2 = reverse("inventory:reject_count_session", kwargs={"session_id": session2.id})
        resp_rej = self.client.post(reject_url2, {"rejection_reason": "Admin self-rejected session"})
        self.assertEqual(resp_rej.status_code, 302)
        session2.refresh_from_db()
        self.assertEqual(session2.status, PhysicalCountSession.Status.REJECTED)

    def test_administrator_can_approve_and_reject_another_users_count_session(self):
        # Staff creates and submits session
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.filter(created_by=self.staff).first()
        lines = list(session.lines.order_by("item__name"))
        detail_url = reverse("inventory:count_session_detail", kwargs={"session_id": session.id})
        self.client.post(detail_url, {
            "action": "submit_for_review",
            f"count_{lines[0].id}": "50",
            f"count_{lines[1].id}": "20",
        })

        # Admin approves staff's session
        self.client.login(username="count_admin", password="password123")
        approve_url = reverse("inventory:approve_count_session", kwargs={"session_id": session.id})
        resp_app = self.client.post(approve_url, {"approval_notes": "Approved staff count"})
        self.assertEqual(resp_app.status_code, 302)
        session.refresh_from_db()
        self.assertEqual(session.status, PhysicalCountSession.Status.APPROVED)
        self.assertEqual(session.reviewed_by, self.admin)

    def test_viewer_has_readonly_access(self):
        self.client.login(username="count_staff", password="password123")
        self.client.post(reverse("inventory:create_count_session"), {"location": self.loc1.id})
        session = PhysicalCountSession.objects.first()

        self.client.login(username="count_viewer", password="password123")

        # Viewer can see list and detail
        resp_list = self.client.get(reverse("inventory:count_session_list"))
        self.assertEqual(resp_list.status_code, 200)

        resp_detail = self.client.get(reverse("inventory:count_session_detail", kwargs={"session_id": session.id}))
        self.assertEqual(resp_detail.status_code, 200)

        # Viewer cannot create session
        resp_create = self.client.get(reverse("inventory:create_count_session"))
        self.assertEqual(resp_create.status_code, 403)

        # Viewer cannot post count updates
        resp_post = self.client.post(
            reverse("inventory:count_session_detail", kwargs={"session_id": session.id}),
            {"action": "save_draft"}
        )
        self.assertEqual(resp_post.status_code, 403)



class EnhancedDashboardTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.staff = User.objects.create_user("staff_dash", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))
        self.client.login(username="staff_dash", password="password123")

        self.category = Category.objects.create(name="Fasteners")
        self.loc_a = Location.objects.create(name="Warehouse A", is_central_stockroom=True)
        self.loc_b = Location.objects.create(name="Station 1", is_central_stockroom=False)

        self.item1 = InventoryItem.objects.create(
            name="Hex Bolt 10mm",
            category=self.category,
            unit_of_measure="box",
            low_stock_threshold=10,
        )
        self.item2 = InventoryItem.objects.create(
            name="Hex Nut 10mm",
            category=self.category,
            unit_of_measure="box",
            low_stock_threshold=5,
        )

        # item1 low stock at loc_a: 4 boxes (threshold 10, deficit 6)
        StockLevel.objects.create(item=self.item1, location=self.loc_a, quantity=4)
        # item2 healthy stock at loc_b: 20 boxes (threshold 5)
        StockLevel.objects.create(item=self.item2, location=self.loc_b, quantity=20)

    def test_dashboard_displays_low_stock_deficit_and_shortcuts(self):
        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)

        # Deficit of 6 should be calculated and displayed
        self.assertContains(resp, "Hex Bolt 10mm")
        self.assertContains(resp, "-6 box")
        self.assertContains(resp, "+ Receive")
        self.assertContains(resp, "Transfer")

    def test_dashboard_displays_location_summary_metrics(self):
        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)

        # Check location metrics in context
        summary = {loc.name: loc for loc in resp.context["location_summary"]}
        self.assertIn("Warehouse A", summary)
        self.assertIn("Station 1", summary)
        self.assertEqual(summary["Warehouse A"].total_units, 4)
        self.assertEqual(summary["Warehouse A"].low_stock_count, 1)
        self.assertEqual(summary["Station 1"].total_units, 20)
        self.assertEqual(summary["Station 1"].low_stock_count, 0)

    def test_dashboard_active_physical_count_banner(self):
        # Without count sessions, banner does not show
        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, "Physical Audit in Progress")

        # Create active count session
        PhysicalCountSession.objects.create(
            location=self.loc_a,
            created_by=self.staff,
            status=PhysicalCountSession.Status.SUBMITTED,
        )

        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Physical Audit in Progress")
        self.assertContains(resp, "1 submitted awaiting Administrator review")



class CSVImportExportTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("admin_csv", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.viewer = User.objects.create_user("viewer_csv", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.category = Category.objects.create(name="Tools")
        self.existing_item = InventoryItem.objects.create(
            name="Hammer 16oz",
            category=self.category,
            unit_of_measure="ea",
            low_stock_threshold=5,
        )

    def test_template_download(self):
        self.client.login(username="admin_csv", password="password123")
        resp = self.client.get(reverse("inventory:download_csv_template"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("attachment; filename=", resp["Content-Disposition"])
        content = resp.content.decode("utf-8-sig")
        self.assertIn("Item Name,Category,Unit of Measure,Low Stock Threshold,Description", content)

    def test_viewer_cannot_download_template_or_import(self):
        self.client.login(username="viewer_csv", password="password123")
        resp_tpl = self.client.get(reverse("inventory:download_csv_template"))
        self.assertEqual(resp_tpl.status_code, 403)

        resp_imp_get = self.client.get(reverse("inventory:import_inventory_csv"))
        self.assertEqual(resp_imp_get.status_code, 403)

        resp_imp_post = self.client.post(reverse("inventory:import_inventory_csv"), {})
        self.assertEqual(resp_imp_post.status_code, 403)

    def test_successful_csv_import(self):
        self.client.login(username="admin_csv", password="password123")

        csv_content = (
            "Item Name,Category,Unit of Measure,Low Stock Threshold,Description\n"
            "Screwdriver Set,Tools,set,8,Phillips and flathead set\n"
            "Safety Goggles,Safety Gear,ea,15,Z87 rated eye protection\n"
        ).encode("utf-8")

        uploaded = SimpleUploadedFile("items.csv", csv_content, content_type="text/csv")
        resp = self.client.post(reverse("inventory:import_inventory_csv"), {
            "file": uploaded,
            "create_missing_categories": "on",
        })
        self.assertEqual(resp.status_code, 302)

        # Check items created
        item1 = InventoryItem.objects.get(name="Screwdriver Set")
        self.assertEqual(item1.category.name, "Tools")
        self.assertEqual(item1.unit_of_measure, "set")
        self.assertEqual(item1.low_stock_threshold, 8)
        self.assertEqual(item1.description, "Phillips and flathead set")

        item2 = InventoryItem.objects.get(name="Safety Goggles")
        self.assertEqual(item2.category.name, "Safety Gear")  # Auto-created category
        self.assertEqual(item2.unit_of_measure, "ea")
        self.assertEqual(item2.low_stock_threshold, 15)

    def test_csv_import_validation_duplicate_db_name(self):
        self.client.login(username="admin_csv", password="password123")

        csv_content = (
            "Item Name,Category,Unit of Measure,Low Stock Threshold,Description\n"
            "Hammer 16oz,Tools,ea,5,Existing duplicate hammer\n"
        ).encode("utf-8")

        uploaded = SimpleUploadedFile("items.csv", csv_content, content_type="text/csv")
        resp = self.client.post(reverse("inventory:import_inventory_csv"), {
            "file": uploaded,
            "create_missing_categories": "on",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "already exists in inventory")
        self.assertEqual(InventoryItem.objects.count(), 1)

    def test_csv_import_validation_duplicate_within_csv(self):
        self.client.login(username="admin_csv", password="password123")

        csv_content = (
            "Item Name,Category,Unit of Measure,Low Stock Threshold,Description\n"
            "Wrench 10mm,Tools,ea,5,First row\n"
            "Wrench 10mm,Tools,ea,10,Second duplicate row\n"
        ).encode("utf-8")

        uploaded = SimpleUploadedFile("items.csv", csv_content, content_type="text/csv")
        resp = self.client.post(reverse("inventory:import_inventory_csv"), {
            "file": uploaded,
            "create_missing_categories": "on",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Duplicate item name")
        self.assertEqual(InventoryItem.objects.count(), 1)

    def test_csv_import_validation_invalid_threshold(self):
        self.client.login(username="admin_csv", password="password123")

        csv_content = (
            "Item Name,Category,Unit of Measure,Low Stock Threshold,Description\n"
            "Tape Measure,Tools,ea,-5,Negative threshold\n"
        ).encode("utf-8")

        uploaded = SimpleUploadedFile("items.csv", csv_content, content_type="text/csv")
        resp = self.client.post(reverse("inventory:import_inventory_csv"), {
            "file": uploaded,
            "create_missing_categories": "on",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Low Stock Threshold must be 0 or greater")
        self.assertEqual(InventoryItem.objects.count(), 1)

    def test_csv_import_missing_category_flag_disabled(self):
        self.client.login(username="admin_csv", password="password123")

        csv_content = (
            "Item Name,Category,Unit of Measure,Low Stock Threshold,Description\n"
            "Drill Bits,Power Tools,set,3,New category without auto-create\n"
        ).encode("utf-8")

        uploaded = SimpleUploadedFile("items.csv", csv_content, content_type="text/csv")
        resp = self.client.post(reverse("inventory:import_inventory_csv"), {
            "file": uploaded,
            # create_missing_categories left off
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Category &#x27;Power Tools&#x27; does not exist.")
        self.assertEqual(InventoryItem.objects.count(), 1)
        self.assertFalse(Category.objects.filter(name="Power Tools").exists())


User = get_user_model()


class MobileResponsivenessTests(TestCase):
    """Automated verification of mobile responsiveness elements, meta tags, and role-based mobile navigation."""

    def setUp(self):
        call_command('setup_roles', stdout=__import__('io').StringIO())
        self.admin = User.objects.create_superuser(username='mobile_admin', password='password123', email='admin@test.com')
        self.staff = User.objects.create_user(username='mobile_staff', password='password123')
        self.staff.groups.add(Group.objects.get(name='Staff'))
        self.viewer = User.objects.create_user(username='mobile_viewer', password='password123')
        self.viewer.groups.add(Group.objects.get(name='Viewer'))

        self.category = Category.objects.create(name='Hardware')
        self.loc = Location.objects.create(name='Main Warehouse')
        self.item = InventoryItem.objects.create(
            name='Hammer',
            category=self.category,
            unit_of_measure='ea',
            low_stock_threshold=5,
        )

    def test_mobile_header_elements_authenticated(self):
        self.client.login(username='mobile_admin', password='password123')
        resp = self.client.get(reverse('inventory:dashboard'))
        self.assertEqual(resp.status_code, 200)
        # Check viewport meta tag includes viewport-fit=cover
        self.assertContains(resp, 'viewport-fit=cover')
        # Check mobile hamburger toggle is present
        self.assertContains(resp, 'id="mobile-menu-btn"')
        self.assertContains(resp, 'class="mobile-nav-toggle"')
        # Check theme toggle is present in header
        self.assertContains(resp, 'id="theme-toggle"')
        # Check mobile user card is present inside navigation
        self.assertContains(resp, 'class="mobile-user-card"')
        self.assertContains(resp, 'mobile_admin')

    def test_mobile_header_unauthenticated_login(self):
        resp = self.client.get(reverse('login'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'viewport-fit=cover')
        self.assertContains(resp, 'id="theme-toggle"')
        self.assertContains(resp, 'class="theme-toggle-btn"')

    def test_mobile_table_containers_present_across_views(self):
        self.client.login(username='mobile_admin', password='password123')
        urls = [
            reverse('inventory:dashboard'),
            reverse('inventory:inventory_list'),
            reverse('inventory:category_list'),
            reverse('inventory:location_list'),
            reverse('inventory:transaction_history'),
            reverse('inventory:count_session_list'),
            reverse('inventory:user_list'),
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f'Failed on {url}')
            self.assertContains(resp, 'class="table-container"', msg_prefix=f'Missing table-container on {url}')

    def test_mobile_navigation_role_permissions(self):
        # Viewer should not see Users link or Receive Stock in mobile nav
        self.client.login(username='mobile_viewer', password='password123')
        resp = self.client.get(reverse('inventory:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, reverse('inventory:user_list'))
        self.assertNotContains(resp, reverse('inventory:receive_stock'))
        self.assertContains(resp, 'role-viewer')

        # Administrator should see Users link
        self.client.login(username='mobile_admin', password='password123')
        resp = self.client.get(reverse('inventory:dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, reverse('inventory:user_list'))
        self.assertContains(resp, 'role-administrator')



# ==============================================================================
# PHASE 3: EQUIPMENT TRACKING AUTOMATED TEST SUITE
# ==============================================================================


class EquipmentModelAndServiceTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        self.user = get_user_model().objects.create_user(
            username="eq_tester",
            password="password123",
        )
        self.category = Category.objects.create(name="POS Hardware")
        self.printer_item = InventoryItem.objects.create(
            name="Epson Receipt Printer",
            category=self.category,
            unit_of_measure="each",
        )
        self.scanner_item = InventoryItem.objects.create(
            name="Honeywell Barcode Scanner",
            category=self.category,
            unit_of_measure="each",
        )
        self.stockroom = Location.objects.create(
            name="Central Stockroom",
            is_central_stockroom=True,
        )
        self.terminal_loc = Location.objects.create(name="Front Desk Terminal 1")
        self.repair_loc = Location.objects.create(name="IT Repair Bench")

    def test_generate_next_asset_tag_sequential(self):
        tag1 = generate_next_asset_tag()
        self.assertEqual(tag1, "EQ-00001")

        EquipmentAsset.objects.create(
            asset_tag="EQ-00001",
            item=self.printer_item,
            current_location=self.stockroom,
        )
        tag2 = generate_next_asset_tag()
        self.assertEqual(tag2, "EQ-00002")

        # Handles existing higher numbers
        EquipmentAsset.objects.create(
            asset_tag="EQ-00049",
            item=self.printer_item,
            current_location=self.stockroom,
        )
        tag3 = generate_next_asset_tag()
        self.assertEqual(tag3, "EQ-00050")

    def test_register_equipment_standalone(self):
        asset = register_equipment(
            item=self.printer_item,
            current_location=self.stockroom,
            user=self.user,
            serial_number="EP-987654",
            notes="Initial batch",
            reason="Purchased under PO-1001",
        )
        self.assertEqual(asset.asset_tag, "EQ-00001")
        self.assertEqual(asset.status, EquipmentAsset.Status.AVAILABLE)
        self.assertEqual(asset.condition, EquipmentAsset.Condition.GOOD)
        self.assertEqual(asset.current_location, self.stockroom)

        # Verify initial history
        history = asset.history_logs.first()
        self.assertIsNotNone(history)
        self.assertEqual(history.action, EquipmentHistory.Action.REGISTERED)
        self.assertEqual(history.performed_by, self.user)
        self.assertIn("PO-1001", history.reason)

    def test_register_equipment_deduct_from_stock(self):
        # Stock initial bulk quantity of 5
        StockLevel.objects.create(
            item=self.printer_item,
            location=self.stockroom,
            quantity=5,
        )

        asset = register_equipment(
            item=self.printer_item,
            current_location=self.stockroom,
            user=self.user,
            deduct_from_stock=True,
            reason="Serializing warehouse unit",
        )
        # Bulk stock must be decremented to 4
        stock = StockLevel.objects.get(item=self.printer_item, location=self.stockroom)
        self.assertEqual(stock.quantity, 4)

        # StockTransaction of type ISSUE must be recorded
        tx = StockTransaction.objects.filter(item=self.printer_item, transaction_type="ISSUE").first()
        self.assertIsNotNone(tx)
        self.assertEqual(tx.quantity, 1)
        self.assertIn(asset.asset_tag, tx.reason)

    def test_register_equipment_deduct_insufficient_stock_fails(self):
        StockLevel.objects.create(
            item=self.printer_item,
            location=self.stockroom,
            quantity=0,
        )
        with self.assertRaises(ValueError) as ctx:
            register_equipment(
                item=self.printer_item,
                current_location=self.stockroom,
                user=self.user,
                deduct_from_stock=True,
            )
        self.assertIn("No bulk units", str(ctx.exception))

    def test_assign_equipment(self):
        asset = register_equipment(
            item=self.printer_item,
            current_location=self.stockroom,
            user=self.user,
        )
        custodian = get_user_model().objects.create_user(username="cashier_alice", password="password123")

        assigned_asset = assign_equipment(
            asset=asset,
            to_location=self.terminal_loc,
            to_user=custodian,
            department_or_station="Station 1A",
            user=self.user,
            reason="Terminal 1 deployment",
        )
        self.assertEqual(assigned_asset.status, EquipmentAsset.Status.ASSIGNED)
        self.assertEqual(assigned_asset.current_location, self.terminal_loc)
        self.assertEqual(assigned_asset.assigned_to_user, custodian)
        self.assertEqual(assigned_asset.department_or_station, "Station 1A")

        # History check
        event = asset.history_logs.order_by("-timestamp").first()
        self.assertEqual(event.action, EquipmentHistory.Action.ASSIGNED)
        self.assertEqual(event.to_location, self.terminal_loc)
        self.assertEqual(event.to_user, custodian)
        self.assertEqual(event.to_department, "Station 1A")

    def test_assign_equipment_when_in_maintenance_or_retired_fails(self):
        asset = register_equipment(
            item=self.printer_item,
            current_location=self.stockroom,
            user=self.user,
        )
        report_equipment_damaged(asset=asset, user=self.user, reason="Motor burned out")

        with self.assertRaises(ValueError) as ctx:
            assign_equipment(
                asset=asset,
                to_location=self.terminal_loc,
                user=self.user,
                reason="Attempted checkout",
            )
        self.assertIn("while it is in maintenance", str(ctx.exception))

    def test_transfer_equipment(self):
        asset = register_equipment(
            item=self.printer_item,
            current_location=self.stockroom,
            user=self.user,
        )
        transfer_equipment(
            asset=asset,
            to_location=self.terminal_loc,
            department_or_station="Lane 4",
            user=self.user,
            reason="Move to Front Desk",
        )
        asset.refresh_from_db()
        self.assertEqual(asset.current_location, self.terminal_loc)
        self.assertEqual(asset.department_or_station, "Lane 4")

        event = asset.history_logs.first()
        self.assertEqual(event.action, EquipmentHistory.Action.TRANSFERRED)
        self.assertEqual(event.from_location, self.stockroom)
        self.assertEqual(event.to_location, self.terminal_loc)

    def test_return_equipment_good_condition(self):
        asset = register_equipment(item=self.printer_item, current_location=self.stockroom, user=self.user)
        assign_equipment(asset=asset, to_location=self.terminal_loc, user=self.user, reason="Check out")

        return_equipment(
            asset=asset,
            to_location=self.stockroom,
            return_condition=EquipmentAsset.Condition.GOOD,
            user=self.user,
            reason="Event ended",
        )
        asset.refresh_from_db()
        self.assertEqual(asset.status, EquipmentAsset.Status.AVAILABLE)
        self.assertEqual(asset.current_location, self.stockroom)
        self.assertIsNone(asset.assigned_to_user)
        self.assertEqual(asset.department_or_station, "")

    def test_return_equipment_damaged_condition_routes_to_maintenance(self):
        asset = register_equipment(item=self.printer_item, current_location=self.stockroom, user=self.user)
        assign_equipment(asset=asset, to_location=self.terminal_loc, user=self.user, reason="Check out")

        return_equipment(
            asset=asset,
            to_location=self.repair_loc,
            return_condition=EquipmentAsset.Condition.DAMAGED,
            user=self.user,
            reason="Dropped and broken",
        )
        asset.refresh_from_db()
        # Returns with DAMAGED condition must automatically transition to IN_MAINTENANCE
        self.assertEqual(asset.status, EquipmentAsset.Status.IN_MAINTENANCE)
        self.assertEqual(asset.condition, EquipmentAsset.Condition.DAMAGED)
        self.assertEqual(asset.current_location, self.repair_loc)

    def test_report_equipment_damaged_and_repair(self):
        asset = register_equipment(item=self.printer_item, current_location=self.terminal_loc, user=self.user)
        assign_equipment(asset=asset, to_location=self.terminal_loc, user=self.user, reason="Deployed")

        # Report damaged
        report_equipment_damaged(
            asset=asset,
            condition=EquipmentAsset.Condition.DAMAGED,
            move_to_location=self.repair_loc,
            user=self.user,
            reason="Cutter jammed, smoking",
        )
        asset.refresh_from_db()
        self.assertEqual(asset.status, EquipmentAsset.Status.IN_MAINTENANCE)
        self.assertEqual(asset.condition, EquipmentAsset.Condition.DAMAGED)
        self.assertEqual(asset.current_location, self.repair_loc)
        self.assertIsNone(asset.assigned_to_user)

        # Repair
        repair_equipment(
            asset=asset,
            new_condition=EquipmentAsset.Condition.GOOD,
            return_to_location=self.stockroom,
            user=self.user,
            repair_notes="Replaced cutter motor, tested successfully",
        )
        asset.refresh_from_db()
        self.assertEqual(asset.status, EquipmentAsset.Status.AVAILABLE)
        self.assertEqual(asset.condition, EquipmentAsset.Condition.GOOD)
        self.assertEqual(asset.current_location, self.stockroom)

    def test_replace_equipment_atomic_swap(self):
        custodian = get_user_model().objects.create_user(username="bob_user", password="password123")
        # Asset 1 (Damaged on terminal)
        damaged = register_equipment(
            item=self.printer_item,
            current_location=self.terminal_loc,
            user=self.user,
            asset_tag="EQ-00010",
        )
        assign_equipment(
            asset=damaged,
            to_location=self.terminal_loc,
            to_user=custodian,
            department_or_station="Lane 3 POS",
            user=self.user,
            reason="Lane 3 terminal setup",
        )

        # Asset 2 (Available spare in stockroom)
        spare = register_equipment(
            item=self.printer_item,
            current_location=self.stockroom,
            user=self.user,
            asset_tag="EQ-00011",
        )

        # Execute replacement swap
        dmg_res, rep_res = replace_equipment(
            damaged_asset=damaged,
            replacement_asset=spare,
            user=self.user,
            reason="Thermal head failed during rush",
            maintenance_location=self.repair_loc,
        )

        dmg_res.refresh_from_db()
        rep_res.refresh_from_db()

        # Damaged asset verification
        self.assertEqual(dmg_res.status, EquipmentAsset.Status.IN_MAINTENANCE)
        self.assertEqual(dmg_res.condition, EquipmentAsset.Condition.DAMAGED)
        self.assertEqual(dmg_res.current_location, self.repair_loc)
        self.assertIsNone(dmg_res.assigned_to_user)
        self.assertEqual(dmg_res.department_or_station, "")

        # Replacement spare verification
        self.assertEqual(rep_res.status, EquipmentAsset.Status.ASSIGNED)
        self.assertEqual(rep_res.current_location, self.terminal_loc)
        self.assertEqual(rep_res.assigned_to_user, custodian)
        self.assertEqual(rep_res.department_or_station, "Lane 3 POS")

        # History cross-reference verification
        dmg_event = dmg_res.history_logs.first()
        self.assertEqual(dmg_event.action, EquipmentHistory.Action.REPLACED)
        self.assertEqual(dmg_event.related_asset, rep_res)
        self.assertIn("EQ-00011", dmg_event.reason)

        rep_event = rep_res.history_logs.first()
        self.assertEqual(rep_event.action, EquipmentHistory.Action.REPLACED)
        self.assertEqual(rep_event.related_asset, dmg_res)
        self.assertIn("EQ-00010", rep_event.reason)

    def test_replace_equipment_incompatible_model_blocked(self):
        damaged = register_equipment(item=self.printer_item, current_location=self.terminal_loc, user=self.user)
        scanner_spare = register_equipment(item=self.scanner_item, current_location=self.stockroom, user=self.user)

        with self.assertRaises(ValueError) as ctx:
            replace_equipment(
                damaged_asset=damaged,
                replacement_asset=scanner_spare,
                user=self.user,
                reason="Swap attempt",
                override_item_mismatch=False,
            )
        self.assertIn("Incompatible replacement", str(ctx.exception))

        # Admin override permits replacement
        _, rep_res = replace_equipment(
            damaged_asset=damaged,
            replacement_asset=scanner_spare,
            user=self.user,
            reason="Emergency scanner substitution authorized",
            override_item_mismatch=True,
        )
        self.assertEqual(rep_res.status, EquipmentAsset.Status.AVAILABLE)

    def test_add_equipment_note(self):
        asset = register_equipment(item=self.printer_item, current_location=self.stockroom, user=self.user)
        add_equipment_note(asset=asset, user=self.user, note_text="Monthly dust inspection completed.")

        event = asset.history_logs.first()
        self.assertEqual(event.action, EquipmentHistory.Action.NOTE_ADDED)
        self.assertEqual(event.reason, "Monthly dust inspection completed.")

    def test_retire_and_reactivate_equipment(self):
        asset = register_equipment(item=self.printer_item, current_location=self.stockroom, user=self.user)
        retire_equipment(asset=asset, user=self.user, reason="Disposed at end of lifecycle")
        asset.refresh_from_db()
        self.assertEqual(asset.status, EquipmentAsset.Status.RETIRED)

        # Cannot assign or transfer retired equipment
        with self.assertRaises(ValueError):
            assign_equipment(asset=asset, to_location=self.terminal_loc, user=self.user, reason="Test")

        # Reactivate
        reactivate_equipment(asset=asset, to_location=self.stockroom, user=self.user, reason="Reactivated for seasonal rush")
        asset.refresh_from_db()
        self.assertEqual(asset.status, EquipmentAsset.Status.AVAILABLE)

    def test_equipment_hard_delete_protected(self):
        asset = register_equipment(item=self.printer_item, current_location=self.stockroom, user=self.user)
        from django.db.models import ProtectedError
        with self.assertRaises(ProtectedError):
            asset.delete()


class EquipmentPermissionAndSecurityTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        self.viewer = get_user_model().objects.create_user(username="viewer_user", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.staff = get_user_model().objects.create_user(username="staff_user", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))

        self.admin = get_user_model().objects.create_user(username="admin_user", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        category = Category.objects.create(name="POS Hardware")
        self.item = InventoryItem.objects.create(name="Test Terminal", category=category, unit_of_measure="each")
        self.location = Location.objects.create(name="Store 1")
        self.asset = register_equipment(
            item=self.item,
            current_location=self.location,
            user=self.admin,
            asset_tag="EQ-TEST01",
        )

    def test_directory_and_detail_permissions(self):
        # Viewer, Staff, and Admin can all view equipment directory and detail
        for user in [self.viewer, self.staff, self.admin]:
            self.client.login(username=user.username, password="password123")
            resp_list = self.client.get(reverse("inventory:equipment_list"))
            self.assertEqual(resp_list.status_code, 200)

            resp_detail = self.client.get(reverse("inventory:equipment_detail", args=[self.asset.id]))
            self.assertEqual(resp_detail.status_code, 200)

            resp_dash = self.client.get(reverse("inventory:equipment_dashboard"))
            self.assertEqual(resp_dash.status_code, 200)

            resp_csv = self.client.get(reverse("inventory:export_equipment_csv"))
            self.assertEqual(resp_csv.status_code, 200)

    def test_registration_restricted_to_admin(self):
        # Viewer and Staff must be forbidden (403)
        for user in [self.viewer, self.staff]:
            self.client.login(username=user.username, password="password123")
            resp = self.client.get(reverse("inventory:equipment_register"))
            self.assertEqual(resp.status_code, 403)

        # Admin allowed (200)
        self.client.login(username=self.admin.username, password="password123")
        resp = self.client.get(reverse("inventory:equipment_register"))
        self.assertEqual(resp.status_code, 200)

    def test_assignment_and_transfer_permissions(self):
        # Viewer forbidden
        self.client.login(username=self.viewer.username, password="password123")
        resp = self.client.get(reverse("inventory:equipment_assign", args=[self.asset.id]))
        self.assertEqual(resp.status_code, 403)

        # Staff allowed
        self.client.login(username=self.staff.username, password="password123")
        resp = self.client.get(reverse("inventory:equipment_assign", args=[self.asset.id]))
        self.assertEqual(resp.status_code, 200)

    def test_maintenance_and_replace_permissions(self):
        # Viewer forbidden
        self.client.login(username=self.viewer.username, password="password123")
        resp = self.client.get(reverse("inventory:equipment_report_damaged", args=[self.asset.id]))
        self.assertEqual(resp.status_code, 403)

        # Staff allowed
        self.client.login(username=self.staff.username, password="password123")
        resp = self.client.get(reverse("inventory:equipment_report_damaged", args=[self.asset.id]))
        self.assertEqual(resp.status_code, 200)

    def test_retirement_and_metadata_restricted_to_admin(self):
        # Viewer and Staff forbidden
        for user in [self.viewer, self.staff]:
            self.client.login(username=user.username, password="password123")
            resp_retire = self.client.get(reverse("inventory:equipment_retire", args=[self.asset.id]))
            self.assertEqual(resp_retire.status_code, 403)

            resp_meta = self.client.get(reverse("inventory:equipment_edit_metadata", args=[self.asset.id]))
            self.assertEqual(resp_meta.status_code, 403)

        # Admin allowed
        self.client.login(username=self.admin.username, password="password123")
        resp_retire = self.client.get(reverse("inventory:equipment_retire", args=[self.asset.id]))
        self.assertEqual(resp_retire.status_code, 200)

        resp_meta = self.client.get(reverse("inventory:equipment_edit_metadata", args=[self.asset.id]))
        self.assertEqual(resp_meta.status_code, 200)

    def test_staff_can_add_operational_notes_viewer_forbidden(self):
        # Viewer forbidden
        self.client.login(username=self.viewer.username, password="password123")
        resp = self.client.post(
            reverse("inventory:equipment_add_note", args=[self.asset.id]),
            {"note": "Viewer note"},
        )
        self.assertEqual(resp.status_code, 403)

        # Staff allowed
        self.client.login(username=self.staff.username, password="password123")
        resp = self.client.post(
            reverse("inventory:equipment_add_note", args=[self.asset.id]),
            {"note": "Staff operational inspection passed"},
        )
        self.assertEqual(resp.status_code, 302)
        event = self.asset.history_logs.first()
        self.assertEqual(event.action, EquipmentHistory.Action.NOTE_ADDED)
        self.assertEqual(event.reason, "Staff operational inspection passed")


class EquipmentWorkflowEdgeCasesTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        self.admin = get_user_model().objects.create_user(username="admin2", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.category = Category.objects.create(name="POS Hardware")
        self.item = InventoryItem.objects.create(name="Monitor", category=self.category, unit_of_measure="each")
        self.location = Location.objects.create(name="Main Hub")
        self.inactive_location = Location.objects.create(name="Closed Branch", is_active=False)

    def test_inactive_location_rejection(self):
        with self.assertRaises(ValueError) as ctx:
            register_equipment(
                item=self.item,
                current_location=self.inactive_location,
                user=self.admin,
            )
        self.assertIn("inactive location", str(ctx.exception))

    def test_csv_export_content(self):
        from datetime import date
        register_equipment(
            item=self.item,
            current_location=self.location,
            user=self.admin,
            asset_tag="EQ-CSV-001",
            serial_number="SN-12345",
            purchase_date=date(2026, 1, 15),
            purchase_cost=299.99,
        )
        self.client.login(username=self.admin.username, password="password123")
        resp = self.client.get(reverse("inventory:export_equipment_csv"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8-sig")
        self.assertIn("EQ-CSV-001", content)
        self.assertIn("Monitor", content)
        self.assertIn("SN-12345", content)
        self.assertIn("299.99", content)


# ==============================================================================
# NAVIGATION REDESIGN AUTOMATED TEST SUITE
# ==============================================================================


class NavigationRedesignTests(TestCase):
    """
    Automated verification of the simplified, expandable navigation architecture:
    - Grouped structure: Dashboard, Inventory, Equipment, Operations, Administration
    - Expandable/collapsible behavior indicators and parent-child active highlighting
    - Automatic expansion of parent group when on a child page
    - Removal of redundant global quick-actions and placement of contextual actions
    - Role-based navigation visibility for Viewer, Staff, and Administrator
    - Strict server-side permission enforcement across routes
    """

    def setUp(self):
        call_command("setup_roles", stdout=__import__("io").StringIO())
        User = get_user_model()
        self.admin = User.objects.create_superuser(
            username="nav_admin", password="password123", email="admin@test.com"
        )
        self.staff = User.objects.create_user(
            username="nav_staff", password="password123"
        )
        self.staff.groups.add(Group.objects.get(name="Staff"))

        self.viewer = User.objects.create_user(
            username="nav_viewer", password="password123"
        )
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.category = Category.objects.create(name="Office Equipment")
        self.location = Location.objects.create(name="HQ Warehouse")
        self.item = InventoryItem.objects.create(
            name="Thermal Printer",
            category=self.category,
            unit_of_measure="unit",
            low_stock_threshold=3,
        )

    def test_navigation_structure_for_administrator(self):
        """Administrator should see all 5 navigation groups and all associated sub-items."""
        self.client.login(username="nav_admin", password="password123")
        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)

        # 1. Main Navigation Categories
        self.assertContains(resp, "Dashboard")
        self.assertContains(resp, "Inventory")
        self.assertContains(resp, "Equipment")
        self.assertContains(resp, "Operations")
        self.assertContains(resp, "Administration")

        # 2. Inventory Sub-items
        self.assertContains(resp, reverse("inventory:inventory_list"))
        self.assertContains(resp, "All Inventory Items")
        self.assertContains(resp, reverse("inventory:category_list"))
        self.assertContains(resp, "Categories")
        self.assertContains(resp, reverse("inventory:location_list"))
        self.assertContains(resp, "Locations")

        # 3. Equipment Sub-items
        self.assertContains(resp, reverse("inventory:equipment_list"))
        self.assertContains(resp, "All Equipment")
        self.assertContains(resp, reverse("inventory:equipment_dashboard"))
        self.assertContains(resp, "Equipment Analytics")

        # 4. Operations Sub-items
        self.assertContains(resp, "Stock Operations")
        self.assertContains(resp, reverse("inventory:receive_stock"))
        self.assertContains(resp, reverse("inventory:issue_stock"))
        self.assertContains(resp, reverse("inventory:transfer_stock"))
        self.assertContains(resp, reverse("inventory:return_stock"))
        self.assertContains(resp, reverse("inventory:correct_stock"))
        self.assertContains(resp, "Records &amp; Audits")
        self.assertContains(resp, reverse("inventory:transaction_history"))
        self.assertContains(resp, reverse("inventory:count_session_list"))

        # 5. Administration Sub-items
        self.assertContains(resp, reverse("inventory:user_list"))
        self.assertContains(resp, "User Management")

        # 6. Global persistent quick-actions removed from navigation bar
        self.assertNotContains(resp, 'class="nav-quick-actions"')
        self.assertNotContains(resp, 'class="btn-quick"')

    def test_navigation_structure_for_staff(self):
        """Staff should see Dashboard, Inventory, Equipment, and Operations, but NOT Administration."""
        self.client.login(username="nav_staff", password="password123")
        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)

        # Should see staff-authorized groups
        self.assertContains(resp, "Dashboard")
        self.assertContains(resp, "Inventory")
        self.assertContains(resp, "Equipment")
        self.assertContains(resp, "Operations")
        self.assertContains(resp, reverse("inventory:receive_stock"))
        self.assertContains(resp, reverse("inventory:issue_stock"))
        self.assertContains(resp, reverse("inventory:transfer_stock"))
        self.assertContains(resp, reverse("inventory:return_stock"))
        self.assertContains(resp, reverse("inventory:correct_stock"))
        self.assertContains(resp, reverse("inventory:transaction_history"))
        self.assertContains(resp, reverse("inventory:count_session_list"))

        # Should NOT see Administration or User Management
        self.assertNotContains(resp, reverse("inventory:user_list"))
        self.assertNotContains(resp, "User Management")
        self.assertNotContains(resp, "nav-sub-admin")

    def test_navigation_structure_for_viewer(self):
        """Viewer should see Dashboard, Inventory, Equipment, and view-only History, but NOT mutating stock operations or Administration."""
        self.client.login(username="nav_viewer", password="password123")
        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)

        # Should see viewer-permitted groups
        self.assertContains(resp, "Dashboard")
        self.assertContains(resp, "Inventory")
        self.assertContains(resp, "Equipment")
        self.assertContains(resp, reverse("inventory:inventory_list"))
        self.assertContains(resp, reverse("inventory:equipment_list"))
        self.assertContains(resp, reverse("inventory:transaction_history"))

        # Should NOT see mutating stock operations or admin links
        self.assertNotContains(resp, reverse("inventory:receive_stock"))
        self.assertNotContains(resp, reverse("inventory:issue_stock"))
        self.assertNotContains(resp, reverse("inventory:transfer_stock"))
        self.assertNotContains(resp, reverse("inventory:return_stock"))
        self.assertNotContains(resp, reverse("inventory:correct_stock"))
        self.assertNotContains(resp, reverse("inventory:user_list"))
        self.assertNotContains(resp, "nav-sub-admin")

    def test_active_page_and_parent_group_auto_expansion(self):
        """When visiting an inventory, equipment, operations, or user page, the parent group must be active and expanded."""
        self.client.login(username="nav_admin", password="password123")

        # 1. On Inventory Items page -> Inventory group active & expanded
        resp_inv = self.client.get(reverse("inventory:inventory_list"))
        self.assertEqual(resp_inv.status_code, 200)
        self.assertContains(resp_inv, 'nav-sub-inventory')
        self.assertContains(resp_inv, 'is-active is-expanded')
        self.assertContains(resp_inv, 'aria-controls="nav-sub-inventory"')

        # 2. On Equipment List page -> Equipment group active & expanded
        resp_eq = self.client.get(reverse("inventory:equipment_list"))
        self.assertEqual(resp_eq.status_code, 200)
        self.assertContains(resp_eq, 'aria-controls="nav-sub-equipment"')

        # 3. On Receive Stock page -> Operations group active & expanded
        resp_ops = self.client.get(reverse("inventory:receive_stock"))
        self.assertEqual(resp_ops.status_code, 200)
        self.assertContains(resp_ops, 'aria-controls="nav-sub-operations"')

        # 4. On User List page -> Administration group active & expanded
        resp_admin = self.client.get(reverse("inventory:user_list"))
        self.assertEqual(resp_admin.status_code, 200)
        self.assertContains(resp_admin, 'aria-controls="nav-sub-admin"')

        # 5. On Dashboard page -> Dashboard is active
        resp_dash = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp_dash.status_code, 200)
        self.assertContains(resp_dash, 'Dashboard')

    def test_dashboard_contextual_actions_for_roles(self):
        """Dashboard page header provides contextual actions to staff/admin while keeping viewers clean."""
        # Admin sees contextual actions on dashboard
        self.client.login(username="nav_admin", password="password123")
        resp_admin = self.client.get(reverse("inventory:dashboard"))
        self.assertContains(resp_admin, reverse("inventory:receive_stock"))
        self.assertContains(resp_admin, reverse("inventory:issue_stock"))
        self.assertContains(resp_admin, reverse("inventory:transfer_stock"))

        # Staff sees contextual actions on dashboard
        self.client.login(username="nav_staff", password="password123")
        resp_staff = self.client.get(reverse("inventory:dashboard"))
        self.assertContains(resp_staff, reverse("inventory:receive_stock"))
        self.assertContains(resp_staff, reverse("inventory:issue_stock"))
        self.assertContains(resp_staff, reverse("inventory:transfer_stock"))

        # Viewer does NOT see mutating action buttons on dashboard
        self.client.login(username="nav_viewer", password="password123")
        resp_viewer = self.client.get(reverse("inventory:dashboard"))
        self.assertNotContains(resp_viewer, reverse("inventory:receive_stock"))
        self.assertNotContains(resp_viewer, reverse("inventory:issue_stock"))
        self.assertNotContains(resp_viewer, reverse("inventory:transfer_stock"))

    def test_direct_url_permission_protection(self):
        """Server-side permission enforcement must block unauthorized role access directly."""
        # Viewer accessing user list directly -> 403 Forbidden
        self.client.login(username="nav_viewer", password="password123")
        resp = self.client.get(reverse("inventory:user_list"))
        self.assertEqual(resp.status_code, 403)

        # Viewer accessing receive stock directly -> 403 Forbidden
        resp_receive = self.client.get(reverse("inventory:receive_stock"))
        self.assertEqual(resp_receive.status_code, 403)

        # Staff accessing user list directly -> 403 Forbidden
        self.client.login(username="nav_staff", password="password123")
        resp_staff = self.client.get(reverse("inventory:user_list"))
        self.assertEqual(resp_staff.status_code, 403)

        # Anonymous user accessing inventory -> 302 Redirect to Login
        self.client.logout()
        resp_anon = self.client.get(reverse("inventory:inventory_list"))
        self.assertEqual(resp_anon.status_code, 302)
        self.assertIn("/accounts/login/", resp_anon.url)



class DarkModeContrastTests(TestCase):
    def setUp(self):
        call_command("setup_roles", verbosity=0)
        User = get_user_model()
        self.admin = User.objects.create_user("dark_admin", password="password123")
        self.admin.groups.add(Group.objects.get(name="Administrator"))

        self.staff = User.objects.create_user("dark_staff", password="password123")
        self.staff.groups.add(Group.objects.get(name="Staff"))

        self.viewer = User.objects.create_user("dark_viewer", password="password123")
        self.viewer.groups.add(Group.objects.get(name="Viewer"))

        self.loc = Location.objects.create(name="Warehouse Central", is_active=True)
        self.cat = Category.objects.create(name="Electronics", is_active=True)

    def test_dark_theme_css_tokens_and_palette(self):
        """base.html must contain high-contrast CSS variables and overrides for dark mode."""
        self.client.login(username="dark_admin", password="password123")
        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)

        content = resp.content.decode("utf-8")
        self.assertIn('[data-theme="dark"]', content)
        self.assertIn('--navy-900: #f1f5f9;', content)
        self.assertIn('--navy-800: #e2e8f0;', content)
        self.assertIn('--navy-700: #cbd5e1;', content)
        self.assertIn('--text-secondary: #cbd5e1;', content)
        self.assertIn('--text-muted: #94a3b8;', content)
        self.assertIn('[data-theme="dark"] input::placeholder', content)
        self.assertIn('[data-theme="dark"] .btn-secondary', content)
        self.assertIn('[data-theme="dark"] .low-stock', content)
        self.assertIn('[data-theme="dark"] .empty', content)
        self.assertIn('[data-theme="dark"] .alert-banner', content)

    def test_equipment_list_accessible_empty_state_and_metrics(self):
        """Equipment list page renders empty states and metric cards without hardcoded low-contrast colors."""
        self.client.login(username="dark_admin", password="password123")
        resp = self.client.get(reverse("inventory:equipment_list"))
        self.assertEqual(resp.status_code, 200)

        self.assertContains(resp, 'class="empty-state"')
        self.assertContains(resp, 'No equipment assets found')

        self.assertContains(resp, 'metric-card-total')
        self.assertContains(resp, 'metric-card-available')
        self.assertContains(resp, 'metric-card-assigned')
        self.assertContains(resp, 'metric-card-maintenance')
        self.assertContains(resp, 'metric-card-retired')

        content = resp.content.decode("utf-8")
        self.assertNotIn('color: #065f46; margin-top: 2px;', content)
        self.assertNotIn('color: #1e40af; margin-top: 2px;', content)
        self.assertNotIn('color: #92400e; margin-top: 2px;', content)
        self.assertNotIn('color: #334155; margin-top: 2px;', content)

    def test_equipment_dashboard_accessible_classes(self):
        """Equipment dashboard renders with semantic high-contrast classes."""
        self.client.login(username="dark_admin", password="password123")
        resp = self.client.get(reverse("inventory:equipment_dashboard"))
        self.assertEqual(resp.status_code, 200)

        self.assertContains(resp, 'metric-card-total')
        self.assertContains(resp, 'metric-card-available')
        self.assertContains(resp, 'metric-card-assigned')
        self.assertContains(resp, 'metric-card-maintenance')
        self.assertContains(resp, 'metric-card-retired')
        self.assertContains(resp, 'attention-queue-title')

    def test_physical_count_accessible_callouts_and_banners(self):
        """Physical count session pages use semantic callout and banner classes."""
        self.client.login(username="dark_staff", password="password123")
        resp_start = self.client.get(reverse("inventory:create_count_session"))
        self.assertEqual(resp_start.status_code, 200)
        self.assertContains(resp_start, 'class="callout-info"')
        self.assertContains(resp_start, 'class="callout-info-title"')
        self.assertContains(resp_start, 'class="callout-info-text"')
        self.assertNotContains(resp_start, 'style="margin: 0; font-size: 13.5px; color: #1e3a8a;')

        session = PhysicalCountSession.objects.create(
            location=self.loc,
            created_by=self.staff,
            status=PhysicalCountSession.Status.REJECTED,
            rejection_reason="Variance discrepancy",
        )
        resp_detail = self.client.get(reverse("inventory:count_session_detail", args=[session.pk]))
        self.assertEqual(resp_detail.status_code, 200)
        self.assertContains(resp_detail, 'session-rejected-text')
        self.assertNotContains(resp_detail, 'style="margin: 0; font-size: 13px; color: #7f1d1d;')

    def test_dashboard_audit_progress_and_transaction_badges(self):
        """Dashboard uses semantic banner and transaction badge classes."""
        self.client.login(username="dark_admin", password="password123")
        PhysicalCountSession.objects.create(
            location=self.loc,
            created_by=self.staff,
            status=PhysicalCountSession.Status.SUBMITTED,
        )

        item = InventoryItem.objects.create(
            name="Test Screws",
            category=self.cat,
            unit_of_measure="ea",
        )
        StockTransaction.objects.create(
            item=item,
            destination_location=self.loc,
            quantity=10,
            transaction_type=StockTransaction.TransactionType.CORRECTION_IN,
            performed_by=self.admin,
        )

        resp = self.client.get(reverse("inventory:dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'audit-progress-banner')
        self.assertContains(resp, 'audit-progress-banner-text')
        self.assertContains(resp, 'audit-progress-banner-highlight')
        self.assertContains(resp, 'badge-correction')

    def test_login_dark_mode_tokens(self):
        """Login page has dark mode variables and placeholder contrast rules."""
        resp = self.client.get(reverse("login"))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode("utf-8")
        self.assertIn('--danger-text: #f87171;', content)
        self.assertIn('input::placeholder', content)
        self.assertIn('color: var(--danger-text);', content)

    def test_password_templates_use_semantic_tokens(self):
        """Password management templates use semantic tokens for headings and error boxes."""
        self.client.login(username="dark_admin", password="password123")
        resp_chg = self.client.get(reverse("password_change"))
        self.assertEqual(resp_chg.status_code, 200)
        self.assertContains(resp_chg, 'class="helptext"')

        resp_reset = self.client.get(reverse("password_reset"))
        self.assertEqual(resp_reset.status_code, 200)
        self.assertContains(resp_reset, 'color: var(--navy-900);')
