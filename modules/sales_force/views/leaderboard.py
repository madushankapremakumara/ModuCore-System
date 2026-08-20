"""
modules/sales_force/views/leaderboard.py
"""
import json
from django.shortcuts import render, redirect
from django.contrib import messages
from django.db.models import Sum, Count
from django.utils import timezone

from core.decorators import require_permission
from core.audit import log_action
from core.models import User
from modules.sales_force.models import SfLeaderboardMember, SfSale, CURRENCY
from modules.sales_force.helpers import is_lb_admin, sf_unread


@require_permission("sales_force", "view")
def leaderboard(request):
    user      = request.user
    now       = timezone.now()
    sel_year  = request.GET.get("year",  str(now.year))
    sel_month = request.GET.get("month", f"{now.month:02d}")
    pers_year = request.GET.get("py",    str(now.year))
    years     = list(range(now.year - 3, now.year + 1))
    month_str = f"{sel_year}-{int(sel_month):02d}"

    # Leaderboard members with monthly totals
    members_raw = (
        SfLeaderboardMember.objects
        .select_related("user")
        .order_by("user__username")
    )

    member_list = []
    for m in members_raw:
        agg = SfSale.objects.filter(
            assigned_to=m.user,
            created_at__year=sel_year,
            created_at__month=int(sel_month),
        ).aggregate(
            total_qty=Sum("quantity"),
            total_orders=Count("id"),
        )
        member_list.append({
            "id":           m.user_id,
            "username":     m.user.username,
            "total_qty":    float(agg["total_qty"] or 0),
            "total_orders": agg["total_orders"] or 0,
        })
    member_list.sort(key=lambda x: x["total_qty"], reverse=True)

    lb_labels = json.dumps([m["username"]       for m in member_list])
    lb_qty    = json.dumps([m["total_qty"]       for m in member_list])
    lb_orders = json.dumps([m["total_orders"]    for m in member_list])

    # Personal: monthly totals for logged-in user
    pers_qty    = [0.0] * 12
    pers_orders = [0]   * 12
    for row in (
        SfSale.objects
        .filter(assigned_to=user, created_at__year=pers_year)
        .values("created_at__month")
        .annotate(total_qty=Sum("quantity"), total_orders=Count("id"))
    ):
        idx = row["created_at__month"] - 1
        pers_qty[idx]    = float(row["total_qty"]    or 0)
        pers_orders[idx] = int(row["total_orders"] or 0)

    # Available users to add (admin only)
    existing_ids     = SfLeaderboardMember.objects.values_list("user_id", flat=True)
    available_users  = User.objects.exclude(pk__in=existing_ids).order_by("username") \
                        if is_lb_admin(user) else []

    return render(request, "modules/sales_force/leaderboard.html", {
        "members":       member_list,
        "lb_labels":     lb_labels,
        "lb_qty":        lb_qty,
        "lb_orders":     lb_orders,
        "pers_qty":      json.dumps(pers_qty),
        "pers_orders":   json.dumps(pers_orders),
        "sel_year":      sel_year,
        "sel_month":     sel_month,
        "pers_year":     pers_year,
        "years":         years,
        "month_str":     month_str,
        "is_lb_admin":   is_lb_admin(user),
        "available_users": available_users,
        "currency":      CURRENCY,
        "is_manager":    is_lb_admin(user),
        "subtitle_text": "Monthly units sold per executive",
    })


@require_permission("sales_force", "admin")
def leaderboard_member_add(request):
    if request.method == "POST":
        user_id = request.POST.get("user_id", "").strip()
        if not user_id:
            messages.error(request, "Please select a user.")
            return redirect("/m/sales_force/leaderboard/")
        if SfLeaderboardMember.objects.filter(user_id=user_id).exists():
            messages.warning(request, "That user is already on the leaderboard.")
            return redirect("/m/sales_force/leaderboard/")
        member = SfLeaderboardMember.objects.create(user_id=user_id, added_by=request.user)
        log_action(
            user=request.user,
            action="sales_force.leaderboard_member.added",
            target=f"Leaderboard Member #{member.id}",
            detail=f"User #{user_id} added to leaderboard",
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        messages.success(request, "Executive added to leaderboard.")
    return redirect("/m/sales_force/leaderboard/")


@require_permission("sales_force", "admin")
def leaderboard_member_remove(request, uid):
    if request.method == "POST":
        SfLeaderboardMember.objects.filter(user_id=uid).delete()
        log_action(
            user=request.user,
            action="sales_force.leaderboard_member.removed",
            target=f"Leaderboard Member User #{uid}",
            detail=f"User #{uid} removed from leaderboard",
            ip_address=request.META.get("REMOTE_ADDR"),
        )
        messages.warning(request, "Executive removed from leaderboard.")
    return redirect("/m/sales_force/leaderboard/")
