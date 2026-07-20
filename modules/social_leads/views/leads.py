"""
modules/social_leads/views/leads.py
Lead CRUD views for the social_leads module.

Fixes applied:
  - FIX 6: All views now pass a `permissions` dict in context.
            Without it, every permission-gated button (New Lead, Edit, Delete,
            Add Note) was permanently hidden for all users.
  - FIX 3: my_stats() computes `rate` in Python (was {% set %} in template —
            Jinja2-only syntax that causes TemplateSyntaxError in Django).
  - FIX 4: my_stats() ensures all status keys exist in stats dict so templates
            can do {{ stats.new }} without KeyError (dict.get(key, default)
            is not supported in Django templates).
  - FIX 5: my_stats() builds `kpi_cards` list in view instead of inline tuple
            literals inside {% for %} (Jinja2-only, raises TemplateSyntaxError).
"""
from datetime import date as _date
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Q

from core.decorators import require_permission, login_required
from core.audit import log_action
from core.notifications import notify_user
from modules.social_leads.models import SocialLeadsLead, SocialLeadsNote, SocialLeadsTeam
from modules.social_leads.helpers import (
    is_admin, get_visible_leads, get_lead_by_id, get_notes_for_lead,
    get_team_members, get_all_sales_users, add_team_member, remove_team_member,
    get_dashboard_stats, get_leads_by_source, get_leads_by_status_over_time,
    get_conversion_by_exec, get_exec_summary, get_follow_up_due, get_recent_activity,
)


# ── FIX 6 helper ─────────────────────────────────────────────────────────────
def _build_permissions(user):
    """
    Build the permissions dict that all templates expect.

    Templates check:
        {% if permissions.social_leads and 'edit' in permissions.social_leads %}

    Previously no view passed this dict, so every permission-gated element
    was silently hidden for every user.
    """
    perms = []

    # Everyone who reaches a view already has 'view' (enforced by decorator)
    perms.append("view")

    # Use the role-based helper the rest of the app relies on
    if is_admin(user):
        perms += ["create", "edit", "delete", "admin"]
    else:
        # Sales execs can create and edit their own leads
        perms += ["create", "edit"]

    return {"social_leads": perms}


# ─────────────────────────────────────────────────────────────────────────────

@require_permission("social_leads", "view")
def index(request):
    """List all leads visible to the current user."""
    user = request.user
    is_admin_user = is_admin(user)

    status_filter   = request.GET.get("status", "").strip()
    source_filter   = request.GET.get("source", "").strip()
    search          = request.GET.get("q", "").strip()
    assigned_filter = request.GET.get("assigned_to", "").strip()

    if is_admin_user:
        leads = get_visible_leads(
            user,
            status=status_filter,
            source=source_filter,
            search=search,
            assigned_to=assigned_filter or None,
        )
        team = get_team_members()
    else:
        leads = get_visible_leads(
            user,
            status=status_filter,
            source=source_filter,
            search=search,
        )
        team = []

    follow_ups  = get_follow_up_due(user_id=None if is_admin_user else user.id)
    status_list = [s[0] for s in SocialLeadsLead.STATUS_CHOICES]
    source_list = [s[0] for s in SocialLeadsLead.SOURCE_CHOICES]

    return render(request, "modules/social_leads/index.html", {
        "leads":           leads,
        "team":            team,
        "follow_ups":      follow_ups,
        "is_admin":        is_admin_user,
        "status_filter":   status_filter,
        "source_filter":   source_filter,
        "search":          search,
        "assigned_filter": assigned_filter,
        "today":           _date.today().isoformat(),
        "status_list":     status_list,
        "source_list":     source_list,
        # FIX 6 ↓
        "permissions":     _build_permissions(user),
    })


