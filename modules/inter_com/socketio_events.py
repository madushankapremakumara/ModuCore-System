"""
Socket.IO Events for Inter-Com Module — Real-time Chat
========================================================
Handles WebSocket events for instant messaging, typing indicators,
read receipts, and online status.
"""

import socketio
from datetime import datetime
from db.database import query, execute

# Create Socket.IO server instance (will be bound in init_socketio)
sio = socketio.Server(async_mode='eventlet')

# Store online users: {user_id: sid}
online_users = {}

# Store typing status: {(conversation_id or channel_id, user_id): timestamp}
typing_status = {}


def get_user_by_id(user_id):
    """Get user by ID from database."""
    return query(
        "SELECT u.*, r.name AS role_name, r.is_system AS role_is_system "
        "FROM users u LEFT JOIN roles r ON r.id = u.role_id "
        "WHERE u.id = ? AND u.is_active = 1",
        (user_id,), one=True
    )


def init_socketio(socketio_server):
    """Attach Socket.IO server and register event handlers."""
    global sio
    sio = socketio_server
    
    # Register all event handlers
    sio.on('connect', handle_connect)
    sio.on('disconnect', handle_disconnect)
    sio.on('join_conversation', handle_join_conversation)
    sio.on('leave_conversation', handle_leave_conversation)
    sio.on('send_message', handle_send_message)
    sio.on('typing_start', handle_typing_start)
    sio.on('typing_stop', handle_typing_stop)
    sio.on('mark_read', handle_mark_read)
    sio.on('get_online_users', handle_get_online_users)


def handle_connect(sid, environ):
    """Handle client connection."""
    print(f"[SocketIO] Client connected: {sid}")


def handle_disconnect(sid):
    """Handle client disconnection."""
    print(f"[SocketIO] Client disconnected: {sid}")
    
    # Remove user from online_users
    user_id_to_remove = None
    for user_id, user_sid in list(online_users.items()):
        if user_sid == sid:
            user_id_to_remove = user_id
            break
    
    if user_id_to_remove:
        del online_users[user_id_to_remove]
        # Broadcast offline status
        sio.emit('user_offline', {'user_id': user_id_to_remove}, broadcast=True)


@sio.on('auth')
def handle_auth(sid, data):
    """Authenticate user after connection."""
    user_id = data.get('user_id')
    if not user_id:
        sio.emit('auth_error', {'message': 'User ID required'}, room=sid)
        return
    
    user = get_user_by_id(user_id)
    if not user:
        sio.emit('auth_error', {'message': 'Invalid user'}, room=sid)
        return
    
    # Store user's session
    online_users[user_id] = sid
    
    # Join user-specific room for direct messages
    sio.enter_room(sid, f'user_{user_id}')
    
    # Notify others that user is online
    sio.emit('user_online', {'user_id': user_id, 'username': user['username']}, broadcast=True)
    
    # Send confirmation to user
    sio.emit('auth_success', {
        'user_id': user_id,
        'username': user['username']
    }, room=sid)
    
    print(f"[SocketIO] User {user_id} ({user['username']}) authenticated")


def handle_join_conversation(sid, data):
    """Join a conversation or channel room."""
    user_id = data.get('user_id')
    conversation_id = data.get('conversation_id')
    channel_id = data.get('channel_id')
    
    if not user_id:
        sio.emit('error', {'message': 'User ID required'}, room=sid)
        return
    
    room = None
    room_type = None
    
    if conversation_id:
        room = f'conv_{conversation_id}'
        room_type = 'conversation'
    elif channel_id:
        room = f'channel_{channel_id}'
        room_type = 'channel'
    
    if room:
        sio.enter_room(sid, room)
        print(f"[SocketIO] User {user_id} joined {room_type} room: {room}")
        
        # Send confirmation
        sio.emit('joined_room', {
            'room': room,
            'room_type': room_type,
            'conversation_id': conversation_id,
            'channel_id': channel_id
        }, room=sid)


def handle_leave_conversation(sid, data):
    """Leave a conversation or channel room."""
    user_id = data.get('user_id')
    conversation_id = data.get('conversation_id')
    channel_id = data.get('channel_id')
    
    room = None
    if conversation_id:
        room = f'conv_{conversation_id}'
    elif channel_id:
        room = f'channel_{channel_id}'
    
    if room:
        sio.leave_room(sid, room)
        print(f"[SocketIO] User {user_id} left room: {room}")


