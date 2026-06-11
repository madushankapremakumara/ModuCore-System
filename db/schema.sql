-- ─────────────────────────────────────────────
--  Modular Auth System — SQLite Schema
-- ─────────────────────────────────────────────

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS roles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    description TEXT,
    is_system   INTEGER NOT NULL DEFAULT 0,   -- 1 = built-in, cannot delete
    created_by  INTEGER,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    username      TEXT    NOT NULL UNIQUE,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    role_id       INTEGER REFERENCES roles(id) ON DELETE SET NULL,
    is_active     INTEGER NOT NULL DEFAULT 1,
    must_change_pw INTEGER NOT NULL DEFAULT 0,
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    TEXT    NOT NULL DEFAULT (datetime('now')),
    last_login    TEXT
);

CREATE TABLE IF NOT EXISTS modules (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slug        TEXT    NOT NULL UNIQUE,   -- used as folder name & URL prefix
    name        TEXT    NOT NULL,
    description TEXT,
    version     TEXT    NOT NULL DEFAULT '1.0.0',
    icon        TEXT    NOT NULL DEFAULT 'grid',
    is_enabled  INTEGER NOT NULL DEFAULT 1,
    sort_order  INTEGER NOT NULL DEFAULT 100,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- action values: view | create | edit | delete | admin
CREATE TABLE IF NOT EXISTS role_permissions (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    role_id   INTEGER NOT NULL REFERENCES roles(id)   ON DELETE CASCADE,
    module_id INTEGER NOT NULL REFERENCES modules(id) ON DELETE CASCADE,
    action    TEXT    NOT NULL CHECK(action IN ('view','create','edit','delete','admin')),
    UNIQUE(role_id, module_id, action)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    username   TEXT,                       -- denormalised snapshot
    action     TEXT    NOT NULL,           -- e.g. 'user.create', 'auth.login'
    target     TEXT,                       -- e.g. 'user:5', 'module:reports'
    detail     TEXT,                       -- JSON or short description
    ip_address TEXT,
    timestamp  TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_audit_user      ON audit_log(user_id);
CREATE INDEX IF NOT EXISTS idx_audit_timestamp ON audit_log(timestamp);
CREATE INDEX IF NOT EXISTS idx_rp_role         ON role_permissions(role_id);

-- ─────────────────────────────────────────────
--  Network Nodes
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS network_nodes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT    NOT NULL,
    ip_address   TEXT    NOT NULL UNIQUE,
    mac_address  TEXT,
    description  TEXT,
    status       TEXT    NOT NULL DEFAULT 'active'
                         CHECK(status IN ('active','blocked','pending')),
    node_role    TEXT    NOT NULL DEFAULT 'client',  -- client | viewer | trusted
    last_seen    TEXT,
    registered_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_nodes_ip     ON network_nodes(ip_address);
CREATE INDEX IF NOT EXISTS idx_nodes_status ON network_nodes(status);

-- ─────────────────────────────────────────────
--  Module migration tracking
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS module_migrations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    module_slug TEXT    NOT NULL,
    filename    TEXT    NOT NULL,
    applied_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    checksum    TEXT    NOT NULL,
    UNIQUE(module_slug, filename)
);

CREATE INDEX IF NOT EXISTS idx_migrations_slug ON module_migrations(module_slug);

-- Add install_status column to modules (safe if already exists)
-- SQLite doesn't support IF NOT EXISTS on ALTER TABLE,
-- so we handle this in Python during init_db
