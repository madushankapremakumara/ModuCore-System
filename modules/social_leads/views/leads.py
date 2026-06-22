"""
modules/social_leads/views/leads.py
Lead CRUD views for the social_leads module.
"""
from datetime import date as _date
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Q
from django.utils import timezone

from core.decorators import require_permission, login_required
from modules.social_leads.models import SocialLeadsLead, SocialLeadsNote, SocialLeadsTeam
from modules.social_leads.helpers import (
    is_admin, get_visible_leads, get_lead_by_id, get_notes_for_lead,
    get_team_members, get_all_sales_users, add_team_member, remove_team_member,
    get_dashboard_stats, get_leads_by_source, get_leads_by_status_over_time,
    get_conversion_by_exec, get_exec_summary, get_follow_up_due, get_recent_activity,
)


@require_permission("social_leads", "view")
def index(request):
    """List all leads visible to the current user."""
    user = request.user
    is_admin_user = is_admin(user)

    status_filter = request.GET.get("status", "").strip()
    source_filter = request.GET.get("source", "").strip()
    search = request.GET.get("q", "").strip()
    assigned_filter = request.GET.get("assigned_to", "").strip()

    if is_admin_user:
        leads = get_visible_leads(
            user,
            status=status_filter,
            source=source_filter,
            search=search,
            assigned_to=assigned_filter or None
        )
        team = get_team_members()
    else:
        leads = get_visible_leads(
            user,
            status=status_filter,
            source=source_filter,
            search=search
        )
        team = []

    follow_ups = get_follow_up_due(user_id=None if is_admin_user else user.id)

    # Get status and source lists for filter dropdowns
    status_list = [s[0] for s in SocialLeadsLead.STATUS_CHOICES]
    source_list = [s[0] for s in SocialLeadsLead.SOURCE_CHOICES]

    return render(request, "modules/social_leads/index.html", {
        "leads": leads,
        "team": team,
        "follow_ups": follow_ups,
        "is_admin": is_admin_user,
        "status_filter": status_filter,
        "source_filter": source_filter,
        "search": search,
        "assigned_filter": assigned_filter,
        "today": _date.today().isoformat(),
        "status_list": status_list,
        "source_list": source_list,
    })


