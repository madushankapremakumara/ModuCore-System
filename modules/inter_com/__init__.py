"""
Inter-Com Module — ModuCore
========================================
Internal Communication & Messaging System

Roles:
  all authenticated users → send/receive messages, participate in channels
  admin / super_admin → full access, manage announcements

Features:
  - Direct messaging between users
  - Group channels (public/private)
  - Announcements from admin
  - Message threading
  - Read receipts
  - File attachments support
  - Real-time chat with Socket.IO
"""

import os
from functools import wraps
from flask import (Blueprint, render_template, request,
                   redirect, url_for, flash, jsonify, g, current_app)
from werkzeug.utils import secure_filename
from core.decorators import require_permission as _rp
from db.database import query, execute
from datetime import datetime
import json

# ─── Module metadata (auto-discovered by ModuCore) ──────────────────────────

MODULE_META = {
    "slug":        "inter_com",
    "name":        "Inter-Com",
    "description": "Internal communication system with messaging, channels, and announcements.",
    "version":     "1.0.0",
    "icon":        "message-square",
}

# File upload settings for attachments
ATTACHMENT_FOLDER = os.path.join('static', 'inter_com_attachments')
ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'xls', 'xlsx', 'png', 'jpg', 'jpeg', 'gif', 'txt', 'zip'}

blueprint = Blueprint(
    "inter_com", __name__,
    template_folder="templates"
)

# Socket.IO instance for real-time features
_socketio = None


def init_socketio(socketio):
    """Initialize Socket.IO for the Inter-Com module."""
    global _socketio
    _socketio = socketio
    
    # Import and initialize socket events
    from modules.inter_com.socketio_events import init_socketio as init_socket_events
    init_socket_events(socketio)


# ─── Permission decorator ────────────────────────────────────────────────────

def _ic_require(action):
    """
    Drop-in for @require_permission('inter_com', action).
    super_admin always passes.
    """
    def decorator(f):
        guarded = _rp("inter_com", action)(f)

        @wraps(f)
        def wrapped(*args, **kwargs):
            user = getattr(g, 'user', None)
            if user:
                role = (
                    user.get('role_slug') or
                    user.get('role_name') or ''
                ).lower()
                if role == 'super_admin':
                    return f(*args, **kwargs)
            return guarded(*args, **kwargs)
        return wrapped
    return decorator


# ─── Database initialisation ────────────────────────────────────────────────

_db_ready = False


@blueprint.before_request
def _ensure_db():
    global _db_ready
    if not _db_ready:
        _init_tables()
        _db_ready = True


