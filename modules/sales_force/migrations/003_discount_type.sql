-- ============================================================
-- Sales Force Module — Migration 003
-- Adds discount_type to distinguish % vs fixed-amount discounts.
-- ============================================================

ALTER TABLE sf_sales ADD COLUMN discount_type TEXT DEFAULT 'percent';
-- Values: 'percent'  → discount is a percentage of subtotal (0-100)
--         'fixed'    → discount is a flat currency amount
