"""
modules/inter_com/views/inbox.py
Main Inter-Com inbox / dashboard view.
"""
from django.shortcuts import render
from core.decorators import require_permission
from modules.inter_com.helpers import get_recent_conversations, get_unread_count
from modules.inter_com.models import IcChannelMember


@require_permission("inter_com", "view")
def index(request):
    """Show main inbox with recent DMs and channels the user belongs to."""
    user          = request.user
    conversations = get_recent_conversations(user)
    memberships   = (
        IcChannelMember.objects
        .filter(user=user)
        .select_related("channel")
        .order_by("-channel__updated_at")
    )
    channels     = [m.channel for m in memberships]
    unread_total = get_unread_count(user)

    return render(request, "modules/inter_com/inbox.html", {
        "conversations": conversations,
        "channels":      channels,
        "unread_total":  unread_total,
    })
