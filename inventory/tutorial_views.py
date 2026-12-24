import json
from django.http import JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .models import UserTutorialProgress
from .tutorial_data import get_tutorial_steps_for_role


def _get_user_role_name(user, is_demo=False, demo_role=None):
    if is_demo:
        return (demo_role or "viewer").lower()

    if not user.is_authenticated:
        return "viewer"
    if user.is_superuser or user.groups.filter(name="Administrator").exists():
        return "administrator"
    if user.groups.filter(name="Staff").exists():
        return "staff"
    return "viewer"


@require_GET
def tutorial_status(request):
    """
    Returns the current tutorial status, active step, and step content tailored
    for the user's role. Separate handling for demonstration and business users.
    """
    is_demo = getattr(request, "is_demo", False)
    demo_role = getattr(request, "demo_role", "viewer")
    role = _get_user_role_name(request.user, is_demo=is_demo, demo_role=demo_role)
    steps = get_tutorial_steps_for_role(role)

    if is_demo:
        status = request.session.get("demo_tutorial_status", "not_started")
        current_step = request.session.get("demo_tutorial_step", 1)
        return JsonResponse({
            "is_demo": True,
            "role": role,
            "status": status,
            "current_step": current_step,
            "total_steps": len(steps),
            "steps": steps,
        })

    if not request.user.is_authenticated:
        return JsonResponse({"status": "unauthenticated", "steps": []})

    progress, _ = UserTutorialProgress.objects.using("default").get_or_create(
        user=request.user,
        defaults={"status": UserTutorialProgress.Status.NOT_STARTED, "current_step": 1},
    )

    return JsonResponse({
        "is_demo": False,
        "role": role,
        "status": progress.status,
        "current_step": progress.current_step,
        "total_steps": len(steps),
        "steps": steps,
    })


@require_POST
def tutorial_update(request):
    """
    Persists tutorial progress (advancing steps, skipping, or completing).
    When skipping or finishing, step is reset to 1 for clean future re-runs.
    """
    try:
        data = json.loads(request.body.decode("utf-8"))
    except Exception:
        data = request.POST

    action = data.get("action", "").lower().strip()
    step = int(data.get("step", 1))

    is_demo = getattr(request, "is_demo", False)

    if is_demo:
        if action == "skip":
            request.session["demo_tutorial_status"] = "skipped"
            request.session["demo_tutorial_step"] = 1
        elif action in ("finish", "complete"):
            request.session["demo_tutorial_status"] = "completed"
            request.session["demo_tutorial_step"] = 1
        elif action == "step":
            request.session["demo_tutorial_status"] = "in_progress"
            request.session["demo_tutorial_step"] = step
        return JsonResponse({"success": True, "status": request.session.get("demo_tutorial_status")})

    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required"}, status=401)

    progress, _ = UserTutorialProgress.objects.using("default").get_or_create(
        user=request.user,
        defaults={"status": UserTutorialProgress.Status.NOT_STARTED, "current_step": 1},
    )

    if action == "skip":
        progress.status = UserTutorialProgress.Status.SKIPPED
        progress.current_step = 1
        progress.save(using="default")
    elif action in ("finish", "complete"):
        progress.status = UserTutorialProgress.Status.COMPLETED
        progress.current_step = 1
        progress.completed_at = timezone.now()
        progress.save(using="default")
    elif action == "step":
        progress.status = UserTutorialProgress.Status.IN_PROGRESS
        progress.current_step = step
        progress.save(using="default")

    return JsonResponse({"success": True, "status": progress.status, "current_step": progress.current_step})


@require_POST
def tutorial_reset(request):
    """
    Replay functionality: Resets the user's tutorial state so they can
    walk through the onboarding guide again at any time starting from Step 1.
    """
    is_demo = getattr(request, "is_demo", False)

    if is_demo:
        request.session["demo_tutorial_status"] = "in_progress"
        request.session["demo_tutorial_step"] = 1
    elif request.user.is_authenticated:
        progress, _ = UserTutorialProgress.objects.using("default").get_or_create(
            user=request.user,
            defaults={"status": UserTutorialProgress.Status.NOT_STARTED},
        )
        progress.status = UserTutorialProgress.Status.IN_PROGRESS
        progress.current_step = 1
        progress.save(using="default")

    next_url = request.POST.get("next") or request.META.get("HTTP_REFERER")
    if next_url:
        return redirect(next_url)
    return JsonResponse({"success": True, "status": "in_progress", "current_step": 1})
