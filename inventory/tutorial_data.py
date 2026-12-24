"""
Role-based Onboarding Tutorial Step Definitions
Provides structured, readable, and accessible walkthrough content for:
- Viewer (9 steps)
- Staff (18 steps)
- Administrator (22 steps)
"""

VIEWER_STEPS = [
    {
        "step": 1,
        "title": "Welcome to Inventory Tracker",
        "badge": "Overview",
        "highlight": ".site-header",
        "description": "Welcome to the inventory tracking system. As a Viewer, you have full visibility to inspect stock levels, search items, view locations, and review transaction history across the organization without modifying records.",
        "tip": "You can revisit this walkthrough at any time by selecting 'Help & Tutorial' in your account menu.",
    },
    {
        "step": 2,
        "title": "Operations Dashboard",
        "badge": "Dashboard",
        "highlight": ".dashboard-cards",
        "description": "The dashboard provides an instant summary of overall inventory health. Monitor total items tracked, items requiring replenishment, central storage levels, and active audit progress banners.",
        "tip": "Click on the 'Low Stock Alerts' card on the dashboard to immediately filter items below their minimum threshold.",
    },
    {
        "step": 3,
        "title": "Browsing Inventory",
        "badge": "Catalog",
        "highlight": '[aria-controls="nav-sub-inventory"]',
        "description": "Navigate to Inventory > All Items to browse the full product catalog. The table displays current quantities across facilities, measurement units, and low-stock indicators.",
        "tip": "Use the column headers to sort by item name, category, or available quantity.",
    },
    {
        "step": 4,
        "title": "Search & Category Filters",
        "badge": "Navigation",
        "highlight": ".filters",
        "description": "Quickly locate specific items using the search bar or filter by category and location. You can isolate active low-stock deficits with a single click.",
        "tip": "Combine category filters with the 'Low stock only' checkbox to focus on replenishment priorities.",
    },
    {
        "step": 5,
        "title": "Item Details & Locations",
        "badge": "Details",
        "highlight": ".page-container",
        "description": "Click any item name to view its detailed specifications, unit of measure, low-stock threshold, and exact breakdown of quantities stored at each facility location.",
        "tip": "The item detail page also lists the recent transaction history specifically for that product.",
    },
    {
        "step": 6,
        "title": "Facility Locations",
        "badge": "Locations",
        "highlight": '[aria-controls="nav-sub-inventory"]',
        "description": "Under Inventory > Locations, review all active warehouse facilities, storage closets, retail counters, and department rooms. Click any location to see its complete stock list.",
        "tip": "Central stockrooms are highlighted with a dedicated badge indicating primary distribution hubs.",
    },
    {
        "step": 7,
        "title": "Equipment Registry",
        "badge": "Equipment",
        "highlight": '[aria-controls="nav-sub-equipment"]',
        "description": "Under the Equipment menu, inspect individually tracked physical assets (such as barcode scanners, receipt printers, and monitors). Review asset tags, serial numbers, conditions, and current assignments.",
        "tip": "Equipment assets are tracked individually with sequential tags (e.g., EQ-00001) separate from bulk stock.",
    },
    {
        "step": 8,
        "title": "Transaction History & Audit Trails",
        "badge": "Audit Log",
        "highlight": '[aria-controls="nav-sub-operations"]',
        "description": "Review the permanent audit trail under Operations > Transaction History. Every incoming receipt, issue, transfer, return, and count adjustment is recorded with user identity, timestamp, and reason.",
        "tip": "Transaction history is immutable and provides complete transparency for financial and inventory auditing.",
    },
    {
        "step": 9,
        "title": "Tutorial Complete!",
        "badge": "Finished",
        "highlight": ".site-header",
        "description": "You are ready to begin exploring the system. Use the top navigation bar to navigate between sections, and toggle Light/Dark mode via the header button to match your preference.",
        "tip": "Need a refresher later? Click 'Help & Tutorial' in your account menu at any time.",
    },
]

