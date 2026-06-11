-- ============================================================
-- Sales Force Module — Migration 001
-- Creates all tables required by the sales_force module.
-- Run automatically by ModuCore on module installation.
-- ============================================================

-- Sale pipeline statuses (e.g. Lead, Confirmed, On Production…)
CREATE TABLE IF NOT EXISTS sf_statuses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    color       TEXT    NOT NULL DEFAULT '#6c757d',
    order_index INTEGER NOT NULL DEFAULT 0,
    is_system   INTEGER NOT NULL DEFAULT 0   -- 1 = built-in, cannot be deleted
);

-- Seed default statuses
INSERT OR IGNORE INTO sf_statuses (name, color, order_index, is_system) VALUES
    ('Lead',          '#17a2b8', 1, 1),
    ('Pending',       '#ffc107', 2, 1),
    ('Quotation',     '#6f42c1', 3, 1),
    ('Confirmed',     '#007bff', 4, 1),
    ('On Design',     '#fd7e14', 5, 1),
    ('On Production', '#20c997', 6, 1),
    ('Fully Paid',    '#28a745', 7, 1),
    ('Finished',      '#343a40', 8, 1);

-- Customers
CREATE TABLE IF NOT EXISTS sf_customers (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    phone      TEXT,
    email      TEXT,
    company    TEXT,
    address    TEXT,
    notes      TEXT,
    created_by INTEGER,                              -- FK → users.id
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Sales
CREATE TABLE IF NOT EXISTS sf_sales (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_ref     TEXT UNIQUE,                        -- e.g. SALE-0001
    name         TEXT NOT NULL,
    description  TEXT,
    total_amount REAL NOT NULL DEFAULT 0,
    status_id    INTEGER REFERENCES sf_statuses(id),
    customer_id  INTEGER REFERENCES sf_customers(id),
    assigned_to  INTEGER,                            -- FK → users.id (the agent)
    created_by   INTEGER,                            -- FK → users.id
    created_at   TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at   TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Payment instalments per sale
CREATE TABLE IF NOT EXISTS sf_payments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id      INTEGER NOT NULL REFERENCES sf_sales(id),
    amount       REAL    NOT NULL,
    payment_date TEXT    NOT NULL,
    reference    TEXT,
    notes        TEXT,
    recorded_by  INTEGER,                            -- FK → users.id
    created_at   TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Follow-up notes / activity log per sale
CREATE TABLE IF NOT EXISTS sf_sale_notes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id    INTEGER NOT NULL REFERENCES sf_sales(id),
    note       TEXT    NOT NULL,
    created_by INTEGER,                              -- FK → users.id
    created_at TEXT DEFAULT (datetime('now', 'localtime'))
);
