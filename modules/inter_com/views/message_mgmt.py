"""
modules/inter_com/views/message_mgmt.py
Message management (edit, delete, mark-read) and JSON API endpoints.
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse

from core.decorators import require_permission
from core.audit import log_action
from modules.inter_com.helpers import (
    mark_as_read, mark_messages_read, get_unread_count, get_recent_conversations,
    serialize_messages, shell_bootstrap, get_or_create_conversation, send_message,
)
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


# ─── Forward message ──────────────────────────────────────────────────────────

@require_permission("inter_com", "create")
def forward_message(request, message_id):
    """POST: forward a message to another user or channel."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    
    from modules.inter_com.models import IcMessage, IcChannel, IcChannelMember
    
    original_msg = get_object_or_404(IcMessage, pk=message_id)
    target_type = request.POST.get("target_type", "").strip()  # 'user' or 'channel'
    target_id = request.POST.get("target_id", "").strip()
    forward_text = request.POST.get("forward_text", "").strip()
    
    if not target_id:
        return JsonResponse({"error": "Target is required"}, status=400)
    
    # Verify access to original message
    user = request.user
    can_access = False
    
    if original_msg.message_type == "direct" and original_msg.conversation_id:
        conv = original_msg.conversation
        can_access = user.id in (conv.participant_1_id, conv.participant_2_id)
    elif original_msg.message_type == "channel" and original_msg.channel_id:
        channel = original_msg.channel
        if channel.channel_type == "public":
            can_access = True
        else:
            can_access = IcChannelMember.objects.filter(channel=channel, user=user).exists()
    elif original_msg.message_type == "announcement":
        can_access = True
    
    if not can_access:
        return JsonResponse({"error": "Access denied"}, status=403)
    
    # Prepare forwarded content
    forwarded_content = ""
    if forward_text:
        forwarded_content += forward_text + "\n\n"
    forwarded_content += f"━━━ Forwarded Message ━━━\n"
    forwarded_content += f"From: {original_msg.sender.username}\n"
    if original_msg.content and not original_msg.is_deleted:
        forwarded_content += f"\n{original_msg.content}"
    
    # Send to target
    new_msg = None
    if target_type == "user":
        target_user = get_object_or_404(User, pk=target_id, is_active=True)
        if target_user.id == user.id:
            return JsonResponse({"error": "Cannot forward to yourself"}, status=400)
        
        conversation, _ = get_or_create_conversation(user, target_user)
        new_msg = send_message(
            request,
            content=forwarded_content,
            message_type="direct",
            conversation=conversation,
        )
        
        # Copy attachments
        for att in original_msg.attachments.all():
            _copy_attachment(att, new_msg)
        
        # Notify recipient
        from core.notifications import notify_user
        notify_user(
            target_user,
            f"📩 Forwarded message from {user.username}",
            module="inter_com",
            verb="message.forwarded",
            link=f"/m/inter_com/chat/{target_user.id}/",
        )
        
    elif target_type == "channel":
        channel = get_object_or_404(IcChannel, pk=target_id)
        
        # Check membership for private/restricted channels
        if channel.channel_type in ("private", "restricted"):
            if not IcChannelMember.objects.filter(channel=channel, user=user).exists():
                return JsonResponse({"error": "Access denied"}, status=403)
        
        new_msg = send_message(
            request,
            content=forwarded_content,
            message_type="channel",
            channel=channel,
        )
        
        # Copy attachments
        for att in original_msg.attachments.all():
            _copy_attachment(att, new_msg)
    
    else:
        return JsonResponse({"error": "Invalid target type"}, status=400)
    
    # Log the action
    log_action(
        user.id,
        user.username,
        "inter_com.message_forwarded",
        target=f"message:{message_id}",
        detail=f"Forwarded message {message_id} to {target_type} {target_id}",
        ip=request.META.get("REMOTE_ADDR"),
    )
    
    return JsonResponse({
        "success": True,
        "new_message_id": new_msg.id if new_msg else None,
    })


def _copy_attachment(original_att, new_message):
    """Copy an attachment to a new message."""
    import os
    import shutil
    from django.conf import settings
    from django.utils import timezone
    from modules.inter_com.models import IcAttachment
    
    # Copy file on disk
    original_path = os.path.join(settings.BASE_DIR, ATTACHMENT_SUBDIR, original_att.filename)
    timestamp = timezone.now().strftime("%Y%m%d_%H%M%S")
    parts = original_att.original_name.rsplit(".", 1)
    new_filename = f"{parts[0]}_fwd_{timestamp}.{parts[1]}" if len(parts) > 1 else f"{parts[0]}_fwd_{timestamp}"
    new_path = os.path.join(settings.BASE_DIR, ATTACHMENT_SUBDIR, new_filename)
    
    shutil.copy2(original_path, new_path)
    
    # Create new attachment record
    IcAttachment.objects.create(
        message=new_message,
        filename=new_filename,
        original_name=original_att.original_name,
        file_size=original_att.file_size,
        mime_type=original_att.mime_type,
        uploaded_by=new_message.sender,
    )


# ─── Edit message ─────────────────────────────────────────────────────────────

