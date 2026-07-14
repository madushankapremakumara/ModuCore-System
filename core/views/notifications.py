"""
core/views/notifications.py — AJAX endpoints backing the floating notification button.
"""
from django.http import JsonResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_POST

from core.decorators import login_required
from core.notifications import (
    recent_for_user, unread_count, mark_read, mark_all_read,
)


def _serialize(n):
    return {
        "id":          n.id,
        "module":      n.module_slug,
        "verb":        n.verb,
        "message":     n.message,
        "link":        n.link,
        "level":       n.level,
        "is_read":     n.is_read,
        "created_at":  n.created_at.strftime("%Y-%m-%d %H:%M"),
    }


@login_required
def feed(request):
    """JSON feed of recent notifications + unread count, polled by the floating button."""
    notifications = recent_for_user(request.user, limit=20)
    return JsonResponse({
        "unread_count": unread_count(request.user),
        "notifications": [_serialize(n) for n in notifications],
    })


@login_required
@require_POST
def mark_one_read(request, notification_id):
    ok = mark_read(request.user, notification_id)
    return JsonResponse({"ok": ok, "unread_count": unread_count(request.user)})


@login_required
@require_POST
def mark_all(request):
    count = mark_all_read(request.user)
    return JsonResponse({"ok": True, "marked": count, "unread_count": 0})


@login_required
def go(request, notification_id):
    """Mark a notification read then redirect to its link (used for non-JS fallback)."""
    mark_read(request.user, notification_id)
    from core.models import Notification
    try:
        n = Notification.objects.get(pk=notification_id, user=request.user)
        target = n.link or "/"
    except Notification.DoesNotExist:
        target = "/"
    return redirect(target)
