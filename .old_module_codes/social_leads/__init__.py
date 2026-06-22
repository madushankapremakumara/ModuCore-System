"""
social_leads/__init__.py
────────────────────────────────────────────────────────────────────────────
Social Media Lead Management Module
Tracks leads from Meta Ads, Instagram, TikTok, and other campaigns.

Permissions:
  view   – see own leads (sales exec)
  create – add new leads
  edit   – update own leads
  delete – remove own leads
  admin  – see all leads, charts, manage team assignments
────────────────────────────────────────────────────────────────────────────
"""
from datetime import date as _date
from flask import (
    Blueprint, render_template, request, redirect,
    url_for, flash, g
)
from core.decorators import require_permission
from modules.social_leads.models import (
    get_leads_for_user, get_all_leads, get_lead_by_id,
    create_lead, update_lead, delete_lead,
    get_dashboard_stats, get_leads_by_source,
    get_leads_by_status_over_time, get_conversion_by_exec,
    get_team_members, add_team_member, remove_team_member,
    get_all_sales_users, get_exec_summary,
    get_follow_up_due, get_recent_activity,
    add_note, get_notes,
)

# ── Module metadata ───────────────────────────────────────────────────────────
MODULE_META = {
    "slug":        "social_leads",
    "name":        "Social Leads",
    "description": "Manage and track leads from Meta Ads, Instagram, TikTok, and other social media campaigns.",
    "version":     "1.0.0",
    "icon":        "users",
}

# ── Blueprint ─────────────────────────────────────────────────────────────────
blueprint = Blueprint(
    "social_leads", __name__,
    template_folder="templates"
)

# ─────────────────────────────────────────────────────────────────────────────
# Helper
# ─────────────────────────────────────────────────────────────────────────────
def _has_admin_perm():
    perms = g.permissions.get("social_leads", [])
    return "admin" in perms or g.user.get("role") == "super_admin"


# ─────────────────────────────────────────────────────────────────────────────
# LEAD LIST / DASHBOARD
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/")
@require_permission("social_leads", "view")
def index():
    is_admin = _has_admin_perm()
    status_filter  = request.args.get("status", "")
    source_filter  = request.args.get("source", "")
    search         = request.args.get("q", "")
    assigned_filter = request.args.get("assigned_to", "")

    if is_admin:
        leads = get_all_leads(
            status=status_filter,
            source=source_filter,
            search=search,
            assigned_to=assigned_filter or None,
        )
        team  = get_team_members()
    else:
        leads = get_leads_for_user(
            user_id=g.user["id"],
            status=status_filter,
            source=source_filter,
            search=search,
        )
        team  = []

    follow_ups = get_follow_up_due(
        user_id=None if is_admin else g.user["id"]
    )

    return render_template(
        "modules/social_leads/index.html",
        leads=leads,
        team=team,
        follow_ups=follow_ups,
        is_admin=is_admin,
        status_filter=status_filter,
        source_filter=source_filter,
        search=search,
        assigned_filter=assigned_filter,
        today=_date.today().isoformat(),
    )


# ─────────────────────────────────────────────────────────────────────────────
# CREATE LEAD
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/create", methods=["POST"])
@require_permission("social_leads", "create")
def create():
    mobile      = request.form.get("mobile", "").strip()
    source      = request.form.get("source", "").strip()
    description = request.form.get("description", "").strip()
    notes       = request.form.get("notes", "").strip()
    status      = request.form.get("status", "new").strip()
    follow_up   = request.form.get("follow_up_date", "").strip() or None
    assigned_to = request.form.get("assigned_to", "").strip() or None

    if not mobile:
        flash("Mobile number is required.", "danger")
        return redirect(url_for("social_leads.index"))

    lead_id = create_lead(
        mobile=mobile,
        source=source,
        description=description,
        notes=notes,
        status=status,
        follow_up_date=follow_up,
        created_by=g.user["id"],
        assigned_to=int(assigned_to) if assigned_to else g.user["id"],
    )
    flash(f"Lead #{lead_id} created successfully.", "success")
    return redirect(url_for("social_leads.index"))


# ─────────────────────────────────────────────────────────────────────────────
# VIEW / DETAIL
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/<int:lead_id>")
@require_permission("social_leads", "view")
def detail(lead_id):
    lead = get_lead_by_id(lead_id)
    if not lead:
        flash("Lead not found.", "danger")
        return redirect(url_for("social_leads.index"))

    is_admin = _has_admin_perm()
    if not is_admin and lead["assigned_to"] != g.user["id"]:
        flash("Access denied.", "danger")
        return redirect(url_for("social_leads.index"))

    notes_list = get_notes(lead_id)
    team       = get_team_members() if is_admin else []

    return render_template(
        "modules/social_leads/detail.html",
        lead=lead,
        notes_list=notes_list,
        is_admin=is_admin,
        team=team,
        today=_date.today().isoformat(),
    )