@require_permission("inter_com", "edit")
def edit_message(request, message_id):
    """GET/POST: edit own message."""
    msg    = get_object_or_404(IcMessage, pk=message_id)
    is_xhr = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if msg.sender_id != request.user.id:
        if is_xhr:
            return JsonResponse({"error": "Cannot edit another user's message"}, status=403)
        messages.error(request, "Cannot edit another user's message.")
        return redirect("ic_chats_page")

    if request.method == "POST":
        content = request.POST.get("content", "").strip()
        if not content:
            if is_xhr:
                return JsonResponse({"error": "Message cannot be empty"}, status=400)
            messages.warning(request, "Message cannot be empty.")
        else:
            old_content = msg.content
            msg.content   = content
            msg.is_edited = True
            msg.save(update_fields=["content", "is_edited", "updated_at"])
            # Log the action for audit trail
            log_action(
                request.user.id,
                request.user.username,
                "inter_com.message_edited",
                target=f"message:{msg.id}",
                detail=f"Edited message {msg.id}: '{old_content[:30]}...' -> '{content[:30]}...'",
                ip=request.META.get("REMOTE_ADDR"),
            )
            if is_xhr:
                return JsonResponse({
                    "success":   True,
                    "content":   msg.content,
                    "is_edited": True,
                })
            messages.success(request, "Message updated!")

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

    return redirect("ic_chats_page")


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
    conv = get_object_or_404(IcConversation, pk=conversation_id)

    # Only the two participants may read a DM.
    if request.user.id not in (conv.participant_1_id, conv.participant_2_id):
        return JsonResponse({"error": "Access denied"}, status=403)

    return _messages_payload(request, IcMessage.objects.filter(conversation=conv))


@require_permission("inter_com", "view")
def api_channel_messages(request, channel_id):
    """GET /api/channel-messages/<id>/ — messages in a channel."""
    from modules.inter_com.models import IcChannel, IcChannelMember

    channel   = get_object_or_404(IcChannel, pk=channel_id)
    is_member = IcChannelMember.objects.filter(channel=channel, user=request.user).exists()

    # Same membership rule the channel page enforces.
    if channel.channel_type in ("private", "restricted") and not is_member:
        return JsonResponse({"error": "Access denied"}, status=403)

    return _messages_payload(
        request, IcMessage.objects.filter(channel=channel), mark_read=is_member,
    )


@require_permission("inter_com", "view")
def api_overview(request):
    """
    GET /api/overview/ — contacts, channels, announcements and unread counts.

    One call feeds the Overview tab, both sidebars and the tab badges, so the
    shell only needs a single background poll.
    """
    return JsonResponse(shell_bootstrap(request))


def _messages_payload(request, base_qs, mark_read=True):
    """
    Shared body for the two message APIs.

    Supports cursor-based pagination for efficient message history loading:
    - `since`: returns messages updated at or after timestamp (for polling)
    - `cursor`: ID of the oldest loaded message; returns older messages before this point
    - `limit`: max messages to return (default 60, max 200)

    Without `since` or `cursor` it returns the newest page oldest-first.
    With `since` it returns everything touched at or after that moment — which
    covers new messages, edits and deletions alike, so the client can upsert by
    id instead of rebuilding the pane.
    """
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime
    from modules.inter_com.models import IcReadReceipt
    from django.conf import settings as django_settings

    # Configurable message limit with sensible default
    DEFAULT_MESSAGE_LIMIT = getattr(django_settings, 'INTER_COM_MESSAGE_LIMIT', 60)
    MAX_MESSAGE_LIMIT = getattr(django_settings, 'INTER_COM_MAX_MESSAGE_LIMIT', 200)

    user  = request.user
    now   = timezone.now()
    since = parse_datetime(request.GET.get("since", "") or "")
    cursor = request.GET.get("cursor", "")

    if since:
        # Polling mode: get all changes since timestamp
        qs = base_qs.filter(updated_at__gte=since).order_by("created_at")
    elif cursor:
        # Pagination mode: get older messages before cursor
        try:
            cursor_id = int(cursor)
            limit = max(1, min(int(request.GET.get("limit") or DEFAULT_MESSAGE_LIMIT), MAX_MESSAGE_LIMIT))
        except (TypeError, ValueError):
            cursor_id = None
            limit = DEFAULT_MESSAGE_LIMIT
        
        if cursor_id:
            # Get messages older than cursor, ordered newest first, then reverse for display
            older_ids = list(
                base_qs.filter(id__lt=cursor_id)
                .order_by("-created_at")
                .values_list("id", flat=True)[:limit]
            )
            # Reverse to get chronological order
            older_ids.reverse()
            qs = base_qs.filter(id__in=older_ids).order_by("created_at")
        else:
            recent_ids = list(base_qs.order_by("-created_at").values_list("id", flat=True)[:limit])
            qs = base_qs.filter(id__in=recent_ids).order_by("created_at")
    else:
        # Initial load: get most recent messages
        try:
            limit = max(1, min(int(request.GET.get("limit") or DEFAULT_MESSAGE_LIMIT), MAX_MESSAGE_LIMIT))
        except (TypeError, ValueError):
            limit = DEFAULT_MESSAGE_LIMIT
        recent_ids = list(base_qs.order_by("-created_at").values_list("id", flat=True)[:limit])
        qs = base_qs.filter(id__in=recent_ids).order_by("created_at")

    if mark_read:
        unread_ids = list(
            qs.exclude(sender=user).filter(is_deleted=False).values_list("id", flat=True)
        )
        if unread_ids:
            IcReadReceipt.objects.bulk_create(
                [IcReadReceipt(message_id=i, user=user) for i in unread_ids],
                ignore_conflicts=True,
            )

    # Build response with pagination cursor
    messages_data = serialize_messages(qs, user)
    response_data = {
        "messages": messages_data,
        "server_time": now.isoformat(),
    }
    
    # Add cursor for pagination if there are more messages
    if messages_data and not since:
        oldest_msg_id = messages_data[0].get("id") if messages_data else None
        has_older = base_qs.filter(id__lt=oldest_msg_id).exists() if oldest_msg_id else False
        response_data["has_older"] = has_older
        response_data["oldest_cursor"] = oldest_msg_id
    
    return JsonResponse(response_data)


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
