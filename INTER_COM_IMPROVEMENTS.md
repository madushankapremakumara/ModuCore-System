# Inter-Com Module Improvements - Thread/Reply & Message Forwarding

## Summary

This document outlines the implementation of two major features for the Inter-Com messaging module:
1. **Thread/Reply UI** - Allow users to reply to specific messages
2. **Message Forwarding** - Allow users to forward messages to other users or channels

---

## 1. Thread/Reply Feature

### Backend Changes

#### A. Model Support (Already Existed)
- `IcMessage.parent` field already exists in `models.py` (line 136-139)
- Self-referential foreign key with `related_name="replies"`
- No migration needed - schema already supports threading

#### B. Helper Functions (`modules/inter_com/helpers.py`)

**Modified `serialize_messages()` function:**
- Added `select_related("parent__sender")` for efficient parent message loading
- Added `parent_id` field to serialized output
- Added `parent_preview` object with:
  - Parent message ID
  - Sender name and color
  - Truncated content preview (80 chars)
  - Deleted status
- Added `reply_count` to show number of replies to a message

**New `_serialize_parent_preview()` helper:**
- Creates safe preview of parent messages
- Handles deleted parent messages gracefully
- Truncates long content for UI display

#### C. Direct Messaging (`modules/inter_com/views/direct.py`)

**Modified `send_direct_message()` view:**
- Accepts optional `parent_id` parameter from POST data
- Validates parent message belongs to same conversation
- Passes parent to `send_message()` helper
- Prevents cross-conversation replies

#### D. Channel Messaging (`modules/inter_com/views/channels.py`)

**Modified `send_channel_message()` view:**
- Accepts optional `parent_id` parameter from POST data
- Validates parent message belongs to same channel
- Passes parent to `send_message()` helper
- Prevents cross-channel replies

---

## 2. Message Forwarding Feature

### Backend Implementation

#### New View Function (`modules/inter_com/views/message_mgmt.py`)

**`forward_message()` view:**
- Accepts POST with:
  - `target_type`: "user" or "channel"
  - `target_id`: ID of recipient user or channel
  - `forward_text`: Optional comment to prepend
  
**Access Control:**
- Verifies user has access to original message
- Respects private/restricted channel membership
- Allows forwarding from announcements to all users

**Content Formatting:**
```
[Optional forward text]

━━━ Forwarded Message ━━━
From: {original_sender}

{original_content}
```

**Attachment Handling:**
- Copies all attachments from original message
- Creates new file with "_fwd_{timestamp}" suffix
- Preserves original filename, size, and MIME type
- Uses `shutil.copy2()` to preserve metadata

**Notification:**
- Notifies recipients of forwarded messages
- Logs action for audit trail

**Helper Function `_copy_attachment()`:**
- Handles file system copy
- Creates new `IcAttachment` record
- Generates unique filename to prevent collisions

#### URL Configuration (`modules/inter_com/urls.py`)

Added new route:
```python
path("message/<int:message_id>/forward/", message_mgmt.forward_message, name="ic_forward_message")
```

#### Import Updates (`modules/inter_com/views/message_mgmt.py`)

Added imports:
- `get_or_create_conversation` - for creating DM conversations when forwarding
- `send_message` - for creating forwarded messages

---

## Frontend Integration Requirements

### JavaScript Changes Needed (`static/js/inter_com.js`)

#### For Thread/Reply:

1. **Message Bubble Enhancement:**
   - Display parent preview when message has `parent_preview`
   - Show reply count badge on messages with replies
   - Add "Reply" button to message actions

2. **Compose Area:**
   - Show reply preview when replying
   - Include hidden `parent_id` input in form
   - Add cancel reply button

3. **Message Rendering:**
```javascript
// In bubbleInner() or similar:
if (m.parent_preview) {
  html += '<div class="ic-reply-preview">' +
          '<span style="color:' + m.parent_preview.sender_color + '">' +
          esc(m.parent_preview.sender_name) + '</span>: ' +
          esc(m.parent_preview.content) +
          '</div>';
}
```

4. **Sending Logic:**
```javascript
// When sending message:
formData.append('parent_id', state.replyToId || '');
```

