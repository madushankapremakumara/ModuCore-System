"""
modules/inter_com/views/attachments.py
Permission-checked download endpoint for message attachments.

Attachments used to be reachable only through /static/, which meant they were
undownloadable whenever DEBUG was off and readable by anyone who guessed a
filename. Serving them here applies the same access rules as the message they
belong to.
"""
import os

from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404

from core.decorators import require_permission
from modules.inter_com.helpers import attachment_path, can_access_attachment
from modules.inter_com.models import IcAttachment


@require_permission("inter_com", "view")
def download_attachment(request, attachment_id):
    """GET /attachment/<id>/ — stream an attachment to an authorised user."""
    att = get_object_or_404(
        IcAttachment.objects.select_related("message__conversation", "message__channel"),
        pk=attachment_id,
    )

    if not can_access_attachment(request.user, att):
        return HttpResponseForbidden("You don't have access to this attachment.")

    path = attachment_path(att)
    if not os.path.exists(path):
        raise Http404("Attachment file is missing.")

    return FileResponse(
        open(path, "rb"),
        as_attachment=True,
        filename=att.original_name,
        content_type=att.mime_type or "application/octet-stream",
    )
