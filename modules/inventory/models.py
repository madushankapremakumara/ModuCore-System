"""
modules/inventory/models.py

Data models for the Inventory module.

NOTE ON HISTORY: this module was originally named "office_inventory" and was
later renamed to "inventory". To avoid a risky data migration, the models
below still point at the ORIGINAL database tables via `db_table` in each
Meta class (e.g. "office_inventory_oiitem"). This means:
  - The Python class names (InvCategory, InvItem, ...) and the app label
    ("inventory") are new/current.
  - The actual SQL table names on disk are still the old "office_inventory_*"
    ones. This is intentional — don't "clean this up" by removing db_table
    unless you also write a real data migration, or you will lose data.

Handles three item types, each with different behavior:
  - "fixed"      — permanent assets (furniture, fixtures). No checkout/stock
                   tracking, just condition/location/status.
  - "portable"   — tools/equipment that leave the office and come back.
                   Tracked via InvCheckout (who has it, when it's due back).
  - "consumable" — stock that gets used up (paper, supplies). Tracked via
                   InvTransaction (usage/restock/adjustment history) and has
                   a quantity + min_quantity low-stock threshold.
"""
from django.db import models
from core.models import User


# ── Choice lists (shared by models, forms, and views) ──────────────────────
# Keeping these as module-level constants (rather than inner classes) means
# views can import ITEM_TYPE_CHOICES etc. directly without reaching into
# the model class.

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
    ("usage",      "Usage"),       # stock deducted (something was used)
    ("restock",    "Restock"),     # stock added (new purchase/delivery arrived)
    ("adjustment", "Adjustment"),  # manual correction (stock count fix, damage write-off, etc.)
    ("initial",    "Initial"),     # the very first stock entry when an item is created
]

# Short code used inside generated item IDs, e.g. "FRN-FXD-001".
# Keys must match the `value` half of ITEM_TYPE_CHOICES above.
_TYPE_CODE = {"fixed": "FXD", "portable": "PRT", "consumable": "CSM"}


class InvCategory(models.Model):
    """
    A grouping for items (e.g. "Furniture", "Stationery").

    `prefix` is the short uppercase code (2–5 letters) used to build
    human-readable item IDs — see InvItem.generate_item_id() below.
    Changing a category's prefix after items already exist under it will
    NOT retroactively rename those items' IDs; only new items get the
    updated prefix.
    """
    name        = models.CharField(max_length=200, unique=True)
    prefix      = models.CharField(max_length=5, unique=True)  # 2-5 uppercase letters
    description = models.TextField(blank=True, default="")
    created_by  = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_categories"
    )
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "office_inventory_oicategory"  # see module docstring — historical table name, keep as-is
        ordering = ["name"]

    def __str__(self):
        return self.name


class InvItem(models.Model):
    """
    A single inventory item (or a stock line, for consumables).

    `item_id` is the human-facing code like "FRN-FXD-001" — auto-generated
    once at creation time by generate_item_id() and never changed afterwards.

    Field usage differs by `item_type`:
      - fixed/portable : `quantity` is usually 1 (or the count of identical
                          units at one location); `min_quantity` is unused.
      - consumable      : `quantity` is the current stock level and
                          `min_quantity` is the threshold that triggers the
                          "low stock" warning on the dashboard.
    """
    item_id        = models.CharField(max_length=30, unique=True)  # e.g. FRN-FXD-001
    name           = models.CharField(max_length=300)
    category       = models.ForeignKey(
        # PROTECT: a category can't be deleted while items still reference it.
        # The category_delete view catches this and shows a friendly error.
        InvCategory, on_delete=models.PROTECT, related_name="items"
    )
    item_type      = models.CharField(max_length=10, choices=ITEM_TYPE_CHOICES)
    description    = models.TextField(blank=True, default="")
    quantity       = models.IntegerField(default=1)
    min_quantity   = models.IntegerField(default=0)   # low-stock alert threshold (consumables only)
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
        db_table = "office_inventory_oiitem"  # see module docstring — historical table name, keep as-is
        ordering = ["item_id"]
        indexes  = [
            # These three fields are the ones views/items.py filters by most
            # often (category dropdown, type tabs, status filter), so they're
            # indexed for faster lookups as the item count grows.
            models.Index(fields=["category"]),
            models.Index(fields=["item_type"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self):
        return f"{self.item_id} — {self.name}"

    @classmethod
    def generate_item_id(cls, category_prefix: str, item_type: str) -> str:
        """
        Build the next sequential item ID for a given category + type,
        e.g. category_prefix="FRN", item_type="fixed" -> "FRN-FXD-004".

        How the sequence number is picked:
          1. Look at all existing items whose ID starts with "FRN-FXD-".
          2. Sort them descending as strings and take the first one
             (works because the numeric suffix is always zero-padded to
             3 digits, so string-sort == numeric-sort here).
          3. Parse out the trailing number and add 1. If nothing exists
             yet (or parsing fails for some reason), start at 1.

        Note: this is a simple "read then pick next" approach, not an
        atomic counter. Under heavy concurrent item creation it could
        theoretically hand out a duplicate suggestion; the `item_id`
        column's `unique=True` constraint will reject a real collision
        rather than silently overwrite anything.
        """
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
                # e.g. "FRN-FXD-003" -> take text after the last "-" -> 3 -> next is 4
                seq = int(last.item_id.rsplit("-", 1)[-1]) + 1
            except ValueError:
                pass
        return f"{prefix}{seq:03d}"

    def is_low_stock(self) -> bool:
        """True only for consumables that have dropped to/below their min_quantity."""
        return self.item_type == "consumable" and self.quantity <= self.min_quantity


class InvCheckout(models.Model):
    """
    One "portable item went out and (maybe) came back" record.

    `actual_return` is NULL while the item is still out — that's the
    signal used everywhere (dashboard, checkouts list, item detail page)
    to decide whether a checkout is "active". Once it's filled in, the
    checkout is considered closed/historical, even if it came back late.

    `expected_return` in the past + `actual_return` still NULL = overdue.
    That comparison is done in views/helpers, not stored as a flag here,
    so it's always evaluated against "today" rather than going stale.
    """
    item               = models.ForeignKey(InvItem, on_delete=models.CASCADE, related_name="checkouts")
    quantity           = models.IntegerField(default=1)
    checked_out_by     = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="inv_checkouts"
    )
    purpose            = models.CharField(max_length=300, blank=True, default="")
    destination        = models.CharField(max_length=300, blank=True, default="")
    expected_return    = models.DateField(null=True, blank=True)
    actual_return      = models.DateField(null=True, blank=True)  # NULL = still checked out
    returned_condition = models.CharField(
        max_length=10, choices=CONDITION_CHOICES, null=True, blank=True
    )
    return_notes       = models.TextField(blank=True, default="")
    authorized_by      = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_authorized_checkouts"
    )
    checked_out_at      = models.DateTimeField(auto_now_add=True)
    returned_at         = models.DateTimeField(null=True, blank=True)  # timestamp the return was processed (distinct from actual_return, which is a date the user picks)
    created_by          = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_created_checkouts"
    )

    class Meta:
        db_table = "office_inventory_oicheckout"  # see module docstring — historical table name, keep as-is
        ordering = ["-checked_out_at"]
        indexes  = [
            models.Index(fields=["item"]),
            models.Index(fields=["checked_out_by"]),
            # Indexed because "is this still active" (actual_return IS NULL)
            # and overdue queries filter on this column on every dashboard load.
            models.Index(fields=["actual_return"]),
        ]

    def __str__(self):
        return f"{self.item.item_id} → {self.checked_out_by}"


