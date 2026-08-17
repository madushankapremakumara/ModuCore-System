"""
modules/inter_com/urls.py
URL patterns for the Inter-Com module.
All paths mounted under /m/inter_com/ by the core router.
"""
from django.urls import path
from modules.inter_com.views import (
    inbox, direct, channels, announcements, message_mgmt, attachments,
)

urlpatterns = [
    # ── Inbox ──────────────────────────────────────────────────────────────────
    path("",                                    inbox.index,                        name="ic_index"),
    path("chats/",                              inbox.chats_page,                   name="ic_chats_page"),
    path("channels-page/",                      inbox.channels_page,                name="ic_channels_page"),

    # ── Direct messaging ───────────────────────────────────────────────────────
    path("users/",                              direct.user_list,                   name="ic_user_list"),
    path("chat/<int:user_id>/",                 direct.chat_with_user,              name="ic_chat_with_user"),
    path("chat/<int:user_id>/send/",            direct.send_direct_message,         name="ic_send_direct_message"),

    # ── Channels ───────────────────────────────────────────────────────────────
    path("channel/create/",                     channels.create_channel,            name="ic_create_channel"),
    path("channel/<int:channel_id>/",           channels.view_channel,              name="ic_view_channel"),
    path("channel/<int:channel_id>/send/",      channels.send_channel_message,      name="ic_send_channel_message"),
    path("channel/<int:channel_id>/join/",      channels.join_channel,              name="ic_join_channel"),

    # ── Announcements ──────────────────────────────────────────────────────────
    path("announcements/",                      announcements.announcement_list,    name="ic_announcement_list"),
    path("announcement/create/",                announcements.create_announcement,  name="ic_create_announcement"),

    # ── Message management ─────────────────────────────────────────────────────
    path("message/<int:message_id>/read/",      message_mgmt.mark_message_read,     name="ic_mark_read"),
    path("message/<int:message_id>/edit/",      message_mgmt.edit_message,          name="ic_edit_message"),
    path("message/<int:message_id>/delete/",    message_mgmt.delete_message,        name="ic_delete_message"),
    path("message/<int:message_id>/forward/",   message_mgmt.forward_message,       name="ic_forward_message"),

    # ── Attachments ────────────────────────────────────────────────────────────
    path("attachment/<int:attachment_id>/",     attachments.download_attachment,    name="ic_download_attachment"),

    # ── JSON API ───────────────────────────────────────────────────────────────
    path("api/unread-count/",                   message_mgmt.api_unread_count,      name="ic_api_unread_count"),
    path("api/conversations/",                  message_mgmt.api_conversations,     name="ic_api_conversations"),
    path("api/overview/",                       message_mgmt.api_overview,          name="ic_api_overview"),
    path("api/messages/<int:conversation_id>/", message_mgmt.api_messages,          name="ic_api_messages"),
    path("api/channel-messages/<int:channel_id>/", message_mgmt.api_channel_messages, name="ic_api_channel_messages"),
    path("api/users/search/",                   message_mgmt.api_search_users,      name="ic_api_search_users"),
]
