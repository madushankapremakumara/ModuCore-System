"""
modules/inter_com/models.py
All Inter-Com tables converted from Flask _init_tables() raw SQL to Django ORM.
Prefix: Ic  (Inter-Com)
"""
from django.db import models
from core.models import User


# ─── Message types lookup ─────────────────────────────────────────────────────

class IcMessageType(models.Model):
    """Lookup table for message categories (direct, channel, announcement)."""
    name        = models.CharField(max_length=50, unique=True)
    description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


# ─── Channels ─────────────────────────────────────────────────────────────────

CHANNEL_TYPE_CHOICES = [
    ("public",     "Public"),
    ("private",    "Private"),
    ("restricted", "Restricted"),
]

CHANNEL_MEMBER_ROLE_CHOICES = [
    ("owner",  "Owner"),
    ("admin",  "Admin"),
    ("member", "Member"),
]


class IcChannel(models.Model):
    """Group conversation channel."""
    name         = models.CharField(max_length=200)
    slug         = models.SlugField(max_length=200, unique=True)
    description  = models.TextField(blank=True, default="")
    channel_type = models.CharField(
        max_length=20, choices=CHANNEL_TYPE_CHOICES, default="public"
    )
    created_by   = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="ic_created_channels"
    )
    created_at   = models.DateTimeField(auto_now_add=True)
    updated_at   = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"#{self.name}"

    def member_count(self):
        return self.members.count()


class IcChannelMember(models.Model):
    """Membership record linking a user to a channel with a role."""
    channel   = models.ForeignKey(
        IcChannel, on_delete=models.CASCADE, related_name="members"
    )
    user      = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="ic_channel_memberships"
    )
    role      = models.CharField(
        max_length=10, choices=CHANNEL_MEMBER_ROLE_CHOICES, default="member"
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("channel", "user")]
        ordering = ["joined_at"]

    def __str__(self):
        return f"{self.user.username} in #{self.channel.name}"


# ─── Direct conversations ─────────────────────────────────────────────────────

class IcConversation(models.Model):
    """Direct 1-to-1 conversation between two users."""
    participant_1   = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="ic_conversations_as_p1"
    )
    participant_2   = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="ic_conversations_as_p2"
    )
    created_at      = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("participant_1", "participant_2")]
        ordering = ["-last_message_at"]

    def __str__(self):
        return f"DM: {self.participant_1.username} ↔ {self.participant_2.username}"

    def other_participant(self, user):
        """Return the other participant given one of them."""
        return self.participant_2 if self.participant_1_id == user.id else self.participant_1


# ─── Messages ─────────────────────────────────────────────────────────────────

MESSAGE_TYPE_CHOICES = [
    ("direct",       "Direct"),
    ("channel",      "Channel"),
    ("announcement", "Announcement"),
]


class IcMessage(models.Model):
    """A single message — may be direct, channel, or announcement."""
    message_type    = models.CharField(
        max_length=20, choices=MESSAGE_TYPE_CHOICES, default="direct"
    )
    conversation    = models.ForeignKey(
        IcConversation, null=True, blank=True, on_delete=models.CASCADE,
        related_name="messages"
    )
    channel         = models.ForeignKey(
        IcChannel, null=True, blank=True, on_delete=models.CASCADE,
        related_name="messages"
    )
    sender          = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="ic_sent_messages"
    )
    content         = models.TextField()
    parent          = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="replies"
    )
    is_edited       = models.BooleanField(default=False)
    is_deleted      = models.BooleanField(default=False)
    created_at      = models.DateTimeField(auto_now_add=True)
    updated_at      = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"[{self.message_type}] {self.sender.username}: {self.content[:40]}"

    def read_count(self):
        return self.read_receipts.count()

    def is_read_by(self, user):
        return self.read_receipts.filter(user=user).exists()


# ─── Attachments ──────────────────────────────────────────────────────────────

class IcAttachment(models.Model):
    """File attached to a message."""
    message       = models.ForeignKey(
        IcMessage, on_delete=models.CASCADE, related_name="attachments"
    )
    filename      = models.CharField(max_length=255)
    original_name = models.CharField(max_length=255)
    file_size     = models.PositiveIntegerField(null=True, blank=True)
    mime_type     = models.CharField(max_length=100, blank=True, default="")
    uploaded_by   = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="ic_attachments"
    )
    uploaded_at   = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]

    def __str__(self):
        return self.original_name


# ─── Read receipts ────────────────────────────────────────────────────────────

class IcReadReceipt(models.Model):
    """Tracks which user read which message and when."""
    message = models.ForeignKey(
        IcMessage, on_delete=models.CASCADE, related_name="read_receipts"
    )
    user    = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="ic_read_receipts"
    )
    read_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("message", "user")]
        ordering = ["-read_at"]

    def __str__(self):
        return f"{self.user.username} read msg {self.message_id}"


# ─── User preferences ─────────────────────────────────────────────────────────

class IcUserPreference(models.Model):
    """Per-user notification and UI settings."""
    THEME_CHOICES = [("light", "Light"), ("dark", "Dark")]

    user                  = models.OneToOneField(
        User, on_delete=models.CASCADE, related_name="ic_preferences"
    )
    email_notifications   = models.BooleanField(default=True)
    desktop_notifications = models.BooleanField(default=True)
    sound_enabled         = models.BooleanField(default=True)
    theme                 = models.CharField(
        max_length=10, choices=THEME_CHOICES, default="light"
    )
    updated_at            = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Prefs for {self.user.username}"
