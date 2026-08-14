"""
modules/inventory/views/categories.py

CRUD for InvCategory. Categories are simple (name + prefix + description),
so add/edit/delete are handled via modal forms on the same categories.html
page rather than separate pages — each POST just redirects back to
"inv_categories" whether it succeeded or failed (errors surface as
Django `messages`, rendered at the top of the page).
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db import IntegrityError
from django.db.models import Count

from core.decorators import require_permission
from core.audit import log_action
from core.pagination import paginate
from modules.inventory.models import InvCategory


@require_permission("inventory", "view")
def categories(request):
    """List all categories with a live count of how many items use each one."""
    cats = InvCategory.objects.annotate(item_count=Count("items")).order_by("name")
    return render(request, "modules/inventory/categories.html", {
        "categories": paginate(request, cats),
    })


@require_permission("inventory", "create")
def category_add(request):
    """
    Create a new category. `prefix` is forced uppercase since it's used
    verbatim inside generated item IDs (see InvItem.generate_item_id).
    IntegrityError is caught to give a friendly message for a duplicate
    name/prefix instead of a raw 500 (both columns are `unique=True`).
    """
    if request.method == "POST":
        name   = request.POST.get("name", "").strip()
        prefix = request.POST.get("prefix", "").strip().upper()
        desc   = request.POST.get("description", "").strip()
        if not name or not prefix:
            messages.error(request, "Name and prefix are required.")
        elif len(prefix) > 5:
            messages.error(request, "Prefix must be 5 characters or fewer.")
        else:
            try:
                InvCategory.objects.create(
                    name=name, prefix=prefix, description=desc,
                    created_by=request.user,
                )
                
                # Log the category creation for audit purposes
                log_action(
                    request.user.id, request.user.username, "inventory.category.create",
                    target=f"category:{name}",
                    detail=f"Created category '{name}' with prefix '{prefix}'",
                    ip=getattr(request, "client_ip", None)
                )
                
                messages.success(request, f"Category '{name}' created.")
            except IntegrityError as e:
                messages.error(request, f"Error: {e}")
    return redirect("inv_categories")


@require_permission("inventory", "edit")
def category_edit(request, cat_id):
    """
    Update an existing category's name/prefix/description.
    NOTE: changing the prefix here does NOT rename any item IDs that were
    already generated under the old prefix — only items created after
    this change will use the new one. This mirrors the original Flask
    behavior; if that's ever a problem, it needs an explicit "re-ID all
    items in this category" migration, not a change here.
    """
    cat = get_object_or_404(InvCategory, pk=cat_id)
    if request.method == "POST":
        name   = request.POST.get("name", "").strip()
        prefix = request.POST.get("prefix", "").strip().upper()
        desc   = request.POST.get("description", "").strip()
        if not name or not prefix:
            messages.error(request, "Name and prefix are required.")
        else:
            try:
                old_name = cat.name
                cat.name        = name
                cat.prefix      = prefix
                cat.description = desc
                cat.save()
                
                # Log the category edit for audit purposes
                log_action(
                    request.user.id, request.user.username, "inventory.category.edit",
                    target=f"category:{cat_id}",
                    detail=f"Updated category from '{old_name}' to '{name}'",
                    ip=getattr(request, "client_ip", None)
                )
                
                messages.success(request, "Category updated.")
            except IntegrityError as e:
                messages.error(request, f"Error: {e}")
    return redirect("inv_categories")


@require_permission("inventory", "delete")
def category_delete(request, cat_id):
    """
    Delete a category. This will fail (raise ProtectedError, caught by the
    bare `except Exception` below) if any InvItem still references it,
    because InvItem.category uses on_delete=models.PROTECT. That's
    intentional — deleting a category out from under existing items would
    orphan them, so the user has to move/delete those items first.
    """
    cat = get_object_or_404(InvCategory, pk=cat_id)
    try:
        name = cat.name
        cat.delete()
        
        # Log the category deletion for audit purposes
        log_action(
            request.user.id, request.user.username, "inventory.category.delete",
            target=f"category:{cat_id}",
            detail=f"Deleted category '{name}'",
            ip=getattr(request, "client_ip", None)
        )
        
        messages.success(request, f"Category '{name}' deleted.")
    except Exception as e:
        messages.error(request, f"Cannot delete: {e}")
    return redirect("inv_categories")
