"""
core/audit.py — Write audit entries via Django ORM.
Replaces the raw SQL execute() call in the Flask version.

AUDIT LOG GUIDELINES:
- The audit log should track ALL significant actions in the system.
- This includes both routine activities (login/logout) and important events.
- Every action that modifies data or affects security should be logged.
- The audit log is separate from notifications - it's a complete history for
  security auditing, debugging, and compliance purposes.

Action naming convention: domain.verb
  auth.login  auth.logout  auth.login_fail
  user.create  user.edit  user.deactivate  user.activate
  user.reset_password  user.change_password
  role.create  role.edit  role.delete
  module.enable  module.disable
  permission.update
  node.register  node.approve  node.block  node.delete
"""
from __future__ import annotations


def log_action(
    user_id: int | None = None,
    username: str | None = None,
    action: str = "",
    target: str = "",
    detail: str = "",
    ip: str | None = None,
    *,
    user: object | int | None = None,
    ip_address: str | None = None,
):
    """
    Insert one audit log entry.
    Safe to call before migrations are applied (catches DB errors silently).

    Accept both the legacy `user_id, username` positional form and the newer
    `user=` alias for convenience.

    action naming:  domain.verb
      auth.login  auth.logout  auth.login_fail
      user.create  user.edit  user.deactivate  user.activate
      user.reset_password  user.change_password
      role.create  role.edit  role.delete
      module.enable  module.disable
      permission.update
      node.register  node.approve  node.block  node.delete
    """
    if user is not None:
        if hasattr(user, "id"):
            user_id = user.id
        else:
            user_id = int(user) if user is not None else None
        if username is None and hasattr(user, "username"):
            username = user.username

    if ip_address is not None:
        ip = ip_address

    try:
        from core.models import AuditLog
        AuditLog.objects.create(
            user_id=user_id,
            username=username or "",
            action=action,
            target=target or "",
            detail=detail or "",
            ip_address=ip or None,
        )
    except Exception:
        pass
