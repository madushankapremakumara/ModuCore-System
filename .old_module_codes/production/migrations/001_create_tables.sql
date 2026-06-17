-- ============================================================
-- Production Module — Migration 001
-- Creates production tracking tables and form configuration.
-- ============================================================

-- Production statuses for tracking progress
CREATE TABLE IF NOT EXISTS prod_statuses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    color       TEXT    NOT NULL DEFAULT '#6c757d',
    order_index INTEGER NOT NULL DEFAULT 0,
    is_system   INTEGER NOT NULL DEFAULT 0
);

-- Main production records linked to sales
CREATE TABLE IF NOT EXISTS prod_orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id         INTEGER NOT NULL UNIQUE REFERENCES sf_sales(id) ON DELETE CASCADE,
    status_id       INTEGER REFERENCES prod_statuses(id),
    confirmed_by    INTEGER REFERENCES users(id),
    confirmed_at    TEXT,
    created_at      TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at      TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Customizable form fields configuration
CREATE TABLE IF NOT EXISTS prod_form_fields (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    field_name  TEXT    NOT NULL UNIQUE,
    field_label TEXT    NOT NULL,
    field_type  TEXT    NOT NULL DEFAULT 'text' 
                CHECK(field_type IN ('text', 'number', 'date', 'textarea', 'select', 'image')),
    options     TEXT,               -- JSON array for select options
    is_required INTEGER NOT NULL DEFAULT 0,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    is_active   INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Production order data entries (values for form fields)
CREATE TABLE IF NOT EXISTS prod_order_data (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    prod_order_id   INTEGER NOT NULL REFERENCES prod_orders(id) ON DELETE CASCADE,
    field_id        INTEGER NOT NULL REFERENCES prod_form_fields(id),
    field_value     TEXT,
    updated_by      INTEGER REFERENCES users(id),
    updated_at      TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(prod_order_id, field_id)
);

-- Production progress timeline
CREATE TABLE IF NOT EXISTS prod_timeline (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    prod_order_id   INTEGER NOT NULL REFERENCES prod_orders(id) ON DELETE CASCADE,
    status_id       INTEGER REFERENCES prod_statuses(id),
    notes           TEXT,
    created_by      INTEGER REFERENCES users(id),
    created_at      TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Seed default production statuses
INSERT OR IGNORE INTO prod_statuses (name, color, order_index, is_system) VALUES
    ('Received',     '#6f42c1', 1, 1),
    ('In Progress',  '#007bff', 2, 1),
    ('Quality Check','#fd7e14', 3, 1),
    ('Completed',    '#28a745', 4, 1),
    ('On Hold',      '#dc3545', 5, 1);

-- Seed default form fields (customizable by admin)
INSERT OR IGNORE INTO prod_form_fields (field_name, field_label, field_type, options, is_required, sort_order) VALUES
    ('product_specs', 'Product Specifications', 'textarea', NULL, 1, 1),
    ('materials', 'Materials Used', 'textarea', NULL, 0, 2),
    ('dimensions', 'Dimensions', 'text', NULL, 0, 3),
    ('color_finish', 'Color/Finish', 'text', NULL, 0, 4),
    ('production_start', 'Production Start Date', 'date', NULL, 1, 5),
    ('expected_completion', 'Expected Completion Date', 'date', NULL, 1, 6),
    ('actual_completion', 'Actual Completion Date', 'date', NULL, 0, 7),
    ('quality_notes', 'Quality Control Notes', 'textarea', NULL, 0, 8),
    ('final_image', 'Final Product Image', 'image', NULL, 0, 9);
