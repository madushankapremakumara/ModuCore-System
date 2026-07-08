# Module Development Guide for ModuCore Django

A comprehensive deep-dive guide on creating modules in the ModuCore Django framework.

---

## Table of Contents

1. [Overview](#overview)
2. [Module Architecture](#module-architecture)
3. [Creating a New Module](#creating-a-new-module)
4. [Module Configuration (apps.py)](#module-configuration-appspy)
5. [Defining Models](#defining-models)
6. [Creating Views](#creating-views)
7. [URL Routing](#url-routing)
8. [Templates](#templates)
9. [Static Files](#static-files)
10. [Database Migrations](#database-migrations)
11. [Enabling the Module](#enabling-the-module)
12. [Complete Example: Creating a "Projects" Module](#complete-example-creating-a-projects-module)
13. [Best Practices](#best-practices)
14. [Troubleshooting](#troubleshooting)

---

## Overview

ModuCore is a modular Django-based authentication and role management system. Modules are self-contained Django apps that plug into the core system through a well-defined registration mechanism. Each module can define its own models, views, templates, URLs, and business logic while integrating seamlessly with the base system's authentication, authorization, and audit logging infrastructure.

### Key Characteristics

- **Self-contained**: Each module lives in `modules/<slug>/` with all its components
- **Auto-registered**: Modules are automatically discovered and registered at startup
- **Permission-aware**: All views integrate with the RBAC (Role-Based Access Control) system
- **Config-driven**: Module metadata is defined in `apps.py` and synced to the database

### Currently Installed Modules

As of this writing, `settings.toml` enables these six modules via `installed_modules` (in both the `[default]` and `[production]` sections):

| Slug | Name | Has Models? | Structure |
|------|------|-------------|-----------|
| `sample_inventory` | Inventory | No — stub `views.py` only | Simple |
| `reports` | Reports | No — stub `views.py` only | Simple |
| `sales_force` | Sales Force | Yes (`SfCustomer`, `SfSale`, `SfPayment`, `SfInvoice`, etc.) | Complex, split `views/` |
| `production` | Production | Yes | Complex |
| `inter_com` | Inter-Com | Yes | Complex, split `views/` |
| `social_leads` | Social Leads | Yes | Complex, split `views/` |

`sample_inventory` and `reports` are currently minimal placeholder modules — each has only an `apps.py`, `urls.py`, and a single `views.py` with one view rendering a static template. Neither defines any models, so the `Si`-prefix examples used later in this guide (e.g. `SiProduct`) are illustrative only and do not reflect code that exists in this repository. `sales_force` is the most fully-built module and is used as the primary real-world reference throughout this guide.

---

## Module Architecture

### Directory Structure

#### Simple Module Structure

For basic modules with few views:

```
modules/
└── your_module/
    ├── __init__.py           # Package marker
    ├── apps.py               # Module configuration & MODULE_META (REQUIRED)
    ├── models.py             # Database models (optional)
    ├── views.py              # View functions
    ├── urls.py               # URL patterns (REQUIRED if module has routes)
    ├── helpers.py            # Shared utility functions (optional)
    ├── seed.py               # Data seeding script (optional)
    ├── migrations/           # Auto-generated migrations
    │   ├── __init__.py
    │   └── 0001_initial.py
    └── templates/
        └── modules/
            └── your_module/
                └── *.html    # Module-specific templates
```

#### Complex Module Structure (Recommended for Large Modules)

For modules with many views (like `sales_force`), organize views into submodules:

```
modules/
└── sales_force/
    ├── __init__.py
    ├── apps.py               # MODULE_META + post_migrate signal for seeding
    ├── models.py             # All database models (SfStatus, SfCustomer, SfSale, etc.)
    ├── urls.py               # Main URL routing importing from views/
    ├── helpers.py            # Shared helpers (role checks, query filters, utilities)
    ├── seed.py               # Default data seeding (called post-migrate)
    ├── templatetags/
    │   ├── __init__.py
    │   └── sf_tags.py        # Custom template filters/tags
    ├── views/
    │   ├── __init__.py
    │   ├── sales.py          # Sale CRUD views
    │   ├── customers.py      # Customer management views
    │   ├── payments.py       # Payment & note views
    │   ├── invoices.py       # Invoice request/approval views
    │   ├── admin_views.py    # Admin-only views (banks, statuses)
    │   └── leaderboard.py    # Leaderboard feature views
    ├── migrations/
    │   ├── __init__.py
    │   └── 0001_initial.py
    └── templates/
        └── modules/
            └── sales_force/
                ├── index.html
                ├── sale_detail.html
                ├── sale_form.html
                ├── customers.html
                └── ...
```

### Module Lifecycle

1. **Discovery**: At startup, Django's app registry loads all apps listed in `INSTALLED_APPS`
2. **Registration**: `core/module_registry.py` reads `MODULE_META` from each AppConfig and syncs to the `Module` database table
3. **URL Mounting**: `moducore/urls.py` auto-discovers modules and mounts their URLs at `/m/<slug>/`
4. **Permission Resolution**: `core/middleware.py` builds per-user permission sets from `RolePermission` table
5. **Template Integration**: `core/context_processors.py` injects `sidebar_modules` for navigation

---

## Creating a New Module

### Step 1: Create the Module Directory

```bash
mkdir -p modules/my_module/templates/modules/my_module
touch modules/my_module/__init__.py
touch modules/my_module/apps.py
touch modules/my_module/views.py
touch modules/my_module/urls.py
```

### Step 2: Define MODULE_META in apps.py

The `MODULE_META` dictionary is the primary mechanism for module registration:

```python
# modules/my_module/apps.py
from django.apps import AppConfig


class MyModuleConfig(AppConfig):
    name = "modules.my_module"
    label = "my_module"  # Must be unique across all apps
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug":        "my_module",      # Unique identifier, used in URLs
        "name":        "My Module",      # Display name in sidebar
        "description": "Description of what this module does",
        "version":     "1.0.0",          # Semantic versioning
        "icon":        "box",            # Feather icon name
        "menu_order":  50,               # Sort order in sidebar (lower = higher)
    }
```

### MODULE_META Fields

| Field | Type | Required | Description |
|-------|------|----------|-------------|
| `slug` | string | **Yes** | Unique identifier. Used in URLs (`/m/my_module/`), permissions (`my_module.view`), and database lookups. Use lowercase with underscores. |
| `name` | string | **Yes** | Human-readable display name shown in sidebar and admin interface. |
| `description` | string | No | Brief description of module functionality. Shown in admin module list. |
| `version` | string | No | Module version (default: `"1.0.0"`). Useful for tracking updates. |
| `icon` | string | No | Feather icon name (default: `"grid"`). See [Feather Icons](https://feathericons.com/) for available icons. |
| `menu_order` | int | No | Sidebar sort order (default: `100`). Lower numbers appear first. |

---

## Defining Models

### Best Practices

1. **Prefix model names** with module slug abbreviation to avoid collisions (e.g., `SfCustomer` for Sales Force)
2. **Reference core User model** using `from core.models import User`
3. **Use standard Django ORM** patterns for relationships and queries
4. **Define `__str__` methods** for admin-friendly representations
5. **Add Meta ordering** for consistent query results

### Example Model

```python
# modules/my_module/models.py
from django.db import models
from core.models import User


class MmProject(models.Model):
    """Example project model for my_module."""
    
    STATUS_CHOICES = [
        ("planning", "Planning"),
        ("active", "Active"),
        ("completed", "Completed"),
        ("cancelled", "Cancelled"),
    ]
    
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20, 
        choices=STATUS_CHOICES, 
        default="planning"
    )
    budget = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    
    # Relationships to core User
    created_by = models.ForeignKey(
        User, 
        null=True, 
        blank=True, 
        on_delete=models.SET_NULL,
        related_name="mm_created_projects"
    )
    assigned_to = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="mm_assigned_projects"
    )
    
    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Project"
        verbose_name_plural = "Projects"
    
    def __str__(self):
        return f"{self.name} ({self.get_status_display()})"
    
    def progress_percentage(self):
        """Calculate project progress based on tasks."""
        total_tasks = self.tasks.count()
        if total_tasks == 0:
            return 0
        completed = self.tasks.filter(status="completed").count()
        return round((completed / total_tasks) * 100, 2)
```

### Model Naming Convention

Follow the pattern used in existing modules:
- `sales_force` → `SfCustomer`, `SfSale`, `SfPayment`
- `production` → uses a `Prod` prefix (e.g. `ProdOrder`, `ProdTimeline`)
- `inter_com` → uses an `Ic` prefix
- `social_leads` → uses the full `SocialLeads` prefix (e.g. `SocialLeadsLead`, `SocialLeadsNote`) rather than an abbreviation
- `sample_inventory` → currently has no models at all; if you add any, an `Si` prefix would follow the convention
- Your module `my_module` → `MmProject`, `MmTask`, etc.

---

## Creating Views

### Permission Decorators

All module views should use permission decorators for access control:

```python
from core.decorators import login_required, require_permission, admin_required


# Basic view with view permission
@require_permission("my_module", "view")
def index(request):
    return render(request, "modules/my_module/index.html")


# Create action requires create permission
@require_permission("my_module", "create")
def create_item(request):
    ...


# Edit action requires edit permission
@require_permission("my_module", "edit")
def edit_item(request, item_id):
    ...


# Delete action requires delete permission
@require_permission("my_module", "delete")
def delete_item(request, item_id):
    ...
```

### Available Decorators

| Decorator | Description |
|-----------|-------------|
| `@login_required` | Redirects to login if user not authenticated |
| `@require_permission(slug, action)` | Checks if user has specific module permission |
| `@admin_required` | Restricts to admin/super_admin roles |
| `@super_admin_required` | Restricts to super_admin only |

### Permission Actions

The system supports five standard actions:
- `view` — Read/list access
- `create` — Create new records
- `edit` — Modify existing records
- `delete` — Remove records
- `admin` — Administrative functions

### View Structure Example

```python
# modules/my_module/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Q
from core.decorators import require_permission
from .models import MmProject


@require_permission("my_module", "view")
def index(request):
    """List all projects visible to the current user."""
    search = request.GET.get("q", "").strip()
    
    qs = MmProject.objects.select_related("created_by", "assigned_to")
    
    # Filter by search query
    if search:
        qs = qs.filter(
            Q(name__icontains=search) |
            Q(description__icontains=search)
        )
    
    return render(request, "modules/my_module/project_list.html", {
        "projects": qs,
        "search": search,
    })


@require_permission("my_module", "create")
def project_create(request):
    """Create a new project."""
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            messages.error(request, "Project name is required.")
            return render(request, "modules/my_module/project_form.html", {
                "form": request.POST,
                "action": "create"
            })
        
        MmProject.objects.create(
            name=name,
            description=request.POST.get("description", "").strip(),
            status=request.POST.get("status", "planning"),
            budget=float(request.POST.get("budget", 0) or 0),
            created_by=request.user,
        )
        messages.success(request, "Project created successfully.")
        return redirect("mm_index")
    
    return render(request, "modules/my_module/project_form.html", {
        "form": {},
        "action": "create"
    })


@require_permission("my_module", "edit")
def project_edit(request, project_id):
    """Edit an existing project."""
    project = get_object_or_404(MmProject, pk=project_id)
    
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            messages.error(request, "Project name is required.")
            return render(request, "modules/my_module/project_form.html", {
                "form": request.POST,
                "project": project,
                "action": "edit"
            })
        
        project.name = name
        project.description = request.POST.get("description", "").strip()
        project.status = request.POST.get("status", "planning")
        project.budget = float(request.POST.get("budget", 0) or 0)
        project.save()
        
        messages.success(request, "Project updated successfully.")
        return redirect("mm_index")
    
    return render(request, "modules/my_module/project_form.html", {
        "form": {
            "name": project.name,
            "description": project.description,
            "status": project.status,
            "budget": project.budget,
        },
        "project": project,
        "action": "edit"
    })


@require_permission("my_module", "delete")
def project_delete(request, project_id):
    """Delete a project."""
    project = get_object_or_404(MmProject, pk=project_id)
    
    if request.method == "POST":
        project.delete()
        messages.success(request, "Project deleted successfully.")
        return redirect("mm_index")
    
    return render(request, "modules/my_module/project_confirm_delete.html", {
        "project": project
    })
```

### Helper Functions

For complex modules, create a `helpers.py` file:

```python
# modules/my_module/helpers.py
"""Shared helper functions for my_module views."""

from .models import MmProject


def is_project_manager(user):
    """Check if user has manager-level access."""
    role = (user.role_name or "").lower()
    return "admin" in role or "manager" in role


def get_visible_projects(user):
    """Return queryset of projects visible to user."""
    if is_project_manager(user):
        return MmProject.objects.all()
    return MmProject.objects.filter(
        assigned_to=user
    )
```

---

## URL Routing

### Basic URL Configuration

```python
# modules/my_module/urls.py
from django.urls import path
from . import views

app_name = "my_module"  # Optional but recommended for reverse()

urlpatterns = [
    # Index page
    path("", views.index, name="mm_index"),
    
    # CRUD operations
    path("projects/", views.index, name="mm_project_list"),
    path("projects/add/", views.project_create, name="mm_project_create"),
    path("projects/<int:project_id>/", views.project_detail, name="mm_project_detail"),
    path("projects/<int:project_id>/edit/", views.project_edit, name="mm_project_edit"),
    path("projects/<int:project_id>/delete/", views.project_delete, name="mm_project_delete"),
]
```

### URL Patterns

The root URLconf (`moducore/urls.py`) automatically mounts module URLs:

```python
# This happens automatically in moducore/urls.py
path(f"m/{slug}/", include(mod_urls))
```

So your module URLs will be accessible at:
- `/m/my_module/` → index
- `/m/my_module/projects/` → project list
- `/m/my_module/projects/add/` → create form
- `/m/my_module/projects/42/edit/` → edit project 42

### Complex Module URL Structure

For larger modules, organize views into subdirectories:

```
modules/sales_force/
├── views/
│   ├── __init__.py
│   ├── sales.py
│   ├── customers.py
│   ├── payments.py
│   ├── invoices.py
│   └── admin_views.py
└── urls.py
```

```python
# modules/sales_force/urls.py
from django.urls import path
from modules.sales_force.views import (
    sales, customers, payments, invoices, admin_views
)

urlpatterns = [
    # Sales pipeline
    path("", sales.index, name="sf_index"),
    path("sales/add/", sales.sale_add, name="sf_sale_add"),
    
    # Customers
    path("customers/", customers.customers, name="sf_customers"),
    path("customers/add/", customers.customer_add, name="sf_customer_add"),
    
    # Admin
    path("admin/banks/", admin_views.admin_banks, name="sf_admin_banks"),
]
```

---

## Templates

### Template Location

Module templates must be placed in:
```
templates/modules/<module_slug>/
```

### Base Template Extension

All module templates should extend `base.html`:

```html+django
{# templates/modules/my_module/project_list.html #}
{% extends "base.html" %}
{% block title %}Projects{% endblock %}
{% block page_title %}Projects{% endblock %}

{% block content %}
<div class="card">
    <div class="card-header d-flex justify-content-between align-items-center">
        <h5 class="mb-0">All Projects</h5>
        {% if 'create' in permissions.my_module %}
        <a href="{% url 'mm_project_create' %}" class="btn btn-primary">
            <i data-feather="plus"></i> New Project
        </a>
        {% endif %}
    </div>
    <div class="card-body">
        <!-- Content here -->
    </div>
</div>
{% endblock %}
```

### Available Context Variables

Injected by `core/context_processors.py`:

| Variable | Type | Description |
|----------|------|-------------|
| `current_user` | User or None | Currently logged-in user |
| `sidebar_modules` | list[Module] | Enabled modules user can access |
| `permissions` | dict | `{module_slug: set(actions)}` for current user |
| `node_pending` | bool | True if user's IP is pending network approval |
| `node_ip` | str | Client IP address |

### Checking Permissions in Templates

```html+django
{% if 'create' in permissions.my_module %}
    <a href="{% url 'mm_project_create' %}">Create</a>
{% endif %}

{% if 'edit' in permissions.my_module %}
    <a href="{% url 'mm_project_edit' project.id %}">Edit</a>
{% endif %}

{% if 'delete' in permissions.my_module %}
    <a href="{% url 'mm_project_delete' project.id %}">Delete</a>
{% endif %}
```

### Using Custom Template Tags

```html+django
{% load moducore_tags %}

{# Use custom template tags from core/templatetags/moducore_tags.py #}
```

---

## Static Files

### Location

Module-specific static files should go in:
```
static/modules/<module_slug>/
```

Or use the main static directories:
```
static/css/
static/js/
static/images/
```

### Referencing Static Files

```html+django
{% load static %}

<link rel="stylesheet" href="{% static 'css/style.css' %}">
<script src="{% static 'js/my_module.js' %}"></script>
<img src="{% static 'images/my_module/logo.png' %}" alt="Logo">
```

---

## Database Migrations

### Creating Migrations

After defining models:

```bash
python manage.py makemigrations my_module
python manage.py migrate
```

### Migration Best Practices

1. **Always test migrations** in a clean database before deploying
2. **Use descriptive migration names**:
   ```bash
   python manage.py makemigrations my_module --name add_budget_field
   ```
3. **Review generated migrations** before applying
4. **Run migrations after deployment** before starting the application

### Post-Migration Module Sync

After running migrations, the module registry automatically syncs `MODULE_META` to the database via the `post_migrate` signal in `core/apps.py`.

---

## Enabling the Module

### Step 1: Add to settings.toml

```toml
[default]
installed_modules = ["sample_inventory", "reports", "sales_force", "production", "inter_com", "social_leads", "my_module"]
```

### Step 2: Run Migrations

```bash
python manage.py makemigrations my_module  # If module has models
python manage.py migrate
```

### Step 3: Seed Module-Specific Data (Optional)

For modules that need default data (like statuses, categories, etc.), create a `seed.py` file:

```python
# modules/my_module/seed.py
DEFAULT_STATUSES = [
    ("Pending", "#ffc107", 1),
    ("Active", "#007bff", 2),
    ("Completed", "#28a745", 3),
]


def seed_statuses(sender, **kwargs):
    """Seed default statuses after migration."""
    try:
        from modules.my_module.models import MyStatus
        for name, color, order in DEFAULT_STATUSES:
            MyStatus.objects.get_or_create(
                name=name,
                defaults={"color": color, "order_index": order},
            )
    except Exception:
        pass
```

Then connect it in `apps.py`:

```python
# modules/my_module/apps.py
from django.apps import AppConfig
from django.db.models.signals import post_migrate


class MyModuleConfig(AppConfig):
    name = "modules.my_module"
    label = "my_module"
    
    MODULE_META = {...}
    
    def ready(self):
        from modules.my_module.seed import seed_statuses
        post_migrate.connect(seed_statuses, sender=self)
```

Also update `core/management/commands/seed.py` to include default permissions for your module:

```python
# In core/management/commands/seed.py
modules_data = [
    ("reports", "Reports", "...", "1.0.0", "bar-chart-2", True, 10),
    ("sample_inventory", "Inventory", "...", "1.0.0", "package", True, 20),
    ("my_module", "My Module", "Description", "1.0.0", "box", True, 50),
]
```

### Step 4: Restart Server

```bash
python manage.py runserver
```

Your module should now appear in the sidebar for users with appropriate permissions!

---

## Module Components Deep Dive

### apps.py - Module Configuration

The `apps.py` file is the primary entry point for module registration. It must contain:

1. **AppConfig class** with `name`, `label`, and `default_auto_field`
2. **MODULE_META dictionary** with module metadata
3. **Optional `ready()` method** for connecting signals

Example from `sales_force`:

```python
# modules/sales_force/apps.py
from django.apps import AppConfig
from django.db.models.signals import post_migrate


class SalesForceConfig(AppConfig):
    name  = "modules.sales_force"
    label = "sales_force"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug":        "sales_force",
        "name":        "Sales Force",
        "description": "Manage customers, sales pipeline, payments and follow-ups.",
        "version":     "1.0.0",
        "icon":        "briefcase",
        "menu_order":  40,
    }

    def ready(self):
        from modules.sales_force.seed import seed_statuses
        post_migrate.connect(seed_statuses, sender=self)
```

### models.py - Database Models

Key conventions for models:

1. **Prefix model names** with module abbreviation (e.g., `SfCustomer`, `SfSale`)
2. **Use ForeignKey to core User** for audit trails
3. **Define related_name** with module prefix to avoid conflicts
4. **Add Meta ordering** for consistent query results

Example from `sales_force`:

```python
# modules/sales_force/models.py
from django.db import models
from core.models import User

CURRENCY = "LKR"  # Module-level constant


class SfCustomer(models.Model):
    name       = models.CharField(max_length=200)
    phone      = models.CharField(max_length=50, blank=True, default="")
    email      = models.EmailField(blank=True, default="")
    company    = models.CharField(max_length=200, blank=True, default="")
    address    = models.TextField(blank=True, default="")
    notes      = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_customers"  # Prefixed to avoid conflicts
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class SfSale(models.Model):
    sale_ref             = models.CharField(max_length=30, unique=True, null=True, blank=True)
    name                 = models.CharField(max_length=300)
    description          = models.TextField(blank=True, default="")
    total_amount         = models.FloatField(default=0)
    status               = models.ForeignKey(
        SfStatus, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sales"
    )
    customer             = models.ForeignKey(
        SfCustomer, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sales"
    )
    assigned_to          = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_assigned_sales"
    )
    created_by           = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sf_created_sales"
    )
    # ... more fields ...

    class Meta:
        ordering = ["-created_at"]

    def paid_amount(self):
        """Method to calculate paid amount from related payments."""
        return self.payments.aggregate(total=models.Sum("amount"))["total"] or 0.0

    def balance(self):
        """Method to calculate remaining balance."""
        return self.total_amount - self.paid_amount()
```

### helpers.py - Shared Utility Functions

The `helpers.py` file contains shared logic used across multiple views:

1. **Role checking functions** (`is_manager`, `is_lb_admin`)
2. **Query filter helpers** (`access_filter` for permission-based filtering)
3. **Data processing utilities** (`parse_charges`, `calc_total`)
4. **Notification helpers** (`notify`, `notify_admins`)
5. **Business logic functions** (`make_invoice`, `generate_ref`)

Example from `sales_force`:

```python
# modules/sales_force/helpers.py
from django.db.models import Sum
from modules.sales_force.models import SfSale, SfStatus, SfCustomer, SfPayment, SfNotification
from core.models import User


def is_manager(user) -> bool:
    """Check if user has manager-level access."""
    role = (user.role_name or "").lower()
    return "admin" in role or "manager" in role


def access_filter(user):
    """Return filter kwargs that restrict data based on user role."""
    if is_manager(user):
        return {}  # Managers see all
    return {"assigned_to": user}  # Agents see only their records


def get_sale_with_amounts(sale_id, user):
    """Fetch a sale with paid/balance annotations respecting permissions."""
    qs = (
        SfSale.objects
        .select_related("status", "customer", "assigned_to")
        .annotate(paid=Sum("payments__amount"))
        .filter(pk=sale_id)
        .filter(**access_filter(user))
    )
    sale = qs.first()
    if sale:
        sale.paid_amount = sale.paid or 0.0
        sale.balance = sale.total_amount - sale.paid_amount
    return sale


def calc_total(post):
    """Parse pricing fields from POST data and calculate totals."""
    errors = []
    try:
        unit_price = float(post.get("unit_price") or 0)
        quantity = float(post.get("quantity") or 1)
    except ValueError:
        errors.append("Unit price and quantity must be valid numbers.")
        return 0, 1, 0, "percent", 0, 0, errors
    
    # ... calculation logic ...
    return unit_price, quantity, discount, discount_type, discount_amount, total, errors
```

### views/ Subdirectory - View Organization

For complex modules, split views into logical submodules:

```
modules/sales_force/views/
├── __init__.py       # Empty or export key functions
├── sales.py          # Sale CRUD operations
├── customers.py      # Customer management
├── payments.py       # Payment & note handling
├── invoices.py       # Invoice requests & approvals
├── admin_views.py    # Admin-only configuration
└── leaderboard.py    # Leaderboard feature
```

Each view file imports decorators from core and uses helpers:

```python
# modules/sales_force/views/sales.py
from core.decorators import require_permission, login_required
from modules.sales_force.models import SfSale, SfStatus, SfCustomer
from modules.sales_force.helpers import (
    is_manager, access_filter, get_sale_with_amounts,
    generate_ref, save_prod_image, calc_total, ...
)


@require_permission("sales_force", "view")
def index(request):
    user = request.user
    qs = SfSale.objects.filter(**access_filter(user)).exclude(status__name="Finished")
    # ... render template ...


@require_permission("sales_force", "create")
def sale_add(request):
    if request.method == "POST":
        # Validate and create sale
        # Log action via core.audit.log_action
        ...
```

### urls.py - URL Routing

The `urls.py` imports views and defines URL patterns:

```python
# modules/sales_force/urls.py
from django.urls import path
from modules.sales_force.views import sales, customers, payments, invoices, admin_views, leaderboard

urlpatterns = [
    # Pipeline
    path("", sales.index, name="sf_index"),
    path("finished/", sales.finished_sales, name="sf_finished"),
    
    # Sales CRUD
    path("sales/add/", sales.sale_add, name="sf_sale_add"),
    path("sales/<int:sale_id>/", sales.sale_detail, name="sf_sale_detail"),
    path("sales/<int:sale_id>/edit/", sales.sale_edit, name="sf_sale_edit"),
    
    # Customers
    path("customers/", customers.customers, name="sf_customers"),
    path("customers/add/", customers.customer_add, name="sf_customer_add"),
    
    # Invoices
    path("invoices/", invoices.invoices, name="sf_invoices"),
    path("sales/<int:sale_id>/invoice/request/", invoices.invoice_request, name="sf_invoice_request"),
    
    # Admin
    path("admin/banks/", admin_views.admin_banks, name="sf_admin_banks"),
    path("admin/statuses/", admin_views.admin_statuses, name="sf_admin_statuses"),
    
    # Leaderboard
    path("leaderboard/", leaderboard.leaderboard, name="sf_leaderboard"),
]
```

URLs are auto-mounted at `/m/<module_slug>/` by the core system.

### templatetags/ - Custom Template Filters

Modules can define custom template tags for reusable formatting:

```python
# modules/sales_force/templatetags/sf_tags.py
from django import template

register = template.Library()


@register.filter
def currency_fmt(value, decimals=0):
    """Format number with comma separators."""
    try:
        if decimals:
            return f"{float(value):,.{int(decimals)}f}"
        return f"{float(value):,.0f}"
    except (ValueError, TypeError):
        return "0"


@register.simple_tag
def pct_of(paid, total):
    """Calculate payment percentage."""
    try:
        if float(total) <= 0:
            return 0
        return min(100, max(0, float(paid) / float(total) * 100))
    except (ValueError, TypeError, ZeroDivisionError):
        return 0
```

Usage in templates:
```html+django
{% load sf_tags %}
{{ amount|currency_fmt }}
{% pct_of paid total as percentage %}
```

### seed.py - Default Data Seeding

The `seed.py` file provides initial data after migrations:

```python
# modules/sales_force/seed.py
DEFAULT_STATUSES = [
    ("Pending", "#ffc107", 1),
    ("Quotation", "#6f42c1", 2),
    ("Confirmed", "#007bff", 3),
    ("On Design", "#fd7e14", 4),
    ("On Production", "#20c997", 5),
    ("Fully Paid", "#28a745", 6),
    ("Finished", "#343a40", 7),
]


def seed_statuses(sender, **kwargs):
    """Seed default statuses. Safe to call multiple times."""
    try:
        from modules.sales_force.models import SfStatus
        for name, color, order in DEFAULT_STATUSES:
            SfStatus.objects.get_or_create(
                name=name,
                defaults={"color": color, "order_index": order, "is_system": True},
            )
    except Exception:
        pass
```

---

## Complete Example: Creating a "Projects" Module

> **Note:** The `projects` module used in this walkthrough is a hypothetical, from-scratch example built to demonstrate the full workflow end-to-end. It does not exist in this repository — for a real, working module to read alongside this example, look at `modules/sales_force/` (complex, split `views/`) or `modules/production/` (complex, single-directory views).

Let's create a complete module from scratch:

### 1. Directory Structure

```bash
cd /workspace
mkdir -p modules/projects/templates/modules/projects
mkdir -p modules/projects/migrations
touch modules/projects/__init__.py
touch modules/projects/apps.py
touch modules/projects/models.py
touch modules/projects/views.py
touch modules/projects/urls.py
touch modules/projects/helpers.py
touch modules/projects/migrations/__init__.py
```

### 2. apps.py

```python
# modules/projects/apps.py
from django.apps import AppConfig


class ProjectsConfig(AppConfig):
    name = "modules.projects"
    label = "projects"
    default_auto_field = "django.db.models.BigAutoField"

    MODULE_META = {
        "slug": "projects",
        "name": "Projects",
        "description": "Manage projects, tasks, and team assignments",
        "version": "1.0.0",
        "icon": "folder",
        "menu_order": 30,
    }
```

### 3. models.py

```python
# modules/projects/models.py
from django.db import models
from core.models import User


class ProjectStatus(models.Model):
    name = models.CharField(max_length=50, unique=True)
    color = models.CharField(max_length=20, default="#6c757d")
    order_index = models.IntegerField(default=0)
    
    class Meta:
        ordering = ["order_index"]
    
    def __str__(self):
        return self.name


class Project(models.Model):
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    status = models.ForeignKey(
        ProjectStatus, 
        null=True, 
        blank=True, 
        on_delete=models.SET_NULL,
        related_name="projects"
    )
    budget = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    
    created_by = models.ForeignKey(
        User, 
        null=True, 
        blank=True, 
        on_delete=models.SET_NULL,
        related_name="created_projects"
    )
    assigned_to = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_projects"
    )
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ["-created_at"]
    
    def __str__(self):
        return self.name
    
    def progress(self):
        total = self.tasks.count()
        if total == 0:
            return 0
        completed = self.tasks.filter(is_complete=True).count()
        return round((completed / total) * 100, 2)


class Task(models.Model):
    project = models.ForeignKey(
        Project, 
        on_delete=models.CASCADE, 
        related_name="tasks"
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    is_complete = models.BooleanField(default=False)
    due_date = models.DateField(null=True, blank=True)
    assigned_to = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_tasks"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ["due_date", "id"]
    
    def __str__(self):
        return f"{self.project.name} - {self.title}"
```

### 4. helpers.py

```python
# modules/projects/helpers.py
"""Helper functions for projects module."""


def is_project_manager(user):
    """Check if user can manage all projects."""
    role = (user.role_name or "").lower()
    return "admin" in role or "manager" in role


def get_visible_projects(user):
    """Get projects visible to user based on role."""
    from .models import Project
    
    if is_project_manager(user):
        return Project.objects.all()
    return Project.objects.filter(
        assigned_to=user
    )
```

### 5. views.py

```python
# modules/projects/views.py
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Count, Q
from core.decorators import require_permission
from .models import Project, Task, ProjectStatus
from .helpers import get_visible_projects, is_project_manager


@require_permission("projects", "view")
def index(request):
    """Dashboard showing all visible projects."""
    search = request.GET.get("q", "").strip()
    status_id = request.GET.get("status", "")
    
    qs = get_visible_projects(request.user).select_related(
        "status", "created_by", "assigned_to"
    ).annotate(task_count=Count("tasks"))
    
    if search:
        qs = qs.filter(
            Q(name__icontains=search) |
            Q(description__icontains=search)
        )
    
    if status_id:
        qs = qs.filter(status_id=status_id)
    
    return render(request, "modules/projects/index.html", {
        "projects": qs,
        "statuses": ProjectStatus.objects.all(),
        "search": search,
        "selected_status": status_id,
    })


@require_permission("projects", "create")
def project_create(request):
    """Create a new project."""
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            messages.error(request, "Project name is required.")
            return render(request, "modules/projects/project_form.html", {
                "form": request.POST,
                "action": "create"
            })
        
        Project.objects.create(
            name=name,
            description=request.POST.get("description", "").strip(),
            status_id=request.POST.get("status_id") or None,
            budget=float(request.POST.get("budget", 0) or 0),
            created_by=request.user,
        )
        messages.success(request, "Project created successfully.")
        return redirect("projects_index")
    
    return render(request, "modules/projects/project_form.html", {
        "form": {},
        "action": "create",
        "statuses": ProjectStatus.objects.all(),
    })


@require_permission("projects", "edit")
def project_edit(request, project_id):
    """Edit an existing project."""
    project = get_object_or_404(Project, pk=project_id)
    
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            messages.error(request, "Project name is required.")
            return render(request, "modules/projects/project_form.html", {
                "form": request.POST,
                "project": project,
                "action": "edit"
            })
        
        project.name = name
        project.description = request.POST.get("description", "").strip()
        project.status_id = request.POST.get("status_id") or None
        project.budget = float(request.POST.get("budget", 0) or 0)
        project.save()
        
        messages.success(request, "Project updated successfully.")
        return redirect("projects_index")
    
    return render(request, "modules/projects/project_form.html", {
        "form": {
            "name": project.name,
            "description": project.description,
            "status_id": project.status_id,
            "budget": project.budget,
        },
        "project": project,
        "action": "edit",
        "statuses": ProjectStatus.objects.all(),
    })
```

### 6. urls.py

```python
# modules/projects/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="projects_index"),
    path("add/", views.project_create, name="projects_create"),
    path("<int:project_id>/edit/", views.project_edit, name="projects_edit"),
]
```

### 7. Templates

```html+django
{# templates/modules/projects/index.html #}
{% extends "base.html" %}
{% block title %}Projects{% endblock %}
{% block page_title %}Projects{% endblock %}

{% block content %}
<div class="card">
    <div class="card-header d-flex justify-content-between align-items-center">
        <h5 class="mb-0">All Projects</h5>
        {% if 'create' in permissions.projects %}
        <a href="{% url 'projects_create' %}" class="btn btn-primary">
            <i data-feather="plus"></i> New Project
        </a>
        {% endif %}
    </div>
    <div class="card-body">
        <table class="table">
            <thead>
                <tr>
                    <th>Name</th>
                    <th>Status</th>
                    <th>Budget</th>
                    <th>Tasks</th>
                    <th>Actions</th>
                </tr>
            </thead>
            <tbody>
                {% for project in projects %}
                <tr>
                    <td>{{ project.name }}</td>
                    <td>
                        <span class="badge" style="background-color: {{ project.status.color|default:'#6c757d' }}">
                            {{ project.status.name|default:'No Status' }}
                        </span>
                    </td>
                    <td>${{ project.budget }}</td>
                    <td>{{ project.task_count }}</td>
                    <td>
                        {% if 'edit' in permissions.projects %}
                        <a href="{% url 'projects_edit' project.id %}" class="btn btn-sm btn-outline-primary">
                            Edit
                        </a>
                        {% endif %}
                    </td>
                </tr>
                {% empty %}
                <tr>
                    <td colspan="5" class="text-center text-muted">No projects found.</td>
                </tr>
                {% endfor %}
            </tbody>
        </table>
    </div>
</div>
{% endblock %}
```

### 8. Enable Module

Add to `settings.toml`:

```toml
[default]
installed_modules = ["sample_inventory", "reports", "sales_force", "production", "inter_com", "social_leads", "projects"]
```

### 9. Run Migrations

```bash
python manage.py makemigrations projects
python manage.py migrate
python manage.py seed  # To create default permissions
```

---

## Best Practices

### Code Organization

1. **Keep modules self-contained** — minimize cross-module dependencies
2. **Use helpers.py** for shared logic within a module
3. **Split views into submodules** for complex modules (like `sales_force`)
4. **Prefix models** with module abbreviation to avoid naming conflicts

### Security

1. **Always use permission decorators** on views
2. **Check permissions in templates** before showing action buttons
3. **Validate all user input** in forms
4. **Use parameterized queries** (Django ORM does this by default)
5. **Log sensitive actions** using `core.audit.log_action()`

### Performance

1. **Use `select_related()`** for foreign key optimization
2. **Use `prefetch_related()`** for many-to-many relationships
3. **Add database indexes** on frequently queried fields
4. **Paginate large result sets**

### Testing

1. **Test with different roles** (super_admin, admin, viewer)
2. **Verify permission checks** work correctly
3. **Test edge cases** (empty data, invalid input)
4. **Run migrations on clean database** before deployment

---

## Troubleshooting

### Module Not Appearing in Sidebar

1. Check `MODULE_META` is defined in `apps.py`
2. Verify module slug is in `installed_modules` in `settings.toml`
3. Run `python manage.py migrate` to sync module to database
4. Check user has at least `view` permission for the module
5. Restart the development server

### Permission Denied Errors

1. Verify user role has permissions in `RolePermission` table
2. Check decorator syntax: `@require_permission("slug", "action")`
3. Ensure module is enabled (`is_enabled=True` in Module table)
4. Super admins bypass all permission checks

### URL Not Found (404)

1. Verify `urls.py` exists in module directory
2. Check URL pattern matches the requested path
3. Ensure module is listed in `installed_modules`
4. Restart server after adding new URLs

### Migration Errors

1. Delete problematic migration files (keep `__init__.py`)
2. Run `python manage.py makemigrations <module>` again
3. For fresh development: delete `db.sqlite3` and re-migrate

### Import Errors

1. Use absolute imports: `from modules.my_module.models import MyModel`
2. Ensure `__init__.py` files exist in all directories
3. Check app label in `apps.py` matches directory structure

---

## Summary

Creating a module in ModuCore involves:

1. **Create directory structure** under `modules/<slug>/`
2. **Define `MODULE_META`** in `apps.py`
3. **Create models** (optional) with proper relationships
4. **Implement views** with permission decorators
5. **Configure URLs** in `urls.py`
6. **Create templates** extending `base.html`
7. **Add module to `settings.toml`**
8. **Run migrations** and seed data
9. **Restart server**

The framework handles automatic registration, URL mounting, permission resolution, and sidebar integration, allowing you to focus on business logic.
