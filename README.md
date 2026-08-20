# ModuCore Django

Django port of the ModuCore modular authentication system.

## Stack
- **Django 5.x** — web framework
- **dynaconf + settings.toml** — replaces config.py + env vars
- **BCrypt** — password hashing (via Django's `BCryptSHA256PasswordHasher`)
- **Django sessions** — replaces Flask session + PyJWT
- **SQLite** — default DB (swap to PostgreSQL via `settings.toml`)

## Setup

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Run migrations
python manage.py migrate

# 3. Seed default roles, users, and modules
python manage.py seed

# 4. Start the dev server
python manage.py runserver
```

Visit http://127.0.0.1:8000 — login with `superadmin / Admin@1234`
(you will be forced to change the password on first login).

## Configuration — settings.toml

All settings live in `settings.toml`. Switch environments with:
```bash
MODUCORE_ENV=production python manage.py runserver
```

Key settings:
```toml
[default]
secret_key = "change-me"
debug = true
installed_modules = ["sample_inventory", "reports"]
```

## Adding a New Module

1. Create `modules/<slug>/` with `apps.py`, `views.py`, `urls.py`
2. Set `MODULE_META` in `apps.py`
3. Add slug to `installed_modules` in `settings.toml`
4. Run `python manage.py makemigrations <slug>` (if the module has models)
5. Run `python manage.py migrate`
6. Restart the server

```python
# modules/mymodule/apps.py
from django.apps import AppConfig

class MyModuleConfig(AppConfig):
    name  = "modules.mymodule"
    label = "mymodule"

    MODULE_META = {
        "slug":       "mymodule",
        "name":       "My Module",
        "icon":       "box",
        "version":    "1.0.0",
        "menu_order": 30,
    }
```

## Permission Decorators

```python
from core.decorators import login_required, require_permission, admin_required

@login_required
def my_view(request): ...

@require_permission("mymodule", "create")
def create_something(request): ...

@admin_required
def admin_only(request): ...
```

## Project Structure

```
moducore_django/
├── settings.toml               ← all configuration (TOML)
├── manage.py
├── requirements.txt
├── moducore/
│   ├── settings.py             ← loads settings.toml via dynaconf
│   └── urls.py                 ← root URLs + auto module registration
├── core/                       ← auth, RBAC, middleware, audit
│   ├── models.py               ← User, Role, Module, RolePermission, AuditLog, NetworkNode
│   ├── backends.py             ← ModuleCoreAuthBackend (has_perm wired to RolePermission)
│   ├── middleware.py           ← NetworkGuardMiddleware + CurrentUserMiddleware
│   ├── decorators.py           ← @login_required, @require_permission, @admin_required
│   ├── audit.py                ← log_action()
│   ├── module_registry.py      ← startup sync + sidebar query
│   ├── context_processors.py   ← sidebar_modules, permissions injected into all templates
│   ├── views/                  ← auth, dashboard, admin, network, errors
│   ├── urls/                   ← auth, dashboard, admin, network
│   └── management/commands/seed.py
├── modules/
│   ├── sample_inventory/       ← example module
│   └── reports/                ← example module
├── templates/                  ← Django templates (ported from Jinja2)
└── static/css/style.css        ← unchanged from original
```

## Default Credentials

| Username    | Password     | Role        |
|-------------|--------------|-------------|
| superadmin  | Admin@1234   | super_admin |

Password change is forced on first login.
