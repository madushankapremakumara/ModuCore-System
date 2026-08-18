"""
modules/inter_com/views/direct.py
Direct messaging (1-to-1) views.
"""
from django.shortcuts import redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse

from core.decorators import require_permission
from core.models import User
from modules.inter_com.helpers import (
    get_or_create_conversation, send_message, save_attachment,
)
from modules.inter_com.views.inbox import render_shell


@require_permission("inter_com", "view")
def user_list(request):
    """Chats tab with no conversation selected."""
    return redirect("ic_chats_page")


@require_permission("inter_com", "view")
def chat_with_user(request, user_id):
    """Chats tab with a direct conversation open."""
    if user_id == request.user.id:
        messages.warning(request, "Cannot chat with yourself.")
        return redirect("ic_chats_page")

    target_user = get_object_or_404(User, pk=user_id, is_active=True)
    get_or_create_conversation(request.user, target_user)

    return render_shell(request, active_tab="chats", selected_user_id=target_user.id, template="modules/inter_com/chats.html")


@require_permission("inter_com", "create")
def send_direct_message(request, user_id):
    """POST: send a direct message to another user. Supports reply to parent message."""
    if request.method != "POST":
        return redirect("ic_chat_with_user", user_id=user_id)

    if user_id == request.user.id:
        return JsonResponse({"error": "Cannot message yourself"}, status=400)

    target_user    = get_object_or_404(User, pk=user_id, is_active=True)
    content        = request.POST.get("content", "").strip()
    parent_id      = request.POST.get("parent_id", "").strip()
    is_xhr         = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if not content:
        if is_xhr:
            return JsonResponse({"error": "Message cannot be empty"}, status=400)
        messages.warning(request, "Message cannot be empty.")
        return redirect("ic_chat_with_user", user_id=user_id)

    conversation, _ = get_or_create_conversation(request.user, target_user)
    
    # Get parent message if replying
    parent_msg = None
    if parent_id:
        from modules.inter_com.models import IcMessage
        parent_msg = get_object_or_404(IcMessage, pk=parent_id)
        # Ensure parent belongs to same conversation
        if parent_msg.conversation_id != conversation.id:
            parent_msg = None
    
    msg = send_message(
        request,
        content=content,
        message_type="direct",
        conversation=conversation,
        parent=parent_msg,
    )

    # Notify recipient about the new direct message
    from core.notifications import notify_user
    notify_user(
        target_user,
        f"💬 New message from {request.user.username}: {content[:50]}",
        module="inter_com",
        verb="message.received",
        link=f"/m/inter_com/chat/{user_id}/",
    )

    # Log the action for audit trail
    from core.audit import log_action
    log_action(
        request.user.id,
        request.user.username,
        "inter_com.message_sent",
        target=f"user:{target_user.id}",
        detail=f"Sent direct message to {target_user.username}: {content[:50]}",
        ip=request.META.get("REMOTE_ADDR"),
    )

    if "attachment" in request.FILES:
        save_attachment(request, request.FILES["attachment"], msg)

    if is_xhr:
        from modules.inter_com.helpers import serialize_messages
        from modules.inter_com.models import IcMessage
        payload = serialize_messages(IcMessage.objects.filter(pk=msg.id), request.user)
        return JsonResponse({
            "success":         True,
            "message_id":      msg.id,
            "message":         payload[0] if payload else None,
            "conversation_id": conversation.id,
        })

    return redirect("ic_chat_with_user", user_id=user_id)
