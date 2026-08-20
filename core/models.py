"""
core/models.py — All ModuCore models.
Replaces schema.sql + raw sqlite3 queries entirely.
"""
from django.db import models
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin


# ── Role ──────────────────────────────────────────────────────────────────────

class Role(models.Model):
    name        = models.CharField(max_length=80, unique=True)
    description = models.TextField(blank=True, default="")
    is_system   = models.BooleanField(default=False)  # protected — cannot delete
    created_by  = models.ForeignKey(
        "User", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="created_roles"
    )
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_system", "name"]

    def __str__(self):
        return self.name


# ── User ──────────────────────────────────────────────────────────────────────

class UserManager(BaseUserManager):
    def create_user(self, username, email, password, role=None, **extra):
        if not username:
            raise ValueError("Username required")
        email = self.normalize_email(email)
        user  = self.model(username=username, email=email, role=role, **extra)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, email, password, **extra):
        role, _ = Role.objects.get_or_create(
            name="super_admin",
            defaults={"description": "Full system access.", "is_system": True},
        )
        return self.create_user(username, email, password, role=role,
                                is_active=True, must_change_pw=False, **extra)


class User(AbstractBaseUser):
    username      = models.CharField(max_length=150, unique=True)
    email         = models.EmailField(unique=True)
    role          = models.ForeignKey(
        Role, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="users"
    )
    is_active     = models.BooleanField(default=True)
    must_change_pw = models.BooleanField(default=True)
    created_by    = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="created_users"
    )
    created_at    = models.DateTimeField(auto_now_add=True)
    last_login    = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD  = "username"
    REQUIRED_FIELDS = ["email"]

    objects = UserManager()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.username

    @property
    def role_name(self):
        return self.role.name if self.role else None

    def is_admin(self):
        return self.role_name in ("admin", "super_admin")

    def is_super_admin(self):
        return self.role_name == "super_admin"


# ── Module ────────────────────────────────────────────────────────────────────

class Module(models.Model):
    slug        = models.SlugField(unique=True)
    name        = models.CharField(max_length=100)
    description = models.TextField(blank=True, default="")
    version     = models.CharField(max_length=20, default="1.0.0")
    icon        = models.CharField(max_length=60, default="grid")
    is_enabled  = models.BooleanField(default=True)
    sort_order  = models.IntegerField(default=100)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "name"]

    def __str__(self):
        return self.name


# ── RolePermission ────────────────────────────────────────────────────────────

ACTION_CHOICES = [
    ("view",   "View"),
    ("create", "Create"),
    ("edit",   "Edit"),
    ("delete", "Delete"),
    ("admin",  "Admin"),
]

class RolePermission(models.Model):
    role   = models.ForeignKey(Role,   on_delete=models.CASCADE, related_name="permissions")
    module = models.ForeignKey(Module, on_delete=models.CASCADE, related_name="permissions")
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)

    class Meta:
        unique_together = ("role", "module", "action")

    def __str__(self):
        return f"{self.role.name} → {self.module.slug}.{self.action}"


# ── AuditLog ──────────────────────────────────────────────────────────────────

class AuditLog(models.Model):
    user       = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="audit_entries"
    )
    username   = models.CharField(max_length=150, blank=True, default="")
    action     = models.CharField(max_length=80)   # e.g. "auth.login"
    target     = models.CharField(max_length=200, blank=True, default="")
    detail     = models.TextField(blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    timestamp  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes  = [
            models.Index(fields=["user"]),
            models.Index(fields=["timestamp"]),
        ]

    def __str__(self):
        return f"[{self.timestamp:%Y-%m-%d %H:%M}] {self.username} — {self.action}"


# ── Notification ──────────────────────────────────────────────────────────────
# System-wide notification center. Any module (or core itself) can create a
# Notification for a user via core.notifications.notify_user() / notify_admins().
# This is intentionally generic (module_slug + verb + message + link) rather than
# a GenericForeignKey to a source object, so it stays decoupled from every
# module's models and never needs a migration when a new module is added.

class Notification(models.Model):
    LEVEL_CHOICES = [
        ("info",    "Info"),
        ("success", "Success"),
        ("warning", "Warning"),
        ("danger",  "Danger"),
    ]

    user        = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="notifications"
    )
    module_slug = models.CharField(max_length=60, default="core")  # "core" or a module slug
    verb        = models.CharField(max_length=80, blank=True, default="")  # e.g. "user.created"
    message     = models.CharField(max_length=255)
    link        = models.CharField(max_length=300, blank=True, default="")
    level       = models.CharField(max_length=10, choices=LEVEL_CHOICES, default="info")
    is_read     = models.BooleanField(default=False)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes  = [
            models.Index(fields=["user", "is_read"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self):
        return f"[{self.module_slug}] {self.message[:40]} → {self.user.username}"

NODE_STATUS = [
    ("active",  "Active"),
    ("blocked", "Blocked"),
    ("pending", "Pending"),
]

NODE_ROLE = [
    ("client",  "Client"),
    ("viewer",  "Viewer"),
    ("trusted", "Trusted"),
]

class NetworkNode(models.Model):
    name          = models.CharField(max_length=150)
    ip_address    = models.GenericIPAddressField(unique=True)
    mac_address   = models.CharField(max_length=17, blank=True, default="")
    description   = models.TextField(blank=True, default="")
    status        = models.CharField(max_length=10, choices=NODE_STATUS, default="pending")
    node_role     = models.CharField(max_length=10, choices=NODE_ROLE, default="client")
    last_seen     = models.DateTimeField(null=True, blank=True)
    registered_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="registered_nodes"
    )
    created_at    = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes  = [
            models.Index(fields=["ip_address"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.ip_address})"
