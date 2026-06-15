# ModuCore — Data Transfer Guide

A comprehensive guide to understanding how data flows between modules, core components, and routes in the ModuCore authentication system.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Request Lifecycle & Data Flow](#request-lifecycle--data-flow)
3. [Core Data Carriers](#core-data-carriers)
4. [Database Layer Communication](#database-layer-communication)
5. [Module-to-Core Data Exchange](#module-to-core-data-exchange)
6. [Inter-Module Communication](#inter-module-communication)
7. [Session & User Context Propagation](#session--user-context-propagation)
8. [Permission Data Flow](#permission-data-flow)
9. [Audit Log Data Flow](#audit-log-data-flow)
10. [Network Access Data Flow](#network-access-data-flow)
11. [Module Installation Data Flow](#module-installation-data-flow)
12. [Best Practices](#best-practices)

---

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                         Flask App (app.py)                       │
│  ┌─────────────┐  ┌──────────────┐  ┌─────────────────────────┐ │
│  │   Routes    │  │     Core     │  │        Modules          │ │
│  │  (Blueprints)│  │  (Managers)  │  │   (Dynamic Blueprints)  │ │
│  └──────┬──────┘  └──────┬───────┘  └───────────┬─────────────┘ │
│         │                │                       │               │
│         └────────────────┼───────────────────────┘               │
│                          │                                       │
│                  ┌───────▼────────┐                              │
│                  │  db.database   │                              │
│                  │  (SQLite)      │                              │
│                  └────────────────┘                              │
└─────────────────────────────────────────────────────────────────┘
```

**Key Layers:**
- **Routes**: Handle HTTP requests/responses, call core managers
- **Core**: Business logic, authentication, permissions, audit logging
- **Modules**: Pluggable features with their own blueprints and tables
- **Database**: Central SQLite store shared by all components

---

## Request Lifecycle & Data Flow

### 1. Request Entry Point (`app.py`)

```python
# app.py - before_request hook
@app.before_request
def before_request():
    # Skip static files
    if request.path.startswith("/static"):
        return

    # Get client IP (handles X-Forwarded-For)
    client_ip = request.headers.get("X-Forwarded-For", request.remote_addr)

    # Network access check (for non-localhost)
    if client_ip not in ("127.0.0.1", "::1", "localhost"):
        from core.network_manager import check_node_access
        access = check_node_access(client_ip)
        
        if access == "blocked":
            return render_template("errors/blocked.html", ip=client_ip), 403
        
        if access in ("pending", "new"):
            g.node_pending = True
            g.node_ip = client_ip

    # Load user context into Flask's g object
    load_current_user()
```

**Data Flow:**
```
HTTP Request → client_ip extraction → network_manager.check_node_access() 
→ DB lookup (network_nodes table) → Status decision (allow/blocked/pending/new)
→ g object population → load_current_user() → Ready for route handler
```

---

## Core Data Carriers

### Flask's `g` Object (Request-Scoped Storage)

The `g` object is the primary vehicle for passing data through a single request:

```python
# Set in core/auth.py::load_current_user()
g.user = {
    "id": 1,
    "username": "admin",
    "email": "admin@example.com",
    "role_id": 2,
    "role_name": "admin",
    "is_active": 1,
    # ... all user columns
}

g.permissions = {
    "production": {"view", "edit"},
    "sales_force": {"view", "create", "edit"},
    # module_slug -> set of actions
}
```

### Flask's `session` Object (Persistent Storage)

```python
# Set in core/auth.py::login_user()
session["user_id"] = user_row["id"]
session["username"] = user_row["username"]
session["role_name"] = user_row["role_name"]
```

### Template Context Globals

```python
# app.py - context_processor
@app.context_processor
def inject_globals():
    user = getattr(g, "user", None)
    sidebar_modules = []
    if user and user.get("role_id"):
        sidebar_modules = get_enabled_modules_for_user(user["role_id"])
    
    return {
        "current_user": user,
        "sidebar_modules": sidebar_modules,
        "permissions": getattr(g, "permissions", {}),
        "node_pending": getattr(g, "node_pending", False),
        "node_ip": getattr(g, "node_ip", None),
    }
```

**Available in ALL templates automatically.**

---

## Database Layer Communication

### Connection Helper (`db/database.py`)

```python
def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # Dict-like access
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def query(sql: str, params=(), one=False):
    """SELECT helper - returns Row or list of Rows"""
    conn = get_connection()
    cur = conn.execute(sql, params)
    result = cur.fetchone() if one else cur.fetchall()
    conn.close()
    return result

def execute(sql: str, params=()) -> int:
    """INSERT/UPDATE/DELETE helper - returns lastrowid"""
    conn = get_connection()
    cur = conn.execute(sql, params)
    conn.commit()
    last_id = cur.lastrowid
    conn.close()
    return last_id
```

### Usage Pattern Across Modules

```python
from db.database import query, execute

# SELECT with parameterized query
user = query(
    "SELECT * FROM users WHERE id = ?",
    (user_id,),
    one=True
)
# Access columns like dict: user["username"]

# INSERT returning new ID
new_id = execute(
    "INSERT INTO users (username, email) VALUES (?, ?)",
    (username, email)
)

# UPDATE
execute(
    "UPDATE users SET is_active = ? WHERE id = ?",
    (1, user_id)
)
```

---

## Module-to-Core Data Exchange

### 1. Module Registration (Startup)

**Flow:** `app.create_app()` → `module_loader.discover_and_register()` → DB + Blueprint registration

```python
# core/module_loader.py
def discover_and_register(app: Flask):
    modules_path = Path(modules_pkg.__file__).parent
    
    for finder, name, ispkg in pkgutil.iter_modules([str(modules_path)]):
        if not ispkg:
            continue
        
        # Import module package
        mod = importlib.import_module(f"modules.{name}")
        
        # Extract metadata
        meta = getattr(mod, "MODULE_META", None)
        blueprint = getattr(mod, "blueprint", None)
        
        # Run migrations first
        run_migrations(meta["slug"])
        
        # Upsert module record in DB
        existing = query("SELECT id FROM modules WHERE slug=?", (meta["slug"],), one=True)
        if existing:
            execute("UPDATE modules SET ... WHERE slug=?", (...))
        else:
            execute("INSERT INTO modules (...) VALUES (...)")
        
        # Register blueprint with URL prefix /m/{slug}
        app.register_blueprint(blueprint, url_prefix=f"/m/{slug}")
```

**Module Requirements (`modules/my_module/__init__.py`):**

```python
from flask import Blueprint

MODULE_META = {
    "slug": "my_module",
    "name": "My Module",
    "description": "What it does",
    "version": "1.0.0",
    "icon": "feather-icon-name",
}

blueprint = Blueprint("my_module", __name__, template_folder="templates")

@blueprint.route("/")
def index():
    return render_template("modules/my_module/index.html")
```

### 2. Permission Checking

**Decorator → Core Auth → DB Lookup**

```python
# Module route uses decorator
from core.decorators import require_permission

@blueprint.route("/create")
@require_permission("my_module", "create")
def create():
    ...

# Decorator checks permission
def decorated(*args, **kwargs):
    if not has_permission(module_slug, action):
        abort(403)
    return f(*args, **kwargs)

# has_permission() checks g.permissions (loaded from DB at request start)
def has_permission(module_slug: str, action: str) -> bool:
    user = current_user()
    if user["role_name"] == "super_admin":
        return True
    perms = getattr(g, "permissions", {})
    return action in perms.get(module_slug, set())
```

**Permission Data Loading (in `load_current_user()`):**

```python
# Build permission set from DB
perms_raw = query(
    "SELECT m.slug, rp.action "
    "FROM role_permissions rp "
    "JOIN modules m ON m.id = rp.module_id "
    "WHERE rp.role_id = ? AND m.is_enabled = 1",
    (user["role_id"],)
)

permissions = {}
for row in perms_raw:
    permissions.setdefault(row["slug"], set()).add(row["action"])

g.permissions = permissions
```

---

## Inter-Module Communication

### Method 1: Direct Database Access (Recommended)

Modules communicate by reading/writing to each other's tables via shared DB:

```python
# production module reads from sales_force module
def _get_pending_production_orders():
    rows = query("""
        SELECT s.*, st.name AS status_name,
               c.name AS customer_name,
               u.username AS agent_name,
               po.id AS prod_order_id
        FROM sf_sales s
        LEFT JOIN sf_statuses st ON st.id = s.status_id
        LEFT JOIN sf_customers c ON c.id = s.customer_id
        LEFT JOIN users u ON u.id = s.assigned_to
        LEFT JOIN prod_orders po ON po.sale_id = s.id
        WHERE st.name = 'On Production'
        ORDER BY s.created_at DESC
    """)
    return [dict(row) for row in rows] if rows else []
```

**Key Points:**
- No direct imports between modules
- Tables use slug-based prefixes (`sf_`, `prod_`)
- Foreign keys link across modules (`sale_id REFERENCES sf_sales(id)`)

### Method 2: Shared Helper Functions

Create reusable helpers in `core/` for cross-module operations:

```python
# core/sales_helper.py (hypothetical)
def get_sale_by_id(sale_id: int):
    return query("SELECT * FROM sf_sales WHERE id = ?", (sale_id,), one=True)

def update_sale_status(sale_id: int, status_name: str):
    execute("""
        UPDATE sf_sales 
        SET status_id = (SELECT id FROM sf_statuses WHERE name = ?),
            updated_at = datetime('now')
        WHERE id = ?
    """, (status_name, sale_id))
```

Then any module can import:
```python
from core.sales_helper import get_sale_by_id, update_sale_status
```

### Method 3: Flask Signals (Advanced)

For decoupled event-driven communication:

```python
# In sender module
from flask import current_app
current_app.extensions['on_sale_created'].send(current_app._get_current_object(), sale_id=new_id)

# In receiver module
@current_app.extensions['on_sale_created'].connect_via(current_app)
def handle_sale_created(sender, sale_id):
    # React to sale creation
    pass
```

---

## Session & User Context Propagation

### Login Flow

```
POST /login → auth_routes.login()
    ↓
core/auth.py::attempt_login(username, password, ip)
    ↓
DB query: SELECT u.*, r.name AS role_name FROM users u 
          LEFT JOIN roles r ON r.id = u.role_id 
          WHERE u.username = ?
    ↓
Check: user exists? is_active? password matches?
    ↓
Log audit: log_action(action="auth.login", ...)
    ↓
Update: UPDATE users SET last_login = datetime('now') WHERE id = ?
    ↓
Return: (user_row, None)
    ↓
auth_routes: login_user(user_row)
    ↓
Set session: session["user_id"] = user_row["id"]
             session["username"] = user_row["username"]
             session["role_name"] = user_row["role_name"]
    ↓
Redirect to dashboard
```

### Subsequent Requests

```
Any Request → app.before_request
    ↓
load_current_user()
    ↓
Read session: user_id = session.get("user_id")
    ↓
DB query: SELECT u.*, r.name AS role_name, r.is_system AS role_is_system
          FROM users u 
          LEFT JOIN roles r ON r.id = u.role_id
          WHERE u.id = ? AND u.is_active = 1
    ↓
DB query: SELECT m.slug, rp.action
          FROM role_permissions rp
          JOIN modules m ON m.id = rp.module_id
          WHERE rp.role_id = ? AND m.is_enabled = 1
    ↓
Build permissions dict
    ↓
Set g.user = dict(user_row)
    Set g.permissions = permissions_dict
    ↓
Route handler executes with full context
```

---

## Permission Data Flow

### 1. Permission Assignment (Admin UI)

```
POST /admin/roles/{role_id}/permissions
    ↓
admin_routes.edit_role_permissions()
    ↓
Parse form: module_actions = {module_id: ["view", "create", ...], ...}
    ↓
core/role_manager.update_permissions(role_id, module_actions, actor_id)
    ↓
DELETE FROM role_permissions WHERE role_id = ?
    ↓
INSERT OR IGNORE INTO role_permissions (role_id, module_id, action) 
VALUES (?, ?, ?) -- batch insert
    ↓
log_action(action="permission.update", ...)
```

### 2. Permission Enforcement (Route Level)

```python
@blueprint.route("/delete/<int:id>")
@require_permission("sales_force", "delete")
def delete_sale(id):
    ...

# Decorator execution:
# 1. Check if user logged in
# 2. Check g.permissions["sales_force"] contains "delete"
# 3. super_admin always passes
# 4. If fails → flash message + abort(403)
```

### 3. Permission Check (Template Level)

```html
{# templates/modules/sales_force/list.html #}
{% if current_user.role_name == 'super_admin' or 'delete' in permissions.get('sales_force', []) %}
    <a href="{{ url_for('sales_force.delete', id=sale.id) }}">Delete</a>
{% endif %}
```

---

## Audit Log Data Flow

### Logging Function

```python
# core/audit.py
def log_action(user_id, username, action: str, target: str = None,
               detail: str = None, ip: str = None):
    execute(
        "INSERT INTO audit_log (user_id, username, action, target, detail, ip_address) "
        "VALUES (?,?,?,?,?,?)",
        (user_id, username, action, target, detail, ip)
    )
```

### Action Naming Convention

```
auth.login          → Successful login
auth.logout         → Logout
auth.login_fail     → Failed login attempt
user.create         → New user created
user.edit           → User updated
user.deactivate     → User deactivated
user.change_password → Password changed
role.create         → New role created
role.edit           → Role updated
role.delete         → Role deleted
module.enable       → Module enabled
module.disable      → Module disabled
module.install      → Module installed
module.uninstall    → Module uninstalled
permission.update   → Permissions changed
node.register       → Network node registered
node.approve        → Node approved
node.block          → Node blocked
```

### Example: User Creation Audit Trail

```python
# core/user_manager.py
def create_user(username, email, password, role_id, created_by, must_change_pw=True):
    # ... validation ...
    
    pw_hash = hash_password(password)
    uid = execute(
        "INSERT INTO users (username, email, password_hash, role_id, created_by, must_change_pw) "
        "VALUES (?,?,?,?,?,?)",
        (username, email, pw_hash, role_id, created_by, int(must_change_pw))
    )
    
    # Audit log entry
    log_action(
        user_id=created_by,
        username=None,
        action="user.create",
        target=f"user:{uid}",
        detail=f"Created user '{username}' with role_id={role_id}"
    )
    
    return uid, None
```

---

## Network Access Data Flow

### Node Registration Flow

```
Incoming Request from 192.168.1.50
    ↓
app.before_request calls check_node_access("192.168.1.50")
    ↓
core/network_manager.check_node_access()
    ↓
DB: SELECT * FROM network_nodes WHERE ip_address = "192.168.1.50"
    ↓
┌─────────────┬──────────────────────────────────────────┐
│ Not Found   │ Auto-register as 'pending':              │
│             │ INSERT INTO network_nodes (...)          │
│             │ Return "new"                             │
├─────────────┼──────────────────────────────────────────┤
│ Status=active│ Update last_seen, return "allow"        │
├─────────────┼──────────────────────────────────────────┤
│ Status=blocked│ Return "blocked" → 403 page            │
├─────────────┼──────────────────────────────────────────┤
│ Status=pending│ Return "pending" → show pending notice │
└─────────────┴──────────────────────────────────────────┘
```

### Admin Node Management

```python
# routes/network_routes.py
@network_bp.route("/<int:node_id>/status", methods=["POST"])
@admin_required
def change_status(node_id):
    new_status = request.form.get("status")  # active/blocked/pending
    set_node_status(node_id, new_status, g.user["id"])
    # ↓
    # core/network_manager.set_node_status()
    #   UPDATE network_nodes SET status=? WHERE id=?
    #   log_action(action="node.approve" | "node.block", ...)
```

---

## Module Installation Data Flow

### Upload → Install Pipeline

```
POST /admin/installer/upload (ZIP file)
    ↓
installer_routes.upload()
    ↓
core/module_installer.install_module(zip_path, actor_id=g.user["id"])
    ↓
┌─────────────────────────────────────────────────────────────┐
│ Step 1: validate_zip()                                      │
│ - Check valid ZIP                                           │
│ - Single top-level folder (the slug)                        │
│ - Slug format validation                                    │
│ - Reserved names check                                      │
│ - Must have __init__.py with MODULE_META + blueprint        │
│ - Must have migrations/ folder with 001_*.sql               │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ Step 2: extract_module()                                    │
│ - Remove existing folder (if update)                        │
│ - Extract to modules/{slug}/                                │
│ - On error: cleanup_extraction()                            │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ Step 3: run_migrations()                                    │
│ - List .sql files in migrations/                            │
│ - Check already applied (module_migrations table)           │
│ - Verify checksums on applied files                         │
│ - Execute pending migrations in order                       │
│ - Record each in module_migrations table                    │
│ - On error: rollback, cleanup_extraction()                  │
└─────────────────────────────────────────────────────────────┘
    ↓
┌─────────────────────────────────────────────────────────────┐
│ Step 4: register_module_in_db()                             │
│ - Import MODULE_META from extracted module                  │
│ - UPSERT into modules table                                 │
│ - Set install_status='pending_restart'                      │
│ - Log audit action                                          │
└─────────────────────────────────────────────────────────────┘
    ↓
Flash message: "Module installed. Restart server to activate."
```

### Migration File Format

```sql
-- modules/my_module/migrations/001_create_tables.sql
CREATE TABLE IF NOT EXISTS my_module_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS my_module_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER REFERENCES my_module_items(id),
    action TEXT NOT NULL
);
```

---

## Best Practices

### 1. Use Parameterized Queries Always

```python
# ✅ GOOD
user = query("SELECT * FROM users WHERE id = ?", (user_id,), one=True)

# ❌ BAD - SQL injection risk
user = query(f"SELECT * FROM users WHERE id = {user_id}", one=True)
```

### 2. Wrap Related Operations in Transactions

```python
conn = get_connection()
try:
    conn.execute("BEGIN")
    conn.execute("INSERT INTO orders (...) VALUES (...)")
    conn.execute("INSERT INTO order_items (...) VALUES (...)")
    conn.commit()
finally:
    conn.close()
```

### 3. Log All Side Effects

```python
# After any CREATE/UPDATE/DELETE
log_action(
    user_id=g.user["id"],
    username=g.user["username"],
    action="resource.create",
    target=f"resource:{new_id}",
    detail=f"Created by {g.user['username']}"
)
```

### 4. Use g Object for Request-Scoped Data

```python
# ✅ GOOD - Clear ownership
g.user = user_data
g.permissions = permissions

# ❌ BAD - Hard to track
global_user = user_data
```

### 5. Module Table Naming Convention

```python
# Prefix all tables with module slug
"sf_customers"    # sales_force module
"sf_sales"
"prod_orders"     # production module
"prod_statuses"
```

### 6. Cross-Module Foreign Keys

```sql
-- Link production order to sales_force sale
CREATE TABLE prod_orders (
    sale_id INTEGER NOT NULL REFERENCES sf_sales(id) ON DELETE CASCADE,
    ...
);
```

### 7. Graceful Module Dependencies

```python
# Check if another module's table exists before querying
def _safe_get_sale(sale_id):
    try:
        return query("SELECT * FROM sf_sales WHERE id = ?", (sale_id,), one=True)
    except Exception:
        # sales_force module may not be installed
        return None
```

### 8. Use Decorators Consistently

```python
# Standard pattern for module routes
from core.decorators import require_permission

@blueprint.route("/")
@require_permission("my_module", "view")
def index():
    ...

@blueprint.route("/create", methods=["GET", "POST"])
@require_permission("my_module", "create")
def create():
    ...
```

---

## Quick Reference: Data Flow Diagrams

### Authentication Flow
```
User Credentials → attempt_login() → DB (users + roles) 
→ session["user_id"] → load_current_user() → g.user + g.permissions
```

### Permission Check Flow
```
Route Request → @require_permission → has_permission() 
→ g.permissions[module][action] → Allow/403
```

### Module Installation Flow
```
ZIP Upload → Validate → Extract → Migrate → Register DB 
→ Mark pending_restart → Server Restart → Active
```

### Inter-Module Data Flow
```
Module A Route → Query DB (Module B tables) 
→ Process Data → Render Response
```

### Audit Trail Flow
```
Action → log_action() → DB (audit_log) 
→ Admin View → Filter/Search → Compliance Report
```

---

## Summary

ModuCore uses a **shared database architecture** with clear separation of concerns:

1. **Routes** handle HTTP and call core managers
2. **Core** provides business logic and utilities
3. **Modules** are self-contained plugins with isolated namespaces
4. **Database** is the central communication bus
5. **Flask's g object** carries request-scoped context
6. **Session** maintains user identity across requests
7. **Audit logging** tracks all significant actions

This design enables:
- ✅ Loose coupling between modules
- ✅ Easy addition of new features
- ✅ Centralized security and permissions
- ✅ Complete audit trail
- ✅ Flexible deployment options