STAFF_OPERATIONAL_STEPS = [
    {
        "step": 10,
        "title": "Receiving Inbound Stock",
        "badge": "Stock Operations",
        "highlight": '[aria-controls="nav-sub-operations"]',
        "description": "When vendor shipments or purchase orders arrive, use Operations > Receive Stock. Select the destination location, enter the verified quantity, and provide a clear operational reason.",
        "tip": "Always verify packing slip quantities before submitting an inbound receiving transaction.",
    },
    {
        "step": 11,
        "title": "Issuing Stock for Operations",
        "badge": "Stock Operations",
        "highlight": '[aria-controls="nav-sub-operations"]',
        "description": "When supplies or consumables leave storage for daily operations, customer use, or department work, record an Issue Stock movement to decrement the location's stock level.",
        "tip": "Stock cannot be issued below zero; the system will prevent negative inventory.",
    },
    {
        "step": 12,
        "title": "Transferring Between Locations",
        "badge": "Stock Operations",
        "highlight": '[aria-controls="nav-sub-operations"]',
        "description": "Use Transfer Stock when relocating inventory from central warehouse storage to a retail counter, kitchen, or branch closet. Both source and destination quantities update atomically.",
        "tip": "Transfers create a linked audit pair ensuring no stock is lost in transit.",
    },
    {
        "step": 13,
        "title": "Processing Stock Returns",
        "badge": "Stock Operations",
        "highlight": '[aria-controls="nav-sub-operations"]',
        "description": "If previously issued supplies or unused materials are returned to storage, use Return Stock to return the units into inventory and maintain accurate usage tracking.",
        "tip": "Always record the department or reason for the return in the required explanation field.",
    },
    {
        "step": 14,
        "title": "Authorized Stock Corrections",
        "badge": "Stock Operations",
        "highlight": '[aria-controls="nav-sub-operations"]',
        "description": "Stock Corrections should only be used to correct a verified discrepancy (such as damaged goods or broken items). It is an audit adjustment, never a substitute for normal receipts or issues.",
        "tip": "Corrections require specifying direction ('IN' for surplus, 'OUT' for shrinkage) and a detailed audit reason.",
    },
    {
        "step": 15,
        "title": "Physical Inventory Counts",
        "badge": "Audits",
        "highlight": '[aria-controls="nav-sub-operations"]',
        "description": "Under Operations > Physical Counts, initiate a count session for a location. Staff record physically counted quantities. The system compares counts against snapshot levels and flags discrepancies for review.",
        "tip": "If live stock moves while a count is pending, the system provides a live movement warning to administrators.",
    },
    {
        "step": 16,
        "title": "Deploying & Assigning Equipment",
        "badge": "Equipment",
        "highlight": '[aria-controls="nav-sub-equipment"]',
        "description": "Under Equipment, staff can deploy available devices by assigning them to specific workstations, retail counters, or custodians. The asset status transitions from Available to Assigned.",
        "tip": "Always verify the device's physical asset tag before assigning it to a new location.",
    },
    {
        "step": 17,
        "title": "Equipment Transfers & Returns",
        "badge": "Equipment",
        "highlight": '[aria-controls="nav-sub-equipment"]',
        "description": "When equipment needs to be moved between stations or returned to IT storage, use the Transfer Equipment or Return to Storage actions on the asset detail page.",
        "tip": "Returning an asset to storage automatically sets its status back to Available.",
    },
    {
        "step": 18,
        "title": "Maintenance, Damage & Swaps",
        "badge": "Equipment",
        "highlight": '[aria-controls="nav-sub-equipment"]',
        "description": "If a device malfunctions, staff can Report Fault / Damage, transitioning it to In Maintenance. Staff can also record operational notes or swap damaged equipment with an available replacement.",
        "tip": "When swapping equipment, the damaged unit moves to maintenance while the replacement is assigned atomically.",
    },
]

