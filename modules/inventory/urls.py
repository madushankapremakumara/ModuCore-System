"""
modules/inventory/urls.py

URL routes for the Inventory module. This file is included by the project's
dynamic module loader (see moducore/urls.py) under the prefix "/m/inventory/",
so e.g. "checkouts/new/" below is actually reachable at
"/m/inventory/checkouts/new/".

Naming convention: every route name is prefixed "inv_" (e.g. "inv_items")
so it can't collide with URL names from other modules (sales_force uses
"sf_", inter_com uses "ic_", etc.) — this lets templates do
{% url 'inv_item_detail' item.id %} unambiguously anywhere in the project.
"""
from django.urls import path
from modules.inventory.views import (
    dashboard, categories, items, checkouts, transactions, location_history,
)

urlpatterns = [
    # ── Dashboard ─────────────────────────────────────────────────────────────
    path("",                                    dashboard.index,            name="inv_index"),

    # ── Categories ────────────────────────────────────────────────────────────
    path("categories/",                         categories.categories,      name="inv_categories"),
    path("categories/add/",                     categories.category_add,   name="inv_category_add"),
    path("categories/<int:cat_id>/edit/",       categories.category_edit,  name="inv_category_edit"),
    path("categories/<int:cat_id>/delete/",     categories.category_delete,name="inv_category_delete"),

    # ── Items ─────────────────────────────────────────────────────────────────
    path("items/",                              items.items,               name="inv_items"),
    path("items/add/",                          items.item_add,            name="inv_item_add"),
    path("items/<int:item_id>/",                items.item_detail,         name="inv_item_detail"),
    path("items/<int:item_id>/edit/",           items.item_edit,           name="inv_item_edit"),
    path("items/<int:item_id>/change-location/", items.item_change_location, name="inv_item_change_location"),
    path("locations/create/",                    items.location_create,     name="inv_location_create"),
    path("items/<int:item_id>/delete/",         items.item_delete,         name="inv_item_delete"),

    # ── Checkouts (portable items only — see InvCheckout in models.py) ──────────
    path("checkouts/",                          checkouts.checkouts,       name="inv_checkouts"),
    path("checkouts/new/",                      checkouts.checkout_new,    name="inv_checkout_new"),
    path("checkouts/<int:co_id>/return/",       checkouts.checkout_return, name="inv_checkout_return"),

    # ── Transactions (consumable stock movements — see InvTransaction) ──────────
    path("transactions/",                       transactions.transactions,     name="inv_transactions"),
    path("transactions/add/",                   transactions.transaction_add,  name="inv_transaction_add"),

    # ── Location History (see LocationHistory in models.py) ─────────────────────
    path("location-history/",                          location_history.index,  name="inv_location_history"),
    path("location-history/add/",                       location_history.add,    name="inv_location_history_add"),
    path("location-history/<int:history_id>/edit/",     location_history.edit,   name="inv_location_history_edit"),
    path("location-history/<int:history_id>/delete/",   location_history.delete, name="inv_location_history_delete"),
    path("location-history/<int:history_id>/detail/",   location_history.detail, name="inv_location_history_detail"),
]
