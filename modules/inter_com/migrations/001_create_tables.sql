-- ============================================================
-- Inter-Com Module — Migration 001
-- Creates internal communication tables for messaging system.
-- ============================================================

-- Message types: direct, channel, announcement
CREATE TABLE IF NOT EXISTS ic_message_types (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,
    description TEXT
);

-- Channels for group conversations
CREATE TABLE IF NOT EXISTS ic_channels (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL,
    slug            TEXT    NOT NULL UNIQUE,
    description     TEXT,
    channel_type    TEXT    NOT NULL DEFAULT 'public' 
                    CHECK(channel_type IN ('public', 'private', 'restricted')),
    created_by      INTEGER REFERENCES users(id),
    created_at      TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at      TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Channel members (for private/restricted channels)
CREATE TABLE IF NOT EXISTS ic_channel_members (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id      INTEGER NOT NULL REFERENCES ic_channels(id) ON DELETE CASCADE,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role            TEXT    NOT NULL DEFAULT 'member' 
                    CHECK(role IN ('owner', 'admin', 'member')),
    joined_at       TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(channel_id, user_id)
);

-- Direct messages between two users
CREATE TABLE IF NOT EXISTS ic_conversations (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    participant_1   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    participant_2   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at      TEXT DEFAULT (datetime('now', 'localtime')),
    last_message_at TEXT,
    UNIQUE(participant_1, participant_2)
);

-- Main messages table (supports direct, channel, and announcement messages)
CREATE TABLE IF NOT EXISTS ic_messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    message_type    TEXT    NOT NULL DEFAULT 'direct' 
                    CHECK(message_type IN ('direct', 'channel', 'announcement')),
    conversation_id INTEGER REFERENCES ic_conversations(id) ON DELETE CASCADE,
    channel_id      INTEGER REFERENCES ic_channels(id) ON DELETE CASCADE,
    sender_id       INTEGER NOT NULL REFERENCES users(id),
    content         TEXT    NOT NULL,
    parent_id       INTEGER REFERENCES ic_messages(id) ON DELETE SET NULL,
    is_edited       INTEGER NOT NULL DEFAULT 0,
    is_deleted      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT DEFAULT (datetime('now', 'localtime')),
    updated_at      TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Message attachments (files, images, documents)
CREATE TABLE IF NOT EXISTS ic_attachments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id      INTEGER NOT NULL REFERENCES ic_messages(id) ON DELETE CASCADE,
    filename        TEXT    NOT NULL,
    original_name   TEXT    NOT NULL,
    file_size       INTEGER,
    mime_type       TEXT,
    uploaded_by     INTEGER REFERENCES users(id),
    uploaded_at     TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Read receipts for tracking message views
CREATE TABLE IF NOT EXISTS ic_read_receipts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id      INTEGER NOT NULL REFERENCES ic_messages(id) ON DELETE CASCADE,
    user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    read_at         TEXT DEFAULT (datetime('now', 'localtime')),
    UNIQUE(message_id, user_id)
);

-- User preferences for notifications and UI settings
CREATE TABLE IF NOT EXISTS ic_user_preferences (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id             INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    email_notifications INTEGER NOT NULL DEFAULT 1,
    desktop_notifications INTEGER NOT NULL DEFAULT 1,
    sound_enabled       INTEGER NOT NULL DEFAULT 1,
    theme               TEXT    NOT NULL DEFAULT 'light',
    updated_at          TEXT DEFAULT (datetime('now', 'localtime'))
);

-- Seed default message types
INSERT OR IGNORE INTO ic_message_types (name, description) VALUES
    ('direct', 'Direct one-to-one messages'),
    ('channel', 'Group channel messages'),
    ('announcement', 'Admin announcements to all users');

-- Seed default 'General' channel (created_by=1 assumes super_admin exists)
INSERT OR IGNORE INTO ic_channels (name, slug, description, channel_type, created_by)
VALUES ('General', 'general', 'Company-wide general discussion', 'public', 1);

-- Add all existing users to the General channel
INSERT OR IGNORE INTO ic_channel_members (channel_id, user_id, role)
SELECT 
    (SELECT id FROM ic_channels WHERE slug = 'general') AS channel_id,
    u.id AS user_id,
    'member' AS role
FROM users u;

-- Create indexes for better query performance
CREATE INDEX IF NOT EXISTS idx_ic_messages_conversation ON ic_messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_ic_messages_channel ON ic_messages(channel_id);
CREATE INDEX IF NOT EXISTS idx_ic_messages_sender ON ic_messages(sender_id);
CREATE INDEX IF NOT EXISTS idx_ic_messages_created ON ic_messages(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_ic_read_receipts_message ON ic_read_receipts(message_id);
CREATE INDEX IF NOT EXISTS idx_ic_read_receipts_user ON ic_read_receipts(user_id);
CREATE INDEX IF NOT EXISTS idx_ic_channel_members_channel ON ic_channel_members(channel_id);
CREATE INDEX IF NOT EXISTS idx_ic_channel_members_user ON ic_channel_members(user_id);
