"""
modules/production/views/config.py
Form configuration views (admin only).
"""
import json
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages

from core.decorators import require_permission
from modules.production.models import ProdFormField
from modules.production.helpers import is_admin, get_form_fields


@require_permission("production", "admin")
def configure_form(request):
    """Configure customizable form fields (admin only)."""
    fields = get_form_fields()
    return render(request, "modules/production/configure_form.html", {"fields": fields})


@require_permission("production", "admin")
def add_form_field(request):
    """Add a new form field."""
    if request.method == "POST":
        field_name = request.POST.get("field_name", "").strip().lower().replace(" ", "_")
        field_label = request.POST.get("field_label", "").strip()
        field_type = request.POST.get("field_type", "text")
        is_required = bool(request.POST.get("is_required"))
        sort_order = int(request.POST.get("sort_order", 0))
        options = request.POST.get("options", "").strip() or None
        
        if not field_name or not field_label:
            messages.error(request, "Field name and label are required.")
            return redirect("production:configure_form")
        
        try:
            ProdFormField.objects.create(
                field_name=field_name,
                field_label=field_label,
                field_type=field_type,
                options=options,
                is_required=is_required,
                sort_order=sort_order
            )
            messages.success(request, "Form field added successfully!")
        except Exception as e:
            messages.error(request, f"Error adding field: {str(e)}")
        
        return redirect("production:configure_form")
    
    return redirect("production:configure_form")


@require_permission("production", "admin")
def toggle_form_field(request, field_id):
    """Toggle form field active/inactive."""
    field = get_object_or_404(ProdFormField, pk=field_id)
    field.is_active = not field.is_active
    field.save()
    messages.success(request, "Field status updated.")
    return redirect("production:configure_form")
