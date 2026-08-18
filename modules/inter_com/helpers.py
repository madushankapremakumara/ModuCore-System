"""
modules/inter_com/helpers.py
Shared helper utilities for the Inter-Com module views.
"""
import os
from django.utils import timezone
from django.conf import settings
from django.utils.text import slugify

ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "xls", "xlsx", "png", "jpg", "jpeg", "gif", "txt", "zip"}
ATTACHMENT_SUBDIR  = os.path.join("static", "inter_com_attachments")


# ─── Permission helpers ───────────────────────────────────────────────────────

def is_admin(user):
    """Return True if the user has admin or super_admin role."""
    role = (user.role_name or "").lower()
    return "admin" in role


# ─── File helpers ─────────────────────────────────────────────────────────────

def allowed_file(filename):
    """Return True if the filename extension is permitted."""
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def save_attachment(request, file_obj, message):
    """
    Save an uploaded file, create an IcAttachment record,
    and return the record or None on failure.
    """
    from modules.inter_com.models import IcAttachment

    if not file_obj or not file_obj.name:
        return None
    if not allowed_file(file_obj.name):
        return None

    original_name = file_obj.name
    timestamp     = timezone.now().strftime("%Y%m%d_%H%M%S")
    parts         = original_name.rsplit(".", 1)
    safe_name     = (
        f"{slugify(parts[0])}_{timestamp}.{parts[1]}"
        if len(parts) > 1
        else f"{slugify(parts[0])}_{timestamp}"
    )

    save_dir = os.path.join(settings.BASE_DIR, ATTACHMENT_SUBDIR)
    os.makedirs(save_dir, exist_ok=True)
    filepath = os.path.join(save_dir, safe_name)

    with open(filepath, "wb+") as dest:
        for chunk in file_obj.chunks():
            dest.write(chunk)

    file_size = os.path.getsize(filepath)

    return IcAttachment.objects.create(
        message=message,
        filename=safe_name,
        original_name=original_name,
        file_size=file_size,
        mime_type=file_obj.content_type or "",
        uploaded_by=request.user,
    )


# ─── Conversation helpers ─────────────────────────────────────────────────────

def get_or_create_conversation(user1, user2):
    """
    Return (conversation, created) for a DM pair.
    Participant IDs are stored with the smaller ID first to enforce UNIQUE.
    """
    from modules.inter_com.models import IcConversation

    p1_id, p2_id = sorted([user1.id, user2.id])
    p1 = user1 if user1.id == p1_id else user2
    p2 = user2 if user2.id == p2_id else user1

    conv, created = IcConversation.objects.get_or_create(
        participant_1=p1,
        participant_2=p2,
    )
    return conv, created


# ─── Message helpers ──────────────────────────────────────────────────────────

def send_message(request, content, message_type="direct",
                 conversation=None, channel=None, parent=None):
    """Create and return a new IcMessage; update related timestamps."""
    from modules.inter_com.models import IcMessage

    msg = IcMessage.objects.create(
        message_type=message_type,
        conversation=conversation,
        channel=channel,
        sender=request.user,
        content=content,
        parent=parent,
    )

    now = timezone.now()
    if conversation:
        conversation.last_message_at = now
        conversation.save(update_fields=["last_message_at"])
    if channel:
        channel.updated_at = now
        channel.save(update_fields=["updated_at"])

    return msg


def mark_as_read(user, message):
    """Record that *user* has read *message* (idempotent)."""
    from modules.inter_com.models import IcReadReceipt
    IcReadReceipt.objects.get_or_create(message=message, user=user)


def mark_messages_read(user, messages_qs):
    """Bulk mark a queryset of messages as read."""
    for msg in messages_qs:
        mark_as_read(user, msg)


# ─── Unread count ─────────────────────────────────────────────────────────────

def get_unread_count(user):
    """Return total unread messages (direct + channel) for *user*."""
    from modules.inter_com.models import IcMessage, IcReadReceipt, IcConversation

    read_ids = IcReadReceipt.objects.filter(user=user).values_list("message_id", flat=True)

    # Unread direct messages in user's conversations
    from django.db.models import Q
    user_convs = IcConversation.objects.filter(
        Q(participant_1=user) | Q(participant_2=user)
    )
    direct_unread = (
        IcMessage.objects
        .filter(message_type="direct", conversation__in=user_convs, is_deleted=False)
        .exclude(sender=user)
        .exclude(id__in=read_ids)
        .count()
    )

    # Unread channel messages in user's channels
    from modules.inter_com.models import IcChannelMember
    user_channels = IcChannelMember.objects.filter(user=user).values_list("channel_id", flat=True)
    channel_unread = (
        IcMessage.objects
        .filter(message_type="channel", channel_id__in=user_channels, is_deleted=False)
        .exclude(sender=user)
        .exclude(id__in=read_ids)
        .count()
    )

    return direct_unread + channel_unread


# ─── Recent conversations ─────────────────────────────────────────────────────

def get_recent_conversations(user, limit=20):
    """
    Return a list of dicts describing user's recent DM conversations,
    enriched with other_user, last_message, and unread_count.
    """
    from modules.inter_com.models import IcConversation, IcMessage, IcReadReceipt

    from django.db.models import Q
    convs = (
        IcConversation.objects
        .filter(Q(participant_1=user) | Q(participant_2=user))
        .select_related("participant_1", "participant_2")
        .order_by("-last_message_at")[:limit]
    )

    read_ids = set(
        IcReadReceipt.objects.filter(user=user).values_list("message_id", flat=True)
    )

    result = []
    for conv in convs:
        other = conv.participant_2 if conv.participant_1_id == user.id else conv.participant_1
        last_msg = (
            IcMessage.objects
            .filter(conversation=conv, is_deleted=False)
            .order_by("-created_at")
            .first()
        )
        unread = (
            IcMessage.objects
            .filter(conversation=conv, is_deleted=False)
            .exclude(sender=user)
            .exclude(id__in=read_ids)
            .count()
        )
        result.append({
            "conv":          conv,
            "other_user":    other,
            "last_message":  last_msg,
            "unread_count":  unread,
        })
    return result


# ─── Slug uniqueness ──────────────────────────────────────────────────────────

def unique_channel_slug(name, user_id):
    """Generate a unique slug for a channel name."""
    from modules.inter_com.models import IcChannel

    base = slugify(name)
    if not IcChannel.objects.filter(slug=base).exists():
        return base
    candidate = f"{base}-{user_id}"
    if not IcChannel.objects.filter(slug=candidate).exists():
        return candidate
    # Fallback: append a counter
    counter = 1
    while True:
        candidate = f"{base}-{counter}"
        if not IcChannel.objects.filter(slug=candidate).exists():
            return candidate
        counter += 1
