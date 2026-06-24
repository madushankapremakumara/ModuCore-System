"""
modules/inter_com/seed.py
Seeds default message types and the General channel after migration.
"""

DEFAULT_MESSAGE_TYPES = [
    ("direct",       "Direct one-to-one messages"),
    ("channel",      "Group channel messages"),
    ("announcement", "Admin announcements to all users"),
]


def seed_defaults(sender, **kwargs):
    """Seed message types and General channel. Safe to call multiple times."""
    try:
        from modules.inter_com.models import IcMessageType, IcChannel, IcChannelMember
        from core.models import User

        # Seed message types
        for name, desc in DEFAULT_MESSAGE_TYPES:
            IcMessageType.objects.get_or_create(
                name=name,
                defaults={"description": desc},
            )

        # Seed General channel
        general, created = IcChannel.objects.get_or_create(
            slug="general",
            defaults={
                "name":         "General",
                "description":  "Company-wide general discussion",
                "channel_type": "public",
                "created_by":   User.objects.filter(id=1).first(),
            },
        )

        if created:
            # Add all existing users to the General channel
            for user in User.objects.all():
                IcChannelMember.objects.get_or_create(
                    channel=general,
                    user=user,
                    defaults={"role": "member"},
                )

    except Exception:
        pass
