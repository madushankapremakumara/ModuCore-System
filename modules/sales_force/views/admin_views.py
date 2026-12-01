"""
modules/sales_force/views/admin_views.py
Status management and bank accounts — admin-only views.
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Max

from core.decorators import require_permission
from core.audit import log_action
from core.pagination import paginate
from modules.sales_force.models import SfStatus, SfBankAccount, SfPayment, CURRENCY
from modules.sales_force.helpers import sf_unread


# ── Bank accounts ─────────────────────────────────────────────────────────────

@require_permission("sales_force", "admin")
def admin_banks(request):
    banks = SfBankAccount.objects.order_by("bank_name")
    return render(request, "modules/sales_force/admin_banks.html", {
        "banks":  paginate(request, banks),
        "unread": sf_unread(request.user.id),
        "sf_extra_actions": [
            {"url": "/m/sales_force/admin/statuses/", "label": "Manage Statuses", "icon": "sliders"},
            {"url": "/m/sales_force/customers/", "label": "Customers", "icon": "users"},
        ],
    })


@require_permission("sales_force", "admin")
def bank_add(request):
    if request.method == "POST":
        bank_name = request.POST.get("bank_name", "").strip()
        if not bank_name:
            messages.error(request, "Bank name is required.")
            return redirect("/m/sales_force/admin/banks/")
        SfBankAccount.objects.create(
            bank_name    = bank_name,
            account_name = request.POST.get("account_name", "").strip(),
            account_no   = request.POST.get("account_no", "").strip(),
            branch       = request.POST.get("branch", "").strip(),
            added_by     = request.user,
        )
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "sales_force.bank_added",
            target=f"bank:{bank_name}",
            detail=f"Added bank account '{bank_name}'",
            ip=request.META.get("REMOTE_ADDR"),
        )
        messages.success(request, f"Bank account '{bank_name}' added.")
    return redirect("/m/sales_force/admin/banks/")


@require_permission("sales_force", "admin")
def bank_toggle(request, bid):
    if request.method == "POST":
        bank = get_object_or_404(SfBankAccount, pk=bid)
        old_status = "active" if bank.is_active else "inactive"
        bank.is_active = not bank.is_active
        bank.save(update_fields=["is_active"])
        verb = "activated" if bank.is_active else "deactivated"
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "sales_force.bank_toggled",
            target=f"bank:{bank.bank_name}",
            detail=f"{verb.capitalize()} bank account '{bank.bank_name}' (was {old_status})",
            ip=request.META.get("REMOTE_ADDR"),
        )
        messages.success(request, f"Bank account {verb}.")
    return redirect("/m/sales_force/admin/banks/")


@require_permission("sales_force", "admin")
def bank_delete(request, bid):
    if request.method == "POST":
        bank = get_object_or_404(SfBankAccount, pk=bid)
        bank_name = bank.bank_name
        if SfPayment.objects.filter(bank_account=bank).exists():
            messages.error(request, "Cannot delete: this account is linked to existing payments.")
        else:
            # Log the action for audit trail before deletion
            log_action(
                request.user.id,
                request.user.username,
                "sales_force.bank_deleted",
                target=f"bank:{bank_name}",
                detail=f"Deleted bank account '{bank_name}'",
                ip=request.META.get("REMOTE_ADDR"),
            )
            bank.delete()
            messages.warning(request, "Bank account deleted.")
    return redirect("/m/sales_force/admin/banks/")


# ── Statuses ──────────────────────────────────────────────────────────────────

@require_permission("sales_force", "admin")
def admin_statuses(request):
    statuses = SfStatus.objects.order_by("order_index")
    return render(request, "modules/sales_force/admin_statuses.html", {
        "statuses": paginate(request, statuses),
        "sf_extra_actions": [
            {"url": "/m/sales_force/admin/banks/", "label": "Bank Accounts", "icon": "credit-card"},
        ],
    })


@require_permission("sales_force", "admin")
def status_add(request):
    if request.method == "POST":
        name  = request.POST.get("name", "").strip()
        color = request.POST.get("color", "#6c757d").strip()
        if not name:
            messages.error(request, "Status name is required.")
            return redirect("/m/sales_force/admin/statuses/")
        if SfStatus.objects.filter(name=name).exists():
            messages.error(request, f"'{name}' already exists.")
            return redirect("/m/sales_force/admin/statuses/")
        max_order = SfStatus.objects.aggregate(m=Max("order_index"))["m"] or 0
        SfStatus.objects.create(name=name, color=color, order_index=max_order + 1, is_system=False)
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "sales_force.status_added",
            target=f"status:{name}",
            detail=f"Added status '{name}' with color {color}",
            ip=request.META.get("REMOTE_ADDR"),
        )
        messages.success(request, f"Status '{name}' added.")
    return redirect("/m/sales_force/admin/statuses/")


@require_permission("sales_force", "admin")
def status_edit(request, sid):
    if request.method == "POST":
        st    = get_object_or_404(SfStatus, pk=sid)
        old_name = st.name
        name  = request.POST.get("name", "").strip()
        color = request.POST.get("color", "#6c757d").strip()
        if not name:
            messages.error(request, "Status name is required.")
            return redirect("/m/sales_force/admin/statuses/")
        if SfStatus.objects.filter(name=name).exclude(pk=sid).exists():
            messages.error(request, f"'{name}' already exists.")
            return redirect("/m/sales_force/admin/statuses/")
        st.name  = name
        st.color = color
        st.save(update_fields=["name", "color"])
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "sales_force.status_edited",
            target=f"status:{sid}",
            detail=f"Updated status '{old_name}' to '{name}' with color {color}",
            ip=request.META.get("REMOTE_ADDR"),
        )
        messages.success(request, f"Status updated to '{name}'.")
    return redirect("/m/sales_force/admin/statuses/")


@require_permission("sales_force", "admin")
def status_move(request, sid):
    if request.method == "POST":
        direction = request.POST.get("direction", "up")
        cur = get_object_or_404(SfStatus, pk=sid)
        if direction == "up":
            nb = SfStatus.objects.filter(order_index__lt=cur.order_index).order_by("-order_index").first()
        else:
            nb = SfStatus.objects.filter(order_index__gt=cur.order_index).order_by("order_index").first()
        if nb:
            cur.order_index, nb.order_index = nb.order_index, cur.order_index
            SfStatus.objects.bulk_update([cur, nb], ["order_index"])
    return redirect("/m/sales_force/admin/statuses/")


@require_permission("sales_force", "admin")
def status_delete(request, sid):
    if request.method == "POST":
        st = get_object_or_404(SfStatus, pk=sid)
        status_name = st.name
        if st.is_system:
            messages.error(request, "Built-in statuses cannot be deleted.")
        elif st.sales.exists():
            messages.error(request, "Cannot delete: status is in use.")
        else:
            # Log the action for audit trail before deletion
            log_action(
                request.user.id,
                request.user.username,
                "sales_force.status_deleted",
                target=f"status:{sid}",
                detail=f"Deleted status '{status_name}'",
                ip=request.META.get("REMOTE_ADDR"),
            )
            st.delete()
            messages.warning(request, "Status deleted.")
    return redirect("/m/sales_force/admin/statuses/")


# ── Invoice Settings ──────────────────────────────────────────────────────────

@require_permission("sales_force", "admin")
def invoice_settings(request):
    """View/edit invoice template company settings."""
    from modules.sales_force.models import SfInvoiceSettings
    
    settings = SfInvoiceSettings.get_settings()
    
    if request.method == "POST":
        settings.company_name    = request.POST.get("company_name", "").strip()
        settings.address         = request.POST.get("address", "").strip()
        settings.contact_number  = request.POST.get("contact_number", "").strip()
        settings.email           = request.POST.get("email", "").strip()
        settings.whatsapp_number = request.POST.get("whatsapp_number", "").strip()
        settings.website_url     = request.POST.get("website_url", "").strip()
        
        # Handle logo upload
        logo_file = request.FILES.get("logo")
        clear_logo = request.POST.get("clear_logo")
        
        if clear_logo:
            settings.logo.delete(save=False)
            settings.logo = None
        elif logo_file:
            settings.logo = logo_file
        
        settings.save(update_fields=[
            "company_name", "address", "contact_number", "email",
            "whatsapp_number", "website_url", "logo", "updated_at"
        ])
        
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "sales_force.invoice_settings_updated",
            target="invoice_settings",
            detail=f"Updated invoice settings (company: {settings.company_name or 'N/A'})",
            ip=request.META.get("REMOTE_ADDR"),
        )
        
        messages.success(request, "Invoice settings saved successfully.")
        return redirect("/m/sales_force/invoice-settings/")
    
    return render(request, "modules/sales_force/invoice_settings.html", {
        "settings": settings,
        "unread": sf_unread(request.user.id),
        "sf_extra_actions": [
            {"url": "/m/sales_force/admin/banks/", "label": "Bank Accounts", "icon": "credit-card"},
            {"url": "/m/sales_force/admin/statuses/", "label": "Manage Statuses", "icon": "sliders"},
        ],
    })
