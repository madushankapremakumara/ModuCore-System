"""
modules/inter_com/views/inbox.py
Entry point for the Inter-Com chat shell.
"""
from django.shortcuts import render
from core.decorators import require_permission
from modules.inter_com.helpers import shell_bootstrap


@require_permission("inter_com", "view")
def index(request):
    """Overview tab — latest activity across chats and channels."""
    return render_shell(request, active_tab="overview")


@require_permission("inter_com", "view")
def chats_page(request):
    """Dedicated Chats page."""
    return render_shell(request, active_tab="chats", template="modules/inter_com/chats.html")


@require_permission("inter_com", "view")
def channels_page(request):
    """Dedicated Channels page."""
    return render_shell(request, active_tab="channels", template="modules/inter_com/channels.html")


def render_shell(request, active_tab="overview", selected_user_id=None,
                 selected_channel_id=None, open_modal="", template="modules/inter_com/app.html"):
    """
    Render the single chat shell.

    Every Inter-Com page routes through here with a different active tab and
    selection, so existing URLs keep working and each one lands on the right tab.
    """
    bootstrap = shell_bootstrap(
        request,
        active_tab=active_tab,
        selected_user_id=selected_user_id,
        selected_channel_id=selected_channel_id,
    )
    return render(request, template, {
        "bootstrap":  bootstrap,
        "active_tab": active_tab,
        "open_modal": open_modal or request.GET.get("new", ""),
        "can_create": bootstrap["perms"]["create"],
        "can_admin":  bootstrap["perms"]["admin"],
    })
