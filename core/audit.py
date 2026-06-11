"""
core/audit.py — Write every significant action to audit_log
"""
from db.database import execute


def log_action(user_id, username, action: str, target: str = None,
               detail: str = None, ip: str = None):
    """
    Insert one audit log entry.

    action naming convention:  domain.verb
      e.g.  auth.login, auth.logout, auth.login_fail
            user.create, user.edit, user.deactivate
            role.create, role.edit, role.delete
            module.enable, module.disable
            permission.update
    """
    execute(
        "INSERT INTO audit_log (user_id, username, action, target, detail, ip_address) "
        "VALUES (?,?,?,?,?,?)",
        (user_id, username, action, target, detail, ip)
    )