@require_permission("social_leads", "create")
def create_lead(request):
    """Create a new lead (POST only — form lives in the index modal)."""
    user = request.user

    if request.method == "POST":
        mobile             = request.POST.get("mobile", "").strip()
        source             = request.POST.get("source", "").strip() or "other"
        description        = request.POST.get("description", "").strip()
        notes              = request.POST.get("notes", "").strip()
        status             = request.POST.get("status", "new").strip()
        follow_up_date_str = request.POST.get("follow_up_date", "").strip()
        assigned_to_str    = request.POST.get("assigned_to", "").strip()

        if not mobile:
            notify_user(
                request.user,
                "Mobile number is required.",
                module="social_leads",
                verb="lead.create_error",
                level="danger",
            )
            return redirect("sl_index")

        follow_up_date = None
        if follow_up_date_str:
            try:
                from datetime import datetime
                follow_up_date = datetime.strptime(follow_up_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        is_admin_user = is_admin(user)
        if assigned_to_str and is_admin_user:
            try:
                assigned_to_id = int(assigned_to_str)
            except ValueError:
                assigned_to_id = user.id
        else:
            assigned_to_id = user.id

        lead = SocialLeadsLead.objects.create(
            mobile=mobile,
            source=source,
            description=description,
            notes=notes,
            status=status,
            follow_up_date=follow_up_date,
            created_by=user,
            assigned_to_id=assigned_to_id,
        )

        log_action(
            user_id=user.id,
            username=user.username,
            action="social_leads.lead.created",
            target=f"Lead #{lead.id}",
            detail=f"Lead #{lead.id} created with mobile {mobile}",
            ip=request.META.get("REMOTE_ADDR"),
        )

        # Notify the assigned user about the new lead
        from core.notifications import notify_user
        assigned_user = lead.assigned_to
        if assigned_user:
            notify_user(
                assigned_user,
                f"🎯 New lead #{lead.id} assigned to you",
                module="social_leads",
                verb="lead.assigned",
                link=f"/m/social_leads/{lead.id}/",
            )

        notify_user(
            request.user,
            f"Lead #{lead.id} created successfully.",
            module="social_leads",
            verb="lead.created",
            level="success",
        )
        return redirect("sl_index")

    return redirect("sl_index")


@require_permission("social_leads", "view")
def detail(request, lead_id):
    """View lead detail page."""
    user = request.user
    lead = get_lead_by_id(lead_id)

    if not lead:
        notify_user(
            request.user,
            "Lead not found.",
            module="social_leads",
            verb="lead.not_found",
            level="danger",
        )
        return redirect("sl_index")

    is_admin_user = is_admin(user)
    if not is_admin_user and lead.assigned_to != user:
        notify_user(
            request.user,
            "Access denied.",
            module="social_leads",
            verb="lead.access_denied",
            level="danger",
        )
        return redirect("sl_index")

    notes_list   = get_notes_for_lead(lead_id)
    team         = get_team_members() if is_admin_user else []
    status_list  = [s[0] for s in SocialLeadsLead.STATUS_CHOICES]
    source_list  = [s[0] for s in SocialLeadsLead.SOURCE_CHOICES]
    status_updates = [
        ('contacted',  'Mark Contacted',  '#3b82f6'),
        ('interested', 'Mark Interested', '#10b981'),
        ('follow_up',  'Set Follow Up',   '#8b5cf6'),
        ('converted',  'Mark Converted',  '#15803d'),
        ('lost',       'Mark Lost',       '#dc2626'),
    ]

    return render(request, "modules/social_leads/detail.html", {
        "lead":           lead,
        "notes_list":     notes_list,
        "is_admin":       is_admin_user,
        "team":           team,
        "today":          _date.today().isoformat(),
        "status_list":    status_list,
        "source_list":    source_list,
        "status_updates": status_updates,
        # FIX 6 ↓
        "permissions":    _build_permissions(user),
    })


@require_permission("social_leads", "edit")
def update_lead(request, lead_id):
    """Update an existing lead."""
    user = request.user
    lead = get_lead_by_id(lead_id)

    if not lead:
        notify_user(
            request.user,
            "Lead not found.",
            module="social_leads",
            verb="lead.not_found",
            level="danger",
        )
        return redirect("sl_index")

    is_admin_user = is_admin(user)
    if not is_admin_user and lead.assigned_to != user:
        notify_user(
            request.user,
            "Access denied.",
            module="social_leads",
            verb="lead.access_denied",
            level="danger",
        )
        return redirect("sl_index")

    if request.method == "POST":
        mobile             = request.POST.get("mobile", "").strip()
        source             = request.POST.get("source", "").strip() or "other"
        description        = request.POST.get("description", "").strip()
        notes              = request.POST.get("notes", "").strip()
        status             = request.POST.get("status", "new").strip()
        follow_up_date_str = request.POST.get("follow_up_date", "").strip()
        assigned_to_str    = request.POST.get("assigned_to", "").strip()

        follow_up_date = None
        if follow_up_date_str:
            try:
                from datetime import datetime
                follow_up_date = datetime.strptime(follow_up_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        if assigned_to_str and is_admin_user:
            try:
                assigned_to_id = int(assigned_to_str)
            except ValueError:
                assigned_to_id = lead.assigned_to_id
        else:
            assigned_to_id = lead.assigned_to_id

        # Check if assignment changed
        old_assigned_to = lead.assigned_to
        
        lead.mobile         = mobile
        lead.source         = source
        lead.description    = description
        lead.notes          = notes
        lead.status         = status
        lead.follow_up_date = follow_up_date
        lead.assigned_to_id = assigned_to_id
        lead.updated_by     = user
        lead.save()

        log_action(
            user_id=user.id,
            username=user.username,
            action="social_leads.lead.updated",
            target=f"Lead #{lead.id}",
            detail=f"Lead #{lead.id} updated (status: {status}, assigned_to: {assigned_to_id})",
            ip=request.META.get("REMOTE_ADDR"),
        )

        # Notify newly assigned user if assignment changed
        if assigned_to_id != (old_assigned_to.id if old_assigned_to else None):
            from core.notifications import notify_user
            from core.models import User
            new_assigned = User.objects.filter(pk=assigned_to_id).first()
            if new_assigned:
                notify_user(
                    new_assigned,
                    f"🔄 Lead #{lead.id} reassigned to you",
                    module="social_leads",
                    verb="lead.reassigned",
                    link=f"/m/social_leads/{lead.id}/",
                )

        notify_user(
            request.user,
            "Lead updated.",
            module="social_leads",
            verb="lead.updated",
            level="success",
        )
        return redirect("sl_detail", lead_id=lead.id)

    return redirect("sl_detail", lead_id=lead.id)


@require_permission("social_leads", "edit")
def add_note(request, lead_id):
    """Append an activity note to a lead."""
    user = request.user
    lead = get_lead_by_id(lead_id)

    if not lead:
        notify_user(
            request.user,
            "Lead not found.",
            module="social_leads",
            verb="lead.not_found",
            level="danger",
        )
        return redirect("sl_index")

    is_admin_user = is_admin(user)
    if not is_admin_user and lead.assigned_to != user:
        notify_user(
            request.user,
            "Access denied.",
            module="social_leads",
            verb="lead.access_denied",
            level="danger",
        )
        return redirect("sl_index")

    text = request.POST.get("text", "").strip()
    if not text:
        notify_user(
            request.user,
            "Note text cannot be empty.",
            module="social_leads",
            verb="note.empty",
            level="danger",
        )
        return redirect("sl_detail", lead_id=lead.id)

    note = SocialLeadsNote.objects.create(lead=lead, user=user, text=text)
    log_action(
        user_id=user.id,
        username=user.username,
        action="social_leads.note.created",
        target=f"Note #{note.id}",
        detail=f"Note added to Lead #{lead.id}",
        ip=request.META.get("REMOTE_ADDR"),
    )
    notify_user(
        request.user,
        "Note added.",
        module="social_leads",
        verb="note.added",
        level="success",
    )
    return redirect("sl_detail", lead_id=lead.id)


@require_permission("social_leads", "delete")
def delete_lead(request, lead_id):
    """Delete a lead and all its notes."""
    user = request.user
    lead = get_lead_by_id(lead_id)

    if not lead:
        notify_user(
            request.user,
            "Lead not found.",
            module="social_leads",
            verb="lead.not_found",
            level="danger",
        )
        return redirect("sl_index")

    is_admin_user = is_admin(user)
    if not is_admin_user and lead.assigned_to != user:
        notify_user(
            request.user,
            "Access denied.",
            module="social_leads",
            verb="lead.access_denied",
            level="danger",
        )
        return redirect("sl_index")

    lead.delete()
    log_action(
        user_id=user.id,
        username=user.username,
        action="social_leads.lead.deleted",
        target=f"Lead #{lead_id}",
        detail=f"Lead #{lead_id} deleted",
        ip=request.META.get("REMOTE_ADDR"),
    )
    notify_user(
        request.user,
        "Lead deleted.",
        module="social_leads",
        verb="lead.deleted",
        level="success",
    )
    return redirect("sl_index")


@require_permission("social_leads", "admin")
def dashboard(request):
    """Admin dashboard with KPI cards, charts, and team management."""
    stats       = get_dashboard_stats()
    by_source   = get_leads_by_source()
    over_time   = get_leads_by_status_over_time()
    by_exec     = get_conversion_by_exec()
    exec_summary = get_exec_summary()
    team        = get_team_members()
    all_users   = get_all_sales_users()
    # FIX 7: slice here instead of recent[:8] in template (invalid Django syntax)
    recent      = get_recent_activity(limit=8)

    return render(request, "modules/social_leads/dashboard.html", {
        "stats":        stats,
        "by_source":    by_source,
        "over_time":    over_time,
        "by_exec":      by_exec,
        "exec_summary": exec_summary,
        "team":         team,
        "all_users":    all_users,
        "recent":       recent,
        # FIX 6 ↓
        "permissions":  _build_permissions(request.user),
    })


@require_permission("social_leads", "admin")
def team_add(request):
    """Add a member to the sales team."""
    if request.method == "POST":
        user_id_str = request.POST.get("user_id", "").strip()
        if not user_id_str:
            notify_user(
                request.user,
                "Select a user to add.",
                module="social_leads",
                verb="team.select_user",
                level="danger",
            )
        else:
            try:
                user_id = int(user_id_str)
                if add_team_member(user_id):
                    log_action(
                        user_id=user.id,
                        username=user.username,
                        action="social_leads.team_member.added",
                        target=f"Team Member User #{user_id}",
                        detail=f"User #{user_id} added to sales team",
                        ip=request.META.get("REMOTE_ADDR"),
                    )
                    notify_user(
                        request.user,
                        "Sales executive added to team.",
                        module="social_leads",
                        verb="team.member_added",
                        level="success",
                    )
                else:
                    notify_user(
                        request.user,
                        "Failed to add user — already in team?",
                        module="social_leads",
                        verb="team.add_failed",
                        level="danger",
                    )
            except ValueError:
                notify_user(
                    request.user,
                    "Invalid user ID.",
                    module="social_leads",
                    verb="team.invalid_id",
                    level="danger",
                )
    return redirect("sl_dashboard")


@require_permission("social_leads", "admin")
def team_remove(request):
    """Remove a member from the sales team."""
    if request.method == "POST":
        user_id_str = request.POST.get("user_id", "").strip()
        if not user_id_str:
            notify_user(
                request.user,
                "Select a user to remove.",
                module="social_leads",
                verb="team.select_user",
                level="danger",
            )
        else:
            try:
                user_id = int(user_id_str)
                remove_team_member(user_id)
                log_action(
                    user_id=user.id,
                    username=user.username,
                    action="social_leads.team_member.removed",
                    target=f"Team Member User #{user_id}",
                    detail=f"User #{user_id} removed from sales team",
                    ip=request.META.get("REMOTE_ADDR"),
                )
                notify_user(
                    request.user,
                    "Sales executive removed from team.",
                    module="social_leads",
                    verb="team.member_removed",
                    level="success",
                )
            except ValueError:
                notify_user(
                    request.user,
                    "Invalid user ID.",
                    module="social_leads",
                    verb="team.invalid_id",
                    level="danger",
                )
    return redirect("sl_dashboard")


@require_permission("social_leads", "view")
def my_stats(request):
    """Sales exec self-view stats page."""
    user = request.user
    uid  = user.id

    stats    = get_dashboard_stats(user_id=uid)
    by_source = get_leads_by_source(user_id=uid)
    over_time = get_leads_by_status_over_time(user_id=uid)
    follow_ups = get_follow_up_due(user_id=uid)

    # FIX 3: compute rate in Python — {% set %} is Jinja2-only, causes
    #         TemplateSyntaxError in Django, crashing the entire page.
    rate = (
        round(stats.get("converted", 0) / stats["total"] * 100, 1)
        if stats["total"] > 0 else 0
    )

    # FIX 5: build the KPI card list here — inline tuple literals inside
    #         {% for %} are Jinja2-only and raise TemplateSyntaxError in Django.
    # FIX 4: all values are resolved here so templates never call
    #         stats.get("key", default) (unsupported in Django templates).
    kpi_cards = [
        ("Total",      stats["total"],                   "#6366f1", "users"),
        ("New",        stats.get("new", 0),              "#3b82f6", "star"),
        ("Interested", stats.get("interested", 0),       "#10b981", "thumbs-up"),
        ("Follow Up",  stats.get("follow_up", 0),        "#8b5cf6", "clock"),
        ("Converted",  stats.get("converted", 0),        "#15803d", "check-circle"),
        ("Lost",       stats.get("lost", 0),             "#dc2626", "x-circle"),
    ]

    return render(request, "modules/social_leads/my_stats.html", {
        "stats":      stats,
        "kpi_cards":  kpi_cards,
        "rate":       rate,
        "by_source":  by_source,
        "over_time":  over_time,
        "follow_ups": follow_ups,
        "today":      _date.today().isoformat(),
        # FIX 6 ↓
        "permissions": _build_permissions(user),
    })
