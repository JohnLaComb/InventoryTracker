# Inventory Tracker

A web app for keeping track of supplies and equipment: what you have, where it is, and who changed it.

## Why This Project Exists

Spreadsheets can tell you how many of something you should have, but not who moved it, why, or whether the shelf actually matches. Inventory Tracker records every stock movement with a user and a reason, tracks quantities by location, and lets you check them against physical counts. It works for offices, grocery stores, IT departments and similar operations.

## What It Does

- **Stock movements** (`inventory/services.py`): Receive, issue, transfer, return and correct stock. Every movement needs a reason and is saved to the transaction history. Issuing, transferring and returning can take stock below zero, so what actually left the shelf gets recorded; a physical count corrects it.
- **Locations and low stock** (`inventory/views.py`): See quantities per location and get a dashboard view of items at or below their low-stock threshold.
- **Physical counts** (`inventory/services.py`): Count a location, submit the results, and have an administrator approve them. Approval adjusts stock to match what was counted.
- **Equipment tracking** (`inventory/services.py`): Give individual assets a tag, then assign, transfer, repair, replace or retire them, with a history for each one.
- **Roles** (`inventory/management/commands/setup_roles.py`): Viewers can look, Staff can move stock and handle equipment, and Administrators also manage items, locations, users and count approvals.
- **CSV tools** (`inventory/views.py`): Import inventory from a CSV file, and export inventory, history and equipment.
- **Starter templates** (`inventory/starter_templates.py`): Set up categories, locations and sample items for a general business, grocery store, IT department or office, or start empty.
- **Demo mode** (`inventory/demo_views.py`): Try each role at `/demo/` with sample data in a separate database, so your real inventory is never touched.

## Requirements

- Python 3.12 or newer
- asgiref 3.12.1
- Django 6.1.2
- sqlparse 0.6.0
- tzdata 2026.5

## Getting Started

Commands are for Windows PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install asgiref==3.12.1 Django==6.1.2 sqlparse==0.6.0 tzdata==2026.5
python manage.py migrate
python manage.py setup_roles
python manage.py createsuperuser
python manage.py runserver
```

Then open http://127.0.0.1:8000/ and log in.

To use the demo, run these once:

```powershell
python manage.py migrate --database=demo
python manage.py load_demo_data
```

Run the tests with `python manage.py test`.

## Static Demo

The `docs/` folder is a read-only copy of the demo for GitHub Pages. To rebuild it after changing the app:

```powershell
python manage.py build_static_demo --output docs
```

## Limitations

- **Set up for local use:** debug mode is on, so turn it off in `config/settings.py` before hosting it.
- **Email:** password reset emails are printed to the terminal instead of being sent.
- **Database:** it uses SQLite, which suits a small team better than heavy simultaneous use.

## Built With

Python, Django, SQLite, and plain HTML, CSS and JavaScript.
