"""
modules/production/models.py
All Production tables converted from Flask _init_tables() raw SQL.
"""
from django.db import models
from core.models import User
from modules.sales_force.models import SfSale, SfStatus as SfStatusModel


class ProdStatus(models.Model):
    """Production workflow statuses (Received, In Progress, Quality Check, Completed, On Hold)."""
    name        = models.CharField(max_length=100, unique=True)
    color       = models.CharField(max_length=20, default="#6c757d")
    order_index = models.IntegerField(default=0)
    is_system   = models.BooleanField(default=False)

    class Meta:
        ordering = ["order_index"]

    def __str__(self):
        return self.name


class ProdOrder(models.Model):
    """
    Production order linked to a sale.
    Created when production team confirms receipt of a sale marked "On Production".
    """
    sale_id        = models.OneToOneField(SfSale, on_delete=models.CASCADE, related_name="prod_order")
    status         = models.ForeignKey(ProdStatus, null=True, blank=True, on_delete=models.SET_NULL, related_name="prod_orders")
    confirmed_by   = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="confirmed_prod_orders")
    confirmed_at   = models.DateTimeField(null=True, blank=True)
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Production Order #{self.id} - {self.sale_id.sale_ref}"


class ProdFormField(models.Model):
    """Customizable form fields for production data entry."""
    FIELD_TYPE_CHOICES = [
        ("text",     "Text"),
        ("textarea", "Textarea"),
        ("number",   "Number"),
        ("date",     "Date"),
        ("select",   "Dropdown Select"),
        ("image",    "Image Upload"),
    ]
    
    field_name  = models.CharField(max_length=100, unique=True)
    field_label = models.CharField(max_length=200)
    field_type  = models.CharField(max_length=20, choices=FIELD_TYPE_CHOICES, default="text")
    options     = models.TextField(blank=True, null=True, help_text="JSON array for select type")
    is_required = models.BooleanField(default=False)
    sort_order  = models.IntegerField(default=0)
    is_active   = models.BooleanField(default=True)
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order"]

    def __str__(self):
        return self.field_label


class ProdOrderData(models.Model):
    """Stores values for customizable form fields per production order."""
    prod_order    = models.ForeignKey(ProdOrder, on_delete=models.CASCADE, related_name="form_data")
    field         = models.ForeignKey(ProdFormField, on_delete=models.CASCADE, related_name="order_data")
    field_value   = models.TextField(blank=True, null=True)
    updated_by    = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="updated_prod_data")
    updated_at    = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ["prod_order", "field"]
        ordering = ["field__sort_order"]

    def __str__(self):
        return f"{self.prod_order} - {self.field.field_label}"


class ProdTimeline(models.Model):
    """Tracks status changes and notes for production orders."""
    prod_order  = models.ForeignKey(ProdOrder, on_delete=models.CASCADE, related_name="timeline")
    status      = models.ForeignKey(ProdStatus, null=True, blank=True, on_delete=models.SET_NULL, related_name="timeline_entries")
    notes       = models.TextField(blank=True, default="")
    created_by  = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="prod_timeline_entries")
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Timeline #{self.id} for Order #{self.prod_order_id}"
