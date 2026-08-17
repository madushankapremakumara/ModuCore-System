"""
modules/inter_com/helpers.py
Shared helper utilities for the Inter-Com module views.
"""
import os
from django.utils import timezone
from django.conf import settings
from django.urls import reverse
from django.utils.text import slugify

ALLOWED_EXTENSIONS = {"pdf", "doc", "docx", "xls", "xlsx", "png", "jpg", "jpeg", "gif", "txt", "zip"}
ATTACHMENT_SUBDIR  = os.path.join("static", "inter_com_attachments")

IMAGE_EXTENSIONS   = {"png", "jpg", "jpeg", "gif"}

# Deterministic avatar palette — index picked from the user id so a given person
# always keeps the same colour across every list, bubble and header.
AVATAR_COLORS = [
    "#2563eb", "#0891b2", "#059669", "#65a30d", "#ca8a04",
    "#ea580c", "#dc2626", "#db2777", "#9333ea", "#4f46e5",
]


# ─── Permission helpers ───────────────────────────────────────────────────────

def is_admin(user):
    """Return True if the user has admin or super_admin role."""
    role = (user.role_name or "").lower()
    return "admin" in role


def has_perm(request, action):
    """Return True if the request user holds *action* on inter_com."""
    if getattr(request.user, "role_name", None) == "super_admin":
        return True
    perms = getattr(request, "moducore_permissions", {})
    return action in perms.get("inter_com", set())


# ─── File helpers ─────────────────────────────────────────────────────────────

# MIME type validation for enhanced security
ALLOWED_MIME_TYPES = {
    # Documents
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/vnd.ms-excel',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    # Images
    'image/png',
    'image/jpeg',
    'image/gif',
    # Text
    'text/plain',
    'text/csv',
    # Archives
    'application/zip',
    'application/x-zip-compressed',
}

def allowed_file(filename):
    """Return True if the filename extension is permitted."""
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def validate_mime_type(file_obj):
    """
    Validate the MIME type of an uploaded file.
    
    Returns True if the MIME type is safe, False otherwise.
    This provides defense-in-depth beyond extension checking.
    """
    content_type = getattr(file_obj, 'content_type', '')
    if not content_type:
        # If no content type provided, rely on extension check only
        return True
    return content_type in ALLOWED_MIME_TYPES


def file_extension(filename):
    """Lowercase extension without the dot, or '' when there is none."""
    return filename.rsplit(".", 1)[1].lower() if "." in filename else ""


def attachment_kind(filename):
    """Coarse category used to pick an icon in the UI."""
    ext = file_extension(filename)
    if ext in IMAGE_EXTENSIONS:
        return "image"
    return {
        "pdf":  "pdf",
        "doc":  "doc", "docx": "doc",
        "xls":  "sheet", "xlsx": "sheet",
        "zip":  "archive",
        "txt":  "text",
    }.get(ext, "file")


def human_size(num_bytes):
    """Render a byte count as a short human string (e.g. '1.2 MB')."""
    if not num_bytes:
        return ""
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def attachment_path(attachment):
    """Absolute path on disk for a stored attachment."""
    return os.path.join(settings.BASE_DIR, ATTACHMENT_SUBDIR, attachment.filename)


def can_access_attachment(user, attachment):
    """
    Return True if *user* may download *attachment*.

    Mirrors the access rules already enforced on the surrounding message:
    DM participants, channel members (or anyone for public channels), and
    every user for announcements.
    """
    from modules.inter_com.models import IcChannelMember

    msg = attachment.message

    if msg.message_type == "announcement":
        return True

    if msg.conversation_id:
        conv = msg.conversation
        return user.id in (conv.participant_1_id, conv.participant_2_id)

    if msg.channel_id:
        channel = msg.channel
        if channel.channel_type == "public":
            return True
        return IcChannelMember.objects.filter(channel_id=channel.id, user=user).exists()

    return False


