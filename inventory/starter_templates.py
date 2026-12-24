import logging
from django.db import transaction
from .db_router import set_active_environment, reset_active_environment
from .models import (
    Category,
    EquipmentAsset,
    EquipmentHistory,
    InventoryItem,
    Location,
    PhysicalCountLine,
    PhysicalCountSession,
    StockLevel,
    StockTransaction,
)
from .services import assign_equipment, register_equipment, report_equipment_damaged

logger = logging.getLogger(__name__)

STARTER_TEMPLATES = {
    "empty": {
        "name": "Empty Inventory",
        "badge": "Clean Slate",
        "description": "Start with a completely blank database. Create your own custom categories, locations, and inventory items from scratch.",
        "categories": [],
        "locations": [
            ("Main Storage", "Primary warehouse storage area", True),
        ],
        "items": [],
    },
    "general_business": {
        "name": "General Business & Operations",
        "badge": "Versatile",
        "description": "Ideal for offices, distribution hubs, light manufacturing, and multi-department facilities.",
        "categories": [
            ("Operations & Logistics", "Shipping, packing materials, and distribution tools"),
            ("Safety & First Aid", "Personal protective equipment, first aid, and compliance items"),
            ("Facilities & Maintenance", "Building upkeep, hand tools, hardware, and lighting"),
            ("Office Supplies", "Stationery, copy paper, writing instruments, and desk organizers"),
            ("Sanitation & Cleaning", "Cleaning chemicals, trash bags, paper towels, and dispensers"),
        ],
        "locations": [
            ("Central Warehouse Hub", "Primary storage and receiving facility", True),
            ("Operations Workstation", "Floor staging and packing workbench", False),
            ("Maintenance Workshop", "Tool storage and repair bench", False),
            ("Administrative Office", "Manager and staff office supply area", False),
        ],
        "items": [
            ("Multi-Purpose Copy Paper 20 lb", "Standard 8.5x11 letter copy paper (Case of 10 reams)", "Office Supplies", "case", 5),
            ("Commercial First Aid Kit (50 Person)", "OSHA compliant wall-mounted emergency kit", "Safety & First Aid", "each", 2),
            ("Heavy Duty Trash Liners 55 Gal (100 Ct)", "Industrial puncture-resistant waste can liners", "Sanitation & Cleaning", "box", 4),
            ("LED Work Light Bulb 60W (4-Pack)", "Energy-efficient maintenance replacement bulbs", "Facilities & Maintenance", "pack", 3),
        ],
    },
    "grocery_store": {
        "name": "Grocery Store & Supermarket",
        "badge": "Retail & Food",
        "description": "Configured for supermarkets, grocery markets, bodegas, and food retail operations.",
        "categories": [
            ("Produce Department", "Fresh fruits, vegetables, and bulk produce"),
            ("Dairy & Refrigerated", "Milk, cheese, butter, yogurt, and eggs"),
            ("Bakery & Breads", "Sliced breads, rolls, buns, and fresh baked goods"),
            ("Frozen Foods", "Frozen entrees, vegetables, ice cream, and treats"),
            ("Pantry & Dry Goods", "Canned vegetables, beans, pasta, sauces, and dry essentials"),
            ("Beverages", "Bottled water, sodas, juices, and sports drinks"),
            ("Store & Packaging Supplies", "Grocery checkout bags, thermal labels, and packaging"),
        ],
        "locations": [
            ("Grocery Stockroom", "Backroom receiving pallets and cold storage", True),
            ("Sales Floor Shelves", "Customer-facing retail aisles and displays", False),
            ("Checkout Registers", "Front entrance cashier lanes and bag stations", False),
        ],
        "items": [
            ("Biodegradable Grocery Bags (Case)", "Recyclable t-shirt shopping carry-out bags (1000 ct)", "Store & Packaging Supplies", "box", 10),
            ("Shelf Price Label Rolls (5000 Labels)", "Adhesive barcode shelf tags for aisle pricing", "Store & Packaging Supplies", "roll", 8),
            ("Thermal Receipt Paper (3 1/8\")", "BPA-free cash register receipt paper rolls", "Store & Packaging Supplies", "roll", 20),
        ],
    },
    "it_equipment": {
        "name": "IT & Technology Equipment",
        "badge": "Technology",
        "description": "Tailored for IT departments, tech support teams, POS station managers, and computer labs.",
        "categories": [
            ("Point of Sale Hardware", "Receipt printers, barcode scanners, and register terminals"),
            ("Computing & Displays", "Desktop workstations, enterprise monitors, and mini PCs"),
            ("Networking Infrastructure", "Switches, routers, patch panels, and access points"),
            ("Cables & Adapters", "Ethernet patch cables, USB printer cables, and power bricks"),
            ("Peripherals & Accessories", "Keyboards, mice, webcams, and presentation remotes"),
        ],
        "locations": [
            ("IT Storage & Staging Lab", "Secure IT hardware storage and build bench", True),
            ("POS Station 01", "Primary front register and checkout counter", False),
            ("Server Room / Rack Unit", "Central network switch and server rack", False),
            ("Back Office Helpdesk", "Internal staff support workstations", False),
        ],
        "items": [
            ("Cat6 Snagless Ethernet Cable 10ft", "Shielded RJ45 gigabit network patch cable", "Cables & Adapters", "cable", 15),
            ("USB-B to USB-A Printer Cable 6ft", "High-speed peripheral communication cable", "Cables & Adapters", "cable", 10),
            ("Universal 12V 5A Power Adapter", "Replacement AC power supply for POS terminals", "Cables & Adapters", "each", 5),
            ("Wireless Optical Desktop Mouse", "Ergonomic 2.4GHz wireless mouse with USB dongle", "Peripherals & Accessories", "each", 6),
        ],
    },
    "office_supplies": {
        "name": "Office Supplies & Administration",
        "badge": "Corporate & Admin",
        "description": "Designed for corporate offices, law firms, healthcare administration, and school administrative desks.",
        "categories": [
            ("Paper & Printing Supplies", "Copy paper, letterheads, cardstock, and photo paper"),
            ("Writing Instruments & Correction", "Ballpoint pens, markers, highlighters, and correction tape"),
            ("Filing & Document Storage", "Manila file folders, hanging folders, binders, and tab dividers"),
            ("Desk Accessories & Fasteners", "Staplers, paper clips, binder clips, and tape dispensers"),
            ("Breakroom & Hospitality", "Coffee, cups, napkins, and breakroom paper products"),
        ],
        "locations": [
            ("Main Supply Closet", "Central corporate inventory and office supply storage", True),
            ("Front Reception Desk", "Guest intake, signing counter, and reception supplies", False),
            ("Executive Suite", "Conference room and management office area", False),
        ],
        "items": [
            ("Multi-Purpose 20 lb Copy Paper (Case)", "Bright white letter paper (10 reams / 5000 sheets)", "Paper & Printing Supplies", "case", 8),
            ("Ballpoint Pens Black Medium (Dozen)", "Smooth ink archival ballpoint writing pens", "Writing Instruments & Correction", "pack", 12),
            ("Heavy Duty Metal Stapler", "Full-strip all-metal desktop stapler (25-sheet capacity)", "Desk Accessories & Fasteners", "each", 4),
            ("Manila File Folders Letter (100 Ct)", "Standard 1/3-cut tab document filing folders", "Filing & Document Storage", "box", 6),
        ],
    },
}


