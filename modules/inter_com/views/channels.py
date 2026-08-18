"""
modules/inter_com/views/channels.py
Channel listing, creation, viewing, joining, and posting.
"""
from django.shortcuts import redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse
from django.urls import reverse

from core.decorators import require_permission
from core.audit import log_action
from modules.inter_com.helpers import send_message, save_attachment, unique_channel_slug
from modules.inter_com.models import IcChannel, IcChannelMember
from modules.inter_com.views.inbox import render_shell


@require_permission("inter_com", "view")
def channel_list(request):
    """Channels tab with no channel selected."""
    return redirect("ic_channels_page")


@require_permission("inter_com", "view")
def view_channel(request, channel_id):
    """Channels tab with a channel open."""
    channel = get_object_or_404(IcChannel, pk=channel_id)

    # Enforce membership for private/restricted channels
    if channel.channel_type in ("private", "restricted"):
        if not IcChannelMember.objects.filter(channel=channel, user=request.user).exists():
            messages.error(request, "You don't have access to this channel.")
            return redirect("ic_channels_page")

    return render_shell(request, active_tab="channels", selected_channel_id=channel.id, template="modules/inter_com/channels.html")


@require_permission("inter_com", "create")
def create_channel(request):
    """POST: create a new channel. GET opens the shell's create-channel modal."""
    if request.method == "POST":
        name         = request.POST.get("name", "").strip()
        description  = request.POST.get("description", "").strip()
        channel_type = request.POST.get("channel_type", "public").strip()

        if not name:
            messages.warning(request, "Channel name is required.")
            return redirect("ic_create_channel")

        slug    = unique_channel_slug(name, request.user.id)
        channel = IcChannel.objects.create(
            name=name,
            slug=slug,
            description=description,
            channel_type=channel_type,
            created_by=request.user,
        )
        IcChannelMember.objects.create(channel=channel, user=request.user, role="owner")

        messages.success(request, f"Channel '#{name}' created successfully!")
        
        # Log the channel creation for audit purposes
        log_action(
            request.user.id, request.user.username, "channel.create",
            target=f"channel:{channel.id}",
            detail=f"Created channel '{name}' ({channel.channel_type})",
            ip=getattr(request, "client_ip", None)
        )
        
        # Notify admins about the new channel
        from core.notifications import notify_admins
        notify_admins(
            f"📢 New channel created: #{name} by {request.user.username}",
            module="inter_com",
            verb="channel.created",
            link=f"/m/inter_com/channels/{channel.id}/",
        )
        return redirect("ic_view_channel", channel_id=channel.id)

    # GET — open the shell on the Channels tab with the create modal showing.
    return redirect(f"{reverse('ic_channels_page')}?new=channel")


@require_permission("inter_com", "create")
def send_channel_message(request, channel_id):
    """POST: send a message to a channel. Supports reply to parent message."""
    if request.method != "POST":
        return redirect("ic_view_channel", channel_id=channel_id)

    channel = get_object_or_404(IcChannel, pk=channel_id)
    user    = request.user
    is_xhr  = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if channel.channel_type in ("private", "restricted"):
        if not IcChannelMember.objects.filter(channel=channel, user=user).exists():
            return JsonResponse({"error": "Access denied"}, status=403)

    content = request.POST.get("content", "").strip()
    parent_id = request.POST.get("parent_id", "").strip()
    if not content:
        if is_xhr:
            return JsonResponse({"error": "Message cannot be empty"}, status=400)
        messages.warning(request, "Message cannot be empty.")
        return redirect("ic_view_channel", channel_id=channel_id)

    # Get parent message if replying
    parent_msg = None
    if parent_id:
        from modules.inter_com.models import IcMessage
        parent_msg = get_object_or_404(IcMessage, pk=parent_id)
        # Ensure parent belongs to same channel
        if parent_msg.channel_id != channel.id:
            parent_msg = None

    msg = send_message(request, content=content, message_type="channel", channel=channel, parent=parent_msg)

    # Log the action for audit trail
    log_action(
        request.user.id,
        request.user.username,
        "inter_com.channel_message_sent",
        target=f"channel:{channel.id}",
        detail=f"Sent message to channel '{channel.name}': {content[:50]}",
        ip=request.META.get("REMOTE_ADDR"),
    )

    if "attachment" in request.FILES:
        save_attachment(request, request.FILES["attachment"], msg)

    if is_xhr:
        from modules.inter_com.helpers import serialize_messages
        from modules.inter_com.models import IcMessage
        payload = serialize_messages(IcMessage.objects.filter(pk=msg.id), request.user)
        return JsonResponse({
            "success":    True,
            "message_id": msg.id,
            "message":    payload[0] if payload else None,
        })

    return redirect("ic_view_channel", channel_id=channel_id)


@require_permission("inter_com", "create")
def join_channel(request, channel_id):
    """POST: join a public channel."""
    if request.method != "POST":
        return redirect("ic_channels_page")

    channel = get_object_or_404(IcChannel, pk=channel_id)
    is_xhr  = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    if channel.channel_type != "public":
        if is_xhr:
            return JsonResponse({"error": "Cannot join this channel directly"}, status=403)
        messages.warning(request, "Cannot join this channel directly.")
        return redirect("ic_channels_page")

    membership, created = IcChannelMember.objects.get_or_create(
        channel=channel, user=request.user,
        defaults={"role": "member"},
    )
    if created:
        messages.success(request, f"Joined #{channel.name}!")
        # Notify channel owner about the new member
        from core.notifications import notify_user
        owner = IcChannelMember.objects.filter(channel=channel, role="owner").select_related("user").first()
        if owner and owner.user != request.user:
            notify_user(
                owner.user,
                f"👥 {request.user.username} joined your channel #{channel.name}",
                module="inter_com",
                verb="channel.member_joined",
                link=f"/m/inter_com/channel/{channel.id}/",
            )
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "inter_com.channel_joined",
            target=f"channel:{channel.id}",
            detail=f"Joined channel '{channel.name}'",
            ip=request.META.get("REMOTE_ADDR"),
        )
    else:
        messages.info(request, "Already a member of this channel.")

    if is_xhr:
        return JsonResponse({"success": True, "joined": created, "channel_id": channel.id})

    return redirect("ic_view_channel", channel_id=channel_id)