# ─────────────────────────────────────────────────────────────────────────────
# UPDATE LEAD
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/<int:lead_id>/update", methods=["POST"])
@require_permission("social_leads", "edit")
def update(lead_id):
    lead = get_lead_by_id(lead_id)
    if not lead:
        flash("Lead not found.", "danger")
        return redirect(url_for("social_leads.index"))

    is_admin = _has_admin_perm()
    if not is_admin and lead["assigned_to"] != g.user["id"]:
        flash("Access denied.", "danger")
        return redirect(url_for("social_leads.index"))

    mobile      = request.form.get("mobile", "").strip()
    source      = request.form.get("source", "").strip()
    description = request.form.get("description", "").strip()
    notes       = request.form.get("notes", "").strip()
    status      = request.form.get("status", "new").strip()
    follow_up   = request.form.get("follow_up_date", "").strip() or None
    assigned_to = request.form.get("assigned_to", "").strip() or None

    update_lead(
        lead_id=lead_id,
        mobile=mobile,
        source=source,
        description=description,
        notes=notes,
        status=status,
        follow_up_date=follow_up,
        assigned_to=int(assigned_to) if assigned_to else lead["assigned_to"],
        updated_by=g.user["id"],
    )
    flash("Lead updated.", "success")
    return redirect(url_for("social_leads.detail", lead_id=lead_id))


# ─────────────────────────────────────────────────────────────────────────────
# ADD NOTE (AJAX)
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/<int:lead_id>/note", methods=["POST"])
@require_permission("social_leads", "edit")
def add_note_route(lead_id):
    lead = get_lead_by_id(lead_id)
    if not lead:
        flash("Lead not found.", "danger")
        return redirect(url_for("social_leads.index"))

    is_admin = _has_admin_perm()
    if not is_admin and lead["assigned_to"] != g.user["id"]:
        flash("Access denied.", "danger")
        return redirect(url_for("social_leads.index"))

    text = request.form.get("text", "").strip()
    if not text:
        flash("Note text cannot be empty.", "danger")
        return redirect(url_for("social_leads.detail", lead_id=lead_id))

    add_note(lead_id=lead_id, user_id=g.user["id"], text=text)
    flash("Note added.", "success")
    return redirect(url_for("social_leads.detail", lead_id=lead_id))


# ─────────────────────────────────────────────────────────────────────────────
# DELETE LEAD
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/<int:lead_id>/delete", methods=["POST"])
@require_permission("social_leads", "delete")
def delete(lead_id):
    lead = get_lead_by_id(lead_id)
    if not lead:
        flash("Lead not found.", "danger")
        return redirect(url_for("social_leads.index"))

    is_admin = _has_admin_perm()
    if not is_admin and lead["assigned_to"] != g.user["id"]:
        flash("Access denied.", "danger")
        return redirect(url_for("social_leads.index"))

    delete_lead(lead_id)
    flash("Lead deleted.", "success")
    return redirect(url_for("social_leads.index"))


# ─────────────────────────────────────────────────────────────────────────────
# ADMIN — DASHBOARD / CHARTS
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/dashboard")
@require_permission("social_leads", "admin")
def dashboard():
    stats        = get_dashboard_stats()
    by_source    = get_leads_by_source()
    over_time    = get_leads_by_status_over_time()
    by_exec      = get_conversion_by_exec()
    exec_summary = get_exec_summary()
    team         = get_team_members()
    all_users    = get_all_sales_users()
    recent       = get_recent_activity()

    return render_template(
        "modules/social_leads/dashboard.html",
        stats=stats,
        by_source=by_source,
        over_time=over_time,
        by_exec=by_exec,
        exec_summary=exec_summary,
        team=team,
        all_users=all_users,
        recent=recent,
    )


# ─────────────────────────────────────────────────────────────────────────────
# ADMIN — TEAM MANAGEMENT
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/team/add", methods=["POST"])
@require_permission("social_leads", "admin")
def team_add():
    user_id = request.form.get("user_id", "").strip()
    if not user_id:
        flash("Select a user to add.", "danger")
    else:
        add_team_member(int(user_id))
        flash("Sales executive added to team.", "success")
    return redirect(url_for("social_leads.dashboard"))


@blueprint.route("/team/remove", methods=["POST"])
@require_permission("social_leads", "admin")
def team_remove():
    user_id = request.form.get("user_id", "").strip()
    if not user_id:
        flash("Select a user to remove.", "danger")
    else:
        remove_team_member(int(user_id))
        flash("Sales executive removed from team.", "success")
    return redirect(url_for("social_leads.dashboard"))


# ─────────────────────────────────────────────────────────────────────────────
# EXEC DASHBOARD (sales exec self-view)
# ─────────────────────────────────────────────────────────────────────────────
@blueprint.route("/my-stats")
@require_permission("social_leads", "view")
def my_stats():
    uid          = g.user["id"]
    stats        = get_dashboard_stats(user_id=uid)
    by_source    = get_leads_by_source(user_id=uid)
    over_time    = get_leads_by_status_over_time(user_id=uid)
    follow_ups   = get_follow_up_due(user_id=uid)

    return render_template(
        "modules/social_leads/my_stats.html",
        stats=stats,
        by_source=by_source,
        over_time=over_time,
        follow_ups=follow_ups,
        today=_date.today().isoformat(),
    )
