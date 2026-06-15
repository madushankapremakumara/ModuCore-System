# ModuCore — Modular Authentication System

A Flask-based authentication platform with dynamic module loading, role-based access control (RBAC), and action-level permissions.

## Quick Start

```bash
# 1. Create virtual environment
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the app (DB is auto-created on first launch)
python app.py
```

Visit: http://localhost:8000

**Default credentials:**
- Username: `superadmin`
- Password: `Admin@1234`
- You will be forced to change the password on first login.

---

## Project Structure

```
modular_auth_system/
├── app.py                    # Flask entry point + factory
├── config.py                 # All configuration
├── requirements.txt
│
├── core/
│   ├── auth.py               # Login, logout, JWT, session, permissions
│   ├── decorators.py         # @login_required, @require_permission, @admin_required
│   ├── user_manager.py       # CRUD: users
│   ├── role_manager.py       # CRUD: roles + permissions
│   ├── module_loader.py      # Dynamic module discovery + registration
│   ├── module_installer.py   # Module install/update/uninstall
│   ├── network_manager.py    # IP/MAC access control
│   └── audit.py              # Audit log writer
│
├── db/
│   ├── schema.sql            # Table definitions
│   ├── seed.py               # Default data (roles, superadmin, modules)
│   └── database.py           # SQLite helpers (query, execute)
│
├── routes/
│   ├── auth_routes.py        # /login  /logout  /change-password
│   ├── dashboard_routes.py   # /
│   ├── admin_routes.py       # /admin/*
│   ├── network_routes.py     # Network node management
│   └── installer_routes.py   # Module installation UI
│
├── modules/                  # Pluggable feature modules
│   ├── production/           # Production management module
│   ├── sales_force/          # Sales force module
│   └── inter_com/            # Internal communication module
│
├── templates/                # Jinja2 templates
│   ├── base.html             # Shell (sidebar, topbar, flash)
│   ├── auth/
│   ├── dashboard/
│   ├── admin/
│   ├── modules/
│   └── errors/
│
└── static/
    └── css/style.css
```

---

## Adding a New Module

1. Create a folder: `modules/your_module_name/`
2. Create `__init__.py` with this structure:

```python
from flask import Blueprint, render_template
from core.decorators import require_permission

MODULE_META = {
    "slug":        "your_module_name",   # must match folder name
    "name":        "Your Module",
    "description": "What it does.",
    "version":     "1.0.0",
    "icon":        "feather-icon-name",  # any Feather icon slug
}

blueprint = Blueprint("your_module_name", __name__,
                      template_folder="templates")

@blueprint.route("/")
@require_permission("your_module_name", "view")
def index():
    return render_template("modules/your_module_name/index.html")
```

3. Create `templates/modules/your_module_name/index.html`
4. Restart the app — the module is auto-discovered, registered in DB, and appears in the sidebar.
5. Go to **Admin → Roles → Permissions** to grant access to roles.

---

## Role System

| Role        | Managed by    | Notes                                    |
|-------------|---------------|------------------------------------------|
| super_admin | Hardcoded     | All access, cannot be edited/deleted     |
| admin       | System        | User/role/module management              |
| Custom roles| Admin/SA      | Any name, any module+action combination  |

**5 action types per module:** `view` · `create` · `edit` · `delete` · `admin`

The `admin` action is reserved for super_admin only (module-level config).

---

## Environment Variables

| Variable          | Default                     | Description              |
|-------------------|-----------------------------|--------------------------|
| `SECRET_KEY`      | (insecure default)          | Flask session secret     |
| `DB_PATH`         | `db/app.db`                 | SQLite file location     |
| `JWT_EXPIRY_HOURS`| `8`                         | Session token lifetime   |
| `FLASK_DEBUG`     | `0`                         | Enable debug mode        |

---

## Production Checklist

- [ ] Set a strong `SECRET_KEY` environment variable
- [ ] Change the default `superadmin` password
- [ ] Run behind a WSGI server: `gunicorn app:create_app()`
- [ ] Set up HTTPS (nginx + certbot)
- [ ] Back up the SQLite `db/app.db` file regularly
