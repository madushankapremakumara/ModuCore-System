"""
modules/sales_force/views/invoices.py
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.utils import timezone

from core.decorators import require_permission
from core.audit import log_action
from core.pagination import paginate
from modules.sales_force.models import SfInvoice, SfAdditionalCharge, SfPayment, CURRENCY
from modules.sales_force.helpers import (
    is_manager, sf_unread, make_invoice,
    get_sale_unrestricted, notify,
)


@require_permission("sales_force", "view")
def invoices(request):
    user      = request.user
    q         = request.GET.get("q", "").strip()
    from_date = request.GET.get("from_date", "").strip()
    to_date   = request.GET.get("to_date", "").strip()
    status_f  = request.GET.get("status", "").strip()

    qs = (
        SfInvoice.objects
        .select_related("sale__customer", "requested_by", "approved_by")
        .order_by("-requested_at")
    )
    if not is_manager(user):
        qs = qs.filter(requested_by=user)
    if q:
        qs = qs.filter(
            invoice_no__icontains=q
        ) | SfInvoice.objects.filter(
            sale__sale_ref__icontains=q
        ) | SfInvoice.objects.filter(
            sale__name__icontains=q
        ) | SfInvoice.objects.filter(
            sale__customer__name__icontains=q
        ) | SfInvoice.objects.filter(
            requested_by__username__icontains=q
        )
        qs = qs.select_related("sale__customer", "requested_by", "approved_by").order_by("-requested_at")
    if from_date:
        qs = qs.filter(requested_at__date__gte=from_date)
    if to_date:
        qs = qs.filter(requested_at__date__lte=to_date)
    if status_f:
        qs = qs.filter(status=status_f)

    # Mark invoice notifications as read
    from modules.sales_force.models import SfNotification
    SfNotification.objects.filter(
        user=user, is_read=False, link__contains="/invoices"
    ).update(is_read=True)

    return render(request, "modules/sales_force/invoices.html", {
        "invoices":   paginate(request, qs),
        "is_manager": is_manager(user),
        "q":          q,
        "from_date":  from_date,
        "to_date":    to_date,
        "status_f":   status_f,
        "unread":     sf_unread(user.id),
        "subtitle_text": "All invoice requests" if is_manager(user) else "Your invoice requests",
    })


@require_permission("sales_force", "create")
def invoice_request(request, sale_id):
    if request.method != "POST":
        return redirect(f"/m/sales_force/sales/{sale_id}/")

    sale = get_sale_unrestricted(sale_id)
    if not sale:
        messages.error(request, "Sale not found.")
        return redirect("/m/sales_force/")

    invoice_type = request.POST.get("invoice_type", "final")
    if invoice_type not in ("final", "proforma"):
        invoice_type = "final"
    
    # Allow multiple invoices of the same type - they will all share the same invoice number
    
    try:
        deposit_pct = float(request.POST.get("deposit_pct", 50))
    except (ValueError, TypeError):
        deposit_pct = 50
    deposit_pct = max(1.0, min(100.0, deposit_pct))

    _, inv_no = make_invoice(
        sale, invoice_type, request.user, deposit_pct,
        invoice_url="/m/sales_force/invoices/",
    )
    label = f"Deposit ({deposit_pct:g}%) invoice" if invoice_type == "proforma" else "Invoice"
    messages.success(request, f"{label} {inv_no} requested — awaiting admin approval.")
    return redirect(f"/m/sales_force/sales/{sale_id}/")


@require_permission("sales_force", "view")
def invoice_view(request, inv_id):
    user = request.user
    inv  = get_object_or_404(SfInvoice, pk=inv_id)

    if not is_manager(user) and inv.requested_by_id != user.id:
        messages.error(request, "Access denied.")
        return redirect("/m/sales_force/invoices/")
    if not is_manager(user) and inv.status != "approved":
        messages.warning(request, "This invoice has not been approved yet.")
        return redirect("/m/sales_force/invoices/")

    sale    = get_sale_unrestricted(inv.sale_id)
    charges = SfAdditionalCharge.objects.filter(sale_id=inv.sale_id).order_by("id")
    payments= SfPayment.objects.filter(sale_id=inv.sale_id).order_by("payment_date")
    
    # Get invoice settings for company details
    from modules.sales_force.models import SfInvoiceSettings
    invoice_settings = SfInvoiceSettings.get_settings()

    subtotal = (sale.unit_price or 0) * (sale.quantity or 1) if sale else 0
    charges_total = sum(c.amount() for c in charges)
    discount_amount = 0
    if sale and sale.discount and sale.discount > 0:
        if sale.discount_type == "percent":
            discount_amount = subtotal * sale.discount / 100
        else:
            discount_amount = sale.discount

    return render(request, "modules/sales_force/invoice_print.html", {
        "invoice":  inv,
        "sale":     sale,
        "charges":  charges,
        "payments": payments,
        "currency": CURRENCY,
        "subtotal": subtotal,
        "charges_total": charges_total,
        "discount_amount": discount_amount,
        "invoice_settings": invoice_settings,
    })


@require_permission("sales_force", "admin")
def invoice_approve(request, inv_id):
    if request.method == "POST":
        inv = get_object_or_404(SfInvoice, pk=inv_id)
        inv.status      = "approved"
        inv.approved_by = request.user
        inv.approved_at = timezone.now()
        inv.save(update_fields=["status", "approved_by", "approved_at"])
        notify(
            inv.requested_by_id,
            f"✅ Invoice {inv.invoice_no} approved — you can now download it.",
            link=f"/m/sales_force/invoices/{inv_id}/view/",
        )
        # Also send with core notification system with proper verb
        try:
            from core.notifications import notify_user
            from core.models import User
            notify_user(
                User.objects.filter(pk=inv.requested_by_id).first(),
                f"✅ Invoice {inv.invoice_no} approved — you can now download it.",
                module="sales_force",
                verb="invoice.approved",
                link=f"/m/sales_force/invoices/{inv_id}/view/",
            )
        except Exception:
            pass
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "sales_force.invoice_approved",
            target=f"invoice:{inv.invoice_no}",
            detail=f"Approved invoice {inv.invoice_no} for sale {inv.sale_id}",
            ip=request.META.get("REMOTE_ADDR"),
        )
        messages.success(request, f"Invoice {inv.invoice_no} approved.")
    return redirect("/m/sales_force/invoices/")


@require_permission("sales_force", "admin")
def invoice_reject(request, inv_id):
    if request.method == "POST":
        inv    = get_object_or_404(SfInvoice, pk=inv_id)
        reason = request.POST.get("reason", "").strip()
        inv.status           = "rejected"
        inv.approved_by      = request.user
        inv.approved_at      = timezone.now()
        inv.rejection_reason = reason
        inv.save(update_fields=["status", "approved_by", "approved_at", "rejection_reason"])
        msg = f"❌ Invoice {inv.invoice_no} was rejected."
        if reason:
            msg += f" Reason: {reason}"
        notify(inv.requested_by_id, msg, link="/m/sales_force/invoices/")
        # Also send with core notification system with proper verb
        try:
            from core.notifications import notify_user
            from core.models import User
            notify_user(
                User.objects.filter(pk=inv.requested_by_id).first(),
                msg,
                module="sales_force",
                verb="invoice.rejected",
                link="/m/sales_force/invoices/",
            )
        except Exception:
            pass
        # Log the action for audit trail
        log_action(
            request.user.id,
            request.user.username,
            "sales_force.invoice_rejected",
            target=f"invoice:{inv.invoice_no}",
            detail=f"Rejected invoice {inv.invoice_no}. Reason: {reason or 'Not provided'}",
            ip=request.META.get("REMOTE_ADDR"),
        )
        messages.warning(request, f"Invoice {inv.invoice_no} rejected.")
    return redirect("/m/sales_force/invoices/")


@require_permission("sales_force", "admin")
def invoice_delete(request, inv_id):
    if request.method == "POST":
        inv = get_object_or_404(SfInvoice, pk=inv_id)
        inv_no  = inv.invoice_no
        sale_id = inv.sale_id
        return_to = request.POST.get("return_to", "")
        # Log the action for audit trail before deletion
        log_action(
            request.user.id,
            request.user.username,
            "sales_force.invoice_deleted",
            target=f"invoice:{inv_no}",
            detail=f"Deleted invoice {inv_no} for sale {sale_id}",
            ip=request.META.get("REMOTE_ADDR"),
        )
        inv.delete()
        messages.warning(request, f"Invoice {inv_no} permanently deleted.")
        if return_to == "sale":
            return redirect(f"/m/sales_force/sales/{sale_id}/")
    return redirect("/m/sales_force/invoices/")
