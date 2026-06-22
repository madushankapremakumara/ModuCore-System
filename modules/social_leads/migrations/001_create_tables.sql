-- social_leads/migrations/001_create_tables.sql
-- ─────────────────────────────────────────────────────────────────────────────
-- Social Media Lead Management Module — initial schema
-- All tables prefixed with: social_leads_
-- ─────────────────────────────────────────────────────────────────────────────

-- ── Leads ────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS social_leads_leads (
    id             INTEGER  PRIMARY KEY AUTOINCREMENT,

    -- Core lead info
    mobile         TEXT     NOT NULL,
    source         TEXT     NOT NULL DEFAULT 'other',
    -- source values: meta_ads | instagram | tiktok | google | whatsapp | referral | other

    description    TEXT,
    notes          TEXT,

    status         TEXT     NOT NULL DEFAULT 'new',
    -- status values: new | contacted | interested | follow_up | converted | lost

    follow_up_date TEXT,           -- ISO date YYYY-MM-DD, NULL if not set

    -- Ownership
    created_by     INTEGER  REFERENCES users(id) ON DELETE SET NULL,
    assigned_to    INTEGER  REFERENCES users(id) ON DELETE SET NULL,
    updated_by     INTEGER  REFERENCES users(id) ON DELETE SET NULL,

    created_at     TEXT     NOT NULL DEFAULT (datetime('now')),
    updated_at     TEXT
);

CREATE INDEX IF NOT EXISTS idx_sl_leads_assigned_to
    ON social_leads_leads(assigned_to);

CREATE INDEX IF NOT EXISTS idx_sl_leads_status
    ON social_leads_leads(status);

CREATE INDEX IF NOT EXISTS idx_sl_leads_source
    ON social_leads_leads(source);

CREATE INDEX IF NOT EXISTS idx_sl_leads_follow_up
    ON social_leads_leads(follow_up_date);

CREATE INDEX IF NOT EXISTS idx_sl_leads_created_at
    ON social_leads_leads(created_at);


-- ── Notes (per-lead threaded notes) ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS social_leads_notes (
    id         INTEGER  PRIMARY KEY AUTOINCREMENT,
    lead_id    INTEGER  NOT NULL REFERENCES social_leads_leads(id),
    user_id    INTEGER  REFERENCES users(id) ON DELETE SET NULL,
    text       TEXT     NOT NULL,
    created_at TEXT     NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_sl_notes_lead_id
    ON social_leads_notes(lead_id);


-- ── Team (sales executives visible in dashboards) ─────────────────────────────
CREATE TABLE IF NOT EXISTS social_leads_team (
    user_id    INTEGER  PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    added_at   TEXT     NOT NULL DEFAULT (datetime('now'))
);
