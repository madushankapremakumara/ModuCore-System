"""
modules/social_leads/urls.py

Fix applied:
  - Added trailing slashes to all POST-target paths.
    Without them, Django's APPEND_SLASH=True redirects POST → GET,
    silently discarding all form data (create/update/delete/note/team actions).
"""
from django.urls import path
from modules.social_leads.views import leads

urlpatterns = [
    # Index / Lead list
    path("", leads.index, name="sl_index"),

    # CRUD operations  ← FIX: trailing slashes added
    path("create/", leads.create_lead, name="sl_create"),
    path("<int:lead_id>/", leads.detail, name="sl_detail"),
    path("<int:lead_id>/update/", leads.update_lead, name="sl_update"),
    path("<int:lead_id>/delete/", leads.delete_lead, name="sl_delete"),
    path("<int:lead_id>/note/", leads.add_note, name="sl_add_note"),

    # Dashboard / Analytics (admin)
    path("dashboard/", leads.dashboard, name="sl_dashboard"),
    path("team/add/", leads.team_add, name="sl_team_add"),
    path("team/remove/", leads.team_remove, name="sl_team_remove"),

    # My Stats (sales exec self-view)
    path("my-stats/", leads.my_stats, name="sl_my_stats"),
]
