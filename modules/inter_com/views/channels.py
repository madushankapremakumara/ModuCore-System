"""
modules/inter_com/views/channels.py
Channel listing, creation, viewing, joining, and posting.
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.http import JsonResponse

from core.decorators import require_permission
from core.audit import log_action
from modules.inter_com.helpers import send_message, mark_messages_read, save_attachment, unique_channel_slug
from modules.inter_com.models import IcChannel, IcChannelMember, IcMessage


@require_permission("inter_com", "view")
def channel_list(request):
    """List channels the user belongs to, and all public channels."""
    user         = request.user
    my_channel_ids = IcChannelMember.objects.filter(user=user).values_list("channel_id", flat=True)
    my_channels    = IcChannel.objects.filter(id__in=my_channel_ids).order_by("-updated_at")
    public_channels = IcChannel.objects.filter(channel_type="public").order_by("-created_at")

    return render(request, "modules/inter_com/channels.html", {
        "my_channels":     my_channels,
        "public_channels": public_channels,
        "my_channel_ids":  set(my_channel_ids),
    })


@require_permission("inter_com", "view")
def view_channel(request, channel_id):
    """View a channel and its messages."""
    channel = get_object_or_404(IcChannel, pk=channel_id)
    user    = request.user

    # Enforce membership for private/restricted channels
    if channel.channel_type in ("private", "restricted"):
        if not IcChannelMember.objects.filter(channel=channel, user=user).exists():
            messages.error(request, "You don't have access to this channel.")
            return redirect("ic_channel_list")

    msgs = (
        IcMessage.objects
        .filter(channel=channel, is_deleted=False)
        .select_related("sender")
        .order_by("created_at")
    )
    mark_messages_read(user, msgs)

    members = (
        IcChannelMember.objects
        .filter(channel=channel)
        .select_related("user")
        .order_by("joined_at")
    )

    return render(request, "modules/inter_com/channel_view.html", {
        "channel":  channel,
        "messages": msgs,
        "members":  members,
    })


@require_permission("inter_com", "create")
def create_channel(request):
    """GET/POST: create a new channel."""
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

    return render(request, "modules/inter_com/channel_create.html")


@require_permission("inter_com", "create")
def send_channel_message(request, channel_id):
    """POST: send a message to a channel."""
    if request.method != "POST":
        return redirect("ic_view_channel", channel_id=channel_id)

    channel = get_object_or_404(IcChannel, pk=channel_id)
    user    = request.user

    if channel.channel_type in ("private", "restricted"):
        if not IcChannelMember.objects.filter(channel=channel, user=user).exists():
            return JsonResponse({"error": "Access denied"}, status=403)

    content = request.POST.get("content", "").strip()
    if not content:
        messages.warning(request, "Message cannot be empty.")
        return redirect("ic_view_channel", channel_id=channel_id)

    msg = send_message(request, content=content, message_type="channel", channel=channel)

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

    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return JsonResponse({"success": True, "message_id": msg.id})

    return redirect("ic_view_channel", channel_id=channel_id)


@require_permission("inter_com", "create")
def join_channel(request, channel_id):
    """POST: join a public channel."""
    if request.method != "POST":
        return redirect("ic_channel_list")

    channel = get_object_or_404(IcChannel, pk=channel_id)

    if channel.channel_type != "public":
        messages.warning(request, "Cannot join this channel directly.")
        return redirect("ic_channel_list")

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

    return redirect("ic_view_channel", channel_id=channel_id)