class InvTransaction(models.Model):
    """
    An audit-trail row for consumable stock movements. One row is created
    every time a consumable's quantity changes, so `quantity_after` always
    lets you reconstruct the stock history without recalculating anything.

    `quantity_change` sign convention:
      - negative -> stock went down (type="usage")
      - positive -> stock went up   (type="restock" or "initial")
      - "adjustment" can be either sign, for manual corrections.
    """
    item             = models.ForeignKey(InvItem, on_delete=models.CASCADE, related_name="transactions")
    quantity_change  = models.IntegerField()   # negative = usage/deduction; positive = restock
    transaction_type = models.CharField(max_length=10, choices=TRANSACTION_TYPE_CHOICES)
    quantity_after   = models.IntegerField()   # snapshot of the item's quantity right after this transaction
    reference        = models.CharField(max_length=200, blank=True, default="")  # PO number, invoice, etc.
    notes            = models.TextField(blank=True, default="")
    performed_by     = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_transactions"
    )
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "office_inventory_oitransaction"  # see module docstring — historical table name, keep as-is
        ordering = ["-created_at"]
        indexes  = [models.Index(fields=["item"])]

    def __str__(self):
        return f"{self.item.item_id} {self.quantity_change:+d} ({self.transaction_type})"


class LocationHistory(models.Model):
    """
    Tracks location changes for inventory items.
    
    Each time an item's location is changed, a new record is created
    with the old and new locations. The `is_current` flag indicates
    which record represents the most recent location change.
    
    This allows auditing of where items have been over time, even
    after their current location has changed.
    """
    item           = models.ForeignKey(InvItem, on_delete=models.CASCADE, related_name="location_history")
    old_location   = models.CharField(max_length=200, blank=True, null=True)
    new_location   = models.CharField(max_length=200, blank=True, null=True)
    notes          = models.TextField(blank=True, null=True)
    is_current     = models.BooleanField(default=False)
    changed_by     = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_location_changes"
    )
    created_at     = models.DateTimeField(auto_now_add=True)
    updated_at     = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "office_inventory_oilocationhistory"  # see module docstring — historical table name, keep as-is
        ordering = ["-created_at"]
        verbose_name_plural = "Location History"

    def __str__(self):
        return f"{self.item.item_id}: {self.old_location} → {self.new_location}"


class InvLocation(models.Model):
    """
    A physical location/room where inventory items can be placed.
    
    This model provides a controlled list of locations that users can
    select from when assigning items to locations, rather than typing
    free-form text. Helps maintain consistency in location naming.
    
    Examples: "Main Office", "Storage Room A", "Conference Room B"
    """
    name        = models.CharField(max_length=200, unique=True)
    description = models.TextField(blank=True, default="")
    created_by  = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="inv_created_locations"
    )
    created_at  = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "office_inventory_oilocation"  # see module docstring — historical table name, keep as-is
        ordering = ["name"]

    def __str__(self):
        return self.name
