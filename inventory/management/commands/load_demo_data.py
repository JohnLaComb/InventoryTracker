import shutil
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import connections

from inventory.db_router import set_active_environment, reset_active_environment
from inventory.models import (
    Category,
    EquipmentAsset,
    InventoryItem,
    Location,
                    )
from inventory.services import (
    assign_equipment,
    correct_stock,
    issue_stock,
    receive_stock,
    register_equipment,
    report_equipment_damaged,
    retire_equipment,
    return_stock,
    transfer_stock
                    )


class Command(BaseCommand):
    help = "Populate the demonstration database with a rich, multi-industry inventory dataset."

    def add_arguments(self, parser):
        parser.add_argument(
            "--database",
            default="demo",
            help="Target database to populate (default: 'demo')."
                    )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Simulate demonstration data creation without saving changes."
                    )
        parser.add_argument(
            "--no-baseline",
            action="store_true",
            help="Do not copy the initialized database to data/demo_baseline.sqlite3."
                    )

    def handle(self, *args, **options):
        db = options.get("database", "demo")
        dry_run = options.get("dry_run", False)
        no_baseline = options.get("no_baseline", False)

        if dry_run:
            self.stdout.write(self.style.WARNING(f"Executing DRY RUN on database '{db}'..."))

        # Activate the target database context
        token = set_active_environment(db)
        try:
            self._execute_loading(db, dry_run, no_baseline)
        finally:
            reset_active_environment(token)

    def _execute_loading(self, db, dry_run, no_baseline):
        User = get_user_model()

        # Step 1: Ensure Roles and Permissions exist on target database
        self.stdout.write(f"Ensuring roles and permissions on '{db}'...")
        if not dry_run:
            call_command("setup_roles", database=db, verbosity=0)

        # Step 2: Create Demonstration Users
        self.stdout.write(f"Creating demonstration users on '{db}'...")
        users = {}
        for role_name, group_name in [
            ("viewer", "Viewer"),
            ("staff", "Staff"),
            ("administrator", "Administrator"),
        ]:
            username = f"demo_{role_name}"
            user = User.objects.using(db).filter(username=username).first()
            if not user and not dry_run:
                user = User.objects.db_manager(db).create_user(
                    username=username,
                    email=f"{username}@demo.local",
                    password=None,  # Demonstration users cannot log in with passwords directly
                    first_name="Demo",
                    last_name=group_name,
                    is_active=True,
                    is_staff=(role_name == "administrator")
                    )
                group = Group.objects.using(db).get(name=group_name)
                user.groups.add(group)
            users[role_name] = user

        admin_user = users.get("administrator") or User.objects.using(db).first()
        staff_user = users.get("staff") or admin_user

        # Step 3: Create Multi-Industry Categories
        self.stdout.write("Configuring categories...")
        categories_data = [
            ("Point of Sale & IT", "Cash drawers, receipt printers, scanners, monitors, and terminals"),
            ("Networking & Cables", "Switches, patch cables, power adapters, and networking gear"),
            ("Grocery - Produce", "Fresh fruits, vegetables, and bulk produce items"),
            ("Grocery - Dairy & Refrigerated", "Milk, cheese, butter, yogurt, and eggs"),
            ("Grocery - Bakery", "Breads, buns, bagels, and fresh bakery goods"),
            ("Grocery - Frozen Foods", "Frozen entrees, vegetables, ice cream, and treats"),
            ("Grocery - Pantry & Canned", "Canned goods, pasta, rice, grains, and dry essentials"),
            ("Grocery - Beverages", "Bottled water, juices, sodas, and sports drinks"),
            ("Store & Packaging Supplies", "Grocery bags, price stickers, thermal labels, and containers"),
            ("Office Supplies", "Copy paper, writing instruments, staplers, and desk supplies"),
            ("Maintenance & Facilities", "Tools, batteries, safety gear, light bulbs, and hardware"),
            ("Cleaning & Sanitation", "Disinfectants, towels, trash bags, and cleaning supplies"),
        ]
        categories = {}
        for name, desc in categories_data:
            cat, created = Category.objects.using(db).get_or_create(
                name=name,
                defaults={"description": desc, "is_active": True}
                    )
            categories[name] = cat
            if created:
                self.stdout.write(f"  + Category: {name}")

        # Step 4: Create Multi-Department Locations
        self.stdout.write("Configuring locations...")
        locations_data = [
            ("Main Storage Hub", "Central warehouse distribution storage", True),
            ("IT Office & Lab", "Technology repair, staging, and hardware storage", False),
            ("Maintenance Room", "Facility repairs, tools, and maintenance storage", False),
            ("POS Station 01", "Front entrance primary retail sales register", False),
            ("POS Station 02", "Customer service and express checkout counter", False),
            ("Guest Services Desk", "Visitor ticketing, assistance, and office supplies", False),
            ("Grocery Stockroom", "Backroom dry and cold pallet inventory storage", False),
            ("Grocery Sales Floor", "Customer-facing supermarket retail shelves", False),
        ]
        locations = {}
        for name, desc, central in locations_data:
            loc, created = Location.objects.using(db).get_or_create(
                name=name,
                defaults={
                    "description": desc,
                    "is_central_stockroom": central,
                    "is_active": True,
                }
                    )
            locations[name] = loc
            if created:
                self.stdout.write(f"  + Location: {name}")

        if dry_run:
            self.stdout.write(self.style.SUCCESS("Dry run completed successfully."))
            return

        main_hub = locations["Main Storage Hub"]
        it_office = locations["IT Office & Lab"]
        maint_room = locations["Maintenance Room"]
        pos_1 = locations["POS Station 01"]
        pos_2 = locations["POS Station 02"]
        guest_serv = locations["Guest Services Desk"]
        grocery_stock = locations["Grocery Stockroom"]
        grocery_floor = locations["Grocery Sales Floor"]

        # Step 5: Create Inventory Items & Realistic Stock Quantities
        self.stdout.write("Populating inventory items and stock levels...")
        items_specs = [
            # IT & POS (Consumables / Bulk)
            ("Thermal Receipt Paper (3 1/8\")", "High-sensitivity thermal paper rolls for POS printers", "Point of Sale & IT", "roll", 25, [
                (main_hub, 120, "Initial vendor replenishment - 10 cases"),
                (pos_1, 8, "Stock transfer from Main Storage"),
                (pos_2, 6, "Stock transfer from Main Storage"),
            ]),
            ("Cat6 Ethernet Patch Cable 10ft", "Snagless shielded network patch cable", "Networking & Cables", "cable", 15, [
                (main_hub, 65, "Standard bulk cabling order"),
                (it_office, 12, "Transferred to IT Lab for deployments"),
            ]),
            ("Heavy Duty USB-B Printer Cable 6ft", "Gold-plated USB connection cable for label/receipt printers", "Networking & Cables", "cable", 8, [
                (it_office, 14, "Initial staging supplies"),
            ]),
            ("Universal 12V Power Adapter", "Replacement 12V 5A power brick for POS terminals and monitors", "Point of Sale & IT", "each", 5, [
                (it_office, 3, "Low stock warning: only 3 remaining spare units"),
            ]),

            # Grocery Store Inventory
            ("Organic Bananas", "Fresh fair-trade bananas", "Grocery - Produce", "pound", 30, [
                (grocery_stock, 140, "Weekly morning fresh produce delivery"),
                (grocery_floor, 45, "Stocked onto front produce display"),
            ]),
            ("Honeycrisp Apples", "Crisp, sweet premium apples", "Grocery - Produce", "pound", 20, [
                (grocery_stock, 85, "Vendor delivery from orchard supplier"),
                (grocery_floor, 25, "Restocked sales floor display"),
            ]),
            ("Yellow Onions 3 lb Bag", "Mesh bag of sweet cooking onions", "Grocery - Produce", "bag", 15, [
                (grocery_stock, 40, "Bulk produce shipment"),
                (grocery_floor, 18, "Restocked produce aisle"),
            ]),
            ("Whole Milk 1 Gallon", "Grade A pasteurized vitamin D whole milk", "Grocery - Dairy & Refrigerated", "gallon", 15, [
                (grocery_stock, 60, "Dairy farm morning delivery"),
                (grocery_floor, 22, "Filled dairy display case"),
            ]),
            ("Sharp Cheddar Cheese 8 oz", "Aged Wisconsin white cheddar block", "Grocery - Dairy & Refrigerated", "pack", 12, [
                (grocery_stock, 35, "Refrigerated distributor delivery"),
                (grocery_floor, 14, "Shelved in cheese section"),
            ]),
            ("Grade A Large White Eggs (Dozen)", "Farm fresh carton of 12 large white eggs", "Grocery - Dairy & Refrigerated", "carton", 20, [
                (grocery_stock, 50, "Direct dairy delivery"),
                (grocery_floor, 16, "Restocked egg cooler"),
            ]),
            ("Classic Sandwich Bread", "Soft white sliced enriched sandwich bread", "Grocery - Bakery", "loaf", 15, [
                (grocery_floor, 28, "Daily fresh bakery delivery"),
            ]),
            ("Hamburger Buns 8-Pack", "Sesame seed topped bakery hamburger buns", "Grocery - Bakery", "pack", 10, [
                (grocery_floor, 24, "Daily fresh bakery delivery"),
            ]),
            ("Four Cheese Frozen Pizza 12\"", "Stone-fired crust frozen cheese pizza", "Grocery - Frozen Foods", "each", 15, [
                (grocery_stock, 45, "Frozen foods truck delivery"),
                (grocery_floor, 18, "Stocked into freezer door 4"),
            ]),
            ("Frozen Mixed Vegetables 16 oz", "Cut carrots, corn, peas, and green beans", "Grocery - Frozen Foods", "bag", 12, [
                (grocery_stock, 30, "Frozen foods truck delivery"),
                (grocery_floor, 15, "Stocked into freezer aisle"),
            ]),
            ("Canned Sweet Corn 15 oz", "Whole kernel golden sweet corn in water", "Grocery - Pantry & Canned", "can", 30, [
                (grocery_stock, 96, "Two cases received from food distributor"),
                (grocery_floor, 36, "Aisle 3 canned vegetables restocked"),
            ]),
            ("Spaghetti Pasta 16 oz", "Enriched semolina pasta noodles", "Grocery - Pantry & Canned", "box", 25, [
                (grocery_stock, 72, "Dry goods pantry shipment"),
                (grocery_floor, 28, "Pasta section filled"),
            ]),
            ("Natural Spring Water 24-Pack", "Half-liter purified bottled drinking water", "Grocery - Beverages", "case", 20, [
                (grocery_stock, 55, "Pallet beverage delivery"),
                (grocery_floor, 12, "Front drink display replenished"),
            ]),
            ("100% Orange Juice 64 oz", "Pure squeezed pulp-free orange juice", "Grocery - Beverages", "bottle", 10, [
                (grocery_floor, 8, "Cold beverage shelf stocked (low threshold: 10)"),
            ]),
            ("Biodegradable Grocery T-Shirt Bags", "Eco-friendly recyclable checkout carry-out bags", "Store & Packaging Supplies", "box", 10, [
                (main_hub, 40, "Bulk packaging shipment"),
                (pos_1, 2, "Cash register bags replenished"),
                (pos_2, 2, "Customer service desk bags replenished"),
            ]),

            # Office Supplies
            ("Multi-Purpose Copy Paper 20 lb", "Letter size 8.5x11 white copy paper (5000 sheets/case)", "Office Supplies", "case", 10, [
                (main_hub, 32, "Quarterly office depot replenishment"),
                (guest_serv, 3, "Supplied front desk printer"),
                (it_office, 4, "Supplied IT department printer"),
            ]),
            ("Ballpoint Pens Black (12-Pack)", "Medium point 1.0mm smooth writing pens", "Office Supplies", "pack", 8, [
                (main_hub, 24, "Office supply order"),
                (guest_serv, 5, "Supplied guest service counters"),
            ]),
            ("Black Toner Cartridge (High Yield)", "Original laser toner cartridge for office printer", "Office Supplies", "each", 5, [
                (main_hub, 2, "Low stock warning: 2 cartridges in stock (threshold 5)"),
            ]),

            # Maintenance & Cleaning Supplies
            ("Heavy Duty Trash Liners 55 Gallon", "Industrial puncture-resistant commercial trash bags", "Cleaning & Sanitation", "box", 8, [
                (main_hub, 18, "Sanitation supply delivery"),
                (maint_room, 4, "Maintenance team daily stock"),
            ]),
            ("Hospital-Grade Surface Disinfectant 32 oz", "Multi-surface bactericidal cleaner spray bottle", "Cleaning & Sanitation", "bottle", 15, [
                (main_hub, 36, "Janitorial chemical order"),
                (maint_room, 8, "Maintenance room cleaning cart"),
            ]),
            ("AA Alkaline Batteries (24-Pack)", "Long-lasting industrial power AA batteries", "Maintenance & Facilities", "pack", 6, [
                (maint_room, 15, "Device battery replenishment"),
                (pos_1, 2, "Barcode scanner backup batteries"),
            ]),
            ("LED Light Bulb 60W Equivalent (4-Pack)", "Warm white energy-saving indoor light bulbs", "Maintenance & Facilities", "pack", 5, [
                (maint_room, 12, "Facility lighting repair supplies"),
            ]),
        ]

        items = {}
        for name, desc, cat_name, uom, threshold, initial_stocks in items_specs:
            cat = categories[cat_name]
            item, created = InventoryItem.objects.using(db).get_or_create(
                name=name,
                defaults={
                    "description": desc,
                    "category": cat,
                    "unit_of_measure": uom,
                    "low_stock_threshold": threshold,
                    "is_active": True,
                }
                    )
            items[name] = item

            # If newly created, execute realistic initial receiving & distributions
            if created:
                for loc, qty, reason in initial_stocks:
                    receive_stock(
                        item=item,
                        quantity=qty,
                        destination_location=loc,
                        user=staff_user,
                        reason=reason
                    )

        # Step 6: Create Realistic Stock Movement Workflows (Transfer, Issue, Return, Correction)
        self.stdout.write("Simulating realistic stock transactions...")
        paper_item = items["Thermal Receipt Paper (3 1/8\")"]
        
        # Scenario A: Transfer stock from Main Hub to POS Station 02
        if paper_item and main_hub and pos_2:
            try:
                transfer_stock(
                    item=paper_item,
                    quantity=4,
                    source_location=main_hub,
                    destination_location=pos_2,
                    user=staff_user,
                    reason="Shift restocking: POS Station 02 receipt paper replenishment"
                    )
            except Exception as e:
                self.stdout.write(f"  Note on transfer: {e}")

        # Scenario B: Issue stock for daily operation
        copy_paper = items["Multi-Purpose Copy Paper 20 lb"]
        if copy_paper and guest_serv:
            try:
                issue_stock(
                    item=copy_paper,
                    quantity=1,
                    source_location=guest_serv,
                    user=staff_user,
                    reason="Consumable issue: Loading Paper Tray 1 in Main Lobby Printer"
                    )
            except Exception as e:
                self.stdout.write(f"  Note on issue: {e}")

        # Scenario C: Return unneeded stock back to storage
        cable_item = items["Cat6 Ethernet Patch Cable 10ft"]
        if cable_item and it_office and main_hub:
            try:
                return_stock(
                    item=cable_item,
                    quantity=2,
                    source_location=it_office,
                    destination_location=main_hub,
                    user=staff_user,
                    reason="Return excess cabling from completed workstation setup"
                    )
            except Exception as e:
                self.stdout.write(f"  Note on return: {e}")

        # Scenario D: Physical count stock discrepancy correction
        corn_item = items["Canned Sweet Corn 15 oz"]
        if corn_item and grocery_floor:
            try:
                correct_stock(
                    item=corn_item,
                    quantity=1,
                    location=grocery_floor,
                    direction="OUT",
                    user=admin_user,
                    reason="Physical count adjustment: 1 damaged dented can written off",
                )
            except Exception as e:
                self.stdout.write(f"  Note on correction: {e}")

        # Step 7: Create Individually Tracked Equipment Assets (Phase 3 Models)
        self.stdout.write("Registering serialized equipment assets and histories...")
        equip_specs = [
            ("Thermal Receipt Printer (Epson TM-T88VI)", "High-speed direct thermal receipt printer with USB/Ethernet", "Point of Sale & IT", [
                {
                    "tag": "EQ-00001",
                    "sn": "EP-TM-88601",
                    "model": "TM-T88VI",
                    "mfg": "Epson",
                    "status": EquipmentAsset.Status.ASSIGNED,
                    "condition": EquipmentAsset.Condition.GOOD,
                    "loc": pos_1,
                    "target_loc": pos_1,
                    "assign_to": "POS Station 01 Main Register",
                    "note": "Installed and verified active during system deployment",
                },
                {
                    "tag": "EQ-00002",
                    "sn": "EP-TM-88602",
                    "model": "TM-T88VI",
                    "mfg": "Epson",
                    "status": EquipmentAsset.Status.ASSIGNED,
                    "condition": EquipmentAsset.Condition.GOOD,
                    "loc": pos_2,
                    "target_loc": pos_2,
                    "assign_to": "POS Station 02 Express Counter",
                    "note": "Operating normally with latest firmware",
                },
                {
                    "tag": "EQ-00003",
                    "sn": "EP-TM-88603",
                    "model": "TM-T88VI",
                    "mfg": "Epson",
                    "status": EquipmentAsset.Status.AVAILABLE,
                    "condition": EquipmentAsset.Condition.NEW,
                    "loc": it_office,
                    "note": "Hot spare receipt printer in IT storage",
                },
            ]),
            ("Handheld Barcode Scanner (Honeywell Xenon 1900)", "Area-imaging 1D/2D presentation barcode scanner", "Point of Sale & IT", [
                {
                    "tag": "EQ-00004",
                    "sn": "HW-XN-19001",
                    "model": "Xenon 1900g",
                    "mfg": "Honeywell",
                    "status": EquipmentAsset.Status.ASSIGNED,
                    "condition": EquipmentAsset.Condition.GOOD,
                    "loc": pos_1,
                    "target_loc": pos_1,
                    "assign_to": "POS Station 01 Checkout Scanner",
                    "note": "Mounted with USB cradle",
                },
                {
                    "tag": "EQ-00005",
                    "sn": "HW-XN-19002",
                    "model": "Xenon 1900g",
                    "mfg": "Honeywell",
                    "status": EquipmentAsset.Status.IN_MAINTENANCE,
                    "condition": EquipmentAsset.Condition.DAMAGED,
                    "loc": it_office,
                    "damage_condition": EquipmentAsset.Condition.DAMAGED,
                    "damage_desc": "USB interface connector loose; intermittent scanning failure reported",
                    "note": "Queued for cable replacement in IT Lab",
                },
            ]),
            ("Enterprise 24\" FHD Monitor (Dell P2419H)", "IPS anti-glare display with height adjustable stand", "Point of Sale & IT", [
                {
                    "tag": "EQ-00006",
                    "sn": "DL-P24-77101",
                    "model": "P2419H",
                    "mfg": "Dell",
                    "status": EquipmentAsset.Status.ASSIGNED,
                    "condition": EquipmentAsset.Condition.NEW,
                    "loc": guest_serv,
                    "target_loc": guest_serv,
                    "assign_to": "Guest Services Reception Desk",
                    "note": "Primary staff display at visitor kiosk",
                },
                {
                    "tag": "EQ-00007",
                    "sn": "DL-P24-77102",
                    "model": "P2419H",
                    "mfg": "Dell",
                    "status": EquipmentAsset.Status.RETIRED,
                    "condition": EquipmentAsset.Condition.POOR,
                    "loc": maint_room,
                    "retire_reason": "Screen cracked during facility renovation; decommissioned and stripped for parts",
                    "note": "Decommissioned asset record preserved for audit",
                },
            ]),
            ("Managed 24-Port Gigabit Switch (Cisco SG350-28)", "Rackmount Layer 3 managed enterprise switch", "Networking & Cables", [
                {
                    "tag": "EQ-00008",
                    "sn": "CS-SG-35028",
                    "model": "SG350-28",
                    "mfg": "Cisco",
                    "status": EquipmentAsset.Status.ASSIGNED,
                    "condition": EquipmentAsset.Condition.NEW,
                    "loc": it_office,
                    "target_loc": it_office,
                    "assign_to": "Main Network Rack Unit 04",
                    "note": "Core infrastructure switch connecting retail LAN",
                },
            ]),
            ("Commercial Barcode Label Printer (Zebra ZD420)", "Direct thermal desktop label printer with LCD display", "Point of Sale & IT", [
                {
                    "tag": "EQ-00009",
                    "sn": "ZB-ZD-42001",
                    "model": "ZD420",
                    "mfg": "Zebra",
                    "status": EquipmentAsset.Status.AVAILABLE,
                    "condition": EquipmentAsset.Condition.GOOD,
                    "loc": grocery_stock,
                    "note": "Price label and shelf tag printer in grocery stockroom",
                },
            ]),
        ]

        for item_name, item_desc, cat_name, units in equip_specs:
            cat = categories[cat_name]
            eq_item, _ = InventoryItem.objects.using(db).get_or_create(
                name=item_name,
                defaults={
                    "description": item_desc,
                    "category": cat,
                    "unit_of_measure": "each",
                    "low_stock_threshold": 2,
                    "is_active": True,
                }
                    )

            for u in units:
                tag = u["tag"]
                asset = EquipmentAsset.objects.using(db).filter(asset_tag=tag).first()
                if not asset:
                    asset = register_equipment(
                        item=eq_item,
                        current_location=u["loc"],
                        user=admin_user,
                        asset_tag=tag,
                        serial_number=u.get("sn", ""),
                        condition=u.get("condition", EquipmentAsset.Condition.GOOD),
                        department_or_station=u.get("assign_to", ""),
                        notes=u.get("note", ""),
                    )
                    self.stdout.write(f"  + Registered Equipment: {tag} ({item_name})")

                    # Handle state transitions where specified
                    if u.get("status") == EquipmentAsset.Status.ASSIGNED and u.get("assign_to"):
                        assign_equipment(
                            asset=asset,
                            to_location=u.get("target_loc", u["loc"]),
                            department_or_station=u["assign_to"],
                            user=admin_user,
                            reason=u.get("note", "Initial deployment assignment"),
                        )
                    elif u.get("status") == EquipmentAsset.Status.IN_MAINTENANCE and u.get("damage_desc"):
                        report_equipment_damaged(
                            asset=asset,
                            condition=u.get("damage_condition", EquipmentAsset.Condition.DAMAGED),
                            move_to_location=u["loc"],
                            user=staff_user,
                            reason=u["damage_desc"],
                        )
                    elif u.get("status") == EquipmentAsset.Status.RETIRED and u.get("retire_reason"):
                        retire_equipment(
                            asset=asset,
                            user=admin_user,
                            reason=u["retire_reason"],
                        )

        self.stdout.write(self.style.SUCCESS(f"Demonstration data populated successfully on database '{db}'."))

        # Step 8: Save Baseline Snapshot if requested
        if not no_baseline and db == "demo":
            self._save_baseline()

    def _save_baseline(self):
        demo_db_path = Path(settings.DATABASES["demo"]["NAME"])
        baseline_path = demo_db_path.parent / "demo_baseline.sqlite3"
        self.stdout.write(f"Creating baseline snapshot at '{baseline_path}'...")
        
        # Flush connections before file copy
        if "demo" in connections:
            connections["demo"].close()

        shutil.copy2(demo_db_path, baseline_path)
        self.stdout.write(self.style.SUCCESS(f"Baseline snapshot created: {baseline_path}"))
