-- ============================================================
-- Sales Force Module — Migration 009
-- Adds payment method tracking and bank account management.
-- ============================================================

ALTER TABLE sf_payments ADD COLUMN payment_method   TEXT DEFAULT 'cash';
-- Values: 'cash' | 'bank_transfer' | 'cheque'

ALTER TABLE sf_payments ADD COLUMN bank_account_id  INTEGER;
-- FK → sf_bank_accounts.id (only set when payment_method = 'bank_transfer')

ALTER TABLE sf_payments ADD COLUMN cheque_no        TEXT;
-- Cheque number (only set when payment_method = 'cheque')

CREATE TABLE IF NOT EXISTS sf_bank_accounts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    bank_name    TEXT NOT NULL,
    account_name TEXT,
    account_no   TEXT,
    branch       TEXT,
    is_active    INTEGER NOT NULL DEFAULT 1,
    added_by     INTEGER,
    created_at   TEXT DEFAULT (datetime('now', 'localtime'))
);
