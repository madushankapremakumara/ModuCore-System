"""
modules/sales_force/views/sales.py
Sales pipeline CRUD views.
"""
import os
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Sum, Q
from django.utils import timezone

from core.decorators import require_permission, login_required
from core.audit import log_action
from core.pagination import paginate
from modules.sales_force.models import SfSale, SfStatus, SfCustomer, SfAdditionalCharge, CURRENCY
from modules.sales_force.helpers import (
    is_manager, access_filter, get_sale_with_amounts,
    get_sale_unrestricted, generate_ref, sf_unread,
    parse_charges, calc_total, save_prod_image, make_invoice,
    PROD_IMG_FOLDER,
)


@require_permission("sales_force", "view")
def index(request):
    user          = request.user
    status_filter = request.GET.get("status", "").strip()
    search        = request.GET.get("q", "").strip()

    qs = (
        SfSale.objects
        .select_related("status", "customer", "assigned_to")
        .annotate(paid=Sum("payments__amount"))
        .filter(**access_filter(user))
        .exclude(status__name="Finished")
        .order_by("-created_at")
    )
    if status_filter:
        qs = qs.filter(status_id=status_filter)
    if search:
        qs = qs.filter(
            Q(name__icontains=search) |
            Q(sale_ref__icontains=search) |
            Q(customer__name__icontains=search) |
            Q(customer__company__icontains=search)
        )

    sales = []
    for s in qs:
        s.paid_amount = s.paid or 0.0
        s.balance     = s.total_amount - s.paid_amount
        sales.append(s)

    statuses = SfStatus.objects.order_by("order_index")
    stats = {
        "count":   len(sales),
        "amount":  sum(s.total_amount for s in sales),
        "paid":    sum(s.paid_amount  for s in sales),
        "balance": sum(s.balance      for s in sales),
    }

    return render(request, "modules/sales_force/index.html", {
        "sales":         paginate(request, sales),
        "statuses":      statuses,
        "status_filter": status_filter,
        "search":        search,
        "is_manager":    is_manager(user),
        "currency":      CURRENCY,
        "stats":         stats,
        "unread":        sf_unread(user.id),
        "subtitle_text": "All agents' sales" if is_manager(user) else "Your sales",
        "sf_extra_actions": [
            {"url": "/m/sales_force/admin/statuses/", "label": "Statuses", "icon": "sliders"},
            {"url": "/m/sales_force/admin/banks/", "label": "Bank Details", "icon": "bank"},
        ] if is_manager(user) else [
            {"url": "/m/sales_force/admin/banks/", "label": "Bank Details", "icon": "bank"},
        ],
    })


@require_permission("sales_force", "view")
def finished_sales(request):
    user   = request.user
    search = request.GET.get("q", "").strip()

    qs = (
        SfSale.objects
        .select_related("status", "customer", "assigned_to")
        .annotate(paid=Sum("payments__amount"))
        .filter(**access_filter(user), status__name="Finished")
        .order_by("-updated_at")
    )
    if search:
        qs = qs.filter(
            Q(name__icontains=search) |
            Q(sale_ref__icontains=search) |
            Q(customer__name__icontains=search)
        )

    page_obj = paginate(request, qs)
    for s in page_obj:
        s.paid_amount = s.paid or 0.0
        s.balance     = s.total_amount - s.paid_amount

    return render(request, "modules/sales_force/finished_sales.html", {
        "sales":      page_obj,
        "search":     search,
        "is_manager": is_manager(user),
        "currency":   CURRENCY,
        "unread":     sf_unread(user.id),
        "subtitle_text": "Completed orders",
    })


@require_permission("sales_force", "view")
def sale_detail(request, sale_id):
    user = request.user
    sale = get_sale_with_amounts(sale_id, user)
    if not sale:
        messages.error(request, "Sale not found or access denied.")
        return redirect("/m/sales_force/")

    from modules.sales_force.models import SfPayment, SfSaleNote, SfInvoice, SfBankAccount

    payments      = SfPayment.objects.filter(sale=sale).select_related("recorded_by", "bank_account").order_by("-payment_date", "-id")
    notes         = SfSaleNote.objects.filter(sale=sale).select_related("created_by").order_by("-created_at")
    charges       = SfAdditionalCharge.objects.filter(sale=sale).order_by("id")
    statuses      = SfStatus.objects.order_by("order_index")
    sale_invoices = SfInvoice.objects.filter(sale=sale).select_related("requested_by", "approved_by").order_by("-id")
    bank_accounts = SfBankAccount.objects.filter(is_active=True).order_by("bank_name")

    return render(request, "modules/sales_force/sale_detail.html", {
        "sale":          sale,
        "payments":      payments,
        "notes":         notes,
        "charges":       charges,
        "statuses":      statuses,
        "sale_invoices": sale_invoices,
        "bank_accounts": bank_accounts,
        "currency":      CURRENCY,
        "is_manager":    is_manager(user),
        "today":         timezone.now().strftime("%Y-%m-%d"),
        "unread":        sf_unread(user.id),
    })


