"""
core/notifications.py — System-wide notification service.

Any core view or module can call these functions to push a notification
into a user's notification menu. Mirrors the defensive style of
core/audit.py: failures (e.g. DB not migrated yet) are swallowed so a
notification call never breaks the caller's request.

NOTIFICATION GUIDELINES:
- Notifications should ONLY be sent for IMPORTANT business/security events.
- DO NOT send notifications for routine activities like:
  * User login/logout (these are logged in audit log, but don't need notifications)
  * Permission denied errors (this would spam users)
  * Login required redirects (routine access control)
- DO send notifications for:
  * Account creation/deletion
  * Password resets/changes
  * User activation/deactivation
  * Role/permission changes
  * Module enable/disable
  * Important business events from modules (e.g., new sale, lead assignment)
  * Security events (new device pending approval, blocked IP attempts)

Usage from core:
    from core.notifications import notify_user, notify_admins
    notify_user(user, "Your account was created.", module="core", verb="user.created")

Usage from a module:
    from core.notifications import notify_user
    notify_user(sale.assigned_to, f"New sale assigned: {sale.name}",
                module="sales_force", verb="sale.assigned",
                link=f"/m/sales_force/sales/{sale.id}/")
"""
from __future__ import annotations
from datetime import timedelta
from django.utils import timezone


def notify_user(
    user,
    message: str,
    *,
    module: str = "core",
    verb: str = "",
    link: str = "",
    level: str = "info",
):
    """Create one notification for a single user. Safe to call before migrations."""
    if user is None:
        return None
    try:
        from core.models import Notification
        return Notification.objects.create(
            user=user,
            module_slug=module,
            verb=verb,
            message=message,
            link=link or "",
            level=level,
        )
    except Exception:
        return None


def notify_users(users, message: str, **kwargs):
    """Create the same notification for an iterable/queryset of users (bulk_create)."""
    try:
        from core.models import Notification
        user_list = list(users)
        if not user_list:
            return
        Notification.objects.bulk_create([
            Notification(
                user=u,
                module_slug=kwargs.get("module", "core"),
                verb=kwargs.get("verb", ""),
                message=message,
                link=kwargs.get("link", "") or "",
                level=kwargs.get("level", "info"),
            )
            for u in user_list
        ])
    except Exception:
        pass


def notify_role(role_name: str, message: str, **kwargs):
    """Notify every active user whose role name matches `role_name`."""
    try:
        from core.models import User
        users = User.objects.filter(role__name=role_name, is_active=True)
        notify_users(users, message, **kwargs)
    except Exception:
        pass


def notify_admins(message: str, **kwargs):
    """Notify every active admin and super_admin user."""
    try:
        from core.models import User
        users = User.objects.filter(
            role__name__in=["admin", "super_admin"], is_active=True
        )
        notify_users(users, message, **kwargs)
    except Exception:
        pass


def unread_count(user) -> int:
    if not user or not getattr(user, "is_authenticated", False):
        return 0
    try:
        from core.models import Notification
        return Notification.objects.filter(user=user, is_read=False).count()
    except Exception:
        return 0


def recent_for_user(user, limit: int = 20):
    """Most recent notifications for the notification menu (read + unread)."""
    if not user or not getattr(user, "is_authenticated", False):
        return []
    try:
        from core.models import Notification
        return list(Notification.objects.filter(user=user)[:limit])
    except Exception:
        return []


def recent_48h_for_user(user, limit: int = 20):
    """Notifications from the past 48 hours for the bell icon."""
    if not user or not getattr(user, "is_authenticated", False):
        return []
    try:
        from core.models import Notification
        cutoff = timezone.now() - timedelta(hours=48)
        return list(Notification.objects.filter(user=user, created_at__gte=cutoff)[:limit])
    except Exception:
        return []


def last_7days_for_user(user, limit: int | None = 100):
    """
    Notifications from the past 7 days for the dedicated notifications page.

    Pass limit=None to get the queryset back uncapped — the page paginates it,
    so only one page of rows is ever pulled out of the database.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return []
    try:
        from core.models import Notification
        cutoff = timezone.now() - timedelta(days=7)
        qs = Notification.objects.filter(user=user, created_at__gte=cutoff)
        return qs if limit is None else list(qs[:limit])
    except Exception:
        return []


def unread_count_48h(user) -> int:
    """Count of unread notifications from the past 48 hours."""
    if not user or not getattr(user, "is_authenticated", False):
        return 0
    try:
        from core.models import Notification
        cutoff = timezone.now() - timedelta(hours=48)
        return Notification.objects.filter(user=user, is_read=False, created_at__gte=cutoff).count()
    except Exception:
        return 0


def mark_read(user, notification_id) -> bool:
    try:
        from core.models import Notification
        updated = Notification.objects.filter(
            pk=notification_id, user=user
        ).update(is_read=True)
        return bool(updated)
    except Exception:
        return False


def mark_all_read(user) -> int:
    try:
        from core.models import Notification
        return Notification.objects.filter(user=user, is_read=False).update(is_read=True)
    except Exception:
        return 0
