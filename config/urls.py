from django.contrib import admin
from django.urls import include, path
from inventory import demo_views, tutorial_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("demo/switch-role/", demo_views.demo_switch_role, name="demo_switch_role"),
    path("demo/reset/", demo_views.demo_reset_view, name="demo_reset"),
    path("demo/tutorial/status/", tutorial_views.tutorial_status, name="demo_tutorial_status"),
    path("demo/tutorial/update/", tutorial_views.tutorial_update, name="demo_tutorial_update"),
    path("demo/tutorial/reset/", tutorial_views.tutorial_reset, name="demo_tutorial_reset"),
    path("tutorial/status/", tutorial_views.tutorial_status, name="tutorial_status"),
    path("tutorial/update/", tutorial_views.tutorial_update, name="tutorial_update"),
    path("tutorial/reset/", tutorial_views.tutorial_reset, name="tutorial_reset"),
    path("demo/", include(("inventory.urls", "inventory"), namespace="demo")),
    path("", include(("inventory.urls", "inventory"), namespace="inventory")),
    path("accounts/", include("django.contrib.auth.urls")),
]