def save_attachment(request, file_obj, message):
    """
    Save an uploaded file, create an IcAttachment record,
    and return the record or None on failure.
    
    Validates both file extension and MIME type for security.
    """
    from modules.inter_com.models import IcAttachment

    if not file_obj or not file_obj.name:
        return None
    if not allowed_file(file_obj.name):
        return None
    # Enhanced security: validate MIME type
    if not validate_mime_type(file_obj):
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
    """
    Create and return a new IcMessage; update related timestamps.
    
    Implements rate limiting to prevent spam:
    - Configurable via Django settings (defaults: 10 messages/minute for DMs, 30/minute for channels)
    - Returns None if rate limit exceeded
    """
    from django.conf import settings as django_settings
    from modules.inter_com.models import IcMessage
    
    # Rate limiting configuration
    DM_RATE_LIMIT = getattr(django_settings, 'INTER_COM_DM_RATE_LIMIT', 10)  # per minute
    CHANNEL_RATE_LIMIT = getattr(django_settings, 'INTER_COM_CHANNEL_RATE_LIMIT', 30)  # per minute
    ANNOUNCEMENT_RATE_LIMIT = getattr(django_settings, 'INTER_COM_ANNOUNCEMENT_RATE_LIMIT', 5)  # per minute
    
    # Check rate limit
    now = timezone.now()
    one_minute_ago = now - timezone.timedelta(minutes=1)
    
    rate_limit = {
        'direct': DM_RATE_LIMIT,
        'channel': CHANNEL_RATE_LIMIT,
        'announcement': ANNOUNCEMENT_RATE_LIMIT,
    }.get(message_type, DM_RATE_LIMIT)
    
    recent_count = IcMessage.objects.filter(
        sender=request.user,
        message_type=message_type,
        created_at__gte=one_minute_ago
    ).count()
    
    if recent_count >= rate_limit:
        # Rate limit exceeded - return None instead of creating message
        return None
    
    msg = IcMessage.objects.create(
        message_type=message_type,
        conversation=conversation,
        channel=channel,
        sender=request.user,
        content=content,
        parent=parent,
    )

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


# ─── Serialization for the chat shell ─────────────────────────────────────────

def avatar_color(user_id):
    """Stable avatar colour for a user id."""
    return AVATAR_COLORS[(user_id or 0) % len(AVATAR_COLORS)]


def initial_of(username):
    """First letter of a username, uppercased."""
    return (username or "?")[0].upper()


def iso(dt):
    """ISO-8601 string for a datetime, timezone-aware or not."""
    if dt is None:
        return None
    if timezone.is_aware(dt):
        dt = timezone.localtime(dt)
    return dt.isoformat()


def serialize_attachment(att):
    """JSON-safe representation of an attachment, including its download URL."""
    kind = attachment_kind(att.original_name)
    return {
        "id":       att.id,
        "name":     att.original_name,
        "size":     human_size(att.file_size),
        "kind":     kind,
        "is_image": kind == "image",
        "url":      reverse("ic_download_attachment", kwargs={"attachment_id": att.id}),
    }


def serialize_messages(qs, user):
    """
    Serialize a message queryset for the JSON API.

    `is_read` means "seen by somebody other than the sender" so the UI can show
    delivery ticks on the current user's own messages.
    Includes parent message info for thread/reply support.
    
    Optimized with prefetch_related to avoid N+1 queries:
    - select_related for sender and parent__sender (foreign keys)
    - prefetch_related for attachments, read_receipts, and replies (reverse FKs)
    """
    from django.db.models import Prefetch
    msgs = qs.select_related("sender", "parent__sender").prefetch_related(
        "attachments", 
        "read_receipts",
        Prefetch('replies', queryset=IcMessage.objects.only('id', 'parent_id'))
    )
    return [
        {
            "id":             m.id,
            "sender_id":      m.sender_id,
            "sender_name":    m.sender.username,
            "sender_initial": initial_of(m.sender.username),
            "sender_color":   avatar_color(m.sender_id),
            "content":        m.content,
            "is_edited":      m.is_edited,
            "is_deleted":     m.is_deleted,
            "is_mine":        m.sender_id == user.id,
            "is_read":        any(r.user_id != m.sender_id for r in m.read_receipts.all()),
            "created_at":     iso(m.created_at),
            "attachments":    [serialize_attachment(a) for a in m.attachments.all()],
            "parent_id":      m.parent_id,
            "parent_preview": _serialize_parent_preview(m.parent) if m.parent else None,
            "reply_count":    len(list(m.replies.all())) if hasattr(m, 'replies') else 0,
        }
        for m in msgs
    ]


