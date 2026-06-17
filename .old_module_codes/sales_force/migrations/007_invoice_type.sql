-- ============================================================
-- Sales Force Module — Migration 007
-- Adds invoice_type and deposit_amount to sf_invoices.
-- invoice_type: 'final' (default) | 'proforma' (50% deposit)
-- deposit_amount: pre-calculated amount due on this invoice
-- ============================================================

ALTER TABLE sf_invoices ADD COLUMN invoice_type   TEXT DEFAULT 'final';
ALTER TABLE sf_invoices ADD COLUMN deposit_amount REAL DEFAULT 0;
