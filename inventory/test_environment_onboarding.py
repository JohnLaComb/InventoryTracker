import json
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, Client

from inventory.models import (
    Category,
    EquipmentAsset,
    InventoryItem,
    Location,
    UserTutorialProgress,
)
from inventory.db_router import (
    set_active_environment,
    reset_active_environment,
    get_active_environment,
    env_atomic,
)
from inventory.starter_templates import STARTER_TEMPLATES
from inventory.tutorial_data import get_tutorial_steps_for_role


class EnvironmentIsolationAndRouterTests(TestCase):
    databases = {"default", "demo"}

    def test_active_environment_contextvar(self):
        self.assertEqual(get_active_environment(), "default")
        token = set_active_environment("demo")
        self.assertEqual(get_active_environment(), "demo")
        reset_active_environment(token)
        self.assertEqual(get_active_environment(), "default")

    def test_env_atomic_uses_active_environment(self):
        @env_atomic
        def perform_atomic_work():
            return get_active_environment()

        token = set_active_environment("demo")
        try:
            used_db = perform_atomic_work()
            self.assertEqual(used_db, "demo")
        finally:
            reset_active_environment(token)

    def test_strict_database_isolation(self):
        """
        Writing to demo database does not alter default database.
        """
        # Create category in default
        Category.objects.using("default").create(name="Default Cat")
        initial_default_cats = Category.objects.using("default").count()
        initial_demo_cats = Category.objects.using("demo").count()

        # Create category in demo
        Category.objects.using("demo").create(name="Demo Only Cat")

        self.assertEqual(Category.objects.using("default").count(), initial_default_cats)
        self.assertEqual(Category.objects.using("demo").count(), initial_demo_cats + 1)
        self.assertFalse(Category.objects.using("default").filter(name="Demo Only Cat").exists())
        self.assertTrue(Category.objects.using("demo").filter(name="Demo Only Cat").exists())


