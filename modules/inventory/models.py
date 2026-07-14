"""
modules/inventory/models.py
All Office Inventory tables converted from the Flask raw-SQL migration
(inventory/migrations/001_create_tables.sql).

Handles three item types: Fixed, Portable (checkout/return), Consumable (stock).
"""
from django.db import models
from core.models import User


ITEM_TYPE_CHOICES = [
    ("fixed",      "Fixed"),
    ("portable",   "Portable"),
    ("consumable", "Consumable"),
]

CONDITION_CHOICES = [
    ("good",    "Good"),
    ("fair",    "Fair"),
    ("poor",    "Poor"),
    ("damaged", "Damaged"),
    ("retired", "Retired"),
]

STATUS_CHOICES = [
    ("available",   "Available"),
    ("checked_out", "Checked Out"),
    ("maintenance", "Maintenance"),
    ("retired",     "Retired"),
]

TRANSACTION_TYPE_CHOICES = [
    ("usage",      "Usage"),
    ("restock",    "Restock"),
    ("adjustment", "Adjustment"),
    ("initial",    "Initial"),
]

# type code used when building item IDs, e.g. FRN-FXD-001
_TYPE_CODE = {"fixed": "FXD", "portable": "PRT", "consumable": "CSM"}


class InvCategory(models.Model):
    name        = models.CharField(max_length=200, unique=True)
    prefix      = models.CharField(max_length=5, unique=True)  # 2-5 uppercase letters
    description = models.TextField(blank=True, default="")
    created_by  = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_categories"
    )
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "office_inventory_oicategory"
        ordering = ["name"]

    def __str__(self):
        return self.name


class InvItem(models.Model):
    item_id        = models.CharField(max_length=30, unique=True)  # e.g. FRN-FXD-001
    name           = models.CharField(max_length=300)
    category       = models.ForeignKey(
        InvCategory, on_delete=models.PROTECT, related_name="items"
    )
    item_type      = models.CharField(max_length=10, choices=ITEM_TYPE_CHOICES)
    description    = models.TextField(blank=True, default="")
    quantity       = models.IntegerField(default=1)
    min_quantity   = models.IntegerField(default=0)   # low-stock alert threshold
    unit           = models.CharField(max_length=30, default="pcs")
    location       = models.CharField(max_length=200, blank=True, default="")
    condition      = models.CharField(max_length=10, choices=CONDITION_CHOICES, default="good")
    status         = models.CharField(max_length=12, choices=STATUS_CHOICES, default="available")
    purchase_date  = models.DateField(null=True, blank=True)
    purchase_price = models.FloatField(null=True, blank=True)
    notes          = models.TextField(blank=True, default="")
    created_by     = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_created_items"
    )
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "office_inventory_oiitem"
        ordering = ["item_id"]
        indexes  = [
            models.Index(fields=["category"]),
            models.Index(fields=["item_type"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.item_id} — {self.name}"

    @classmethod
    def generate_item_id(cls, category_prefix: str, item_type: str) -> str:
        """Build the next sequential item ID like FRN-FXD-004."""
        code = _TYPE_CODE.get(item_type, "UNK")
        prefix = f"{category_prefix.upper()}-{code}-"
        last = (
            cls.objects.filter(item_id__startswith=prefix)
            .order_by("-item_id")
            .first()
        )
        seq = 1
        if last:
            try:
                seq = int(last.item_id.rsplit("-", 1)[-1]) + 1
            except ValueError:
                pass
        return f"{prefix}{seq:03d}"

    def is_low_stock(self) -> bool:
        return self.item_type == "consumable" and self.quantity <= self.min_quantity


class InvCheckout(models.Model):
    item               = models.ForeignKey(InvItem, on_delete=models.CASCADE, related_name="checkouts")
    quantity           = models.IntegerField(default=1)
    checked_out_by     = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="inv_checkouts"
    )
    purpose            = models.CharField(max_length=300, blank=True, default="")
    destination        = models.CharField(max_length=300, blank=True, default="")
    expected_return    = models.DateField(null=True, blank=True)
    actual_return      = models.DateField(null=True, blank=True)  # NULL = still out
    returned_condition = models.CharField(
        max_length=10, choices=CONDITION_CHOICES, null=True, blank=True
    )
    return_notes       = models.TextField(blank=True, default="")
    authorized_by      = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_authorized_checkouts"
    )
    checked_out_at      = models.DateTimeField(auto_now_add=True)
    returned_at         = models.DateTimeField(null=True, blank=True)
    created_by          = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_created_checkouts"
    )

    class Meta:
        db_table = "office_inventory_oicheckout"
        ordering = ["-checked_out_at"]
        indexes  = [
            models.Index(fields=["item"]),
            models.Index(fields=["checked_out_by"]),
            models.Index(fields=["actual_return"]),
        ]

    def __str__(self):
        return f"{self.item.item_id} → {self.checked_out_by}"


class InvTransaction(models.Model):
    item             = models.ForeignKey(InvItem, on_delete=models.CASCADE, related_name="transactions")
    quantity_change  = models.IntegerField()   # negative = usage/deduction; positive = restock
    transaction_type = models.CharField(max_length=10, choices=TRANSACTION_TYPE_CHOICES)
    quantity_after   = models.IntegerField()   # snapshot of qty after this transaction
    reference        = models.CharField(max_length=200, blank=True, default="")  # PO number, invoice, etc.
    notes            = models.TextField(blank=True, default="")
    performed_by     = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_transactions"
    )
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "office_inventory_oitransaction"
        ordering = ["-created_at"]
        indexes  = [models.Index(fields=["item"])]

    def __str__(self):
        return f"{self.item.item_id} {self.quantity_change:+d} ({self.transaction_type})"
