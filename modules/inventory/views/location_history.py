from django.contrib import messages
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render

from core.decorators import require_permission
from modules.inventory.location_service import change_item_location
from modules.inventory.models import InvCategory, InvItem, InvLocation, LocationHistory
from core.pagination import paginate


@require_permission("inventory", "view")
def index(request):
    item_filter = request.GET.get("item", "").strip()
    cat_filter = request.GET.get("category", "").strip()
    q_filter = request.GET.get("q", "").strip()
    date_from = request.GET.get("date_from", "").strip()
    date_to = request.GET.get("date_to", "").strip()

    items = InvItem.objects.select_related("category").prefetch_related("location_history")
    history = LocationHistory.objects.select_related("item", "item__category", "changed_by")

    if item_filter:
        items = items.filter(pk=item_filter)
        history = history.filter(item_id=item_filter)
    if cat_filter:
        items = items.filter(category_id=cat_filter)
        history = history.filter(item__category_id=cat_filter)
    if q_filter:
        items = items.filter(Q(location__icontains=q_filter) | Q(location_history__new_location__icontains=q_filter)).distinct()
        history = history.filter(Q(old_location__icontains=q_filter) | Q(new_location__icontains=q_filter))
    if date_from:
        history = history.filter(created_at__date__gte=date_from)
    if date_to:
        history = history.filter(created_at__date__lte=date_to)

    items = list(items.order_by("item_id"))
    history = list(history.order_by("-created_at"))
    history_by_item = {}
    for row in history:
        history_by_item.setdefault(row.item_id, []).append(row)

    # Stats and the JS location log below are deliberately built from the full
    # filtered sets, not the current page — the summary cards count every
    # matching item, and the history modal looks up items by id client-side.
    total_items = len(items)
    moved_count = len({row.item_id for row in history})
    last_move = history[0].created_at if history else None

    return render(request, "modules/inventory/location_history.html", {
        "items": paginate(request, items),
        "location_history": history,
        "history_by_item": history_by_item,
        "all_items": InvItem.objects.order_by("item_id"),
        "categories": InvCategory.objects.order_by("name"),
        "locations": InvLocation.objects.order_by("name"),
        "item_filter": int(item_filter) if item_filter.isdigit() else None,
        "cat_filter": int(cat_filter) if cat_filter.isdigit() else None,
        "q_filter": q_filter,
        "date_from": date_from,
        "date_to": date_to,
        "moved_count": moved_count,
        "static_count": max(total_items - moved_count, 0),
        "last_move_at": last_move,
    })


@require_permission("inventory", "create")
def add(request):
    if request.method != "POST":
        return redirect("inv_location_history")
    item = get_object_or_404(InvItem, pk=request.POST.get("item_id"))
    new_location = request.POST.get("new_location") or request.POST.get("location") or ""
    if not new_location.strip():
        messages.error(request, "Please select a new location / room.")
    else:
        change_item_location(item, new_location, request.user, request.POST.get("notes", ""))
        messages.success(request, f"Location updated for {item.item_id} - {item.name}.")
    return redirect("inv_location_history")


@require_permission("inventory", "edit")
def edit(request, history_id):
    history = get_object_or_404(LocationHistory, pk=history_id)
    if request.method != "POST":
        return redirect("inv_location_history")
    new_location = request.POST.get("new_location", "").strip()
    if not new_location:
        messages.error(request, "New location is required.")
        return redirect("inv_location_history")
    history.old_location = request.POST.get("old_location", history.old_location or "").strip()
    history.new_location = new_location
    history.notes = request.POST.get("notes", "").strip()
    history.save()
    if history.is_current:
        history.item.location = new_location
        history.item.save(update_fields=["location", "updated_at"])
    messages.success(request, "Location history updated.")
    return redirect("inv_location_history")


@require_permission("inventory", "delete")
def delete(request, history_id):
    history = get_object_or_404(LocationHistory, pk=history_id)
    if request.method != "POST":
        return redirect("inv_location_history")
    item = history.item
    was_current = history.is_current
    history.delete()
    if was_current:
        previous = LocationHistory.objects.filter(item=item).order_by("-created_at").first()
        LocationHistory.objects.filter(item=item).update(is_current=False)
        if previous:
            previous.is_current = True
            previous.save(update_fields=["is_current", "updated_at"])
            item.location = previous.new_location or ""
        else:
            item.location = ""
        item.save(update_fields=["location", "updated_at"])
    messages.success(request, "Location history record deleted.")
    return redirect("inv_location_history")


@require_permission("inventory", "view")
def detail(request, history_id):
    history = get_object_or_404(LocationHistory.objects.select_related("item", "item__category", "changed_by"), pk=history_id)
    return JsonResponse({
        "id": history.id,
        "item_id": history.item.item_id,
        "item_name": history.item.name,
        "category": history.item.category.name,
        "old_location": history.old_location or "",
        "new_location": history.new_location or "",
        "notes": history.notes or "",
        "changed_by": history.changed_by.username if history.changed_by else "—",
        "changed_at": history.created_at.strftime("%Y-%m-%d %H:%M"),
        "is_current": history.is_current,
    })