@require_permission("sales_force", "create")
def sale_add(request):
    user     = request.user
    statuses = SfStatus.objects.order_by("order_index")

    if request.method == "POST":
        name        = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        item_type   = request.POST.get("item_type", "").strip()
        customer_id = request.POST.get("customer_id") or None
        status_id   = request.POST.get("status_id")   or None
        prod_no     = request.POST.get("production_module_no", "").strip()

        errors = []
        if not name:        errors.append("Sale name is required.")
        if not customer_id: errors.append("Please select a customer.")

        unit_price, quantity, discount, discount_type, _, base_total, calc_errors = calc_total(request.POST)
        errors += calc_errors
        charge_rows, charges_total = parse_charges(request.POST)
        grand_total = round(base_total + charges_total, 2)

        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, "modules/sales_force/sale_form.html", {
                "form": request.POST, "statuses": statuses,
                "currency": CURRENCY, "action": "add", "existing_charges": [],
            })

        sale = SfSale.objects.create(
            name=name, description=description,
            total_amount=grand_total, status_id=status_id, customer_id=customer_id,
            item_type=item_type or "",
            unit_price=unit_price, quantity=quantity,
            discount=discount, discount_type=discount_type,
            production_module_no=prod_no or "",
            assigned_to=user, created_by=user,
        )
        sale.sale_ref = generate_ref(sale.pk)
        save_fields = ["sale_ref"]

        # Production image
        img_file = request.FILES.get("production_image")
        if img_file:
            img_name = save_prod_image(img_file, prod_no, sale.pk)
            if img_name:
                sale.production_image = img_name
                save_fields.append("production_image")

        sale.save(update_fields=save_fields)

        # Additional charges
        SfAdditionalCharge.objects.bulk_create([
            SfAdditionalCharge(sale=sale, description=d, unit_price=p, quantity=q)
            for d, p, q, _ in charge_rows
        ])

        messages.success(request, f"Sale {sale.sale_ref} created.")

        # Log the sale creation for audit purposes
        log_action(
            request.user.id, request.user.username, "sale.create",
            target=f"sale:{sale.id}",
            detail=f"Created sale {sale.sale_ref} for customer '{sale.customer.name if sale.customer else 'Unknown'}'",
            ip=getattr(request, "client_ip", None)
        )

        # Send notification for sale assigned (even if self-assigned)
        try:
            from core.notifications import notify_user
            notify_user(
                sale.assigned_to,
                f"📦 New sale {sale.sale_ref} assigned to you",
                module="sales_force",
                verb="sale.assigned",
                link=f"/m/sales_force/sales/{sale.pk}/",
            )
        except Exception:
            pass

        # Auto-request deposit invoice
        if request.POST.get("auto_deposit_invoice"):
            try:
                dep_pct = float(request.POST.get("deposit_pct", 50))
            except (ValueError, TypeError):
                dep_pct = 50
            dep_pct = max(1.0, min(100.0, dep_pct))
            _, inv_no = make_invoice(
                sale, "proforma", user, dep_pct,
                invoice_url="/m/sales_force/invoices/"
            )
            messages.info(request, f"Deposit invoice {inv_no} ({dep_pct:g}%) requested — awaiting admin approval.")

        return redirect(f"/m/sales_force/sales/{sale.pk}/")

    # Preselect customer from query param
    preselect_customer = None
    cid = request.GET.get("customer_id")
    if cid:
        c = SfCustomer.objects.filter(pk=cid).first()
        if c:
            preselect_customer = {
                "id": c.pk, "name": c.name,
                "phone": c.phone, "company": c.company,
            }

    return render(request, "modules/sales_force/sale_form.html", {
        "form": {}, "statuses": statuses, "currency": CURRENCY,
        "action": "add", "existing_charges": [],
        "preselect_customer": preselect_customer,
    })