def _serialize_parent_preview(parent_msg):
    """Serialize a brief preview of a parent message for reply context."""
    if not parent_msg:
        return None
    return {
        "id":           parent_msg.id,
        "sender_name":  parent_msg.sender.username,
        "sender_color": avatar_color(parent_msg.sender_id),
        "content":      parent_msg.content[:80] + "..." if len(parent_msg.content) > 80 else parent_msg.content,
        "is_deleted":   parent_msg.is_deleted,
    }


def _last_and_unread(messages_qs, user, group_field, read_ids):
    """
    Single-pass sweep returning ({group_id: last_message_row}, {group_id: unread}).
    `messages_qs` must be ordered newest-first.
    """
    last, unread = {}, {}
    for row in messages_qs.values("id", group_field, "sender_id", "content", "created_at"):
        gid = row[group_field]
        if gid not in last:
            last[gid] = row
        if row["sender_id"] != user.id and row["id"] not in read_ids:
            unread[gid] = unread.get(gid, 0) + 1
    return last, unread


def shell_bootstrap(request, active_tab="overview",
                    selected_user_id=None, selected_channel_id=None):
    """
    Build the JSON payload that boots the chat shell: contacts, channels,
    announcements and unread counts. Also served by the overview API so the
    same renderer handles first paint and every poll tick.
    
    Configurable limits via Django settings (defaults provided):
    - INTER_COM_CONTACTS_LIMIT: max contacts to return (default: 40)
    - INTER_COM_CHANNELS_LIMIT: max channels to return (default: 40)
    - INTER_COM_ANNOUNCEMENTS_LIMIT: max announcements (default: 20)
    """
    from django.conf import settings as django_settings
    from django.db.models import Q, Count
    from core.models import User
    from modules.inter_com.models import (
        IcChannel, IcChannelMember, IcConversation, IcMessage, IcReadReceipt,
    )
    
    # Configurable limits with sensible defaults
    CONTACTS_LIMIT = getattr(django_settings, 'INTER_COM_CONTACTS_LIMIT', 40)
    CHANNELS_LIMIT = getattr(django_settings, 'INTER_COM_CHANNELS_LIMIT', 40)
    ANNOUNCEMENTS_LIMIT = getattr(django_settings, 'INTER_COM_ANNOUNCEMENTS_LIMIT', 20)

    user     = request.user
    read_ids = set(
        IcReadReceipt.objects.filter(user=user).values_list("message_id", flat=True)
    )

    # ── Direct conversations, keyed by the other participant ──────────────────
    conv_by_other = {}
    for c in IcConversation.objects.filter(Q(participant_1=user) | Q(participant_2=user)):
        other_id = c.participant_2_id if c.participant_1_id == user.id else c.participant_1_id
        conv_by_other[other_id] = c

    # Optimize: prefetch last messages for all conversations at once
    conv_ids = [c.id for c in conv_by_other.values()]
    conv_last, conv_unread = _last_and_unread(
        IcMessage.objects
        .filter(conversation_id__in=conv_ids, is_deleted=False)
        .order_by("-created_at"),
        user, "conversation_id", read_ids,
    )

    # ── Contacts: every active colleague, most recently active first ──────────
    # Optimize: limit results and use select_related
    contacts = []
    for u in User.objects.filter(is_active=True).exclude(id=user.id).select_related("role")[:CONTACTS_LIMIT]:
        conv = conv_by_other.get(u.id)
        last = conv_last.get(conv.id) if conv else None
        contacts.append({
            "id":              u.id,
            "username":        u.username,
            "role":            (u.role_name or "").replace("_", " ").title(),
            "initial":         initial_of(u.username),
            "color":           avatar_color(u.id),
            "conversation_id": conv.id if conv else None,
            "last_message":    last["content"][:90] if last else "",
            "last_mine":       last["sender_id"] == user.id if last else False,
            "last_at":         iso(last["created_at"]) if last else None,
            "unread":          conv_unread.get(conv.id, 0) if conv else 0,
        })
    contacts.sort(key=lambda c: c["username"].lower())
    contacts.sort(key=lambda c: c["last_at"] or "", reverse=True)

    # ── Channels: mine plus every public one available to join ────────────────
    my_roles = dict(
        IcChannelMember.objects.filter(user=user).values_list("channel_id", "role")
    )
    channel_qs = (
        IcChannel.objects
        .filter(Q(id__in=my_roles.keys()) | Q(channel_type="public"))
        .annotate(n_members=Count("members", distinct=True))
        .distinct()[:CHANNELS_LIMIT]
    )
    chan_last, chan_unread = _last_and_unread(
        IcMessage.objects
        .filter(channel_id__in=[c.id for c in channel_qs], is_deleted=False)
        .order_by("-created_at"),
        user, "channel_id", read_ids,
    )

    channels = []
    for ch in channel_qs:
        last      = chan_last.get(ch.id)
        is_member = ch.id in my_roles
        channels.append({
            "id":           ch.id,
            "name":         ch.name,
            "slug":         ch.slug,
            "description":  ch.description or "",
            "type":         ch.channel_type,
            "initial":      initial_of(ch.name),
            "color":        avatar_color(ch.id + 3),
            "is_member":    is_member,
            "my_role":      my_roles.get(ch.id, ""),
            "member_count": ch.n_members,
            "last_message": last["content"][:90] if last else "",
            "last_at":      iso(last["created_at"]) if last else None,
            "unread":       chan_unread.get(ch.id, 0) if is_member else 0,
        })
    channels.sort(key=lambda c: c["name"].lower())
    channels.sort(key=lambda c: c["last_at"] or "", reverse=True)

    # ── Announcements ─────────────────────────────────────────────────────────
    # Optimize: use select_related and configurable limit
    announcements = [
        {
            "id":             a.id,
            "sender_name":    a.sender.username,
            "sender_initial": initial_of(a.sender.username),
            "sender_color":   avatar_color(a.sender_id),
            "content":        a.content,
            "created_at":     iso(a.created_at),
        }
        for a in IcMessage.objects
        .filter(message_type="announcement", is_deleted=False)
        .select_related("sender")
        .order_by("-created_at")[:ANNOUNCEMENTS_LIMIT]
    ]

    return {
        "me": {
            "id":       user.id,
            "username": user.username,
            "initial":  initial_of(user.username),
            "color":    avatar_color(user.id),
        },
        "perms": {
            "create": has_perm(request, "create"),
            "edit":   has_perm(request, "edit"),
            "delete": has_perm(request, "delete"),
            "admin":  has_perm(request, "admin"),
        },
        "active_tab":       active_tab,
        "selected_user":    selected_user_id,
        "selected_channel": selected_channel_id,
        "contacts":         contacts,
        "channels":         channels,
        "announcements":    announcements,
        "unread_direct":    sum(c["unread"] for c in contacts),
        "unread_channel":   sum(c["unread"] for c in channels),
        "urls": {
            "base":                reverse("ic_index"),
            "overview":            reverse("ic_api_overview"),
            "search_users":        reverse("ic_api_search_users"),
            "create_channel":      reverse("ic_create_channel"),
            "create_announcement": reverse("ic_create_announcement"),
        },
    }
