"""
core/notifications.py — System-wide notification service.

Any core view or module can call these functions to push a notification
into a user's notification menu. Mirrors the defensive style of
core/audit.py: failures (e.g. DB not migrated yet) are swallowed so a
notification call never breaks the caller's request.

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
