# Module-Base System Communication Guide for ModuCore Django

A comprehensive deep-dive into how modules communicate with the core system and each other in the ModuCore Django framework.

---

## Table of Contents

1. [Overview](#overview)
2. [Architecture Overview](#architecture-overview)
3. [Registration & Discovery](#registration--discovery)
4. [Authentication Flow](#authentication-flow)
5. [Authorization & Permission System](#authorization--permission-system)
6. [Request Lifecycle](#request-lifecycle)
7. [Template Context Injection](#template-context-injection)
8. [Database Integration](#database-integration)
9. [Audit Logging](#audit-logging)
10. [Cross-Module Communication](#cross-module-communication)
11. [Signal-Based Communication](#signal-based-communication)
12. [Shared Services](#shared-services)
13. [Error Handling](#error-handling)
14. [Security Considerations](#security-considerations)
15. [Performance Optimization](#performance-optimization)

---

## Overview

The ModuCore system is built on a modular architecture where self-contained modules plug into a central core system. Understanding how these components communicate is essential for building robust, maintainable extensions. This guide covers all communication channels between modules and the base system.

### Core Principles

1. **Loose Coupling**: Modules should minimize direct dependencies on other modules
2. **Core as Authority**: The core system manages authentication, authorization, and shared state
3. **Convention over Configuration**: Standard patterns reduce boilerplate and improve predictability
4. **Explicit Contracts**: Clear interfaces between modules and core

### A Note on Examples in This Guide

Most code samples below use `sales_force` because it's the most fully-built module currently in this repository (models, split `views/` package, `helpers.py`, `templatetags/`, `seed.py`). Three other modules — `production`, `inter_com`, and `social_leads` — are similarly complete and worth reading directly for additional real examples. `sample_inventory` and `reports` are intentionally minimal stub modules (a single `views.py`, no models) and are not representative of a full module. A few sections further down (Signal-Based Communication, Shared Services) describe patterns that are **not yet implemented anywhere in this codebase** — they're marked explicitly where that's the case.

---

## Architecture Overview

### System Components

```
┌─────────────────────────────────────────────────────────────────┐
│                         Django Request                          │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Middleware Layer (core)                      │
│  ┌────────────────────┐  ┌────────────────────┐                │
│  │ NetworkGuard       │  │ CurrentUser        │                │
│  │ - IP filtering     │  │ - Permission build │                │
│  │ - Node status      │  │ - Context attach   │                │
│  └────────────────────┘  └────────────────────┘                │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      URL Routing (moducore/urls.py)             │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │ Auto-discovered module URLs mounted at /m/<slug>/       │   │
│  └─────────────────────────────────────────────────────────┘   │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Module Views                                 │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐             │
│  │ sales_force │  │  reports    │  │  inventory  │             │
│  └─────────────┘  └─────────────┘  └─────────────┘             │
└──────────────────────────┬──────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Core Services                                │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐       │
│  │ Models   │  │ Decorators│  │ Audit    │  │ Registry │       │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘       │
└─────────────────────────────────────────────────────────────────┘
```

### Key Files

| File | Purpose |
|------|---------|
| `moducore/urls.py` | Root URL configuration with auto module discovery |
| `core/middleware.py` | Request preprocessing (auth, permissions, network) |
| `core/module_registry.py` | Module registration and permission queries |
| `core/decorators.py` | Permission checking decorators |
| `core/context_processors.py` | Template context injection |
| `core/backends.py` | Authentication backend |
| `core/models.py` | Shared models (User, Role, Module, RolePermission) |
| `core/audit.py` | Audit logging service |

---

## Registration & Discovery

### MODULE_META Registration

Modules register themselves through the `MODULE_META` dictionary in their `apps.py`:

```python
# modules/my_module/apps.py
from django.apps import AppConfig


class MyModuleConfig(AppConfig):
    name = "modules.my_module"
    label = "my_module"
    
    MODULE_META = {
        "slug": "my_module",
        "name": "My Module",
        "description": "Module description",
        "version": "1.0.0",
        "icon": "box",
        "menu_order": 50,
    }
```

### Startup Sync Process

**File: `core/apps.py`**

```python
class CoreConfig(AppConfig):
    name = "core"
    
    def ready(self):
        from django.db.models.signals import post_migrate
        post_migrate.connect(_sync_modules_after_migrate, sender=self)


def _sync_modules_after_migrate(sender, **kwargs):
    """Sync MODULE_META into DB after every migrate run."""
    try:
        from core.module_registry import sync_all_modules
        sync_all_modules()
    except Exception:
        pass
```

**File: `core/module_registry.py`**

```python
def sync_all_modules():
    """
    For every installed AppConfig that has MODULE_META,
    upsert the corresponding Module row so the DB stays in sync.
    """
    from core.models import Module
    
    for app_cfg in apps.get_app_configs():
        meta = getattr(app_cfg, "MODULE_META", None)
        if not meta:
            continue
        
        slug = meta["slug"]
        Module.objects.update_or_create(
            slug=slug,
            defaults={
                "name": meta.get("name", slug),
                "description": meta.get("description", ""),
                "version": meta.get("version", "1.0.0"),
                "icon": meta.get("icon", "grid"),
                "sort_order": meta.get("menu_order", 100),
            },
        )
```

### How It Works

1. **Django Startup**: Django loads all apps from `INSTALLED_APPS`
2. **AppConfig Loading**: Each app's `AppConfig` class is instantiated
3. **post_migrate Signal**: After migrations, `_sync_modules_after_migrate` is called
4. **DB Sync**: `sync_all_modules()` iterates through all AppConfigs and syncs `MODULE_META` to the `Module` table
5. **Result**: Module records in database match configured modules

### Settings.toml Integration

**File: `moducore/settings.py`**

```python
from dynaconf import Dynaconf
_cfg = Dynaconf(settings_file=str(BASE_DIR / "settings.toml"))

_installed_modules = _cfg.get("INSTALLED_MODULES", [])

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    # ... Django apps
    "core",
] + [f"modules.{slug}" for slug in _installed_modules]
```

**File: `settings.toml`**

```toml
[default]
installed_modules = ["sample_inventory", "reports", "sales_force", "production", "inter_com", "social_leads"]
```

This is the actual current value in this repository's `settings.toml` (mirrored in both the `[default]` and `[production]` sections). `sample_inventory` and `reports` are stub modules with no models; `sales_force`, `production`, `inter_com`, and `social_leads` are fully built out with models, and `sales_force`/`inter_com`/`social_leads` split their views into a `views/` package.

This config-driven approach allows enabling/disabling modules without code changes.

---

## Authentication Flow

### Authentication Backend

**File: `core/backends.py`**

```python
class ModuleCoreAuthBackend(ModelBackend):
    """
    Authenticates against core.User (username + password).
    Also resolves module-level permissions via RolePermission.
    """
    
    def authenticate(self, request, username=None, password=None, **kwargs):
        from core.models import User
        try:
            user = User.objects.select_related("role").get(username=username)
        except User.DoesNotExist:
            return None
        
        if not user.is_active:
            return None
        
        if user.check_password(password):
            return user
        return None
    
    def has_perm(self, user_obj, perm, obj=None):
        """
        perm format: "<module_slug>.<action>"
        e.g. "reports.view", "sample_inventory.delete"
        """
        if not user_obj.is_active:
            return False
        
        # super_admin has all permissions
        if user_obj.role_name == "super_admin":
            return True
        
        if "." not in perm:
            return False
        
        module_slug, action = perm.rsplit(".", 1)
        if not user_obj.role_id:
            return False
        
        return RolePermission.objects.filter(
            role_id=user_obj.role_id,
            module__slug=module_slug,
            module__is_enabled=True,
            action=action,
        ).exists()
```

### Login View Integration

**File: `core/views/auth.py`**

```python
from django.contrib.auth import authenticate, login
from core.audit import log_action


def login_view(request):
    if request.user.is_authenticated:
        return redirect("/")
    
    if request.method == "POST":
        username = request.POST.get("username", "").strip()
        password = request.POST.get("password", "")
        ip = getattr(request, "client_ip", request.META.get("REMOTE_ADDR"))
        
        # Uses ModuleCoreAuthBackend
        user = authenticate(request, username=username, password=password)
        
        if user is None:
            # Log failed attempt
            log_action(None, username, "auth.login_fail", 
                      detail="Bad password", ip=ip)
            error = "Invalid username or password."
        elif not user.is_active:
            error = "Your account has been deactivated."
        else:
            login(request, user)  # Creates session
            user.last_login = timezone.now()
            user.save(update_fields=["last_login"])
            
            log_action(user.id, user.username, "auth.login", 
                      ip=ip)
            
            if user.must_change_pw:
                return redirect("/auth/change-password/")
            
            return redirect("/")
```

### Module Usage

Modules don't need to implement authentication—they use Django's session framework:

```python
# In any module view
from core.decorators import login_required


@login_required
def my_view(request):
    # request.user is available
    user = request.user
    ...
```

---

## Authorization & Permission System

### Permission Resolution in Middleware

**File: `core/middleware.py`**

```python
class CurrentUserMiddleware:
    """
    After session auth, builds and attaches:
      request.moducore_permissions — {module_slug: set(actions)}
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
```

### Permission Decorators

**File: `core/decorators.py`**

```python
from functools import wraps
from django.shortcuts import redirect, render
from django.contrib import messages


def require_permission(module_slug: str, action: str = "view"):
    """
    Decorator factory for permission checking.
    Usage: @require_permission("reports", "create")
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                messages.warning(request, "Please log in.")
                return redirect(f"/auth/login/?next={request.path}")
            
            # super_admin bypasses all checks
            if request.user.role_name == "super_admin":
                return view_func(request, *args, **kwargs)
            
            perms = getattr(request, "moducore_permissions", {})
            if action not in perms.get(module_slug, set()):
                messages.error(
                    request,
                    f"You don't have '{action}' access to this module."
                )
                return render(request, "errors/403.html", status=403)
            
            return view_func(request, *args, **kwargs)
        return wrapper
    return decorator
```

### Module View Integration

```python
# modules/sales_force/views/customers.py
from core.decorators import require_permission


@require_permission("sales_force", "view")
def customers(request):
    # Only accessible if user has sales_force.view permission
    ...


@require_permission("sales_force", "create")
def customer_add(request):
    # Only accessible if user has sales_force.create permission
    ...
```

### Template Permission Checks

Permissions are available in templates via context processor:

```html+django
{% if 'create' in permissions.sales_force %}
    <a href="{% url 'sf_customer_add' %}">Add Customer</a>
{% endif %}

{% if 'edit' in permissions.sales_force %}
    <a href="{% url 'sf_customer_edit' customer.id %}">Edit</a>
{% endif %}
```

---

## Request Lifecycle

### Complete Request Flow

```
1. HTTP Request arrives
         │
         ▼
2. NetworkGuardMiddleware
   - Check IP against NetworkNode table
   - Block/allow based on node status
   - Set request.client_ip, request.node_pending
         │
         ▼
3. Django Session Middleware
   - Restore session from cookie
   - Set request.user (AnonymousUser or authenticated User)
         │
         ▼
4. CurrentUserMiddleware
   - Build permission dict from RolePermission table
   - Attach request.moducore_permissions
         │
         ▼
5. URL Resolver (moducore/urls.py)
   - Match path to view function
   - Module URLs at /m/<slug>/ auto-discovered
         │
         ▼
6. View Function
   - Decorators check permissions
   - Business logic executes
   - Query database via models
         │
         ▼
7. Template Rendering
   - Context processors inject globals
   - Render with sidebar_modules, permissions, etc.
         │
         ▼
8. HTTP Response
```

### Middleware Order (Critical!)

**File: `moducore/settings.py`**

```python
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "core.middleware.NetworkGuardMiddleware",      # After auth
    "core.middleware.CurrentUserMiddleware",       # After NetworkGuard
]
```

Order matters because:
1. `SessionMiddleware` must run before `AuthenticationMiddleware`
2. `AuthenticationMiddleware` sets `request.user`
3. `NetworkGuardMiddleware` needs `request.user` for some checks
4. `CurrentUserMiddleware` needs `request.user` to build permissions

---

## Template Context Injection

### Context Processor

**File: `core/context_processors.py`**

```python
from core.module_registry import get_enabled_modules_for_user


def inject_globals(request):
    user = request.user if request.user.is_authenticated else None
    sidebar_modules = []
    
    if user and getattr(user, "role_id", None):
        try:
            sidebar_modules = get_enabled_modules_for_user(user.role_id)
        except Exception:
            pass
    
    return {
        "current_user": user,
        "sidebar_modules": sidebar_modules,
        "permissions": getattr(request, "moducore_permissions", {}),
        "node_pending": getattr(request, "node_pending", False),
        "node_ip": getattr(request, "client_ip", None),
    }
```

### Sidebar Module Query

**File: `core/module_registry.py`**

```python
def get_enabled_modules_for_user(role_id: int) -> list:
    """
    Return enabled Module objects the given role can at least view.
    Used by sidebar and dashboard.
    """
    from core.models import Module, RolePermission
    
    module_ids = RolePermission.objects.filter(
        role_id=role_id,
        module__is_enabled=True,
        action="view",
    ).values_list("module_id", flat=True)
    
    return list(
        Module.objects.filter(id__in=module_ids, is_enabled=True)
                      .order_by("sort_order")
    )
```

### Base Template Usage

**File: `templates/base.html`**

```html+django
{% if sidebar_modules %}
<div class="nav-section-label">Modules</div>
{% for mod in sidebar_modules %}
<a href="/m/{{ mod.slug }}/"
   class="nav-item {% if request.path|slice:':3' == '/m/' and mod.slug in request.path %}active{% endif %}">
  <i data-feather="{{ mod.icon }}"></i><span>{{ mod.name }}</span>
</a>
{% endfor %}
{% endif %}
```

### Available Context Variables

| Variable | Type | Description |
|----------|------|-------------|
| `current_user` | `User` or `None` | Authenticated user object |
| `sidebar_modules` | `list[Module]` | Enabled modules user can view |
| `permissions` | `dict` | `{slug: set(actions)}` for current user |
| `node_pending` | `bool` | True if user's IP needs approval |
| `node_ip` | `str` | Client IP address |

---

## Database Integration

### Core Models

**File: `core/models.py`**

Modules interact with these core models:

```python
# User - Custom user model with role
class User(AbstractBaseUser):
    username = models.CharField(max_length=150, unique=True)
    email = models.EmailField(unique=True)
    role = models.ForeignKey(Role, null=True, on_delete=models.SET_NULL)
    is_active = models.BooleanField(default=True)
    ...

# Role - User roles (super_admin, admin, viewer, custom)
class Role(models.Model):
    name = models.CharField(max_length=80, unique=True)
    description = models.TextField(blank=True)
    is_system = models.BooleanField(default=False)
    ...

# Module - Registered modules from MODULE_META
class Module(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    is_enabled = models.BooleanField(default=True)
    sort_order = models.IntegerField(default=100)
    ...

# RolePermission - Role-to-module permissions
class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE)
    module = models.ForeignKey(Module, on_delete=models.CASCADE)
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    # ACTION_CHOICES = view, create, edit, delete, admin
    
    class Meta:
        unique_together = ("role", "module", "action")

# AuditLog - System audit trail
class AuditLog(models.Model):
    user = models.ForeignKey(User, null=True, on_delete=models.SET_NULL)
    username = models.CharField(max_length=150)
    action = models.CharField(max_length=80)  # e.g., "auth.login"
    target = models.CharField(max_length=200)
    detail = models.TextField()
    ip_address = models.GenericIPAddressField()
    timestamp = models.DateTimeField(auto_now_add=True)

# NetworkNode - IP-based access control
class NetworkNode(models.Model):
    ip_address = models.GenericIPAddressField(unique=True)
    status = models.CharField(max_length=10, choices=NODE_STATUS)
    # NODE_STATUS = active, blocked, pending
    ...
```

### Module Model Patterns

Modules reference core models using foreign keys:

```python
# modules/sales_force/models.py
from core.models import User


class SfCustomer(models.Model):
    name = models.CharField(max_length=200)
    created_by = models.ForeignKey(
        User, 
        null=True, 
        blank=True, 
        on_delete=models.SET_NULL,
        related_name="sf_customers"  # Unique related_name per module
    )
    created_at = models.DateTimeField(auto_now_add=True)


class SfSale(models.Model):
    customer = models.ForeignKey(
        SfCustomer, 
        on_delete=models.SET_NULL, 
        null=True,
        related_name="sales"
    )
    assigned_to = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sf_assigned_sales"  # Unique related_name
    )
    created_by = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sf_created_sales"  # Unique related_name
    )
```

### Related Name Convention

Use module prefix in `related_name` to avoid conflicts:

```python
# Good - prefixed with module abbreviation
related_name="sf_customers"      # sales_force
related_name="mm_projects"       # my_module
related_name="si_products"       # sample_inventory

# Bad - could conflict
related_name="customers"         # What if another module uses this?
```

---

## Audit Logging

### Audit Service

**File: `core/audit.py`**

```python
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
    Safe to call before migrations are applied (catches DB errors).
    
    Action naming convention: domain.verb
      auth.login, auth.logout, auth.login_fail
      user.create, user.edit, user.deactivate
      role.create, role.edit, role.delete
      module.enable, module.disable
      permission.update
      node.register, node.approve, node.block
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
        pass  # Silent fail if DB not ready
```

### Module Usage

```python
# modules/sales_force/views/sales.py
from core.audit import log_action


@require_permission("sales_force", "create")
def sale_add(request):
    if request.method == "POST":
        # ... create sale ...
        
        # Log the action
        log_action(
            user_id=request.user.id,
            username=request.user.username,
            action="sales_force.sale_create",
            target=f"sale:{sale.id}",
            detail=f"Created sale: {sale.name}",
            ip=getattr(request, "client_ip"),
        )
        
        return redirect("sf_index")
```

### Action Naming Convention

Follow the pattern `module_slug.action_type`:

```
# Authentication
auth.login
auth.logout
auth.login_fail
auth.change_password

# User management
user.create
user.edit
user.deactivate
user.activate
user.reset_password

# Module-specific
sales_force.sale_create
sales_force.payment_add
reports.export_generated
inventory.stock_adjusted
```

---

## Cross-Module Communication

### Direct Model Imports (Use Sparingly)

Modules can import models from other modules, but this creates coupling:

```python
# modules/reports/views.py - NOT RECOMMENDED
from modules.sales_force.models import SfSale
from modules.sample_inventory.models import SiProduct

def generate_report(request):
    sales = SfSale.objects.filter(...)
    products = SiProduct.objects.filter(...)
    # ... combine data ...
```

**Problems:**
- Creates hard dependency between modules
- Can't disable one module without breaking the other
- Circular import risks

### Preferred: Core-Mediated Communication

Instead, route through core models or use abstraction:

```python
# Better approach - use generic interfaces
# modules/reports/views.py
from django.contrib.contenttypes.models import ContentType

def generate_report(request):
    # Query across all content types
    # Or use a core abstraction layer
    ...
```

### Shared Data Through Core

Store shared data in core models when multiple modules need access. This is another proposed pattern — there is no `CoreAttachment` model or generic-relation infrastructure in `core/models.py` today; modules that need file attachments currently roll their own per-module solution (e.g. `sales_force`'s `save_prod_image` helper writes files to a fixed `static/production_images` directory rather than using a shared attachment model):

```python
# Instead of cross-module FKs, use generic relations or core models (proposed)
from django.contrib.contenttypes.fields import GenericForeignKey

class CoreAttachment(models.Model):
    """Generic file attachment usable by any module."""
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey('content_type', 'object_id')
    file = models.FileField(upload_to='attachments/')
    uploaded_by = models.ForeignKey('core.User', on_delete=models.SET_NULL)
```

### Module-to-Module Helper Functions

Modules can expose helper functions for others to use (but document dependencies):

```python
# modules/sales_force/helpers.py
def get_customer_total_spent(customer_id):
    """Calculate total spent by a customer."""
    from modules.sales_force.models import SfPayment
    total = SfPayment.objects.filter(
        sale__customer_id=customer_id
    ).aggregate(total=models.Sum("amount"))["total"]
    return total or 0


# Used in another module (creates coupling - use carefully!)
# modules/reports/views.py
from modules.sales_force.helpers import get_customer_total_spent

def customer_report(request):
    total = get_customer_total_spent(customer_id)
    ...
```

**Caution:** This still creates coupling. Document these dependencies clearly and consider if the functionality should be moved to core.

---

## Signal-Based Communication

> **Not currently used in this codebase.** No module in this repository defines a `signals.py`, connects a custom `Signal`, or listens to `post_save` for cross-module events — this section is a proposed pattern for future loose coupling, not a description of existing code. If you introduce it, this would be new architecture for the project, not an established convention.

### Django Signals for Loose Coupling

Use signals for event-driven communication between modules:

```python
# modules/sales_force/signals.py
from django.db.models.signals import post_save
from django.dispatch import receiver
from modules.sales_force.models import SfSale


@receiver(post_save, sender=SfSale)
def notify_on_sale_created(sender, instance, created, **kwargs):
    if created:
        # Could send notification, update cache, etc.
        # Other modules can connect to this signal too
        pass
```

### Custom Signals

```python
# modules/sales_force/signals.py
import django.dispatch

sale_completed = django.dispatch.Signal(
    providing_args=["sale", "user"]
)


# In views
def mark_sale_finished(request, sale_id):
    sale = get_object_or_404(SfSale, pk=sale_id)
    sale.status = completed_status
    sale.save()
    
    # Send signal - any module can listen
    sale_completed.send(sender=SfSale, sale=sale, user=request.user)


# In modules/reports/apps.py
from modules.sales_force.signals import sale_completed

def handle_sale_completed(sender, sale, user, **kwargs):
    # Update report cache, send notification, etc.
    ...

class ReportsConfig(AppConfig):
    name = "modules.reports"
    
    def ready(self):
        sale_completed.connect(handle_sale_completed)
```

### Best Practices for Signals

1. **Define signals in the source module** (where the event originates)
2. **Connect signals in `ready()` method** of the listening module's `apps.py`
3. **Keep signal handlers lightweight** - avoid long-running operations
4. **Document signal usage** so other modules know what events are available
5. **Handle exceptions gracefully** - one listener's error shouldn't break others

---

## Shared Services

### Helper Functions

Modules can expose helper functions for others to use. This pattern is real and already in use — `modules/sales_force/helpers.py` exists today and is imported directly by the module's own `views/` package (e.g. `access_filter`, `is_manager`, `generate_ref`, `make_invoice`). The example below is illustrative of the *cross-module* variant of this pattern (one module importing another's helper); `get_customer_total_spent` itself is a hypothetical function name for demonstration and is not present in the current `helpers.py`:

```python
# modules/sales_force/helpers.py (hypothetical addition)
def get_customer_total_spent(customer_id):
    """Calculate total spent by a customer."""
    from modules.sales_force.models import SfPayment
    total = SfPayment.objects.filter(
        sale__customer_id=customer_id
    ).aggregate(total=models.Sum("amount"))["total"]
    return total or 0


# Used in another module
# modules/reports/views.py
from modules.sales_force.helpers import get_customer_total_spent

def customer_report(request):
    total = get_customer_total_spent(customer_id)
    ...
```

**Caution:** This still creates coupling. Document these dependencies clearly.

### Common Utilities

> **Not currently used in this codebase.** There is no `core/utils.py` in this repository today. Formatting helpers like currency formatting currently live inside individual modules (e.g. `sf_tags.py`'s `currency_fmt` filter in `sales_force`) rather than in a shared core utility file. The snippet below is a suggested pattern if/when duplicate formatting logic across modules becomes worth centralizing:

```python
# core/utils.py (proposed — does not exist yet)
def format_currency(amount, currency="LKR"):
    """Format amount with currency symbol."""
    symbols = {"LKR": "Rs.", "USD": "$", "EUR": "€"}
    symbol = symbols.get(currency, currency)
    return f"{symbol} {amount:,.2f}"


def generate_reference(prefix, number):
    """Generate standardized reference numbers."""
    return f"{prefix}-{number:04d}"
```

### Module-Provided Services

> **Not currently used in this codebase.** No module defines a `services.py` or a class-based public API like `SalesForceService`. Modules that need shared logic today just import functions directly from another module's `helpers.py` (see above), which is a simpler but more tightly-coupled approach. The class-based service pattern below is a proposed structure for when a module's public surface grows large enough to warrant a dedicated interface:

```python
# modules/sales_force/services.py (proposed — does not exist yet)
class SalesForceService:
    """Public API for sales_force module functionality."""
    
    @staticmethod
    def get_sales_by_customer(customer_id):
        """Get all sales for a customer (respects permissions)."""
        from modules.sales_force.models import SfSale
        return SfSale.objects.filter(customer_id=customer_id)
    
    @staticmethod
    def calculate_customer_lifetime_value(customer_id):
        """Calculate total value of all completed sales."""
        sales = SfSale.objects.filter(
            customer_id=customer_id,
            status__name="Finished"
        )
        return sum(s.total_amount for s in sales)


# modules/reports/views.py
from modules.sales_force.services import SalesForceService

def customer_analytics(request, customer_id):
    ltv = SalesForceService.calculate_customer_lifetime_value(customer_id)
    # ...
```

---

## Error Handling

### Standard Error Responses

Core provides standard error handlers:

**File: `moducore/urls.py`**

```python
handler403 = "core.views.errors.forbidden"
handler404 = "core.views.errors.not_found"
handler500 = "core.views.errors.server_error"
```

**File: `core/views/errors.py`**

```python
def forbidden(request, exception=None):
    return render(request, "errors/403.html", status=403)


def not_found(request, exception=None):
    return render(request, "errors/404.html", status=404)


def server_error(request):
    return render(request, "errors/500.html", status=500)
```

### Module Error Handling

```python
# modules/my_module/views.py
from django.shortcuts import render
from django.http import JsonResponse


def my_api_view(request):
    try:
        # ... operation ...
        return JsonResponse({"success": True})
    except ValueError as e:
        return JsonResponse({"error": str(e)}, status=400)
    except PermissionDenied:
        return JsonResponse({"error": "Permission denied"}, status=403)
    except Exception as e:
        # Log error
        log_action(
            user_id=request.user.id if request.user.is_authenticated else None,
            username=request.user.username if request.user.is_authenticated else "anonymous",
            action="my_module.error",
            detail=str(e),
        )
        return JsonResponse({"error": "Internal error"}, status=500)
```

---

## Security Considerations

### Permission Verification

Always verify permissions, even for indirect access:

```python
# BAD - assumes caller checked permissions
def get_sensitive_data(sale_id):
    return SfSale.objects.get(pk=sale_id)


# GOOD - verify permissions
@require_permission("sales_force", "view")
def get_sensitive_data(request, sale_id):
    # Filter by user's access
    qs = SfSale.objects.filter(**access_filter(request.user))
    return get_object_or_404(qs, pk=sale_id)
```

### Input Validation

Validate all user input:

```python
@require_permission("sales_force", "create")
def sale_add(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            messages.error(request, "Name is required.")
            return render(...)
        
        # Validate numeric fields
        try:
            amount = float(request.POST.get("amount", 0))
            if amount < 0:
                raise ValueError("Amount cannot be negative")
        except ValueError as e:
            messages.error(request, str(e))
            return render(...)
        
        # ... proceed ...
```

### SQL Injection Prevention

Always use Django ORM (parameterized queries):

```python
# SAFE - Django ORM
SfCustomer.objects.filter(name__icontains=search)

# UNSAFE - raw SQL with string interpolation
cursor.execute(f"SELECT * FROM sf_customer WHERE name LIKE '%{search}%'")
```

### XSS Prevention

Django templates auto-escape by default:

```html+django
<!-- SAFE - auto-escaped -->
{{ user_input }}

<!-- UNSAFE - only if explicitly marked safe -->
{{ user_input|safe }}
```

---

## Performance Optimization

### Query Optimization

Use `select_related` and `prefetch_related`:

```python
# Without optimization - N+1 queries
sales = SfSale.objects.all()
for sale in sales:
    print(sale.customer.name)  # Query per sale!

# With optimization - 2 queries total
sales = SfSale.objects.select_related("customer").all()
for sale in sales:
    print(sale.customer.name)  # No additional query
```

### Permission Query Caching

Permissions are built once per request in middleware:

```python
# Built once in CurrentUserMiddleware.__call__
request.moducore_permissions = self._build_permissions(user)

# Reused throughout request
@require_permission("sales_force", "view")
def view1(request):
    # Uses cached permissions
    ...

@require_permission("sales_force", "create")
def view2(request):
    # Uses same cached permissions
    ...
```

### Database Indexes

Add indexes on frequently queried fields:

```python
class SfSale(models.Model):
    sale_ref = models.CharField(max_length=30, unique=True, db_index=True)
    status = models.ForeignKey(SfStatus, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    
    class Meta:
        indexes = [
            models.Index(fields=["status", "-created_at"]),
            models.Index(fields=["assigned_to", "status"]),
        ]
```

---

## Summary

### Communication Channels

| Channel | Direction | Use Case | Example |
|---------|-----------|----------|---------|
| MODULE_META | Module → Core | Module registration | `apps.py` defines slug, name, icon |
| Decorators | Core → Module | Permission enforcement | `@require_permission("sales_force", "view")` |
| Middleware | Core → Request | Permission injection | `request.moducore_permissions` built per-request |
| Context Processors | Core → Templates | Global variables | `permissions`, `sidebar_modules`, `current_user` |
| Foreign Keys | Module → Core | User/role relationships | `created_by = ForeignKey(User)` |
| Audit Log | Module → Core | Activity tracking | `log_action(user.id, ...)` |
| Signals | Module ↔ Module | Event notifications | `sale_completed.send(...)` |
| Helper Functions | Module ↔ Module | Shared utilities | `get_customer_total_spent()` |
| Service Classes | Module ↔ Module | Structured APIs | `SalesForceService.calculate_ltv()` |

### Best Practices

1. **Minimize coupling** — modules should be independently deployable
2. **Use core services** — authentication, permissions, audit logging
3. **Follow conventions** — naming (`SfCustomer`), structure, patterns
4. **Verify permissions** — always check before sensitive operations
5. **Log important actions** — use `log_action()` for audit trail
6. **Optimize queries** — use `select_related`, indexes
7. **Handle errors gracefully** — return appropriate HTTP status codes
8. **Document dependencies** — if you must couple modules, document it
9. **Prefer signals over direct calls** — for loose coupling between modules
10. **Use service classes** — for complex cross-module functionality

### Quick Reference

```python
# Register module
MODULE_META = {"slug": "my_module", ...}  # in apps.py

# Check permission
@require_permission("my_module", "view")
def my_view(request): ...

# Access user
user = request.user

# Access permissions
perms = request.moducore_permissions

# Log action
from core.audit import log_action
log_action(user.id, user.username, "my_module.action", detail="...")

# Query with permission filter
from modules.my_module.helpers import access_filter
qs = MyModel.objects.filter(**access_filter(user))

# Template permission check
{% if 'create' in permissions.my_module %}...{% endif %}

# Send signal (loose coupling)
from modules.my_module.signals import item_created
item_created.send(sender=MyModel, item=item, user=request.user)

# Call another module's service
from modules.sales_force.services import SalesForceService
ltv = SalesForceService.calculate_customer_lifetime_value(customer_id)
```

### Module Structure Checklist

- [ ] `apps.py` with `MODULE_META` and optional `ready()` method
- [ ] `models.py` with prefixed model names (`SfCustomer`)
- [ ] `helpers.py` with role checks, filters, utilities
- [ ] `views/` directory for complex modules (or single `views.py`)
- [ ] `urls.py` with URL patterns
- [ ] `templates/modules/<slug>/` for templates
- [ ] `seed.py` for default data (if needed)
- [ ] `templatetags/` for custom template filters (if needed)
- [ ] `services.py` for public API (if other modules need access)
- [ ] `signals.py` for event emission (if needed)