# Sample equipment shown only in the demo: (item name, category, how many).
DEMO_EQUIPMENT = {
    "general_business": [
        ("Pallet Jack", "Operations & Logistics", 2),
        ("Cordless Drill Kit", "Facilities & Maintenance", 2),
        ("Office Laptop", "Office Supplies", 1),
    ],
    "grocery_store": [
        ("Handheld Price Scanner", "Store & Packaging Supplies", 2),
        ("Digital Produce Scale", "Produce Department", 2),
        ("Pallet Jack", "Pantry & Dry Goods", 1),
    ],
    "it_equipment": [
        ("Thermal Receipt Printer", "Point of Sale Hardware", 2),
        ("Business Laptop", "Computing & Displays", 2),
        ("24-Port Network Switch", "Networking Infrastructure", 1),
    ],
    "office_supplies": [
        ("Office Laptop", "Desk Accessories & Fasteners", 2),
        ("Laser Printer", "Paper & Printing Supplies", 2),
        ("Conference Room Projector", "Desk Accessories & Fasteners", 1),
    ],
}


def _add_demo_equipment(template_key: str, user):
    """Registers sample equipment in the demo, with a mix of available, in use and damaged."""
    token = set_active_environment("demo")
    try:
        locations = list(Location.objects.order_by("-is_central_stockroom", "name"))
        assets = []
        for name, category_name, how_many in DEMO_EQUIPMENT.get(template_key, []):
            item, _ = InventoryItem.objects.get_or_create(
                name=name,
                defaults={
                    "category": Category.objects.get(name=category_name),
                    "unit_of_measure": "each",
                },
            )
            for _number in range(how_many):
                assets.append(register_equipment(item=item, current_location=locations[0], user=user))

        if assets:
            # Put two into use and report one as damaged, so each status has an example.
            for asset, location in zip(assets[:2], locations[1:] or locations):
                assign_equipment(asset, to_location=location, user=user, reason="Sample assignment")
            report_equipment_damaged(assets[-1], user=user, reason="Sample fault report")
    finally:
        reset_active_environment(token)


