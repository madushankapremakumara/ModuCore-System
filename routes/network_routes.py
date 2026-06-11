"""
routes/network_routes.py — Network node management (admin panel)
"""
from flask import (Blueprint, render_template, request,
                   redirect, url_for, flash, g, jsonify)
from core.decorators import admin_required
from core.network_manager import (
    get_all_nodes, get_node_by_id, get_node_stats,
    register_node, update_node, set_node_status, delete_node,
    get_local_ip
)

network_bp = Blueprint("network", __name__, url_prefix="/admin/network")


@network_bp.route("/")
@admin_required
def index():
    status_filter = request.args.get("status", "")
    nodes = get_all_nodes(status_filter if status_filter else None)
    stats = get_node_stats()
    server_ip = get_local_ip()
    return render_template("admin/network.html",
                           nodes=nodes, stats=stats,
                           server_ip=server_ip,
                           status_filter=status_filter)


@network_bp.route("/add", methods=["GET", "POST"])
@admin_required
def add_node():
    error = None
    if request.method == "POST":
        ip          = request.form.get("ip_address", "").strip()
        name        = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        mac         = request.form.get("mac_address", "").strip()
        node_role   = request.form.get("node_role", "client")
        status      = request.form.get("status", "active")

        if not ip:
            error = "IP address is required."
        else:
            from core.network_manager import get_node_by_ip
            if get_node_by_ip(ip):
                error = f"A node with IP {ip} already exists."
            else:
                register_node(ip=ip, name=name, description=description,
                              mac=mac, node_role=node_role,
                              status=status, registered_by=g.user["id"])
                flash(f"Node '{name or ip}' added successfully.", "success")
                return redirect(url_for("network.index"))

    return render_template("admin/network_form.html",
                           node=None, error=error, mode="add")


@network_bp.route("/<int:node_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_node(node_id):
    node = get_node_by_id(node_id)
    if not node:
        flash("Node not found.", "danger")
        return redirect(url_for("network.index"))

    error = None
    if request.method == "POST":
        name        = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        node_role   = request.form.get("node_role", "client")
        mac         = request.form.get("mac_address", "").strip()

        ok, err = update_node(node_id, name, description,
                              node_role, mac, g.user["id"])
        if ok:
            flash("Node updated.", "success")
            return redirect(url_for("network.index"))
        error = err

    return render_template("admin/network_form.html",
                           node=node, error=error, mode="edit")


@network_bp.route("/<int:node_id>/status", methods=["POST"])
@admin_required
def change_status(node_id):
    new_status = request.form.get("status")
    if new_status not in ("active", "blocked", "pending"):
        flash("Invalid status.", "danger")
        return redirect(url_for("network.index"))

    ok, err = set_node_status(node_id, new_status, g.user["id"])
    if ok:
        labels = {"active": "approved", "blocked": "blocked", "pending": "set to pending"}
        flash(f"Node {labels[new_status]}.", "success")
    else:
        flash(err, "danger")
    return redirect(url_for("network.index"))


@network_bp.route("/<int:node_id>/delete", methods=["POST"])
@admin_required
def remove_node(node_id):
    node = get_node_by_id(node_id)
    ok, err = delete_node(node_id, g.user["id"])
    if ok:
        flash(f"Node '{node['name']}' removed.", "success")
    else:
        flash(err, "danger")
    return redirect(url_for("network.index"))


@network_bp.route("/api/status")
@admin_required
def api_status():
    """JSON endpoint — used by the dashboard live-refresh widget."""
    stats = get_node_stats()
    nodes = get_all_nodes()
    return jsonify({
        "stats": dict(stats),
        "nodes": [dict(n) for n in nodes]
    })