#### For Message Forwarding:

1. **Add Forward Action:**
```javascript
// In actionsHtml():
if (boot.perms.create) {
  btns += '<button type="button" class="ic-msg-action" data-act="forward" title="Forward">' +
          '<i data-feather="share"></i></button>';
}
```

2. **Forward Modal:**
   - User/channel selector with search
   - Text area for optional comment
   - Submit button

3. **API Call:**
```javascript
post(D.urlApiForward.replace('/0/', '/' + messageId + '/'), formData)
  .then(function() { /* show success */ });
```

---

## API Response Format

### Serialized Message (with threading):
```json
{
  "id": 123,
  "sender_id": 5,
  "sender_name": "john_doe",
  "content": "Hello!",
  "is_edited": false,
  "is_deleted": false,
  "is_mine": true,
  "is_read": true,
  "created_at": "2025-01-15T10:30:00",
  "attachments": [...],
  "parent_id": 100,
  "parent_preview": {
    "id": 100,
    "sender_name": "jane_smith",
    "sender_color": "#2563eb",
    "content": "Can you help me?",
    "is_deleted": false
  },
  "reply_count": 3
}
```

### Forward Response:
```json
{
  "success": true,
  "new_message_id": 456
}
```

---

## Security Considerations

1. **Access Validation:**
   - Users can only reply within same conversation/channel
   - Forward requires access to original message
   - Private channel membership enforced

2. **Attachment Copying:**
   - Forwarded attachments get new filenames
   - Original files remain unchanged
   - Access control applies to forwarded copies

3. **Audit Logging:**
   - All forwards logged with IP address
   - Original message reference preserved
   - Target recipient recorded

---

## Testing Checklist

### Thread/Reply:
- [ ] Reply to message in direct chat
- [ ] Reply to message in channel
- [ ] Verify parent preview displays correctly
- [ ] Test reply to deleted message
- [ ] Verify reply count updates
- [ ] Test nested replies (reply to reply)
- [ ] Ensure cross-conversation replies blocked

### Forwarding:
- [ ] Forward message to another user
- [ ] Forward message to channel
- [ ] Forward with custom text
- [ ] Forward without custom text
- [ ] Forward message with attachments
- [ ] Forward from private channel to public
- [ ] Attempt to forward inaccessible message (should fail)
- [ ] Verify attachment copies created
- [ ] Check notifications sent
- [ ] Verify audit logs

---

## Future Enhancements

1. **Thread View:**
   - Dedicated thread panel for viewing all replies
   - Collapse/expand threaded conversations
   - Jump to parent from reply

2. **Forwarding:**
   - Forward multiple messages at once
   - Forward as quote vs. forward as attachment
   - Forward history tracking

3. **Performance:**
   - Cache parent previews
   - Lazy-load reply counts
   - Batch attachment copying

---

## Files Modified

1. `/workspace/modules/inter_com/helpers.py`
   - Enhanced `serialize_messages()` 
   - Added `_serialize_parent_preview()`

2. `/workspace/modules/inter_com/views/direct.py`
   - Modified `send_direct_message()` to support parent_id

3. `/workspace/modules/inter_com/views/channels.py`
   - Modified `send_channel_message()` to support parent_id

4. `/workspace/modules/inter_com/views/message_mgmt.py`
   - Added `forward_message()` view
   - Added `_copy_attachment()` helper
   - Updated imports

5. `/workspace/modules/inter_com/urls.py`
   - Added forward message route

---

## Migration Requirements

**No database migrations required** - the `parent` field already exists in the `IcMessage` model.

However, you should:
1. Run tests to ensure existing functionality unaffected
2. Update frontend JavaScript to utilize new fields
3. Add CSS styles for reply previews and forward modal
4. Update documentation/help texts

---

## Conclusion

The backend infrastructure for both thread/reply and message forwarding is now complete. The implementation:
- ✅ Leverages existing database schema
- ✅ Maintains security and access controls
- ✅ Handles attachments properly
- ✅ Includes audit logging
- ✅ Provides rich serialization for frontend

Next steps involve updating the frontend JavaScript (`static/js/inter_com.js`) and templates to expose these features to users.