def apply_starter_template(template_key: str, using: str = "default"):
    """
    Safely applies a starter template to the Business Database ('default').
    Strict Security Guarantee:
    - Rejects any attempt to apply starter templates to the demonstration database.
    - Prevents destructive wipes; only adds missing categories, locations, and initial catalog items.
    """
    if using != "default":
        raise ValueError("Starter templates may only be applied to the Business Database ('default').")

    if template_key not in STARTER_TEMPLATES:
        raise ValueError(f"Unknown starter template '{template_key}'. Available: {list(STARTER_TEMPLATES.keys())}")

    return _create_from_template(STARTER_TEMPLATES[template_key], using)


def load_demo_template(template_key: str, user):
    """
    Replaces the sample data in the Demonstration Database with a starter template.
    Only ever touches the 'demo' database. Resetting the demo restores the original data.
    """
    if template_key not in STARTER_TEMPLATES:
        raise ValueError(f"Unknown starter template '{template_key}'.")

    with transaction.atomic(using="demo"):
        # Ordered so that protected references are removed first.
        for model in (
            EquipmentHistory, EquipmentAsset, PhysicalCountLine, PhysicalCountSession,
            StockTransaction, StockLevel, InventoryItem, Location, Category,
        ):
            model.objects.using("demo").all().delete()

        counts = _create_from_template(STARTER_TEMPLATES[template_key], "demo")

        # Give the sample items some stock in the main location.
        central = Location.objects.using("demo").filter(is_central_stockroom=True).first()
        if central:
            StockLevel.objects.using("demo").bulk_create(
                StockLevel(item=item, location=central, quantity=item.low_stock_threshold * 2)
                for item in InventoryItem.objects.using("demo").all()
            )
        _add_demo_equipment(template_key, user)
    return counts


def _create_from_template(tpl: dict, using: str):
    """Adds a template's locations, categories and items, skipping any that already exist."""
    created_counts = {"categories": 0, "locations": 0, "items": 0}

    with transaction.atomic(using=using):
        # 1. Locations
        loc_map = {}
        for name, desc, central in tpl["locations"]:
            loc, created = Location.objects.using(using).get_or_create(
                name=name,
                defaults={
                    "description": desc,
                    "is_central_stockroom": central,
                    "is_active": True,
                },
            )
            loc_map[name] = loc
            if created:
                created_counts["locations"] += 1

        # 2. Categories
        cat_map = {}
        for name, desc in tpl["categories"]:
            cat, created = Category.objects.using(using).get_or_create(
                name=name,
                defaults={"description": desc, "is_active": True},
            )
            cat_map[name] = cat
            if created:
                created_counts["categories"] += 1

        # 3. Example catalog items
        for item_data in tpl["items"]:
            name, desc, cat_name, uom, threshold = item_data
            cat = cat_map.get(cat_name) or Category.objects.using(using).filter(name=cat_name).first()
            if cat:
                _, created = InventoryItem.objects.using(using).get_or_create(
                    name=name,
                    defaults={
                        "description": desc,
                        "category": cat,
                        "unit_of_measure": uom,
                        "low_stock_threshold": threshold,
                        "is_active": True,
                    },
                )
                if created:
                    created_counts["items"] += 1

    logger.info(
        f"Applied starter template '{tpl['name']}' to database '{using}': "
        f"{created_counts['categories']} categories, {created_counts['locations']} locations, "
        f"{created_counts['items']} items created."
    )
    return created_counts
