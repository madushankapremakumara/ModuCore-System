"""
modules/sales_force/views/payments.py
"""
from django.shortcuts import redirect, get_object_or_404
from django.contrib import messages

from core.decorators import require_permission
from core.audit import log_action
from modules.sales_force.models import SfPayment, SfStatus, CURRENCY
from modules.sales_force.helpers import get_sale_with_amounts


@require_permission("sales_force", "edit")
def payment_add(request, sale_id):
    if request.method != "POST":
        return redirect(f"/m/sales_force/sales/{sale_id}/")

    sale = get_sale_with_amounts(sale_id, request.user)
    if not sale:
        messages.error(request, "Sale not found.")
        return redirect("/m/sales_force/")

    try:
        amount = float(request.POST.get("amount", "0"))
        if amount <= 0:
            raise ValueError
    except ValueError:
        messages.error(request, "Enter a valid amount greater than zero.")
        return redirect(f"/m/sales_force/sales/{sale_id}/")

    pdate = request.POST.get("payment_date", "").strip()
    if not pdate:
        messages.error(request, "Payment date is required.")
        return redirect(f"/m/sales_force/sales/{sale_id}/")

    method = request.POST.get("payment_method", "cash")
    if method not in ("cash", "bank_transfer", "cheque"):
        method = "cash"

    bank_account_id = request.POST.get("bank_account_id") or None
    cheque_no       = request.POST.get("cheque_no", "").strip()
    reference       = request.POST.get("reference", "").strip()
    notes_val       = request.POST.get("notes", "").strip()

    if method == "bank_transfer" and not bank_account_id:
        messages.error(request, "Please select a bank account for bank transfer.")
        return redirect(f"/m/sales_force/sales/{sale_id}/")
    if method == "cheque" and not cheque_no:
        messages.error(request, "Cheque number is required.")
        return redirect(f"/m/sales_force/sales/{sale_id}/")

    payment = SfPayment.objects.create(
        sale_id        = sale_id,
        amount         = amount,
        payment_date   = pdate,
        payment_method = method,
        bank_account_id= bank_account_id,
        cheque_no      = cheque_no,
        reference      = reference,
        notes          = notes_val,
        recorded_by    = request.user,
    )

    log_action(
        user=request.user,
        action="sales_force.payment.created",
        target=f"Payment #{payment.id}",
        detail=f"Payment of {CURRENCY} {amount:,.2f} ({method}) recorded for Sale #{sale_id}",
        ip_address=request.META.get("REMOTE_ADDR"),
    )

    # Refresh paid amount and auto-set "Fully Paid" status
    updated = get_sale_with_amounts(sale_id, request.user)
    if updated and updated.balance <= 0:
        fp = SfStatus.objects.filter(name="Fully Paid").first()
        if fp:
            updated.status = fp
            updated.save(update_fields=["status"])
        messages.success(request,
            f"Payment of {CURRENCY} {amount:,.2f} recorded. Sale is now Fully Paid! 🎉")
    else:
        labels = {"cash": "Cash", "bank_transfer": "Bank Transfer", "cheque": "Cheque"}
        messages.success(request,
            f"Payment of {CURRENCY} {amount:,.2f} ({labels.get(method, method)}) recorded.")

    return redirect(f"/m/sales_force/sales/{sale_id}/")


@require_permission("sales_force", "delete")
def payment_delete(request, sale_id, pid):
    if request.method == "POST":
        sale = get_sale_with_amounts(sale_id, request.user)
        if not sale:
            messages.error(request, "Sale not found.")
            return redirect("/m/sales_force/")
        
        # Get the payment before deletion to check if it affects Fully Paid status
        payment = SfPayment.objects.filter(pk=pid, sale_id=sale_id).first()
        if payment:
            payment.delete()
            
            # Refresh sale amounts after payment deletion
            updated = get_sale_with_amounts(sale_id, request.user)
            if updated and updated.balance > 0 and updated.status and updated.status.name == "Fully Paid":
                # Remove "Fully Paid" status since there's now a balance
                pending_status = SfStatus.objects.filter(name="Pending").first()
                if pending_status:
                    updated.status = pending_status
                    updated.save(update_fields=["status"])
            
            log_action(
                user=request.user,
                action="sales_force.payment.deleted",
                target=f"Payment #{pid}",
                detail=f"Payment #{pid} removed from Sale #{sale_id}",
                ip_address=request.META.get("REMOTE_ADDR"),
            )
            messages.warning(request, "Payment removed.")
        else:
            messages.error(request, "Payment not found.")
    return redirect(f"/m/sales_force/sales/{sale_id}/")


@require_permission("sales_force", "edit")
def note_add(request, sale_id):
    if request.method == "POST":
        sale = get_sale_with_amounts(sale_id, request.user)
        if not sale:
            messages.error(request, "Sale not found.")
            return redirect("/m/sales_force/")
        note_text = request.POST.get("note", "").strip()
        if not note_text:
            messages.error(request, "Note cannot be empty.")
        else:
            from modules.sales_force.models import SfSaleNote
            note = SfSaleNote.objects.create(sale=sale, note=note_text, created_by=request.user)
            log_action(
                user=request.user,
                action="sales_force.note.created",
                target=f"Note #{note.id}",
                detail=f"Note added to Sale #{sale_id}",
                ip_address=request.META.get("REMOTE_ADDR"),
            )
            messages.success(request, "Note added.")
    return redirect(f"/m/sales_force/sales/{sale_id}/")