@require_permission("sales_force", "edit")
def sale_edit(request, sale_id):
    user = request.user
    sale = get_sale_with_amounts(sale_id, user)
    if not sale:
        messages.error(request, "Sale not found or access denied.")
        return redirect("/m/sales_force/")

    statuses        = SfStatus.objects.order_by("order_index")
    existing_charges = SfAdditionalCharge.objects.filter(sale=sale).order_by("id")

    if request.method == "POST":
        name        = request.POST.get("name", "").strip()
        customer_id = request.POST.get("customer_id") or None
        status_id   = request.POST.get("status_id")   or None
        item_type   = request.POST.get("item_type", "").strip()
        prod_no     = request.POST.get("production_module_no", "").strip()
        description = request.POST.get("description", "").strip()

        errors = []
        if not name:        errors.append("Sale name is required.")
        if not customer_id: errors.append("Please select a customer.")

        unit_price, quantity, discount, discount_type, _, base_total, calc_errors = calc_total(request.POST)
        errors += calc_errors
        charge_rows, charges_total = parse_charges(request.POST)
        grand_total = round(base_total + charges_total, 2)

        if errors:
            for e in errors:
                messages.error(request, e)
            return render(request, "modules/sales_force/sale_form.html", {
                "form": request.POST, "sale": sale, "statuses": statuses,
                "currency": CURRENCY, "action": "edit",
                "existing_charges": existing_charges,
            })

        # Handle image
        img_file = request.FILES.get("production_image")
        if img_file:
            new_img = save_prod_image(img_file, prod_no or str(sale_id), sale_id)
            if new_img:
                sale.production_image = new_img

        sale.name                 = name
        sale.description          = description
        sale.total_amount         = grand_total
        sale.status_id            = status_id
        sale.customer_id          = customer_id
        sale.item_type            = item_type
        sale.unit_price           = unit_price
        sale.quantity             = quantity
        sale.discount             = discount
        sale.discount_type        = discount_type
        sale.production_module_no = prod_no
        sale.save()

        # Rebuild charges
        SfAdditionalCharge.objects.filter(sale=sale).delete()
        SfAdditionalCharge.objects.bulk_create([
            SfAdditionalCharge(sale=sale, description=d, unit_price=p, quantity=q)
            for d, p, q, _ in charge_rows
        ])

        messages.success(request, "Sale updated.")
        
        # Log the sale edit for audit purposes
        log_action(
            request.user.id, request.user.username, "sale.edit",
            target=f"sale:{sale_id}",
            detail=f"Updated sale {sale.sale_ref}",
            ip=getattr(request, "client_ip", None)
        )
        return redirect(f"/m/sales_force/sales/{sale_id}/")

    # Build form dict from model instance for template compatibility
    form_data = {
        "name":                 sale.name,
        "description":          sale.description,
        "item_type":            sale.item_type,
        "unit_price":           sale.unit_price,
        "quantity":             sale.quantity,
        "discount":             sale.discount,
        "discount_type":        sale.discount_type,
        "production_module_no": sale.production_module_no,
        "production_image":     sale.production_image,
        "status_id":            sale.status_id,
        "customer_id":          sale.customer_id,
        "customer_name":        sale.customer.name if sale.customer else "",
        "customer_company":     sale.customer.company if sale.customer else "",
        "customer_phone":       sale.customer.phone if sale.customer else "",
        "total_amount":         sale.total_amount,
        "id":                   sale.pk,
    }

    return render(request, "modules/sales_force/sale_form.html", {
        "form": form_data, "sale": sale, "statuses": statuses,
        "currency": CURRENCY, "action": "edit",
        "existing_charges": existing_charges,
    })


@require_permission("sales_force", "edit")
def sale_status_update(request, sale_id):
    if request.method == "POST":
        sale = get_sale_with_amounts(sale_id, request.user)
        if not sale:
            messages.error(request, "Sale not found.")
            return redirect("/m/sales_force/")
        
        old_status_id = sale.status_id
        sale.status_id = request.POST.get("status_id") or None
        sale.save(update_fields=["status_id", "updated_at"])
        
        # Log the status update for audit purposes
        log_action(
            request.user.id, request.user.username, "sale.status_update",
            target=f"sale:{sale_id}",
            detail=f"Updated status of sale {sale.sale_ref} from {old_status_id} to {sale.status_id}",
            ip=getattr(request, "client_ip", None)
        )
        
        messages.success(request, "Status updated.")
    return redirect(f"/m/sales_force/sales/{sale_id}/")


@require_permission("sales_force", "view")
def production_image(request, filename):
    """Serve production images from the static/production_images/ folder."""
    import mimetypes
    from django.http import FileResponse, Http404
    from django.conf import settings

    img_path = os.path.join(settings.BASE_DIR, PROD_IMG_FOLDER, filename)
    if not os.path.exists(img_path):
        raise Http404("Image not found.")
    mime_type, _ = mimetypes.guess_type(img_path)
    return FileResponse(open(img_path, "rb"), content_type=mime_type or "image/jpeg")
