"""
modules/inter_com/views/direct.py
Direct messaging (1-to-1) views.
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse

from core.decorators import require_permission
from core.models import User
from modules.inter_com.helpers import (
    get_or_create_conversation, send_message,
    mark_messages_read, save_attachment,
)
from modules.inter_com.models import IcMessage, IcReadReceipt


@require_permission("inter_com", "view")
def user_list(request):
    """List all active users available for direct messaging."""
    users = (
        User.objects
        .filter(is_active=True)
        .exclude(id=request.user.id)
        .order_by("username")
    )
    return render(request, "modules/inter_com/users.html", {"users": users})


@require_permission("inter_com", "view")
def chat_with_user(request, user_id):
    """Direct chat view with another user."""
    if user_id == request.user.id:
        messages.warning(request, "Cannot chat with yourself.")
        return redirect("ic_index")

    target_user  = get_object_or_404(User, pk=user_id, is_active=True)
    conversation, _ = get_or_create_conversation(request.user, target_user)

    msgs = (
        IcMessage.objects
        .filter(conversation=conversation, is_deleted=False)
        .select_related("sender")
        .order_by("created_at")
    )
    mark_messages_read(request.user, msgs)

    read_message_ids = set(
        IcReadReceipt.objects
        .filter(user=request.user, message__in=msgs)
        .values_list("message_id", flat=True)
    )

    return render(request, "modules/inter_com/chat.html", {
        "target_user":      target_user,
        "conversation":     conversation,
        "messages":         msgs,
        "read_message_ids": read_message_ids,
    })


@require_permission("inter_com", "create")
def send_direct_message(request, user_id):
    """POST: send a direct message to another user."""
    if request.method != "POST":
        return redirect("ic_chat_with_user", user_id=user_id)

    if user_id == request.user.id:
        return JsonResponse({"error": "Cannot message yourself"}, status=400)

    target_user    = get_object_or_404(User, pk=user_id, is_active=True)
    content        = request.POST.get("content", "").strip()

    if not content:
        messages.warning(request, "Message cannot be empty.")
        return redirect("ic_chat_with_user", user_id=user_id)

    conversation, _ = get_or_create_conversation(request.user, target_user)
    msg = send_message(
        request,
        content=content,
        message_type="direct",
        conversation=conversation,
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

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"success": True, "message_id": msg.id})

    return redirect("ic_chat_with_user", user_id=user_id)
