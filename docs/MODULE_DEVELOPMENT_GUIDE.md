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

---

## Module Architecture

### Directory Structure

```
modules/
└── your_module/
    ├── __init__.py           # Package marker
    ├── apps.py               # Module configuration & MODULE_META (REQUIRED)
    ├── models.py             # Database models (optional)
    ├── views.py              # View functions (or views/ subdirectory for complex modules)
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
- `sample_inventory` → (would use `Si` prefix)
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
installed_modules = ["sample_inventory", "reports", "sales_force", "my_module"]
```

### Step 2: Run Migrations

```bash
python manage.py makemigrations my_module  # If module has models
python manage.py migrate
```

### Step 3: Seed Default Permissions (Optional)

Update `core/management/commands/seed.py` to include default permissions for your module:

```python
# In seed.py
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

## Complete Example: Creating a "Projects" Module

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
installed_modules = ["sample_inventory", "reports", "sales_force", "projects"]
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
