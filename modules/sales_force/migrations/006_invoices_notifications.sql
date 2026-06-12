-- ============================================================
-- Sales Force Module — Migration 006
-- Adds invoice request/approval flow + in-app notifications.
-- Removes "Lead" from default statuses.
-- ============================================================

-- Re-assign any sales using "Lead" status to NULL, then remove
UPDATE sf_sales SET status_id = NULL
  WHERE status_id = (SELECT id FROM sf_statuses WHERE name = 'Lead' LIMIT 1);
DELETE FROM sf_statuses WHERE name = 'Lead';

-- Invoice requests
CREATE TABLE IF NOT EXISTS sf_invoices (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    sale_id          INTEGER NOT NULL REFERENCES sf_sales(id),
    invoice_no       TEXT UNIQUE,
    requested_by     INTEGER NOT NULL,          -- users.id
    requested_at     TEXT DEFAULT (datetime('now','localtime')),
    status           TEXT DEFAULT 'pending',    -- pending | approved | rejected
    approved_by      INTEGER,
    approved_at      TEXT,
    rejection_reason TEXT
);

-- In-app notifications
CREATE TABLE IF NOT EXISTS sf_notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    message    TEXT NOT NULL,
    link       TEXT,
    is_read    INTEGER DEFAULT 0,
    created_at TEXT DEFAULT (datetime('now','localtime'))
);
