-- ============================================================
-- Sales Force Module — Migration 004
-- Adds production module fields and additional charges table.
-- ============================================================

ALTER TABLE sf_sales ADD COLUMN production_module_no TEXT;
ALTER TABLE sf_sales ADD COLUMN production_image     TEXT;

CREATE TABLE IF NOT EXISTS sf_additional_charges (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id     INTEGER NOT NULL REFERENCES sf_sales(id) ON DELETE CASCADE,
    description TEXT,
    unit_price  REAL NOT NULL DEFAULT 0,
    quantity    REAL NOT NULL DEFAULT 1,
    created_at  TEXT DEFAULT (datetime('now', 'localtime'))
);