@require_permission("social_leads", "create")
def create_lead(request):
    """Create a new lead."""
    user = request.user

    if request.method == "POST":
        mobile = request.POST.get("mobile", "").strip()
        source = request.POST.get("source", "").strip() or "other"
        description = request.POST.get("description", "").strip()
        notes = request.POST.get("notes", "").strip()
        status = request.POST.get("status", "new").strip()
        follow_up_date_str = request.POST.get("follow_up_date", "").strip()
        assigned_to_str = request.POST.get("assigned_to", "").strip()

        if not mobile:
            messages.error(request, "Mobile number is required.")
            return redirect("sl_index")

        # Parse follow_up_date
        follow_up_date = None
        if follow_up_date_str:
            try:
                from datetime import datetime
                follow_up_date = datetime.strptime(follow_up_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        # Determine assigned_to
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

        messages.success(request, f"Lead #{lead.id} created successfully.")
        return redirect("sl_index")

    # This should not be reached via GET since form POSTs directly
    return redirect("sl_index")


@require_permission("social_leads", "view")
def detail(request, lead_id):
    """View lead detail page."""
    user = request.user
    lead = get_lead_by_id(lead_id)

    if not lead:
        messages.error(request, "Lead not found.")
        return redirect("sl_index")

    is_admin_user = is_admin(user)
    if not is_admin_user and lead.assigned_to != user:
        messages.error(request, "Access denied.")
        return redirect("sl_index")

    notes_list = get_notes_for_lead(lead_id)
    team = get_team_members() if is_admin_user else []

    # Get status and source lists for dropdowns
    status_list = [s[0] for s in SocialLeadsLead.STATUS_CHOICES]
    source_list = [s[0] for s in SocialLeadsLead.SOURCE_CHOICES]

    # Quick status updates with labels and colors
    status_updates = [
        ('contacted', 'Mark Contacted', '#3b82f6'),
        ('interested', 'Mark Interested', '#10b981'),
        ('follow_up', 'Set Follow Up', '#8b5cf6'),
        ('converted', 'Mark Converted', '#15803d'),
        ('lost', 'Mark Lost', '#dc2626'),
    ]

    return render(request, "modules/social_leads/detail.html", {
        "lead": lead,
        "notes_list": notes_list,
        "is_admin": is_admin_user,
        "team": team,
        "today": _date.today().isoformat(),
        "status_list": status_list,
        "source_list": source_list,
        "status_updates": status_updates,
    })


@require_permission("social_leads", "edit")
def update_lead(request, lead_id):
    """Update an existing lead."""
    user = request.user
    lead = get_lead_by_id(lead_id)

    if not lead:
        messages.error(request, "Lead not found.")
        return redirect("sl_index")

    is_admin_user = is_admin(user)
    if not is_admin_user and lead.assigned_to != user:
        messages.error(request, "Access denied.")
        return redirect("sl_index")

    if request.method == "POST":
        mobile = request.POST.get("mobile", "").strip()
        source = request.POST.get("source", "").strip() or "other"
        description = request.POST.get("description", "").strip()
        notes = request.POST.get("notes", "").strip()
        status = request.POST.get("status", "new").strip()
        follow_up_date_str = request.POST.get("follow_up_date", "").strip()
        assigned_to_str = request.POST.get("assigned_to", "").strip()

        # Parse follow_up_date
        follow_up_date = None
        if follow_up_date_str:
            try:
                from datetime import datetime
                follow_up_date = datetime.strptime(follow_up_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        # Determine assigned_to
        if assigned_to_str and is_admin_user:
            try:
                assigned_to_id = int(assigned_to_str)
            except ValueError:
                assigned_to_id = lead.assigned_to_id
        else:
            assigned_to_id = lead.assigned_to_id

        lead.mobile = mobile
        lead.source = source
        lead.description = description
        lead.notes = notes
        lead.status = status
        lead.follow_up_date = follow_up_date
        lead.assigned_to_id = assigned_to_id
        lead.updated_by = user
        lead.save()

        messages.success(request, "Lead updated.")
        return redirect("sl_detail", lead_id=lead.id)

    return redirect("sl_detail", lead_id=lead.id)


@require_permission("social_leads", "edit")
def add_note(request, lead_id):
    """Add a note to a lead."""
    user = request.user
    lead = get_lead_by_id(lead_id)

    if not lead:
        messages.error(request, "Lead not found.")
        return redirect("sl_index")

    is_admin_user = is_admin(user)
    if not is_admin_user and lead.assigned_to != user:
        messages.error(request, "Access denied.")
        return redirect("sl_index")

    text = request.POST.get("text", "").strip()
    if not text:
        messages.error(request, "Note text cannot be empty.")
        return redirect("sl_detail", lead_id=lead.id)

    SocialLeadsNote.objects.create(
        lead=lead,
        user=user,
        text=text
    )

    messages.success(request, "Note added.")
    return redirect("sl_detail", lead_id=lead.id)


@require_permission("social_leads", "delete")
def delete_lead(request, lead_id):
    """Delete a lead."""
    user = request.user
    lead = get_lead_by_id(lead_id)

    if not lead:
        messages.error(request, "Lead not found.")
        return redirect("sl_index")

    is_admin_user = is_admin(user)
    if not is_admin_user and lead.assigned_to != user:
        messages.error(request, "Access denied.")
        return redirect("sl_index")

    lead_id_display = lead.id
    lead.delete()

    messages.success(request, "Lead deleted.")
    return redirect("sl_index")


@require_permission("social_leads", "admin")
def dashboard(request):
    """Admin dashboard with charts and analytics."""
    stats = get_dashboard_stats()
    by_source = get_leads_by_source()
    over_time = get_leads_by_status_over_time()
    by_exec = get_conversion_by_exec()
    exec_summary = get_exec_summary()
    team = get_team_members()
    all_users = get_all_sales_users()
    recent = get_recent_activity()

    return render(request, "modules/social_leads/dashboard.html", {
        "stats": stats,
        "by_source": by_source,
        "over_time": over_time,
        "by_exec": by_exec,
        "exec_summary": exec_summary,
        "team": team,
        "all_users": all_users,
        "recent": recent,
    })


@require_permission("social_leads", "admin")
def team_add(request):
    """Add a member to the sales team."""
    if request.method == "POST":
        user_id_str = request.POST.get("user_id", "").strip()
        if not user_id_str:
            messages.error(request, "Select a user to add.")
        else:
            try:
                user_id = int(user_id_str)
                if add_team_member(user_id):
                    messages.success(request, "Sales executive added to team.")
                else:
                    messages.error(request, "Failed to add user to team.")
            except ValueError:
                messages.error(request, "Invalid user ID.")

    return redirect("sl_dashboard")


@require_permission("social_leads", "admin")
def team_remove(request):
    """Remove a member from the sales team."""
    if request.method == "POST":
        user_id_str = request.POST.get("user_id", "").strip()
        if not user_id_str:
            messages.error(request, "Select a user to remove.")
        else:
            try:
                user_id = int(user_id_str)
                remove_team_member(user_id)
                messages.success(request, "Sales executive removed from team.")
            except ValueError:
                messages.error(request, "Invalid user ID.")

    return redirect("sl_dashboard")


@require_permission("social_leads", "view")
def my_stats(request):
    """Sales exec self-view stats page."""
    user = request.user
    uid = user.id

    stats = get_dashboard_stats(user_id=uid)
    by_source = get_leads_by_source(user_id=uid)
    over_time = get_leads_by_status_over_time(user_id=uid)
    follow_ups = get_follow_up_due(user_id=uid)

    return render(request, "modules/social_leads/my_stats.html", {
        "stats": stats,
        "by_source": by_source,
        "over_time": over_time,
        "follow_ups": follow_ups,
        "today": _date.today().isoformat(),
    })
