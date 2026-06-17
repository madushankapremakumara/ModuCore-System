-- ============================================================
-- Sales Force Module — Migration 008
-- Stores the actual deposit percentage chosen by the requester.
-- ============================================================

ALTER TABLE sf_invoices ADD COLUMN deposit_pct REAL DEFAULT 50;
