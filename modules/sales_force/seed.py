"""
modules/sales_force/seed.py
Called from the post-migrate signal to seed default statuses.
Safe to call multiple times (uses get_or_create).
"""
DEFAULT_STATUSES = [
    ("Pending",       "#ffc107", 1),
    ("Quotation",     "#6f42c1", 2),
    ("Confirmed",     "#007bff", 3),
    ("On Design",     "#fd7e14", 4),
    ("On Production", "#20c997", 5),
    ("Fully Paid",    "#28a745", 6),
    ("Finished",      "#343a40", 7),
]


def seed_statuses(sender, **kwargs):
    try:
        from modules.sales_force.models import SfStatus
        for name, color, order in DEFAULT_STATUSES:
            SfStatus.objects.get_or_create(
                name=name,
                defaults={"color": color, "order_index": order, "is_system": True},
            )
    except Exception:
        pass
