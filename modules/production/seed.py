"""
modules/production/seed.py
Seed default data for production module after migration.
"""

DEFAULT_STATUSES = [
    ("Received", "#6f42c1", 1),
    ("In Progress", "#007bff", 2),
    ("Quality Check", "#fd7e14", 3),
    ("Completed", "#28a745", 4),
    ("On Hold", "#dc3545", 5),
]


def seed_statuses(sender, **kwargs):
    """Seed default production statuses after migration."""
    from modules.production.models import ProdStatus
    
    for name, color, order in DEFAULT_STATUSES:
        ProdStatus.objects.get_or_create(
            name=name,
            defaults={"color": color, "order_index": order, "is_system": True},
        )
