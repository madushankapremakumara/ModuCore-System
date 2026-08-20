"""
modules/sales_force/views/customers.py
"""
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Count, Q
from django.http import JsonResponse

from core.decorators import require_permission
from core.audit import log_action
from core.pagination import paginate
from modules.sales_force.models import SfCustomer, CURRENCY


@require_permission("sales_force", "view")
def customers(request):
    search = request.GET.get("q", "").strip()
    qs = (
        SfCustomer.objects
        .select_related("created_by")
        .annotate(sale_count=Count("sales"))
        .order_by("name")
    )
    if search:
        qs = qs.filter(
            Q(name__icontains=search)    |
            Q(phone__icontains=search)   |
            Q(email__icontains=search)   |
            Q(company__icontains=search)
        )
    return render(request, "modules/sales_force/customers.html", {
        "customers": paginate(request, qs),
        "search":    search,
    })


@require_permission("sales_force", "view")
def customer_search(request):
    q = request.GET.get("q", "").strip()
    if len(q) < 1:
        return JsonResponse([], safe=False)
    qs = SfCustomer.objects.filter(
        Q(name__icontains=q) | Q(phone__icontains=q) |
        Q(email__icontains=q) | Q(company__icontains=q)
    ).values("id", "name", "phone", "email", "company")[:10]
    return JsonResponse(list(qs), safe=False)


@require_permission("sales_force", "create")
def customer_add(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            messages.error(request, "Customer name is required.")
            return render(request, "modules/sales_force/customer_form.html",
                          {"form": request.POST, "action": "add"})
        SfCustomer.objects.create(
            name=name,
            phone=request.POST.get("phone", "").strip(),
            email=request.POST.get("email", "").strip(),
            company=request.POST.get("company", "").strip(),
            address=request.POST.get("address", "").strip(),
            notes=request.POST.get("notes", "").strip(),
            created_by=request.user,
        )
        messages.success(request, f"Customer '{name}' added.")
        
        # Log the customer creation for audit purposes
        log_action(
            request.user.id, request.user.username, "customer.create",
            target=f"customer:{name}",
            detail=f"Created customer '{name}'",
            ip=getattr(request, "client_ip", None)
        )
        
        next_url = request.GET.get("next") or "/m/sales_force/customers/"
        return redirect(next_url)
    return render(request, "modules/sales_force/customer_form.html",
                  {"form": {}, "action": "add"})


@require_permission("sales_force", "edit")
def customer_edit(request, cid):
    customer = get_object_or_404(SfCustomer, pk=cid)
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            messages.error(request, "Customer name is required.")
            return render(request, "modules/sales_force/customer_form.html",
                          {"form": request.POST, "customer": customer, "action": "edit"})
        customer.name    = name
        customer.phone   = request.POST.get("phone", "").strip()
        customer.email   = request.POST.get("email", "").strip()
        customer.company = request.POST.get("company", "").strip()
        customer.address = request.POST.get("address", "").strip()
        customer.notes   = request.POST.get("notes", "").strip()
        customer.save()
        messages.success(request, f"Customer '{name}' updated.")
        
        # Log the customer edit for audit purposes
        log_action(
            request.user.id, request.user.username, "customer.edit",
            target=f"customer:{cid}",
            detail=f"Updated customer '{name}'",
            ip=getattr(request, "client_ip", None)
        )
        return redirect("/m/sales_force/customers/")
    return render(request, "modules/sales_force/customer_form.html", {
        "form":     {
            "name":    customer.name,    "phone":   customer.phone,
            "email":   customer.email,   "company": customer.company,
            "address": customer.address, "notes":   customer.notes,
        },
        "customer": customer,
        "action":   "edit",
    })
