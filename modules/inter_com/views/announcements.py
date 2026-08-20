"""
modules/inter_com/views/announcements.py
Announcement listing and creation (admin only).
"""
from django.shortcuts import redirect
from django.contrib import messages
from django.urls import reverse

from core.decorators import require_permission
from core.notifications import notify_users
from core.models import User
from modules.inter_com.helpers import send_message
from modules.inter_com.views.inbox import render_shell


@require_permission("inter_com", "view")
def announcement_list(request):
    """Overview tab with the announcements feed expanded."""
    return render_shell(request, active_tab="overview", open_modal=request.GET.get("new", ""))


@require_permission("inter_com", "admin")
def create_announcement(request):
    """POST: post a new announcement. GET opens the shell's announcement modal."""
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

    # GET — open the shell on the Overview tab with the announcement modal showing.
    return redirect(f"{reverse('ic_announcement_list')}?new=announcement")