def handle_send_message(sid, data):
    """Handle sending a message via WebSocket."""
    user_id = data.get('user_id')
    content = data.get('content', '').strip()
    conversation_id = data.get('conversation_id')
    channel_id = data.get('channel_id')
    parent_id = data.get('parent_id')
    
    if not user_id or not content:
        sio.emit('message_error', {'message': 'User ID and content required'}, room=sid)
        return
    
    # Determine message type
    if conversation_id:
        message_type = 'direct'
        room = f'conv_{conversation_id}'
    elif channel_id:
        message_type = 'channel'
        room = f'channel_{channel_id}'
    else:
        sio.emit('message_error', {'message': 'Conversation or channel ID required'}, room=sid)
        return
    
    try:
        # Insert message into database
        msg_id = execute("""
            INSERT INTO ic_messages (message_type, conversation_id, channel_id, sender_id, content, parent_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now', 'localtime'))
        """, (message_type, conversation_id, channel_id, user_id, content, parent_id))
        
        # Get full message record with sender info
        message = query("""
            SELECT m.*, u.username AS sender_name
            FROM ic_messages m
            JOIN users u ON u.id = m.sender_id
            WHERE m.id = ?
        """, (msg_id,), one=True)
        
        if not message:
            sio.emit('message_error', {'message': 'Failed to create message'}, room=sid)
            return
        
        message = dict(message)
        
        # Update conversation last_message_at
        if conversation_id:
            execute("""
                UPDATE ic_conversations SET last_message_at = datetime('now', 'localtime')
                WHERE id = ?
            """, (conversation_id,))
        
        # Update channel updated_at
        if channel_id:
            execute("""
                UPDATE ic_channels SET updated_at = datetime('now', 'localtime')
                WHERE id = ?
            """, (channel_id,))
        
        # Clear typing status for this user in this room
        typing_key = (conversation_id or channel_id, user_id)
        if typing_key in typing_status:
            del typing_status[typing_key]
            # Notify others that user stopped typing
            sio.emit('user_typing', {
                'user_id': user_id,
                'conversation_id': conversation_id,
                'channel_id': channel_id,
                'is_typing': False
            }, room=room)
        
        # Broadcast message to room
        sio.emit('new_message', {
            'id': message['id'],
            'message_type': message['message_type'],
            'conversation_id': message['conversation_id'],
            'channel_id': message['channel_id'],
            'sender_id': message['sender_id'],
            'sender_name': message['sender_name'],
            'content': message['content'],
            'parent_id': message['parent_id'],
            'is_edited': bool(message['is_edited']),
            'is_deleted': bool(message['is_deleted']),
            'created_at': message['created_at'],
            'updated_at': message['updated_at']
        }, room=room)
        
        # Also send to sender
        sio.emit('message_sent', {
            'success': True,
            'message': {
                'id': message['id'],
                'content': message['content'],
                'created_at': message['created_at']
            }
        }, room=sid)
        
        print(f"[SocketIO] Message {msg_id} sent to {room}")
        
    except Exception as e:
        print(f"[SocketIO] Error sending message: {e}")
        sio.emit('message_error', {'message': str(e)}, room=sid)


def handle_typing_start(sid, data):
    """Handle user starting to type."""
    user_id = data.get('user_id')
    username = data.get('username', 'Someone')
    conversation_id = data.get('conversation_id')
    channel_id = data.get('channel_id')
    
    if not user_id:
        return
    
    room = None
    if conversation_id:
        room = f'conv_{conversation_id}'
    elif channel_id:
        room = f'channel_{channel_id}'
    
    if room:
        typing_key = (conversation_id or channel_id, user_id)
        typing_status[typing_key] = datetime.now()
        
        # Broadcast typing status to room (except sender)
        sio.emit('user_typing', {
            'user_id': user_id,
            'username': username,
            'conversation_id': conversation_id,
            'channel_id': channel_id,
            'is_typing': True
        }, room=room)


