from django.contrib import messages
from django.core.management import call_command
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods
from .middleware import DEMO_ROLES


@require_http_methods(["GET", "POST"])
def demo_switch_role(request):
    """
    Switch active simulated demonstration role (Viewer, Staff, Administrator).
    This only affects request.session['demo_role'] and has zero effect on
    real business accounts or permissions.
    """
    if request.method == "POST":
        target_role = request.POST.get("role", "").lower().strip()
    else:
        target_role = request.GET.get("role", "").lower().strip()

    if target_role in DEMO_ROLES:
        request.session["demo_role"] = target_role
        request.session["demo_tutorial_step"] = 1
        request.session["demo_tutorial_status"] = "not_started"
        messages.info(
            request,
            f"Switched demonstration role to {target_role.title()}. Interface permissions updated.",
        )
    else:
        messages.warning(request, f"Invalid demonstration role '{target_role}'.")

    next_url = request.POST.get("next") or request.GET.get("next") or request.META.get("HTTP_REFERER")
    if next_url and next_url.startswith("/demo"):
        return redirect(next_url)
    return redirect("demo:dashboard")


@require_http_methods(["GET", "POST"])
def demo_reset_view(request):
    """
    Confirms and executes demonstration database restoration to its baseline state.
    Completely isolated: never touches or reads the business database.
    """
    if request.method == "POST":
        try:
            call_command("reset_demo_data")
            request.session["demo_role"] = "administrator"
            request.session["demo_tutorial_step"] = 1
            request.session["demo_tutorial_status"] = "not_started"
            messages.success(
                request,
                "Demonstration environment has been cleanly reset to its original baseline dataset.",
            )
        except Exception as e:
            messages.error(request, f"Error resetting demonstration data: {e}")
        return redirect("demo:dashboard")

    return render(request, "inventory/demo_reset_confirm.html")
