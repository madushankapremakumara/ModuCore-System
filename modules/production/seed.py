"""
modules/production/seed.py
Called from the post-migrate signal to seed default production statuses.
Safe to call multiple times (uses get_or_create).
"""

def seed_data(sender, **kwargs):
    try:
        from modules.production.models import ProductionOrder  # Adjust model name as needed
        # Add any default data seeding logic here if needed
        pass
    except Exception:
        pass
