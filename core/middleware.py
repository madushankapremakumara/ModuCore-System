"""
core/middleware.py

NetworkGuardMiddleware  — replaces Flask's before_request IP check.
CurrentUserMiddleware   — attaches request.moducore_permissions for templates.
"""
import re
import socket
from django.shortcuts import render
from django.utils import timezone


# ── Helpers ───────────────────────────────────────────────────────────────────

_STATIC_PREFIXES = ("/static/", "/favicon")

def _is_local(ip: str) -> bool:
    return (
        ip in ("127.0.0.1", "::1", "localhost") or
        ip.startswith("10.") or
        ip.startswith("192.168.") or
        bool(re.match(r"^172\.(1[6-9]|2\d|3[01])\.", ip))
    )

def _client_ip(request) -> str:
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "127.0.0.1")


# ── NetworkGuardMiddleware ────────────────────────────────────────────────────

class NetworkGuardMiddleware:
    """
    Checks every non-static request against the NetworkNode table.
    - Unknown IP  → auto-registered as 'pending', marked on request
    - Blocked IP  → returns 403 immediately
    - Pending IP  → sets request.node_pending = True, passes through
    - Active / local → passes through normally
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Skip static assets
        if any(request.path.startswith(p) for p in _STATIC_PREFIXES):
            return self.get_response(request)

        ip = _client_ip(request)
        request.client_ip  = ip
        request.node_pending = False

        # Localhost always allowed
        if _is_local(ip):
            return self.get_response(request)

        access = self._check_access(ip)

        if access == "blocked":
            return render(request, "errors/blocked.html", {"ip": ip}, status=403)

        if access in ("pending", "new"):
            request.node_pending = True
            # Log node registration for audit purposes
            try:
                from core.models import NetworkNode
                from core.audit import log_action
                node = NetworkNode.objects.filter(ip_address=ip).first()
                if node:
                    log_action(
                        None, None, "node.register",
                        target=f"node:{node.id}",
                        detail=f"Auto-registered {ip} as '{node.name}' (status: {node.status})",
                        ip=ip
                    )
            except Exception:
                pass

        return self.get_response(request)

    def _check_access(self, ip: str) -> str:
        try:
            from core.models import NetworkNode
            from core.audit import log_action
        except Exception:
            return "allow"

        node = NetworkNode.objects.filter(ip_address=ip).first()

        if not node:
            auto_name = f"Node-{ip.replace('.', '-')}"
            NetworkNode.objects.create(
                ip_address=ip, name=auto_name, status="pending"
            )
            try:
                from core.notifications import notify_admins
                notify_admins(
                    f"New device '{auto_name}' ({ip}) is requesting network access.",
                    module="core", verb="node.pending", level="warning",
                    link="/network/?status=pending",
                )
            except Exception:
                pass
            return "new"

        if node.status == "active":
            NetworkNode.objects.filter(pk=node.pk).update(last_seen=timezone.now())
            return "allow"

        return node.status  # "blocked" or "pending"


# ── CurrentUserMiddleware ─────────────────────────────────────────────────────

class CurrentUserMiddleware:
    """
    After session auth, builds and attaches:
      request.moducore_permissions  — {module_slug: set(actions)}

    This replaces Flask's g.permissions populated in load_current_user().
    request.user is already set by Django's session middleware.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.moducore_permissions = {}

        user = getattr(request, "user", None)
        if user and user.is_authenticated and getattr(user, "role_id", None):
            request.moducore_permissions = self._build_permissions(user)

        return self.get_response(request)

    def _build_permissions(self, user) -> dict:
        try:
            from core.models import RolePermission
            rows = RolePermission.objects.filter(
                role_id=user.role_id,
                module__is_enabled=True,
            ).select_related("module").values_list("module__slug", "action")
            perms = {}
            for slug, action in rows:
                perms.setdefault(slug, set()).add(action)
            return perms
        except Exception:
            return {}
