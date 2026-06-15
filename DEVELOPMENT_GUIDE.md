# ModuCore Development Guide

A comprehensive guide for developing with the ModuCore modular authentication system.

---

## Table of Contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Getting Started](#getting-started)
4. [Core Components](#core-components)
5. [Creating Custom Modules](#creating-custom-modules)
6. [Database & Migrations](#database--migrations)
7. [Authentication & Authorization](#authentication--authorization)
8. [Network Access Control](#network-access-control)
9. [Best Practices](#best-practices)
10. [Troubleshooting](#troubleshooting)

---

## Overview

**ModuCore** is a Flask-based authentication platform featuring:
- Dynamic module loading system
- Role-Based Access Control (RBAC) with 5 action types per module
- Action-level permissions (`view`, `create`, `edit`, `delete`, `admin`)
- Network-based access control by IP/MAC address
- Audit logging for all actions
- Module migration system for database schema management

### Key Features

| Feature | Description |
|---------|-------------|
| **Modular Architecture** | Plug-and-play modules auto-discovered at startup |
| **Role System** | Built-in `super_admin` and `admin` roles + custom roles |
| **Permission Actions** | 5 actions per module: view, create, edit, delete, admin |
| **Network Security** | IP/MAC-based node registration and access control |
| **Audit Trail** | Complete logging of user actions with IP tracking |
| **Migration System** | Version-controlled database schema changes per module |

---

## Architecture

### Project Structure

```
modular_auth_system/
├── app.py                    # Flask application factory
├── config.py                 # Configuration settings
├── requirements.txt          # Python dependencies
│
├── core/                     # Core system components
│   ├── auth.py               # Authentication (login, JWT, sessions)
│   ├── decorators.py         # Route decorators (@login_required, etc.)
│   ├── user_manager.py       # User CRUD operations
│   ├── role_manager.py       # Role and permission management
│   ├── module_loader.py      # Dynamic module discovery
│   ├── module_installer.py   # Module install/update/uninstall
│   ├── network_manager.py    # IP/MAC access control
│   └── audit.py              # Audit logging
│
├── db/                       # Database layer
│   ├── schema.sql            # Main database schema
│   ├── seed.py               # Initial data (roles, superadmin)
│   └── database.py           # SQLite helper functions
│
├── routes/                   # System route blueprints
│   ├── auth_routes.py        # /login, /logout, /change-password
│   ├── dashboard_routes.py   # Dashboard home
│   ├── admin_routes.py       # /admin/* (user/role/module mgmt)
│   ├── network_routes.py     # Network node management
│   └── installer_routes.py   # Module installation UI
│
├── modules/                  # Pluggable feature modules
│   ├── production/           # Production management module
│   ├── sales_force/          # Sales force module
│   └── <your_module>/        # Your custom module here
│
├── templates/                # Jinja2 HTML templates
│   ├── base.html             # Base layout (sidebar, topbar)
│   ├── auth/                 # Login, password change
│   ├── dashboard/            # Dashboard views
│   ├── admin/                # Admin panel views
│   ├── modules/              # Module-specific templates
│   └── errors/               # Error pages (403, 404, 500)
│
└── static/                   # Static assets
    └── css/style.css         # Application styles
```

### Request Flow

1. **Request arrives** → `app.before_request` runs
2. **Network check** → IP validated against `network_nodes` table
3. **User loading** → Session/JWT decoded, user loaded into `g.user`
4. **Route handler** → Decorators check permissions
5. **Response** → Template rendered with `current_user`, `permissions`, `sidebar_modules`

---

## Getting Started

### Prerequisites

- Python 3.8+
- pip (Python package manager)

### Installation

```bash
# 1. Clone/navigate to project
cd /workspace

# 2. Create virtual environment
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the application
python app.py
```

The application will start on:
- Local: http://127.0.0.1:8000
- Network: http://<your-ip>:8000

### Default Credentials

| Username | Password | Notes |
|----------|----------|-------|
| `superadmin` | `Admin@1234` | Forced password change on first login |

**Important:** The application runs on port **8000** by default:
- Local access: http://127.0.0.1:8000
- Network access: http://\<your-ip\>:8000

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `SECRET_KEY` | `change-me-in-production-please` | Flask session secret |
| `DB_PATH` | `db/app.db` | SQLite database file location |
| `JWT_EXPIRY_HOURS` | `8` | Session token lifetime |
| `FLASK_DEBUG` | `0` | Enable debug mode (1 = enabled) |

**Production Setup:**
```bash
export SECRET_KEY="your-secure-random-key-here"
export FLASK_DEBUG=0
gunicorn app:create_app()
```

---

## Core Components

### 1. Authentication (`core/auth.py`)

Handles user authentication, session management, and permission checking.

#### Key Functions

```python
# Hash a plain text password
hash_password(plain: str) -> str

# Verify password against hash
check_password(plain: str, hashed: str) -> bool

# Create JWT token for user
create_token(user_id: int) -> str

# Decode and validate JWT token
decode_token(token: str) -> dict | None

# Attempt login with credentials
attempt_login(username: str, password: str, ip: str) -> (user, error)

# Store user in session
login_user(user_row, response=None)

# Clear session and log logout
logout_user()

# Load current user from session into g.user
load_current_user()

# Get current user object
current_user() -> dict

# Check if current user has permission
has_permission(module_slug: str, action: str) -> bool

# Check if user can view module
can_access_module(module_slug: str) -> bool
```

#### Usage Example

```python
from core.auth import current_user, has_permission

# In a route handler
user = current_user()
if has_permission("reports", "create"):
    # User can create reports
    pass
```

### 2. Decorators (`core/decorators.py`)

Route-level permission enforcement.

```python
@login_required
def protected_route():
    """Redirects to login if not authenticated."""

@require_permission("module_slug", "action")
def restricted_route():
    """Returns 403 if user lacks permission."""

@admin_required
def admin_only_route():
    """Restricts to admin and super_admin roles."""

@super_admin_required
def super_admin_only_route():
    """Restricts to super_admin only."""
```

#### Usage Example

```python
from flask import Blueprint, render_template
from core.decorators import require_permission, login_required

blueprint = Blueprint("mymodule", __name__)

@blueprint.route("/")
@login_required
@require_permission("mymodule", "view")
def index():
    return render_template("modules/mymodule/index.html")

@blueprint.route("/create", methods=["POST"])
@require_permission("mymodule", "create")
def create_item():
    # Only users with 'create' permission reach here
    pass
```

### 3. Module Loader (`core/module_loader.py`)

Auto-discovers and registers modules from the `modules/` directory.

#### How It Works

1. Scans `modules/` for packages (folders with `__init__.py`)
2. Imports each module
3. Reads `MODULE_META` dictionary
4. Registers/updates module in database
5. Registers Flask blueprint with URL prefix `/m/{slug}`

#### Module Metadata Format

```python
MODULE_META = {
    "slug":        "my_module",      # Must match folder name
    "name":        "My Module",      # Display name
    "description": "What it does",   # Description
    "version":     "1.0.0",          # Semantic version
    "icon":        "package",        # Feather icon name
}
```

### 4. Module Installer (`core/module_installer.py`)

Handles module installation lifecycle:

```python
# Full install pipeline
install_module(zip_path: Path, actor_id: int) -> dict

# Validation step
validate_zip(zip_path: Path) -> (ok, error, slug)

# Extraction step
extract_module(zip_path: Path, slug: str) -> (ok, error)

# Migration step
run_migrations(slug: str) -> (ok, error, applied_files)

# Registration step
register_module_in_db(slug: str, actor_id: int) -> module_id

# Uninstall
uninstall_module(module_id: int, drop_data: bool, actor_id: int) -> (ok, error)
```

### 5. Database Helpers (`db/database.py`)

SQLite utility functions:

```python
# Get database connection
get_connection() -> sqlite3.Connection

# Execute a query and return results
query(sql: str, params: tuple = (), one: bool = False) -> list | dict

# Execute without returning results
execute(sql: str, params: tuple = ()) -> int (lastrowid)

# Initialize database (create tables)
init_db()
```

### 6. Audit Logger (`core/audit.py`)

Logs all significant actions:

```python
log_action(
    user_id: int,
    username: str,
    action: str,        # e.g., "auth.login", "user.create"
    target: str,        # e.g., "user:5", "module:reports"
    detail: str = None, # Additional context
    ip: str = None
)
```

---

## Creating Custom Modules

### Step-by-Step Guide

#### 1. Create Module Directory

```bash
mkdir -p modules/my_module/{templates/modules/my_module,migrations}
touch modules/my_module/__init__.py
touch modules/my_module/templates/modules/my_module/index.html
touch modules/my_module/migrations/001_create_tables.sql
```

#### 2. Define Module Entry Point (`modules/my_module/__init__.py`)

```python
"""
My Module — Description of what your module does
"""

from flask import Blueprint, render_template, request, redirect, url_for, flash, g
from core.decorators import require_permission
from db.database import query, execute

# Module metadata (required)
MODULE_META = {
    "slug":        "my_module",
    "name":        "My Module",
    "description": "Manages my custom functionality.",
    "version":     "1.0.0",
    "icon":        "package",  # Feather icon name
}

# Create blueprint (required)
blueprint = Blueprint("my_module", __name__, template_folder="templates")


# Optional: Permission decorator shortcut
def _require(action):
    from functools import wraps
    def decorator(f):
        guarded = require_permission("my_module", action)(f)
        @wraps(f)
        def wrapped(*args, **kwargs):
            user = getattr(g, 'user', None)
            if user and user.get('role_name') == 'super_admin':
                return f(*args, **kwargs)
            return guarded(*args, **kwargs)
        return wrapped
    return decorator


# Routes
@blueprint.route("/")
@_require("view")
def index():
    """List all items."""
    items = query("SELECT * FROM my_module_items ORDER BY created_at DESC")
    return render_template("modules/my_module/index.html", items=items)


@blueprint.route("/create", methods=["GET", "POST"])
@_require("create")
def create_item():
    """Create a new item."""
    if request.method == "POST":
        name = request.form.get("name")
        execute("INSERT INTO my_module_items (name) VALUES (?)", (name,))
        flash("Item created successfully!", "success")
        return redirect(url_for("my_module.index"))
    return render_template("modules/my_module/create.html")


@blueprint.route("/<int:item_id>/edit", methods=["GET", "POST"])
@_require("edit")
def edit_item(item_id):
    """Edit an existing item."""
    item = query("SELECT * FROM my_module_items WHERE id = ?", (item_id,), one=True)
    if not item:
        flash("Item not found.", "error")
        return redirect(url_for("my_module.index"))
    
    if request.method == "POST":
        name = request.form.get("name")
        execute("UPDATE my_module_items SET name = ? WHERE id = ?", (name, item_id))
        flash("Item updated successfully!", "success")
        return redirect(url_for("my_module.index"))
    
    return render_template("modules/my_module/edit.html", item=item)


@blueprint.route("/<int:item_id>/delete", methods=["POST"])
@_require("delete")
def delete_item(item_id):
    """Delete an item."""
    execute("DELETE FROM my_module_items WHERE id = ?", (item_id,))
    flash("Item deleted successfully!", "success")
    return redirect(url_for("my_module.index"))
```

#### 3. Create Database Migration (`modules/my_module/migrations/001_create_tables.sql`)

```sql
-- Migration 001: Create tables for my_module
-- This file runs automatically when module is installed

CREATE TABLE IF NOT EXISTS my_module_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    description TEXT,
    created_by  INTEGER REFERENCES users(id),
    created_at  TEXT    DEFAULT (datetime('now', 'localtime')),
    updated_at  TEXT    DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_my_module_items_created ON my_module_items(created_at);
```

**Important:** Migration files must be named with 3-digit prefix (e.g., `001_`, `002_`).

#### 4. Create Templates

**Base List View** (`templates/modules/my_module/index.html`):

```html
{% extends "base.html" %}

{% block title %}My Module{% endblock %}

{% block content %}
<div class="container-fluid">
    <div class="d-flex justify-content-between align-items-center mb-4">
        <h1><i data-feather="package"></i> My Module</h1>
        {% if current_user.role_name == 'super_admin' or 
              'create' in permissions.get('my_module', {}) %}
        <a href="{{ url_for('my_module.create_item') }}" class="btn btn-primary">
            <i data-feather="plus"></i> New Item
        </a>
        {% endif %}
    </div>

    {% with messages = get_flashed_messages(with_categories=true) %}
        {% if messages %}
            {% for category, message in messages %}
            <div class="alert alert-{{ category }} alert-dismissible fade show">
                {{ message }}
                <button type="button" class="btn-close" data-bs-dismiss="alert"></button>
            </div>
            {% endfor %}
        {% endif %}
    {% endwith %}

    <div class="card">
        <div class="card-body">
            {% if items %}
            <table class="table table-hover">
                <thead>
                    <tr>
                        <th>ID</th>
                        <th>Name</th>
                        <th>Created</th>
                        <th>Actions</th>
                    </tr>
                </thead>
                <tbody>
                    {% for item in items %}
                    <tr>
                        <td>{{ item.id }}</td>
                        <td>{{ item.name }}</td>
                        <td>{{ item.created_at }}</td>
                        <td>
                            {% if 'edit' in permissions.get('my_module', {}) %}
                            <a href="{{ url_for('my_module.edit_item', item_id=item.id) }}" 
                               class="btn btn-sm btn-warning">
                                <i data-feather="edit"></i>
                            </a>
                            {% endif %}
                            
                            {% if 'delete' in permissions.get('my_module', {}) %}
                            <form method="POST" 
                                  action="{{ url_for('my_module.delete_item', item_id=item.id) }}"
                                  style="display:inline;"
                                  onsubmit="return confirm('Are you sure?')">
                                <button type="submit" class="btn btn-sm btn-danger">
                                    <i data-feather="trash"></i>
                                </button>
                            </form>
                            {% endif %}
                        </td>
                    </tr>
                    {% endfor %}
                </tbody>
            </table>
            {% else %}
            <p class="text-muted">No items found.</p>
            {% endif %}
        </div>
    </div>
</div>
{% endblock %}
```

#### 5. Restart Application

After creating your module:
```bash
python app.py
```

The module will be:
1. Auto-discovered
2. Registered in the database
3. Available at `/m/my_module/`
4. Visible in sidebar for users with permissions

#### 6. Configure Permissions

Navigate to **Admin → Roles → Permissions** to grant access:
- Select a role
- Find "My Module" in the module list
- Check desired actions: view, create, edit, delete, admin

---

## Database & Migrations

### Schema Overview

#### Core Tables

| Table | Purpose |
|-------|---------|
| `roles` | User roles (super_admin, admin, custom) |
| `users` | User accounts with password hashes |
| `modules` | Registered modules with metadata |
| `role_permissions` | Role-to-module-action mappings |
| `audit_log` | Action history with timestamps |
| `network_nodes` | IP/MAC access control |
| `module_migrations` | Applied migration tracking |

### Writing Migrations

#### Best Practices

1. **Always use numbered prefixes**: `001_`, `002_`, `003_`
2. **Make migrations idempotent**: Use `CREATE TABLE IF NOT EXISTS`
3. **Never edit applied migrations**: Create new migration for changes
4. **Include rollback info in comments**: Document how to reverse
5. **Test migrations**: Install module in test environment first

#### Migration File Template

```sql
-- Migration 002: Add status column to my_module_items
-- Created: 2024-01-15
-- Author: developer@example.com
-- Rollback: ALTER TABLE my_module_items DROP COLUMN status (requires rebuild)

ALTER TABLE my_module_items ADD COLUMN status TEXT DEFAULT 'active';
CREATE INDEX idx_my_module_items_status ON my_module_items(status);
```

### Running Migrations

Migrations run automatically when:
- Module is installed via Admin panel
- Application starts (via `module_loader.py`)

Manual migration check:
```python
from core.module_installer import run_migrations

ok, error, applied = run_migrations("my_module")
if not ok:
    print(f"Migration failed: {error}")
else:
    print(f"Applied: {applied}")
```

---

## Authentication & Authorization

### Role Hierarchy

| Role | Managed By | Capabilities |
|------|-----------|--------------|
| `super_admin` | Hardcoded | All access, cannot be edited/deleted |
| `admin` | System | User/role/module management |
| Custom roles | Admin/SA | Configurable permissions |

### Permission Actions

Each module has 5 action types:

| Action | Description | Typical Use |
|--------|-------------|-------------|
| `view` | Read/list records | Access index/detail pages |
| `create` | Create new records | Access create forms |
| `edit` | Modify existing records | Access edit forms |
| `delete` | Remove records | Delete confirmation actions |
| `admin` | Module configuration | Reserved for super_admin |

### Checking Permissions

#### In Templates

```html
{% if 'create' in permissions.get('my_module', {}) %}
    <a href="{{ url_for('my_module.create') }}">Create New</a>
{% endif %}

{% if current_user.role_name == 'super_admin' %}
    <!-- Super admin only content -->
{% endif %}
```

#### In Python Code

```python
from core.auth import has_permission, current_user

# Check specific permission
if has_permission("my_module", "delete"):
    # Proceed with deletion
    pass

# Get current user
user = current_user()
if user:
    role = user["role_name"]
    # ...
```

#### Using Decorators

```python
from core.decorators import require_permission, admin_required

@blueprint.route("/admin/settings")
@admin_required
def admin_settings():
    # Only admin and super_admin can access
    pass

@blueprint.route("/secret")
@require_permission("my_module", "admin")
def secret_config():
    # Only users with 'admin' action on my_module
    pass
```

### Password Management

#### Password Requirements

- Minimum 8 characters
- Bcrypt hashing with salt
- Forced change on first login for default account

#### Changing Password Programmatically

```python
from core.user_manager import change_own_password

ok, error = change_own_password(user_id, old_password, new_password)
if not ok:
    print(f"Failed: {error}")
```

---

## Network Access Control

### Overview

ModuCore includes IP/MAC-based access control for network security:

- **Active**: Full access granted
- **Pending**: User must authenticate, limited access
- **Blocked**: Access denied completely

### Node Statuses

| Status | Behavior |
|--------|----------|
| `active` | Full access to authenticated features |
| `pending` | Can log in, but flagged for approval |
| `blocked` | 403 Forbidden, shown blocked page |

### Managing Nodes

#### Via Admin Panel

1. Navigate to **Admin → Network**
2. View registered nodes
3. Approve pending nodes
4. Block suspicious IPs
5. Add notes to nodes

#### Programmatically

```python
from core.network_manager import check_node_access, register_node

# Check access for an IP
access_level = check_node_access("192.168.1.100")
# Returns: "active", "pending", "blocked", or "new"

# Register a new node
register_node(
    name="Office PC",
    ip_address="192.168.1.100",
    mac_address="00:1B:44:11:3A:B7",
    node_role="trusted",  # client, viewer, trusted
    registered_by=user_id
)
```

### Network Middleware Flow

```python
@app.before_request
def before_request():
    # Skip static files
    if request.path.startswith("/static"):
        return
    
    client_ip = get_client_ip()  # Handles X-Forwarded-For
    
    # Localhost always allowed
    if client_ip in ("127.0.0.1", "::1", "localhost"):
        load_current_user()
        return
    
    # Check network access
    access = check_node_access(client_ip)
    
    if access == "blocked":
        return render_template("errors/blocked.html", ip=client_ip), 403
    
    if access in ("pending", "new"):
        g.node_pending = True
        g.node_ip = client_ip
        load_current_user()
        return
    
    load_current_user()
```

---

## Best Practices

### Security

1. **Change default credentials immediately**
   ```bash
   # After first login, change superadmin password
   ```

2. **Set strong SECRET_KEY in production**
   ```python
   # Generate secure key
   import secrets
   print(secrets.token_hex(32))
   
   # Set as environment variable
   export SECRET_KEY="<generated-key>"
   ```

3. **Use HTTPS in production**
   - Configure nginx/reverse proxy
   - Use Let's Encrypt for SSL certificates

4. **Regular backups**
   ```bash
   # Backup SQLite database
   cp db/app.db db/app.db.backup.$(date +%Y%m%d)
   ```

5. **Audit log monitoring**
   - Regularly review `audit_log` table
   - Set up alerts for suspicious patterns

### Module Development

1. **Follow naming conventions**
   - Slug: lowercase, underscores only (`my_module`)
   - Templates: `templates/modules/<slug>/`
   - Migrations: `migrations/001_description.sql`

2. **Keep modules independent**
   - Minimize cross-module dependencies
   - Use foreign keys carefully
   - Handle missing dependencies gracefully

3. **Version your modules**
   - Update `MODULE_META["version"]` for releases
   - Document breaking changes
   - Test upgrades in staging first

4. **Error handling**
   ```python
   try:
       # Database operation
       execute("INSERT INTO ...")
   except Exception as e:
       flash(f"Error: {str(e)}", "danger")
       app.logger.error(f"Module error: {e}")
       return redirect(url_for("..."))
   ```

5. **Logging**
   ```python
   from flask import current_app
   
   current_app.logger.info("Module initialized")
   current_app.logger.warning("Deprecated function called")
   current_app.logger.error(f"Critical error: {error}")
   ```

### Performance

1. **Index frequently queried columns**
   ```sql
   CREATE INDEX idx_table_column ON table_name(column);
   ```

2. **Use pagination for large datasets**
   ```python
   PAGE_SIZE = 20
   page = request.args.get('page', 1, type=int)
   offset = (page - 1) * PAGE_SIZE
   
   items = query(
       "SELECT * FROM items LIMIT ? OFFSET ?",
       (PAGE_SIZE, offset)
   )
   ```

3. **Cache expensive queries**
   ```python
   from functools import lru_cache
   
   @lru_cache(maxsize=128)
   def get_expensive_data(key):
       # Cached result
       pass
   ```

### Testing

1. **Test module installation**
   ```bash
   # Fresh install test
   rm db/app.db
   python app.py
   # Verify module appears and works
   ```

2. **Test permission scenarios**
   - Create test users with different roles
   - Verify each role's access level
   - Test edge cases (inactive users, expired sessions)

3. **Test migration upgrades**
   - Install old version
   - Upgrade to new version
   - Verify data integrity

---

## Troubleshooting

### Common Issues

#### Module Not Appearing in Sidebar

**Symptoms:** Module installed but not visible

**Causes:**
1. No `view` permission granted to user's role
2. Module disabled in database
3. MODULE_META missing or incorrect

**Solutions:**
```sql
-- Check module status
SELECT * FROM modules WHERE slug = 'my_module';

-- Enable if disabled
UPDATE modules SET is_enabled = 1 WHERE slug = 'my_module';

-- Grant view permission to role
INSERT INTO role_permissions (role_id, module_id, action)
SELECT r.id, m.id, 'view'
FROM roles r, modules m
WHERE r.name = 'admin' AND m.slug = 'my_module';
```

#### Migration Failures

**Symptoms:** Module install fails with migration error

**Causes:**
1. SQL syntax error in migration file
2. Table already exists (missing IF NOT EXISTS)
3. Foreign key constraint violation

**Solutions:**
```bash
# Check migration status
sqlite3 db/app.db "SELECT * FROM module_migrations WHERE module_slug='my_module';"

# Reset migrations (development only!)
sqlite3 db/app.db "DELETE FROM module_migrations WHERE module_slug='my_module';"

# Fix migration file and reinstall
```

#### Permission Denied (403)

**Symptoms:** User gets 403 when accessing module

**Causes:**
1. Missing permission in role_permissions table
2. Decorator misconfigured

**Solutions:**
```sql
-- Check user's permissions
SELECT m.slug, rp.action
FROM role_permissions rp
JOIN modules m ON m.id = rp.module_id
WHERE rp.role_id = (SELECT role_id FROM users WHERE id = <user_id>);

-- Add missing permission
INSERT INTO role_permissions (role_id, module_id, action)
VALUES (<role_id>, <module_id>, 'view');
```

#### Database Locked

**Symptoms:** `sqlite3.OperationalError: database is locked`

**Causes:**
1. Multiple processes writing simultaneously
2. Long-running transactions
3. Unclosed connections

**Solutions:**
```python
# Ensure connections are closed
conn = get_connection()
try:
    # operations
finally:
    conn.close()

# Use context managers
with get_connection() as conn:
    # operations (auto-closes)
```

#### Session Issues

**Symptoms:** Users logged out unexpectedly

**Causes:**
1. SECRET_KEY changed between restarts
2. Session cookie domain/path mismatch
3. JWT expiry too short

**Solutions:**
```python
# Set persistent SECRET_KEY
export SECRET_KEY="fixed-value"

# Adjust JWT expiry
export JWT_EXPIRY_HOURS=24

# Check session configuration
print(session.keys())
```

### Debug Mode

Enable debug mode for development:

```bash
export FLASK_DEBUG=1
python app.py
```

This provides:
- Auto-reload on code changes
- Detailed error pages
- Interactive debugger

**Warning:** Never enable debug mode in production!

### Useful SQL Queries

```sql
-- List all users with their roles
SELECT u.username, u.email, r.name AS role, u.is_active, u.last_login
FROM users u
LEFT JOIN roles r ON r.id = u.role_id
ORDER BY u.created_at DESC;

-- List all permissions for a role
SELECT m.name AS module, rp.action
FROM role_permissions rp
JOIN modules m ON m.id = rp.module_id
JOIN roles r ON r.id = rp.role_id
WHERE r.name = 'admin'
ORDER BY m.name;

-- Recent audit log entries
SELECT timestamp, username, action, target, detail, ip_address
FROM audit_log
ORDER BY timestamp DESC
LIMIT 50;

-- Find inactive modules
SELECT slug, name, is_enabled, install_status
FROM modules
WHERE is_enabled = 0 OR install_status != 'ok';

-- Count actions by type
SELECT action, COUNT(*) as count
FROM audit_log
GROUP BY action
ORDER BY count DESC;
```

---

## Appendix

### Feather Icons Reference

Common icons used in modules:

| Icon Name | Usage |
|-----------|-------|
| `home` | Dashboard |
| `users` | User management |
| `settings` | Configuration |
| `package` | Modules |
| `shield` | Security/Permissions |
| `file-text` | Reports |
| `bar-chart-2` | Analytics |
| `upload` | Import/Install |
| `download` | Export |
| `trash-2` | Delete |
| `edit-2` | Edit |
| `plus` | Create/Add |
| `search` | Search |
| `filter` | Filter |
| `check-circle` | Success |
| `alert-circle` | Warning |
| `x-circle` | Error |

Full icon list: https://feathericons.com/

### API Endpoints Summary

| Endpoint | Method | Description | Auth Required |
|----------|--------|-------------|---------------|
| `/login` | GET, POST | User login | No |
| `/logout` | GET | User logout | Yes |
| `/change-password` | GET, POST | Change password | Yes |
| `/` | GET | Dashboard | Yes |
| `/admin/*` | Various | Admin panel | Admin |
| `/m/<module>/*` | Various | Module routes | Per module |
| `/network/*` | Various | Network management | Admin |
| `/installer/*` | Various | Module installation | Admin |

### File Size Limits

| Type | Limit |
|------|-------|
| Upload (general) | 20 MB |
| Session data | ~4 KB |
| JWT token | 8 hours default |

---

## Support & Resources

- **Documentation**: This guide + inline code comments
- **Issue Tracking**: Check audit logs for error details
- **Community**: Review existing modules for patterns
- **Updates**: Monitor module versions in Admin panel

---

*Last Updated: 2024*
*Version: 1.0.0*