class MiddlewareAndDemoRoleTests(TestCase):
    databases = {"default", "demo"}

    def setUp(self):
        self.client = Client()
        User = get_user_model()
        call_command("setup_roles", database="demo", verbosity=0)
        call_command("setup_roles", database="default", verbosity=0)
        
        # Ensure demo users exist in demo database with their groups in demo
        token = set_active_environment("demo")
        try:
            viewer_group = Group.objects.using("demo").get(name="Viewer")
            staff_group = Group.objects.using("demo").get(name="Staff")
            admin_group = Group.objects.using("demo").get(name="Administrator")

            u_viewer, _ = User.objects.db_manager("demo").get_or_create(username="demo_viewer")
            u_viewer.groups.set([viewer_group])
            u_staff, _ = User.objects.db_manager("demo").get_or_create(username="demo_staff")
            u_staff.groups.set([staff_group])
            u_admin, _ = User.objects.db_manager("demo").get_or_create(username="demo_administrator")
            u_admin.groups.set([admin_group])
        finally:
            reset_active_environment(token)

    def test_demo_path_activates_demo_mode_and_administrator_by_default(self):
        response = self.client.get("/demo/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.wsgi_request.is_demo)
        self.assertEqual(response.wsgi_request.demo_role, "administrator")

    def test_role_switcher_view(self):
        # Switch to staff
        resp = self.client.post("/demo/switch-role/", {"role": "staff", "next": "/demo/"}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.wsgi_request.demo_role, "staff")
        self.assertEqual(resp.wsgi_request.user.username, "demo_staff")

        # Switch to administrator
        resp = self.client.post("/demo/switch-role/", {"role": "administrator", "next": "/demo/"}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.wsgi_request.demo_role, "administrator")
        self.assertEqual(resp.wsgi_request.user.username, "demo_administrator")

        # Switch to invalid role rejects change and preserves current role
        resp = self.client.post("/demo/switch-role/", {"role": "hacker", "next": "/demo/"}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.wsgi_request.demo_role, "administrator")
        self.assertEqual(resp.wsgi_request.user.username, "demo_administrator")

    def test_demo_role_permissions_enforcement(self):
        # Viewer in demo cannot post stock receive
        self.client.post("/demo/switch-role/", {"role": "viewer", "next": "/demo/"}, follow=True)
        recv_resp = self.client.get("/demo/receive/")
        self.assertEqual(recv_resp.status_code, 403)

        # Staff in demo CAN access stock receive
        self.client.post("/demo/switch-role/", {"role": "staff", "next": "/demo/"}, follow=True)
        recv_resp_staff = self.client.get("/demo/receive/")
        self.assertEqual(recv_resp_staff.status_code, 200)

        # Staff in demo CANNOT access user admin
        user_list_resp = self.client.get("/demo/users/")
        self.assertEqual(user_list_resp.status_code, 403)

        # Administrator in demo CAN access user admin
        self.client.post("/demo/switch-role/", {"role": "administrator", "next": "/demo/"}, follow=True)
        admin_user_resp = self.client.get("/demo/users/")
        self.assertEqual(admin_user_resp.status_code, 200)

    def test_demo_redirect_stays_in_demo_and_does_not_kick_to_login(self):
        # Administrator in demo creates a location
        self.client.post("/demo/switch-role/", {"role": "administrator", "next": "/demo/"}, follow=True)
        resp = self.client.post("/demo/locations/add/", {"name": "Demo Staging Lab", "is_central_stockroom": False}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.redirect_chain[-1][0].startswith("/demo/"))
        self.assertTrue(resp.wsgi_request.is_demo)
        # Location was created in demo database, NOT in default database
        self.assertTrue(Location.objects.using("demo").filter(name="Demo Staging Lab").exists())
        self.assertFalse(Location.objects.using("default").filter(name="Demo Staging Lab").exists())

    def test_demo_mode_link_omitted_from_business_side(self):
        User = get_user_model()
        user = User.objects.db_manager("default").create_user("biz_user_1", password="pw")
        self.client.force_login(user)
        resp = self.client.get("/")
        self.assertNotIn(b'title="Open demonstration sandbox">Demo Mode</a>', resp.content)

    def test_change_password_omitted_from_demo_side(self):
        resp = self.client.get("/demo/")
        self.assertNotIn(b"Change Password", resp.content)


class StarterTemplateSafetyTests(TestCase):
    databases = {"default", "demo"}

    def test_starter_template_management_command_rejects_demo(self):
        with self.assertRaises(CommandError):
            call_command("load_starter_template", "it_equipment", "--database", "demo")

    def test_demo_template_replaces_demo_data_only(self):
        call_command("setup_roles", database="demo", verbosity=0)
        Category.objects.using("demo").create(name="Old Demo Category")
        Category.objects.using("default").create(name="Real Business Category")

        response = self.client.post("/demo/starter-templates/", {"template": "it_equipment"})

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/demo"))
        demo_names = set(Category.objects.using("demo").values_list("name", flat=True))
        self.assertNotIn("Old Demo Category", demo_names)
        self.assertIn("Networking Infrastructure", demo_names)
        self.assertEqual(EquipmentAsset.objects.using("demo").count(), 5)
        self.assertEqual(EquipmentAsset.objects.using("default").count(), 0)
        self.assertEqual(
            list(Category.objects.using("default").values_list("name", flat=True)),
            ["Real Business Category"],
        )

    def test_starter_template_applies_cleanly_to_default(self):
        initial_items = InventoryItem.objects.using("default").count()
        call_command("load_starter_template", "office_supplies", "--database", "default")
        self.assertGreater(InventoryItem.objects.using("default").count(), initial_items)
        self.assertTrue(Category.objects.using("default").filter(name="Writing Instruments & Correction").exists())

    def test_all_starter_templates_have_valid_structure(self):
        for tmpl in STARTER_TEMPLATES.values():
            self.assertIn("name", tmpl)
            self.assertIn("description", tmpl)
            self.assertIn("categories", tmpl)
            self.assertIn("locations", tmpl)
            self.assertIn("items", tmpl)


class RoleBasedTutorialTests(TestCase):
    databases = {"default", "demo"}

    def setUp(self):
        self.client = Client()
        call_command("setup_roles", database="default", verbosity=0)
        User = get_user_model()
        self.viewer_user = User.objects.db_manager("default").create_user("tut_viewer", password="pw")
        self.staff_user = User.objects.db_manager("default").create_user("tut_staff", password="pw")
        self.admin_user = User.objects.db_manager("default").create_user("tut_admin", password="pw")

        viewer_grp = Group.objects.using("default").get(name="Viewer")
        staff_grp = Group.objects.using("default").get(name="Staff")
        admin_grp = Group.objects.using("default").get(name="Administrator")

        self.viewer_user.groups.add(viewer_grp)
        self.staff_user.groups.add(staff_grp)
        self.admin_user.groups.add(admin_grp)

    def test_tutorial_step_counts_per_role(self):
        viewer_steps = get_tutorial_steps_for_role("viewer")
        staff_steps = get_tutorial_steps_for_role("staff")
        admin_steps = get_tutorial_steps_for_role("administrator")

        self.assertEqual(len(viewer_steps), 9)
        self.assertEqual(len(staff_steps), 18)
        self.assertEqual(len(admin_steps), 22)

    def test_first_login_and_progression(self):
        self.client.force_login(self.viewer_user)
        resp = self.client.get("/tutorial/status/")
        self.assertEqual(resp.json()["status"], "not_started")
        self.assertEqual(resp.json()["current_step"], 1)

        # Advance to step 3
        resp = self.client.post("/tutorial/update/", data=json.dumps({"action": "step", "step": 3}), content_type="application/json")
        self.assertEqual(resp.json()["status"], "in_progress")
        self.assertEqual(resp.json()["current_step"], 3)

        # Verify DB persistence
        prog = UserTutorialProgress.objects.using("default").get(user=self.viewer_user)
        self.assertEqual(prog.status, UserTutorialProgress.Status.IN_PROGRESS)
        self.assertEqual(prog.current_step, 3)

        # Skip tutorial resets step to 1
        resp = self.client.post("/tutorial/update/", data=json.dumps({"action": "skip", "step": 3}), content_type="application/json")
        self.assertEqual(resp.json()["status"], "skipped")
        prog.refresh_from_db()
        self.assertEqual(prog.status, UserTutorialProgress.Status.SKIPPED)
        self.assertEqual(prog.current_step, 1)

        # Replay tutorial starts at step 1
        resp = self.client.post("/tutorial/reset/")
        self.assertEqual(resp.json()["status"], "in_progress")
        self.assertEqual(resp.json()["current_step"], 1)
        prog.refresh_from_db()
        self.assertEqual(prog.status, UserTutorialProgress.Status.IN_PROGRESS)
        self.assertEqual(prog.current_step, 1)

        # Complete tutorial resets step to 1
        resp = self.client.post("/tutorial/update/", data=json.dumps({"action": "finish", "step": 9}), content_type="application/json")
        self.assertEqual(resp.json()["status"], "completed")
        prog.refresh_from_db()
        self.assertEqual(prog.status, UserTutorialProgress.Status.COMPLETED)
        self.assertEqual(prog.current_step, 1)
        self.assertIsNotNone(prog.completed_at)