ADMIN_MANAGEMENT_STEPS = [
    {
        "step": 19,
        "title": "Catalog & Item Administration",
        "badge": "Administration",
        "highlight": '[aria-controls="nav-sub-inventory"]',
        "description": "Administrators can create new inventory products, configure units of measure, set low-stock thresholds, edit specifications, and safely deactivate discontinued items.",
        "tip": "Deactivating items preserves all historical transactions while hiding discontinued products from daily operations.",
    },
    {
        "step": 20,
        "title": "Category & Location Management",
        "badge": "Administration",
        "highlight": '[aria-controls="nav-sub-inventory"]',
        "description": "Create and organize business departments, product categories, and physical facilities. Designate central distribution stockrooms to guide replenishment flows.",
        "tip": "Use the Business Setup & Templates page under the Administration menu to quickly initialize new departments.",
    },
    {
        "step": 21,
        "title": "Equipment Analytics & Governance",
        "badge": "Administration",
        "highlight": '[aria-controls="nav-sub-equipment"]',
        "description": "Access the Equipment Analytics dashboard to monitor asset distribution, operational availability rates, warranty expirations, and repair histories. Decommission retired assets safely.",
        "tip": "Export equipment CSV reports for corporate insurance and financial asset audits.",
    },
    {
        "step": 22,
        "title": "User Accounts & Role Permissions",
        "badge": "Administration",
        "highlight": '[aria-controls="nav-sub-admin"]',
        "description": "Under Administration > User Management, create employee user accounts and assign application roles: Viewer (read-only), Staff (operational transactions), or Administrator (full management).",
        "tip": "Always follow the principle of least privilege: assign Staff role to warehouse operators and Viewer role to auditors.",
    },
]


def get_tutorial_steps_for_role(role_name: str):
    """
    Returns the complete list of tutorial steps tailored for the user's role:
    - Viewer: 9 steps (Steps 1-9)
    - Staff: 18 steps (Steps 1-9 + Steps 10-18)
    - Administrator: 22 steps (Steps 1-18 + Steps 19-22)
    """
    norm_role = (role_name or "viewer").lower().strip()
    if norm_role == "administrator" or norm_role == "admin":
        # Full Administrator Walkthrough
        steps = list(VIEWER_STEPS[:-1]) + list(STAFF_OPERATIONAL_STEPS) + list(ADMIN_MANAGEMENT_STEPS)
        # Re-number and append conclusion
        final_steps = []
        for idx, s in enumerate(steps, 1):
            s_copy = dict(s)
            s_copy["step"] = idx
            s_copy["total_steps"] = len(steps) + 1
            final_steps.append(s_copy)
        final_steps.append({
            "step": len(final_steps) + 1,
            "total_steps": len(final_steps) + 1,
            "title": "Administrator Onboarding Complete!",
            "badge": "Finished",
            "highlight": ".site-header",
            "description": "You are fully equipped to manage inventory, oversee stock movements, configure facilities, and administer user accounts. Replay this walkthrough anytime via the user menu.",
            "tip": "Visit the Business Setup & Templates page if you want to quickly add pre-built industry categories.",
        })
        return final_steps

    elif norm_role == "staff":
        # Staff Walkthrough
        steps = list(VIEWER_STEPS[:-1]) + list(STAFF_OPERATIONAL_STEPS)
        final_steps = []
        for idx, s in enumerate(steps, 1):
            s_copy = dict(s)
            s_copy["step"] = idx
            s_copy["total_steps"] = len(steps) + 1
            final_steps.append(s_copy)
        final_steps.append({
            "step": len(final_steps) + 1,
            "total_steps": len(final_steps) + 1,
            "title": "Staff Onboarding Complete!",
            "badge": "Finished",
            "highlight": ".site-header",
            "description": "You are trained on all inventory operations, stock transfers, physical counting, and equipment assignments. Have a great shift!",
            "tip": "Remember to provide clear operational reasons for every stock receipt, issue, or transfer.",
        })
        return final_steps

    else:
        # Viewer Walkthrough
        final_steps = []
        for s in VIEWER_STEPS:
            s_copy = dict(s)
            s_copy["total_steps"] = len(VIEWER_STEPS)
            final_steps.append(s_copy)
        return final_steps
