"""
modules/social_leads/seed.py
Seed default data for social_leads module after migration.
Safe to call multiple times (uses get_or_create).
"""


def seed_team_members(sender, **kwargs):
    """Seed default sales team members after migration if needed."""
    from modules.social_leads.models import SocialLeadsTeam
    from core.models import User
    
    # Optionally seed some default team members based on roles
    # This is a placeholder - actual seeding logic depends on business requirements
    # For now, we just ensure the function exists for the post_migrate signal
    pass

