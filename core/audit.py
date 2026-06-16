"""
core/audit.py — Write audit entries via Django ORM.
Replaces the raw SQL execute() call in the Flask version.
"""
from __future__ import annotations


def log_action(
    user_id: int | None,
    username: str | None,
    action: str,
    target: str = "",
    detail: str = "",
    ip: str | None = None,
):
    """
    Insert one audit log entry.
    Safe to call before migrations are applied (catches DB errors silently).

    action naming:  domain.verb
      auth.login  auth.logout  auth.login_fail
      user.create  user.edit  user.deactivate  user.activate
      user.reset_password  user.change_password
      role.create  role.edit  role.delete
      module.enable  module.disable
      permission.update
      node.register  node.approve  node.block  node.delete
    """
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
