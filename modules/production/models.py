"""
modules/production/models.py
All Production module tables converted from the Flask _init_tables() raw SQL.
"""
from django.db import models
from core.models import User


class ProdStatus(models.Model):
    """Production statuses for tracking progress."""
    name = models.CharField(max_length=100, unique=True)
    color = models.CharField(max_length=20, default="#6c757d")
    order_index = models.IntegerField(default=0)
    is_system = models.BooleanField(default=False)

    class Meta:
        ordering = ["order_index"]

    def __str__(self):
        return self.name


class ProdOrder(models.Model):
    """Main production records linked to sales."""
    sale = models.OneToOneField(
        "sales_force.SfSale",
        on_delete=models.CASCADE,
        related_name="prod_order",
        db_column="sale_id"
    )
    status = models.ForeignKey(
        ProdStatus, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="prod_orders",
        db_column="status_id"
    )
    confirmed_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="confirmed_prod_orders",
        db_column="confirmed_by"
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Production Order #{self.id} (Sale #{self.sale_id})"


FIELD_TYPE_CHOICES = [
    ("text", "Text"),
    ("number", "Number"),
    ("date", "Date"),
    ("textarea", "Textarea"),
    ("select", "Select"),
    ("image", "Image"),
]


class ProdFormField(models.Model):
    """Customizable form fields configuration."""
    field_name = models.CharField(max_length=100, unique=True)
    field_label = models.CharField(max_length=200)
    field_type = models.CharField(
        max_length=20, choices=FIELD_TYPE_CHOICES, default="text"
    )
    options = models.TextField(null=True, blank=True)  # JSON array for select options
    is_required = models.BooleanField(default=False)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order"]

    def __str__(self):
        return self.field_label


class ProdOrderData(models.Model):
    """Production order data entries (values for form fields)."""
    prod_order = models.ForeignKey(
        ProdOrder, on_delete=models.CASCADE, related_name="data_entries",
        db_column="prod_order_id"
    )
    field = models.ForeignKey(
        ProdFormField, on_delete=models.CASCADE, related_name="field_values",
        db_column="field_id"
    )
    field_value = models.TextField(blank=True, default="")
    updated_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="updated_prod_data",
        db_column="updated_by"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["field__sort_order"]
        constraints = [
            models.UniqueConstraint(fields=["prod_order", "field"], name="unique_prod_order_field")
        ]

    def __str__(self):
        return f"Order #{self.prod_order.id} - {self.field.field_name}"


class ProdTimeline(models.Model):
    """Production progress timeline."""
    prod_order = models.ForeignKey(
        ProdOrder, on_delete=models.CASCADE, related_name="timeline_events",
        db_column="prod_order_id"
    )
    status = models.ForeignKey(
        ProdStatus, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="timeline_events",
        db_column="status_id"
    )
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="prod_timeline_entries",
        db_column="created_by"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Timeline #{self.id} for Order #{self.prod_order.id}"
