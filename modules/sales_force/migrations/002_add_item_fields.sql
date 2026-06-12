-- ============================================================
-- Sales Force Module — Migration 002
-- Adds item detail columns to sf_sales.
-- Safe to re-run: uses ALTER TABLE which fails silently
-- if the column already exists (handled in Python layer).
-- ============================================================

ALTER TABLE sf_sales ADD COLUMN item_type   TEXT;           -- e.g. "Design", "Printing"
ALTER TABLE sf_sales ADD COLUMN unit_price  REAL DEFAULT 0; -- price per unit
ALTER TABLE sf_sales ADD COLUMN quantity    REAL DEFAULT 1; -- number of units
ALTER TABLE sf_sales ADD COLUMN discount    REAL DEFAULT 0; -- discount percentage 0-100
