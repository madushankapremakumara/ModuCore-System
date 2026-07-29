"""
modules/inventory/location_service.py

Shared service functions for inventory location management.
This module centralizes location-change logic so it can be reused
across multiple views (items, location_history, transactions) without
duplicating the history-tracking code.
"""
from django.utils import timezone
from modules.inventory.models import InvItem, LocationHistory


def change_item_location(item, new_location, changed_by, notes=""):
    """
    Change an item's location and record the change in LocationHistory.
    
    Args:
        item: InvItem instance to update
        new_location: String representing the new location/room name
        changed_by: User instance making the change
        notes: Optional string explaining why the location changed
    
    Returns:
        tuple: (item, history) - the updated item and created history record
    """
    old_location = item.location
    
    # Update the item's location
    item.location = new_location
    item.save(update_fields=["location", "updated_at"])
    
    # Create a history record
    history = LocationHistory.objects.create(
        item=item,
        old_location=old_location,
        new_location=new_location,
        changed_by=changed_by,
        notes=notes,
        is_current=True
    )
    
    # Mark previous history records as not current
    LocationHistory.objects.filter(
        item=item,
        is_current=True
    ).exclude(
        id=history.id
    ).update(is_current=False)
    
    return item, history