def handle_typing_stop(sid, data):
    """Handle user stopping typing."""
    user_id = data.get('user_id')
    conversation_id = data.get('conversation_id')
    channel_id = data.get('channel_id')
    
    if not user_id:
        return
    
    room = None
    if conversation_id:
        room = f'conv_{conversation_id}'
    elif channel_id:
        room = f'channel_{channel_id}'
    
    if room:
        typing_key = (conversation_id or channel_id, user_id)
        if typing_key in typing_status:
            del typing_status[typing_key]
        
        # Broadcast typing status to room
        sio.emit('user_typing', {
            'user_id': user_id,
            'conversation_id': conversation_id,
            'channel_id': channel_id,
            'is_typing': False
        }, room=room)


def handle_mark_read(sid, data):
    """Handle marking messages as read."""
    user_id = data.get('user_id')
    message_ids = data.get('message_ids', [])
    conversation_id = data.get('conversation_id')
    channel_id = data.get('channel_id')
    
    if not user_id:
        return
    
    try:
        # Mark specific messages as read
        for msg_id in message_ids:
            execute("""
                INSERT OR IGNORE INTO ic_read_receipts (message_id, user_id, read_at)
                VALUES (?, ?, datetime('now', 'localtime'))
            """, (msg_id, user_id))
        
        # If conversation/channel provided, mark all unread messages as read
        if conversation_id:
            # Get unread message IDs
            unread_msgs = query("""
                SELECT m.id FROM ic_messages m
                LEFT JOIN ic_read_receipts rr ON rr.message_id = m.id AND rr.user_id = ?
                WHERE m.conversation_id = ?
                AND m.sender_id != ?
                AND m.is_deleted = 0
                AND rr.id IS NULL
            """, (user_id, conversation_id, user_id))
            
            for msg in unread_msgs:
                execute("""
                    INSERT OR IGNORE INTO ic_read_receipts (message_id, user_id, read_at)
                    VALUES (?, ?, datetime('now', 'localtime'))
                """, (msg['id'], user_id))
        
        elif channel_id:
            # Get unread message IDs
            unread_msgs = query("""
                SELECT m.id FROM ic_messages m
                LEFT JOIN ic_read_receipts rr ON rr.message_id = m.id AND rr.user_id = ?
                WHERE m.channel_id = ?
                AND m.sender_id != ?
                AND m.is_deleted = 0
                AND rr.id IS NULL
            """, (user_id, channel_id, user_id))
            
            for msg in unread_msgs:
                execute("""
                    INSERT OR IGNORE INTO ic_read_receipts (message_id, user_id, read_at)
                    VALUES (?, ?, datetime('now', 'localtime'))
                """, (msg['id'], user_id))
        
        # Emit read receipt to room
        room = None
        if conversation_id:
            room = f'conv_{conversation_id}'
        elif channel_id:
            room = f'channel_{channel_id}'
        
        if room:
            sio.emit('messages_read', {
                'user_id': user_id,
                'conversation_id': conversation_id,
                'channel_id': channel_id,
                'message_ids': message_ids
            }, room=room)
        
        sio.emit('read_confirmed', {'success': True}, room=sid)
        
    except Exception as e:
        print(f"[SocketIO] Error marking read: {e}")
        sio.emit('error', {'message': str(e)}, room=sid)


def handle_get_online_users(sid, data):
    """Return list of currently online users."""
    user_ids = list(online_users.keys())
    
    # Get usernames for online users
    if user_ids:
        placeholders = ','.join(['?' for _ in user_ids])
        users = query(f"SELECT id, username FROM users WHERE id IN ({placeholders})", tuple(user_ids))
        online_list = [{'id': u['id'], 'username': u['username']} for u in users] if users else []
    else:
        online_list = []
    
    sio.emit('online_users', {'users': online_list}, room=sid)


def emit_to_user(user_id, event, data):
    """Emit an event to a specific user."""
    if user_id in online_users:
        sio.emit(event, data, room=online_users[user_id])


def emit_to_conversation(conversation_id, event, data, exclude_user=None):
    """Emit an event to all users in a conversation."""
    room = f'conv_{conversation_id}'
    sio.emit(event, data, room=room)


def emit_to_channel(channel_id, event, data, exclude_user=None):
    """Emit an event to all users in a channel."""
    room = f'channel_{channel_id}'
    sio.emit(event, data, room=room)


def notify_new_announcement(announcement_data):
    """Broadcast new announcement to all connected users."""
    sio.emit('new_announcement', announcement_data, broadcast=True)
