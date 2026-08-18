"""
modules/inter_com/views/message_mgmt.py
Message management (edit, delete, mark-read) and JSON API endpoints.
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse

from core.decorators import require_permission
from core.audit import log_action
from modules.inter_com.helpers import mark_as_read, get_unread_count, get_recent_conversations
from modules.inter_com.models import IcMessage, IcConversation
from core.models import User


# ─── Mark read ────────────────────────────────────────────────────────────────

@require_permission("inter_com", "view")
def mark_message_read(request, message_id):
    """POST: mark a single message as read."""
    if request.method == "POST":
        msg = get_object_or_404(IcMessage, pk=message_id)
        mark_as_read(request.user, msg)
        return JsonResponse({"success": True})
    return JsonResponse({"error": "Method not allowed"}, status=405)


# ─── Edit message ─────────────────────────────────────────────────────────────

@require_permission("inter_com", "edit")
def edit_message(request, message_id):
    """GET/POST: edit own message."""
    msg = get_object_or_404(IcMessage, pk=message_id)

    if msg.sender_id != request.user.id:
        messages.error(request, "Cannot edit another user's message.")
        return redirect("ic_index")

    if request.method == "POST":
        content = request.POST.get("content", "").strip()
        if not content:
            messages.warning(request, "Message cannot be empty.")
        else:
            old_content = msg.content
            msg.content   = content
            msg.is_edited = True
            msg.save(update_fields=["content", "is_edited", "updated_at"])
            messages.success(request, "Message updated!")
            # Log the action for audit trail
            log_action(
                request.user.id,
                request.user.username,
                "inter_com.message_edited",
                target=f"message:{msg.id}",
                detail=f"Edited message {msg.id}: '{old_content[:30]}...' -> '{content[:30]}...'",
                ip=request.META.get("REMOTE_ADDR"),
            )

        # Redirect back to conversation / channel
        return _redirect_from_message(msg, request.user)

    return render(request, "modules/inter_com/message_edit.html", {"message": msg})


# ─── Delete message ───────────────────────────────────────────────────────────

@require_permission("inter_com", "delete")
def delete_message(request, message_id):
    """POST: soft-delete a message."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    msg  = get_object_or_404(IcMessage, pk=message_id)
    user = request.user

    is_admin = ("admin" in (user.role_name or "").lower())
    if msg.sender_id != user.id and not is_admin:
        return JsonResponse({"error": "Cannot delete another user's message"}, status=403)

    old_content = msg.content
    msg.is_deleted = True
    msg.content    = "[Deleted]"
    msg.save(update_fields=["is_deleted", "content", "updated_at"])

    # Log the action for audit trail
    log_action(
        request.user.id,
        request.user.username,
        "inter_com.message_deleted",
        target=f"message:{msg.id}",
        detail=f"Deleted message {msg.id}: '{old_content[:50]}...'",
        ip=request.META.get("REMOTE_ADDR"),
    )

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"success": True})

    messages.info(request, "Message deleted.")
    return _redirect_from_message(msg, request.user)


def _redirect_from_message(msg, user):
    """Return an appropriate redirect after message edit/delete."""
    from django.shortcuts import redirect

    if msg.message_type == "direct" and msg.conversation_id:
        try:
            conv  = IcConversation.objects.get(pk=msg.conversation_id)
            other = conv.participant_2 if conv.participant_1_id == user.id else conv.participant_1
            return redirect("ic_chat_with_user", user_id=other.id)
        except IcConversation.DoesNotExist:
            pass
    elif msg.message_type == "channel" and msg.channel_id:
        return redirect("ic_view_channel", channel_id=msg.channel_id)

    return redirect("ic_index")


# ─── JSON API endpoints ───────────────────────────────────────────────────────

@require_permission("inter_com", "view")
def api_unread_count(request):
    """GET /api/unread-count/ — returns unread count for current user."""
    return JsonResponse({"count": get_unread_count(request.user)})


@require_permission("inter_com", "view")
def api_conversations(request):
    """GET /api/conversations/ — recent DM conversations."""
    limit = int(request.GET.get("limit", 20))
    convs = get_recent_conversations(request.user, limit=limit)
    data  = [
        {
            "id":           c["conv"].id,
            "other_user":   {"id": c["other_user"].id, "username": c["other_user"].username},
            "unread_count": c["unread_count"],
            "last_message": c["last_message"].content[:60] if c["last_message"] else None,
        }
        for c in convs
    ]
    return JsonResponse({"conversations": data})


@require_permission("inter_com", "view")
def api_messages(request, conversation_id):
    """GET /api/messages/<id>/ — messages in a direct conversation."""
    from modules.inter_com.models import IcConversation
    conv = get_object_or_404(IcConversation, pk=conversation_id)
    limit = int(request.GET.get("limit", 50))

    msgs = (
        IcMessage.objects
        .filter(conversation=conv, is_deleted=False)
        .select_related("sender")
        .order_by("created_at")
    )[:limit]

    from modules.inter_com.models import IcReadReceipt
    read_ids = set(
        IcReadReceipt.objects.filter(user=request.user, message__in=msgs)
        .values_list("message_id", flat=True)
    )
    data = [
        {
            "id":          m.id,
            "sender_id":   m.sender_id,
            "sender_name": m.sender.username,
            "content":     m.content,
            "is_edited":   m.is_edited,
            "is_read":     m.id in read_ids,
            "created_at":  m.created_at.strftime("%Y-%m-%d %H:%M"),
        }
        for m in msgs
    ]
    return JsonResponse({"messages": data})


@require_permission("inter_com", "view")
def api_search_users(request):
    """GET /api/users/search/?q=<query> — search users by username."""
    q = request.GET.get("q", "").strip()
    if not q:
        return JsonResponse({"users": []})

    users = (
        User.objects
        .filter(username__icontains=q, is_active=True)
        .exclude(id=request.user.id)
        .values("id", "username", "email")[:10]
    )
    return JsonResponse({"users": list(users)})
