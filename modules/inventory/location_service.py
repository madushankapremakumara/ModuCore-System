"""Shared location update service for Inventory tabs."""
from django.db import transaction

from modules.inventory.models import InvItem, LocationHistory


@transaction.atomic
def change_item_location(item, new_location, user=None, notes=""):
    """Update an item's current location and append one consistent history row."""
    if not isinstance(item, InvItem):
        item = InvItem.objects.select_for_update().get(pk=item)
    else:
        item = InvItem.objects.select_for_update().get(pk=item.pk)

    old_location = (item.location or "").strip()
    new_location = (new_location or "").strip()
    if old_location == new_location:
        return item, None

    LocationHistory.objects.filter(item=item, is_current=True).update(is_current=False)
    history = LocationHistory.objects.create(
        item=item,
        old_location=old_location,
        new_location=new_location,
        notes=(notes or "").strip(),
        changed_by=user if getattr(user, "is_authenticated", False) else None,
        is_current=True,
    )
    item.location = new_location
    item.save(update_fields=["location", "updated_at"])
    return item, history
