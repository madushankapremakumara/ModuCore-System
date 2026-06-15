-- ============================================================
-- Sales Force Module — Migration 005
-- Leaderboard: tracks which sales executives are displayed.
-- ============================================================

CREATE TABLE IF NOT EXISTS sf_leaderboard_members (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id  INTEGER NOT NULL UNIQUE,   -- FK → users.id
    added_by INTEGER,
    added_at TEXT DEFAULT (datetime('now', 'localtime'))
);
