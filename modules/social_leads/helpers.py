"""
modules/social_leads/helpers.py
Shared helper functions for social_leads views.

Fixes applied:
  - get_leads_by_status_over_time(): replaced raw SQL (SQLite `?` placeholders)
    with Django ORM (TruncDate + annotate) — works on SQLite, PostgreSQL, MySQL.
"""
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from datetime import date, timedelta
from core.models import User
from modules.social_leads.models import SocialLeadsLead, SocialLeadsNote, SocialLeadsTeam


def is_admin(user):
    """Check if user has admin-level access."""
    role = (user.role_name or "").lower()
    return "admin" in role or role == "super_admin"


def get_visible_leads(user, status="", source="", search="", assigned_to=None):
    """Return queryset of leads visible to the current user."""
    qs = SocialLeadsLead.objects.select_related('created_by', 'assigned_to')

    if not is_admin(user):
        qs = qs.filter(assigned_to=user)

    if status:
        qs = qs.filter(status=status)
    if source:
        qs = qs.filter(source=source)
    if search:
        qs = qs.filter(
            Q(mobile__icontains=search) | Q(description__icontains=search)
        )
    if assigned_to and is_admin(user):
        qs = qs.filter(assigned_to_id=assigned_to)

    return qs


def get_lead_by_id(lead_id):
    """Get a single lead by ID, or None."""
    try:
        return SocialLeadsLead.objects.select_related('created_by', 'assigned_to').get(id=lead_id)
    except SocialLeadsLead.DoesNotExist:
        return None


def get_notes_for_lead(lead_id):
    """Get all notes for a lead with author info."""
    return list(
        SocialLeadsNote.objects
        .filter(lead_id=lead_id)
        .select_related('user')
        .order_by('created_at')
    )


def get_team_members():
    """Get all sales team members."""
    return list(
        SocialLeadsTeam.objects
        .select_related('user')
        .order_by('user__username')
    )


def get_all_sales_users():
    """Get users NOT already in the sales team."""
    team_user_ids = SocialLeadsTeam.objects.values_list('user_id', flat=True)
    return list(
        User.objects
        .exclude(id__in=team_user_ids)
        .order_by('username')
    )


def add_team_member(user_id):
    """Add a user to the sales team. Returns True on success."""
    from django.db import IntegrityError
    try:
        user = User.objects.get(id=user_id)
        SocialLeadsTeam.objects.create(user=user)
        return True
    except (User.DoesNotExist, IntegrityError):
        return False


def remove_team_member(user_id):
    """Remove a user from the sales team."""
    SocialLeadsTeam.objects.filter(user_id=user_id).delete()


def get_dashboard_stats(user_id=None):
    """
    Return a dict of KPI counts per status plus a 'total' key.
    All status keys are guaranteed to be present (defaulting to 0) so
    templates can safely do {{ stats.new }} without key errors.
    """
    qs = SocialLeadsLead.objects
    if user_id:
        qs = qs.filter(assigned_to=user_id)

    stats = {'total': qs.count()}
    for status_key, _ in SocialLeadsLead.STATUS_CHOICES:
        stats[status_key] = qs.filter(status=status_key).count()

    return stats


def get_leads_by_source(user_id=None):
    """Count of leads grouped by source, descending."""
    qs = SocialLeadsLead.objects
    if user_id:
        qs = qs.filter(assigned_to=user_id)

    return list(
        qs.values('source')
        .annotate(cnt=Count('id'))
        .order_by('-cnt')
    )


# ── FIX 8: replaced raw SQL with ORM ─────────────────────────────────────────
# Original used cursor.execute() with ? placeholders — SQLite-only syntax.
# PostgreSQL requires %s, so this crashed on any non-SQLite database.
# The ORM version with TruncDate + annotate works on all supported databases.
def get_leads_by_status_over_time(user_id=None):
    """
    Leads per calendar day for the last 30 days, grouped by status.
    Returns a list of dicts: [{'day': '2026-05-25', 'status': 'new', 'cnt': 3}, ...]
    """
    thirty_days_ago = date.today() - timedelta(days=30)

    qs = SocialLeadsLead.objects.filter(created_at__date__gte=thirty_days_ago)
    if user_id:
        qs = qs.filter(assigned_to=user_id)

    rows = (
        qs
        .annotate(day=TruncDate('created_at'))
        .values('day', 'status')
        .annotate(cnt=Count('id'))
        .order_by('day')
    )

    return [
        {
            'day': row['day'].isoformat() if row['day'] else '',
            'status': row['status'],
            'cnt': row['cnt'],
        }
        for row in rows
    ]


def get_conversion_by_exec():
    """Per-exec: total leads, converted count, conversion rate %."""
    team_members = SocialLeadsTeam.objects.select_related('user')

    results = []
    for tm in team_members:
        total = SocialLeadsLead.objects.filter(assigned_to=tm.user).count()
        converted = SocialLeadsLead.objects.filter(assigned_to=tm.user, status='converted').count()
        rate = round((converted / total * 100), 1) if total > 0 else 0.0
        results.append({
            'exec_name': tm.user.username,
            'total': total,
            'converted': converted,
            'rate': rate,
        })

    return sorted(results, key=lambda x: x['converted'], reverse=True)


def get_exec_summary():
    """Per-exec breakdown across all statuses (only non-zero rows)."""
    team_user_ids = SocialLeadsTeam.objects.values_list('user_id', flat=True)

    results = []
    for user_id in team_user_ids:
        user = User.objects.get(id=user_id)
        for status_key, _ in SocialLeadsLead.STATUS_CHOICES:
            cnt = SocialLeadsLead.objects.filter(assigned_to=user, status=status_key).count()
            if cnt > 0:
                results.append({
                    'exec_name': user.username,
                    'status': status_key,
                    'cnt': cnt,
                })

    return sorted(results, key=lambda x: (x['exec_name'], x['status']))


def get_follow_up_due(user_id=None):
    """Leads whose follow_up_date is today or overdue (excluding won/lost)."""
    today = date.today()

    qs = SocialLeadsLead.objects.select_related('assigned_to').filter(
        follow_up_date__isnull=False,
        follow_up_date__lte=today,
    ).exclude(status__in=['converted', 'lost'])

    if user_id:
        qs = qs.filter(assigned_to=user_id)

    return list(qs.order_by('follow_up_date'))


def get_recent_activity(limit=20):
    """Latest updated/created leads for the activity feed."""
    qs = SocialLeadsLead.objects.select_related('assigned_to').order_by('-updated_at', '-created_at')[:limit]
    return [
        {
            'id': lead.id,
            'mobile': lead.mobile,
            'status': lead.status,
            'source': lead.source,
            'assignee_name': lead.assigned_to.username if lead.assigned_to else None,
            'activity_at': (lead.updated_at or lead.created_at).isoformat(),
        }
        for lead in qs
    ]
