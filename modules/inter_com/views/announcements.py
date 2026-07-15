"""
modules/inter_com/views/announcements.py
Announcement listing and creation (admin only).
"""
from django.shortcuts import render, redirect
from django.contrib import messages

from core.decorators import require_permission
from core.notifications import notify_users
from core.models import User
from modules.inter_com.helpers import send_message, is_admin
from modules.inter_com.models import IcMessage


@require_permission("inter_com", "view")
def announcement_list(request):
    """List all announcements."""
    announcements = (
        IcMessage.objects
        .filter(message_type="announcement", is_deleted=False)
        .select_related("sender")
        .order_by("-created_at")
    )
    return render(request, "modules/inter_com/announcements.html", {
        "announcements": announcements,
    })


@require_permission("inter_com", "admin")
def create_announcement(request):
    """GET/POST: create a new announcement (admin only)."""
    if request.method == "POST":
        content = request.POST.get("content", "").strip()
        if not content:
            messages.warning(request, "Announcement content is required.")
            return redirect("ic_create_announcement")

        send_message(request, content=content, message_type="announcement")
        messages.success(request, "Announcement posted!")
        # Notify all active users about the new announcement
        notify_users(
            User.objects.filter(is_active=True),
            f"📢 New announcement: {content[:100]}",
            module="inter_com",
            verb="announcement.posted",
            link="/m/inter_com/announcements/",
        )
        # Log the action for audit trail
        from core.audit import log_action
        log_action(
            request.user.id,
            request.user.username,
            "inter_com.announcement_posted",
            target="announcement",
            detail=f"Posted announcement: {content[:100]}",
            ip=request.META.get("REMOTE_ADDR"),
        )
        return redirect("ic_announcement_list")

    return render(request, "modules/inter_com/announcement_create.html")
