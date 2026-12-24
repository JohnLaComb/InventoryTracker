import logging
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from .db_router import set_active_environment, reset_active_environment

logger = logging.getLogger(__name__)

DEMO_ROLES = ("viewer", "staff", "administrator")


class EnvironmentRoutingMiddleware:
    """
    Middleware that enforces complete environment isolation between:
    - Demonstration Environment (under /demo/) -> routes to 'demo' database
    - Business Environment (all other paths)   -> routes to 'default' database

    Also provides safe demonstration identity simulation without touching real
    business users, groups, or credentials.
    Automatically ensures redirects generated inside demo mode stay within
    the demonstration sandbox.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        is_demo_path = path == "/demo" or path.startswith("/demo/")

        if is_demo_path:
            token = set_active_environment("demo")
            request.is_demo = True
            request.current_app = "demo"
            
            # Determine simulated demonstration role
            role = request.session.get("demo_role", "administrator")
            if role not in DEMO_ROLES:
                role = "administrator"
                request.session["demo_role"] = role
            request.demo_role = role

            # Retrieve demonstration user from the demo database
            try:
                User = get_user_model()
                username = f"demo_{role}"
                demo_user = User.objects.using("demo").filter(username=username).first()
                if not demo_user:
                    # Auto-provision simulated demo user if missing
                    role_group_name = role.title()
                    group = Group.objects.using("demo").filter(name=role_group_name).first()
                    demo_user = User.objects.db_manager("demo").create_user(
                        username=username,
                        password=None,
                        is_staff=(role == "administrator"),
                    )
                    if group:
                        demo_user.groups.set([group])
                if demo_user:
                    request.user = demo_user
            except Exception as e:
                logger.warning(f"Could not load demo user for role {role}: {e}")
        else:
            token = set_active_environment("default")
            request.is_demo = False
            request.current_app = "inventory"
            request.demo_role = None

        try:
            response = self.get_response(request)

            # Keep demo user inside demonstration sandbox during internal redirects
            if is_demo_path and response.status_code in (301, 302, 303, 307, 308):
                location = response.get("Location")
                if location and location.startswith("/") and not location.startswith("/demo"):
                    if not (location.startswith("/accounts/") or location.startswith("/static/")):
                        response["Location"] = f"/demo{location}" if location != "/" else "/demo/"

            return response
        finally:
            reset_active_environment(token)
