"""
core/views/network.py — Network node management.
Replaces routes/network_routes.py.
"""
import socket
from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.utils import timezone

from core.decorators import admin_required
from core.models import NetworkNode
from core.audit import log_action
from core.notifications import notify_user
from core.pagination import paginate


def _get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _node_stats() -> dict:
    from django.db.models import Count
    stats = {"active": 0, "blocked": 0, "pending": 0, "total": 0}
    for row in NetworkNode.objects.values("status").annotate(cnt=Count("id")):
        stats[row["status"]] = row["cnt"]
        stats["total"] += row["cnt"]
    return stats


@admin_required
def index(request):
    status_filter = request.GET.get("status", "")
    qs = NetworkNode.objects.select_related("registered_by").order_by("-created_at")
    if status_filter in ("active", "blocked", "pending"):
        qs = qs.filter(status=status_filter)
    return render(request, "admin/network.html", {
        "nodes":         paginate(request, qs),
        "stats":         _node_stats(),
        "server_ip":     _get_local_ip(),
        "status_filter": status_filter,
    })


@admin_required
def add_node(request):
    """
    Adding a network node is an important administrative action.
    Log in audit log and notify the admin.
    """
    error = None
    if request.method == "POST":
        ip          = request.POST.get("ip_address", "").strip()
        name        = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        mac         = request.POST.get("mac_address", "").strip()
        node_role   = request.POST.get("node_role", "client")
        status      = request.POST.get("status", "active")

        if not ip:
            error = "IP address is required."
        elif NetworkNode.objects.filter(ip_address=ip).exists():
            error = f"A node with IP {ip} already exists."
        else:
            node = NetworkNode.objects.create(
                ip_address=ip,
                name=name or f"Node-{ip.replace('.', '-')}",
                description=description,
                mac_address=mac,
                node_role=node_role,
                status=status,
                registered_by=request.user,
            )
            log_action(request.user.id, request.user.username,
                       "node.register", target=f"node:{node.id}",
                       detail=f"Registered {ip} as '{node.name}'")
            notify_user(
                request.user, f"Node '{node.name}' added successfully.",
                module="core", verb="node.registered", level="success",
            )
            return redirect("/network/")

    return render(request, "admin/network_form.html",
                  {"node": None, "error": error, "mode": "add"})


@admin_required
def edit_node(request, node_id):
    """
    Editing a network node is an administrative action.
    Log in audit log and notify the admin.
    """
    node  = get_object_or_404(NetworkNode, pk=node_id)
    error = None

    if request.method == "POST":
        node.name        = request.POST.get("name", "").strip()
        node.description = request.POST.get("description", "").strip()
        node.node_role   = request.POST.get("node_role", "client")
        node.mac_address = request.POST.get("mac_address", "").strip()
        node.save(update_fields=["name", "description", "node_role", "mac_address"])
        log_action(request.user.id, request.user.username,
                   "node.edit", target=f"node:{node_id}",
                   detail=f"Updated node '{node.name}'")
        notify_user(
            request.user, "Node updated.",
            module="core", verb="node.updated", level="success",
        )
        return redirect("/network/")

    return render(request, "admin/network_form.html",
                  {"node": node, "error": error, "mode": "edit"})


@admin_required
def change_status(request, node_id):
    """
    Changing a node's status is an important security action.
    Log in audit log and notify the admin. Error notifications are appropriate too.
    """
    if request.method == "POST":
        new_status = request.POST.get("status")
        if new_status not in ("active", "blocked", "pending"):
            notify_user(
                request.user, "Invalid status.",
                module="core", verb="node.status_error", level="error",
            )
            return redirect("/network/")

        node = get_object_or_404(NetworkNode, pk=node_id)
        node.status = new_status
        node.save(update_fields=["status"])

        action_map = {"active": "node.approve", "blocked": "node.block", "pending": "node.pending"}
        log_action(request.user.id, request.user.username,
                   action_map[new_status], target=f"node:{node_id}",
                   detail=f"Set status={new_status} for {node.ip_address}")
        labels = {"active": "approved", "blocked": "blocked", "pending": "set to pending"}
        notify_user(
            request.user, f"Node {labels[new_status]}.",
            module="core", verb=f"node.{new_status}", level="success",
        )
    return redirect("/network/")


@admin_required
def remove_node(request, node_id):
    """
    Removing a network node is an administrative action.
    Log in audit log and notify the admin.
    """
    if request.method == "POST":
        node = get_object_or_404(NetworkNode, pk=node_id)
        name = node.name
        node.delete()
        log_action(request.user.id, request.user.username,
                   "node.delete", target=f"node:{node_id}",
                   detail=f"Deleted node {name}")
        notify_user(
            request.user, f"Node '{name}' removed.",
            module="core", verb="node.deleted", level="success",
        )
    return redirect("/network/")


@admin_required
def api_status(request):
    """JSON endpoint for dashboard live-refresh widget."""
    nodes = list(NetworkNode.objects.values(
        "id", "name", "ip_address", "status", "node_role", "last_seen"
    ))
    # Convert datetimes to strings for JSON
    for n in nodes:
        if n["last_seen"]:
            n["last_seen"] = n["last_seen"].strftime("%Y-%m-%d %H:%M")
    return JsonResponse({"stats": _node_stats(), "nodes": nodes})
