from django.urls import path
from modules.inventory.views import (
    dashboard, categories, items, checkouts, transactions,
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
    path("items/<int:item_id>/delete/",         items.item_delete,         name="inv_item_delete"),

    # ── Checkouts ─────────────────────────────────────────────────────────────
    path("checkouts/",                          checkouts.checkouts,       name="inv_checkouts"),
    path("checkouts/new/",                      checkouts.checkout_new,    name="inv_checkout_new"),
    path("checkouts/<int:co_id>/return/",       checkouts.checkout_return, name="inv_checkout_return"),

    # ── Transactions ──────────────────────────────────────────────────────────
    path("transactions/",                       transactions.transactions,     name="inv_transactions"),
    path("transactions/add/",                   transactions.transaction_add,  name="inv_transaction_add")
    ,
    
]