def _init_tables():
    """Create tables if they don't exist (fallback if migrations fail)."""
    
    # Message types: direct, channel, announcement
    execute("""
        CREATE TABLE IF NOT EXISTS ic_message_types (\n            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL UNIQUE,
            description TEXT
        )
    """)
    
    # Channels for group conversations
    execute("""
        CREATE TABLE IF NOT EXISTS ic_channels (\n            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT    NOT NULL,
            slug            TEXT    NOT NULL UNIQUE,
            description     TEXT,
            channel_type    TEXT    NOT NULL DEFAULT 'public' 
                            CHECK(channel_type IN ('public', 'private', 'restricted')),
            created_by      INTEGER REFERENCES users(id),
            created_at      TEXT DEFAULT (datetime('now', 'localtime')),
            updated_at      TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    
    # Channel members (for private/restricted channels)
    execute("""
        CREATE TABLE IF NOT EXISTS ic_channel_members (\n            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            channel_id      INTEGER NOT NULL REFERENCES ic_channels(id) ON DELETE CASCADE,
            user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role            TEXT    NOT NULL DEFAULT 'member' 
                            CHECK(role IN ('owner', 'admin', 'member')),
            joined_at       TEXT DEFAULT (datetime('now', 'localtime')),
            UNIQUE(channel_id, user_id)
        )
    """)
    
    # Direct messages
    execute("""
        CREATE TABLE IF NOT EXISTS ic_conversations (\n            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            participant_1   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            participant_2   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at      TEXT DEFAULT (datetime('now', 'localtime')),
            last_message_at TEXT,
            UNIQUE(participant_1, participant_2)
        )
    """)
    
    # Main messages table
    execute("""
        CREATE TABLE IF NOT EXISTS ic_messages (\n            id              INTEGER PRIMARY KEY AUTOINCREMENT,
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
        )
    """)
    
    # Message attachments
    execute("""
        CREATE TABLE IF NOT EXISTS ic_attachments (\n            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id      INTEGER NOT NULL REFERENCES ic_messages(id) ON DELETE CASCADE,
            filename        TEXT    NOT NULL,
            original_name   TEXT    NOT NULL,
            file_size       INTEGER,\n            mime_type       TEXT,
            uploaded_by     INTEGER REFERENCES users(id),
            uploaded_at     TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    
    # Read receipts
    execute("""
        CREATE TABLE IF NOT EXISTS ic_read_receipts (\n            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id      INTEGER NOT NULL REFERENCES ic_messages(id) ON DELETE CASCADE,
            user_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            read_at         TEXT DEFAULT (datetime('now', 'localtime')),
            UNIQUE(message_id, user_id)
        )
    """)
    
    # User preferences (notifications, etc.)
    execute("""
        CREATE TABLE IF NOT EXISTS ic_user_preferences (\n            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id             INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
            email_notifications INTEGER NOT NULL DEFAULT 1,
            desktop_notifications INTEGER NOT NULL DEFAULT 1,
            sound_enabled       INTEGER NOT NULL DEFAULT 1,
            theme               TEXT    NOT NULL DEFAULT 'light',
            updated_at          TEXT DEFAULT (datetime('now', 'localtime'))
        )
    """)
    
    # Seed default message types
    defaults = [
        ('direct', 'Direct one-to-one messages'),
        ('channel', 'Group channel messages'),
        ('announcement', 'Admin announcements to all users'),
    ]
    for name, desc in defaults:
        if not query("SELECT id FROM ic_message_types WHERE name = ?", (name,)):
            execute(
                "INSERT INTO ic_message_types (name, description) VALUES (?, ?)",
                (name, desc)
            )
    
    # Seed default 'General' channel
    if not query("SELECT id FROM ic_channels WHERE slug = 'general'"):
        general_id = execute("""
            INSERT INTO ic_channels (name, slug, description, channel_type, created_by)
            VALUES (?, ?, ?, ?, ?)
        """, ('General', 'general', 'Company-wide general discussion', 'public', 1))
        
        # Add all existing users to general channel
        users = query("SELECT id FROM users")
        for user in users:
            execute("""
                INSERT OR IGNORE INTO ic_channel_members (channel_id, user_id, role)
                VALUES (?, ?, ?)
            """, (general_id, user['id'], 'member'))


# ─── Shared helpers ──────────────────────────────────────────────────────────

def _allowed_file(filename):
    """Check if file extension is allowed."""
    if '.' not in filename:
        return False
    ext = filename.rsplit('.', 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def _save_attachment(file_obj, message_id):
    """Save uploaded attachment; return attachment record or None."""
    if not file_obj or not file_obj.filename:
        return None
    
    if not _allowed_file(file_obj.filename):
        return None
    
    filename = secure_filename(file_obj.filename)
    # Add timestamp to avoid conflicts
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    name_parts = filename.rsplit('.', 1)
    if len(name_parts) > 1:
        filename = f"{name_parts[0]}_{timestamp}.{name_parts[1]}"
    else:
        filename = f"{filename}_{timestamp}"
    
    save_dir = os.path.join(current_app.root_path, ATTACHMENT_FOLDER)
    os.makedirs(save_dir, exist_ok=True)
    filepath = os.path.join(save_dir, filename)
    
    file_obj.save(filepath)
    
    # Get file size
    file_size = os.path.getsize(filepath)
    
    # Save attachment record
    att_id = execute("""
        INSERT INTO ic_attachments (message_id, filename, original_name, file_size, mime_type, uploaded_by)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (message_id, filename, file_obj.filename, file_size, file_obj.content_type, g.user['id']))
    
    return query("SELECT * FROM ic_attachments WHERE id = ?", (att_id,), one=True)


def _get_or_create_conversation(user1_id, user2_id):
    """Get or create a direct conversation between two users."""
    # Check existing conversation (order-independent)
    conv = query("""
        SELECT * FROM ic_conversations 
        WHERE (participant_1 = ? AND participant_2 = ?)
           OR (participant_1 = ? AND participant_2 = ?)
    """, (user1_id, user2_id, user2_id, user1_id))
    
    if conv:
        return dict(conv[0])
    
    # Create new conversation
    conv_id = execute("""
        INSERT INTO ic_conversations (participant_1, participant_2, created_at)
        VALUES (?, ?, datetime('now', 'localtime'))
    """, (min(user1_id, user2_id), max(user1_id, user2_id)))
    
    return query("SELECT * FROM ic_conversations WHERE id = ?", (conv_id,), one=True)


def _send_message(content, message_type='direct', conversation_id=None, channel_id=None, parent_id=None):
    """Send a new message and return the message record."""
    msg_id = execute("""
        INSERT INTO ic_messages (message_type, conversation_id, channel_id, sender_id, content, parent_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, datetime('now', 'localtime'))
    """, (message_type, conversation_id, channel_id, g.user['id'], content, parent_id))
    
    # Update conversation's last_message_at if direct message
    if conversation_id:
        execute("""
            UPDATE ic_conversations SET last_message_at = datetime('now', 'localtime')
            WHERE id = ?
        """, (conversation_id,))
    
    # Update channel's updated_at if channel message
    if channel_id:
        execute("""
            UPDATE ic_channels SET updated_at = datetime('now', 'localtime')
            WHERE id = ?
        """, (channel_id,))
    
    return query("SELECT * FROM ic_messages WHERE id = ?", (msg_id,), one=True)


def _mark_as_read(message_id):
    """Mark a message as read by current user."""
    execute("""
        INSERT OR IGNORE INTO ic_read_receipts (message_id, user_id, read_at)
        VALUES (?, ?, datetime('now', 'localtime'))
    """, (message_id, g.user['id']))


def _get_unread_count(user_id=None):
    """Get count of unread messages for current user."""
    if user_id is None:
        user_id = g.user['id']
    
    # Unread direct messages
    direct_unread = query("""
        SELECT COUNT(*) AS cnt FROM ic_messages m
        JOIN ic_conversations c ON c.id = m.conversation_id
        LEFT JOIN ic_read_receipts rr ON rr.message_id = m.id AND rr.user_id = ?
        WHERE m.message_type = 'direct'
        AND m.sender_id != ?
        AND (c.participant_1 = ? OR c.participant_2 = ?)
        AND rr.id IS NULL
        AND m.is_deleted = 0
    """, (user_id, user_id, user_id, user_id))
    
    # Unread channel messages (simplified - could be optimized)
    channel_unread = query("""
        SELECT COUNT(*) AS cnt FROM ic_messages m
        JOIN ic_channel_members cm ON cm.channel_id = m.channel_id
        LEFT JOIN ic_read_receipts rr ON rr.message_id = m.id AND rr.user_id = ?
        WHERE m.message_type = 'channel'
        AND m.sender_id != ?
        AND cm.user_id = ?
        AND rr.id IS NULL
        AND m.is_deleted = 0
    """, (user_id, user_id, user_id))
    
    direct_count = direct_unread[0]['cnt'] if direct_unread else 0
    channel_count = channel_unread[0]['cnt'] if channel_unread else 0
    
    return direct_count + channel_count


def _get_recent_conversations(limit=20):
    """Get recent conversations for current user with last message preview."""
    rows = query("""
        SELECT c.*,
               u1.username AS participant_1_name,
               u2.username AS participant_2_name,
               (SELECT m.content FROM ic_messages m 
                WHERE m.conversation_id = c.id 
                ORDER BY m.created_at DESC LIMIT 1) AS last_message,
               (SELECT m.created_at FROM ic_messages m 
                WHERE m.conversation_id = c.id 
                ORDER BY m.created_at DESC LIMIT 1) AS last_message_at,
               (SELECT COUNT(*) FROM ic_messages m
                LEFT JOIN ic_read_receipts rr ON rr.message_id = m.id AND rr.user_id = ?
                WHERE m.conversation_id = c.id
                AND m.sender_id != ?
                AND m.is_deleted = 0
                AND rr.id IS NULL) AS unread_count
        FROM ic_conversations c
        JOIN users u1 ON u1.id = c.participant_1
        JOIN users u2 ON u2.id = c.participant_2
        WHERE c.participant_1 = ? OR c.participant_2 = ?
        ORDER BY last_message_at DESC
        LIMIT ?
    """, (g.user['id'], g.user['id'], g.user['id'], g.user['id'], limit))
    
    conversations = []
    for row in rows:
        conv = dict(row)
        # Determine other participant
        if conv['participant_1'] == g.user['id']:
            conv['other_user'] = {
                'id': conv['participant_2'],
                'username': conv['participant_2_name']
            }
        else:
            conv['other_user'] = {
                'id': conv['participant_1'],
                'username': conv['participant_1_name']
            }
        conversations.append(conv)
    
    return conversations


def _get_channel_messages(channel_id, limit=50):
    """Get messages from a channel."""
    rows = query("""
        SELECT m.*,
               u.username AS sender_name,
               (SELECT COUNT(*) FROM ic_read_receipts rr WHERE rr.message_id = m.id) AS read_count,
               (SELECT 1 FROM ic_read_receipts rr 
                WHERE rr.message_id = m.id AND rr.user_id = ?) AS is_read
        FROM ic_messages m
        JOIN users u ON u.id = m.sender_id
        WHERE m.channel_id = ?
        AND m.is_deleted = 0
        ORDER BY m.created_at DESC
        LIMIT ?
    """, (g.user['id'], channel_id, limit))
    
    messages = [dict(row) for row in reversed(rows)] if rows else []
    
    # Mark all as read
    for msg in messages:
        _mark_as_read(msg['id'])
    
    return messages


def _get_conversation_messages(conversation_id, limit=50):
    """Get messages from a direct conversation."""
    rows = query("""
        SELECT m.*,
               u.username AS sender_name,
               (SELECT 1 FROM ic_read_receipts rr 
                WHERE rr.message_id = m.id AND rr.user_id = ?) AS is_read
        FROM ic_messages m
        JOIN users u ON u.id = m.sender_id
        WHERE m.conversation_id = ?
        AND m.is_deleted = 0
        ORDER BY m.created_at DESC
        LIMIT ?
    """, (g.user['id'], conversation_id, limit))
    
    messages = [dict(row) for row in reversed(rows)] if rows else []
    
    # Mark all as read
    for msg in messages:
        _mark_as_read(msg['id'])
    
    return messages


def _get_user_channels(user_id=None):
    """Get channels that user is member of."""
    if user_id is None:
        user_id = g.user['id']
    
    rows = query("""
        SELECT c.*,
               cm.role AS member_role,
               (SELECT COUNT(*) FROM ic_channel_members WHERE channel_id = c.id) AS member_count,
               (SELECT u.username FROM users u WHERE u.id = c.created_by) AS creator_name
        FROM ic_channels c
        JOIN ic_channel_members cm ON cm.channel_id = c.id AND cm.user_id = ?
        ORDER BY c.updated_at DESC
    """, (user_id,))
    
    return [dict(row) for row in rows] if rows else []


def _get_all_users(exclude_current=True):
    """Get list of all active users for messaging."""
    conditions = ["is_active = 1"]
    args = []
    
    if exclude_current:
        conditions.append("id != ?")
        args.append(g.user['id'])
    
    rows = query(f"""
        SELECT id, username, email, role_id
        FROM users
        WHERE {" AND ".join(conditions)}
        ORDER BY username
    """, tuple(args))
    
    return [dict(row) for row in rows] if rows else []


# ════════════════════════════════════════════════════════════════════════════
# DASHBOARD / INBOX
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/")
@_ic_require("view")
def index():
    """Show main inbox/dashboard with recent conversations and unread count."""
    conversations = _get_recent_conversations()
    channels = _get_user_channels()
    unread_total = _get_unread_count()
    
    return render_template("modules/inter_com/inbox.html",
                         conversations=conversations,
                         channels=channels,
                         unread_total=unread_total)


# ════════════════════════════════════════════════════════════════════════════
# DIRECT MESSAGING
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/users")
@_ic_require("view")
def user_list():
    """List all users available for direct messaging."""
    users = _get_all_users()
    return render_template("modules/inter_com/users.html", users=users)


@blueprint.route("/chat/<int:user_id>")
@_ic_require("view")
def chat_with_user(user_id):
    """Direct chat view with another user."""
    if user_id == g.user['id']:
        flash("Cannot chat with yourself.", "warning")
        return redirect(url_for(".index"))
    
    # Verify target user exists and is active
    target = query("SELECT id, username, email FROM users WHERE id = ? AND is_active = 1", (user_id,))
    if not target:
        flash("User not found.", "error")
        return redirect(url_for(".index"))
    
    target = dict(target[0])
    conversation = _get_or_create_conversation(g.user['id'], user_id)
    messages = _get_conversation_messages(conversation['id'])
    
    return render_template("modules/inter_com/chat.html",
                         target_user=target,
                         conversation=conversation,
                         messages=messages)


@blueprint.route("/chat/<int:user_id>/send", methods=["POST"])
@_ic_require("create")
def send_direct_message(user_id):
    """Send a direct message to another user."""
    if user_id == g.user['id']:
        return jsonify({"error": "Cannot message yourself"}), 400
    
    content = request.form.get('content', '').strip()
    if not content:
        flash("Message cannot be empty.", "warning")
        return redirect(url_for(".chat_with_user", user_id=user_id))
    
    conversation = _get_or_create_conversation(g.user['id'], user_id)
    message = _send_message(
        content=content,
        message_type='direct',
        conversation_id=conversation['id']
    )
    
    # Handle file attachment if present
    if 'attachment' in request.files:
        file = request.files['attachment']
        if file and file.filename:
            _save_attachment(file, message['id'])
    
    # Could send notification here
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            "success": True,
            "message": dict(message)
        })
    
    flash("Message sent!", "success")
    return redirect(url_for(".chat_with_user", user_id=user_id))


# ════════════════════════════════════════════════════════════════════════════
# CHANNELS
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/channels")
@_ic_require("view")
def channel_list():
    """List all channels user has access to."""
    channels = _get_user_channels()
    public_channels = query("""
        SELECT c.*, 
               (SELECT u.username FROM users u WHERE u.id = c.created_by) AS creator_name,
               (SELECT COUNT(*) FROM ic_channel_members WHERE channel_id = c.id) AS member_count
        FROM ic_channels c
        WHERE c.channel_type = 'public'
        ORDER BY c.created_at DESC
    """)
    
    return render_template("modules/inter_com/channels.html",
                         my_channels=channels,
                         public_channels=public_channels)


@blueprint.route("/channel/<int:channel_id>")
@_ic_require("view")
def view_channel(channel_id):
    """View channel and its messages."""
    channel = query("SELECT * FROM ic_channels WHERE id = ?", (channel_id,))
    if not channel:
        flash("Channel not found.", "error")
        return redirect(url_for(".channel_list"))
    
    channel = dict(channel[0])
    
    # Check membership for private/restricted channels
    if channel['channel_type'] in ('private', 'restricted'):
        membership = query("""
            SELECT * FROM ic_channel_members 
            WHERE channel_id = ? AND user_id = ?
        """, (channel_id, g.user['id']))
        
        if not membership:
            flash("You don't have access to this channel.", "error")
            return redirect(url_for(".channel_list"))
    
    messages = _get_channel_messages(channel_id)
    members = query("""
        SELECT cm.*, u.username, u.email
        FROM ic_channel_members cm
        JOIN users u ON u.id = cm.user_id
        WHERE cm.channel_id = ?
        ORDER BY cm.joined_at
    """, (channel_id,))
    
    return render_template("modules/inter_com/channel_view.html",
                         channel=channel,
                         messages=messages,
                         members=members)


@blueprint.route("/channel/create", methods=["GET", "POST"])
@_ic_require("create")
def create_channel():
    """Create a new channel."""
    if request.method == "POST":
        name = request.form.get('name', '').strip()
        description = request.form.get('description', '').strip()
        channel_type = request.form.get('channel_type', 'public').strip()
        
        if not name:
            flash("Channel name is required.", "warning")
            return redirect(url_for(".create_channel"))
        
        # Generate slug
        slug = name.lower().replace(' ', '-').replace('_', '-')
        existing = query("SELECT id FROM ic_channels WHERE slug = ?", (slug,))
        if existing:
            slug = f"{slug}-{g.user['id']}"
        
        channel_id = execute("""
            INSERT INTO ic_channels (name, slug, description, channel_type, created_by)
            VALUES (?, ?, ?, ?, ?)
        """, (name, slug, description, channel_type, g.user['id']))
        
        # Add creator as owner
        execute("""
            INSERT INTO ic_channel_members (channel_id, user_id, role)
            VALUES (?, ?, ?)
        """, (channel_id, g.user['id'], 'owner'))
        
        flash(f"Channel '{name}' created successfully!", "success")
        return redirect(url_for(".view_channel", channel_id=channel_id))
    
    return render_template("modules/inter_com/channel_create.html")


@blueprint.route("/channel/<int:channel_id>/send", methods=["POST"])
@_ic_require("create")
def send_channel_message(channel_id):
    """Send a message to a channel."""
    channel = query("SELECT * FROM ic_channels WHERE id = ?", (channel_id,))
    if not channel:
        return jsonify({"error": "Channel not found"}), 404
    
    channel = dict(channel[0])
    
    # Check membership
    if channel['channel_type'] in ('private', 'restricted'):
        membership = query("""
            SELECT * FROM ic_channel_members 
            WHERE channel_id = ? AND user_id = ?
        """, (channel_id, g.user['id']))
        if not membership:
            return jsonify({"error": "Access denied"}), 403
    
    content = request.form.get('content', '').strip()
    if not content:
        flash("Message cannot be empty.", "warning")
        return redirect(url_for(".view_channel", channel_id=channel_id))
    
    message = _send_message(
        content=content,
        message_type='channel',
        channel_id=channel_id
    )
    
    # Handle attachment
    if 'attachment' in request.files:
        file = request.files['attachment']
        if file and file.filename:
            _save_attachment(file, message['id'])
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({
            "success": True,
            "message": dict(message)
        })
    
    flash("Message sent!", "success")
    return redirect(url_for(".view_channel", channel_id=channel_id))


@blueprint.route("/channel/<int:channel_id>/join", methods=["POST"])
@_ic_require("create")
def join_channel(channel_id):
    """Join a public channel."""
    channel = query("SELECT * FROM ic_channels WHERE id = ?", (channel_id,))
    if not channel:
        flash("Channel not found.", "error")
        return redirect(url_for(".channel_list"))
    
    channel = dict(channel[0])
    
    if channel['channel_type'] != 'public':
        flash("Cannot join this channel directly.", "warning")
        return redirect(url_for(".channel_list"))
    
    # Check if already member
    existing = query("""
        SELECT id FROM ic_channel_members 
        WHERE channel_id = ? AND user_id = ?
    """, (channel_id, g.user['id']))
    
    if existing:
        flash("Already a member of this channel.", "info")
        return redirect(url_for(".view_channel", channel_id=channel_id))
    
    execute("""
        INSERT INTO ic_channel_members (channel_id, user_id, role)
        VALUES (?, ?, ?)
    """, (channel_id, g.user['id'], 'member'))
    
    flash(f"Joined channel '{channel['name']}'", "success")
    return redirect(url_for(".view_channel", channel_id=channel_id))


# ════════════════════════════════════════════════════════════════════════════
# ANNOUNCEMENTS (Admin only)
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/announcements")
@_ic_require("view")
def announcement_list():
    """List all announcements."""
    rows = query("""
        SELECT m.*,
               u.username AS sender_name,
               (SELECT COUNT(*) FROM ic_read_receipts rr WHERE rr.message_id = m.id) AS read_count
        FROM ic_messages m
        JOIN users u ON u.id = m.sender_id
        WHERE m.message_type = 'announcement'
        AND m.is_deleted = 0
        ORDER BY m.created_at DESC
    """)
    
    announcements = [dict(row) for row in rows]
    return render_template("modules/inter_com/announcements.html",
                         announcements=announcements)


@blueprint.route("/announcement/create", methods=["GET", "POST"])
@_ic_require("admin")
def create_announcement():
    """Create an announcement (admin only)."""
    if request.method == "POST":
        content = request.form.get('content', '').strip()
        if not content:
            flash("Announcement content is required.", "warning")
            return redirect(url_for(".create_announcement"))
        
        message = _send_message(
            content=content,
            message_type='announcement'
        )
        
        flash("Announcement posted!", "success")
        return redirect(url_for(".announcement_list"))
    
    return render_template("modules/inter_com/announcement_create.html")


# ════════════════════════════════════════════════════════════════════════════
# MESSAGE MANAGEMENT
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/message/<int:message_id>/read", methods=["POST"])
@_ic_require("view")
def mark_message_read(message_id):
    """Mark a specific message as read."""
    _mark_as_read(message_id)
    return jsonify({"success": True})


@blueprint.route("/message/<int:message_id>/edit", methods=["GET", "POST"])
@_ic_require("edit")
def edit_message(message_id):
    """Edit own message."""
    message = query("SELECT * FROM ic_messages WHERE id = ?", (message_id,))
    if not message:
        flash("Message not found.", "error")
        return redirect(url_for(".index"))
    
    message = dict(message[0])
    
    if message['sender_id'] != g.user['id']:
        flash("Cannot edit another user's message.", "error")
        return redirect(url_for(".index"))
    
    if request.method == "POST":
        content = request.form.get('content', '').strip()
        if not content:
            flash("Message cannot be empty.", "warning")
            return redirect(url_for(".edit_message", message_id=message_id))
        
        execute("""
            UPDATE ic_messages 
            SET content = ?, is_edited = 1, updated_at = datetime('now', 'localtime')
            WHERE id = ?
        """, (content, message_id))
        
        flash("Message updated!", "success")
        
        # Redirect back to conversation/channel
        if message['message_type'] == 'direct':
            conv = query("SELECT * FROM ic_conversations WHERE id = ?", (message['conversation_id'],))
            if conv:
                other_id = conv[0]['participant_2'] if conv[0]['participant_1'] == g.user['id'] else conv[0]['participant_1']
                return redirect(url_for(".chat_with_user", user_id=other_id))
        elif message['message_type'] == 'channel':
            return redirect(url_for(".view_channel", channel_id=message['channel_id']))
        
        return redirect(url_for(".index"))
    
    return render_template("modules/inter_com/message_edit.html", message=message)


@blueprint.route("/message/<int:message_id>/delete", methods=["POST"])
@_ic_require("delete")
def delete_message(message_id):
    """Soft delete a message."""
    message = query("SELECT * FROM ic_messages WHERE id = ?", (message_id,))
    if not message:
        return jsonify({"error": "Message not found"}), 404
    
    message = dict(message[0])
    
    # Only sender or admin can delete
    if message['sender_id'] != g.user['id'] and g.user.get('role_name') not in ('admin', 'super_admin'):
        return jsonify({"error": "Cannot delete another user's message"}), 403
    
    execute("""
        UPDATE ic_messages 
        SET is_deleted = 1, content = '[Deleted]', updated_at = datetime('now', 'localtime')
        WHERE id = ?
    """, (message_id,))
    
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return jsonify({"success": True})
    
    flash("Message deleted.", "info")
    
    # Redirect appropriately
    if message['message_type'] == 'direct' and message['conversation_id']:
        conv = query("SELECT * FROM ic_conversations WHERE id = ?", (message['conversation_id'],))
        if conv:
            other_id = conv[0]['participant_2'] if conv[0]['participant_1'] == g.user['id'] else conv[0]['participant_1']
            return redirect(url_for(".chat_with_user", user_id=other_id))
    elif message['message_type'] == 'channel' and message['channel_id']:
        return redirect(url_for(".view_channel", channel_id=message['channel_id']))
    
    return redirect(url_for(".index"))


# ════════════════════════════════════════════════════════════════════════════
# API ENDPOINTS (for AJAX)
# ════════════════════════════════════════════════════════════════════════════

@blueprint.route("/api/unread-count")
@_ic_require("view")
def api_unread_count():
    """Get unread message count."""
    count = _get_unread_count()
    return jsonify({"count": count})


@blueprint.route("/api/conversations")
@_ic_require("view")
def api_conversations():
    """Get recent conversations."""
    limit = request.args.get('limit', 20, type=int)
    conversations = _get_recent_conversations(limit)
    return jsonify({"conversations": conversations})


@blueprint.route("/api/messages/<int:conversation_id>")
@_ic_require("view")
def api_messages(conversation_id):
    """Get messages from a conversation."""
    limit = request.args.get('limit', 50, type=int)
    messages = _get_conversation_messages(conversation_id, limit)
    return jsonify({"messages": messages})


@blueprint.route("/api/users/search")
@_ic_require("view")
def api_search_users():
    """Search users by username."""
    query_str = request.args.get('q', '').strip()
    if not query_str:
        return jsonify({"users": []})
    
    users = query("""
        SELECT id, username, email 
        FROM users 
        WHERE username LIKE ? AND is_active = 1 AND id != ?
        LIMIT 10
    """, (f"%{query_str}%", g.user['id']))
    
    return jsonify({"users": [dict(u) for u in users] if users else []})
