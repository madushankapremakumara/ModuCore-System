from django.urls import path
from modules.sales_force.views import (
    sales, customers, payments, invoices, leaderboard, admin_views
)

urlpatterns = [
    # ── Pipeline ──────────────────────────────────────────────────────────────
    path("",                                        sales.index,               name="sf_index"),
    path("finished/",                               sales.finished_sales,      name="sf_finished"),
    path("production-image/<path:filename>",        sales.production_image,    name="sf_prod_image"),

    # ── Sales CRUD ────────────────────────────────────────────────────────────
    path("sales/add/",                              sales.sale_add,            name="sf_sale_add"),
    path("sales/<int:sale_id>/",                    sales.sale_detail,         name="sf_sale_detail"),
    path("sales/<int:sale_id>/edit/",               sales.sale_edit,           name="sf_sale_edit"),
    path("sales/<int:sale_id>/status/",             sales.sale_status_update,  name="sf_sale_status"),

    # ── Payments & notes ──────────────────────────────────────────────────────
    path("sales/<int:sale_id>/payment/add/",            payments.payment_add,    name="sf_payment_add"),
    path("sales/<int:sale_id>/payment/<int:pid>/delete/",payments.payment_delete,name="sf_payment_delete"),
    path("sales/<int:sale_id>/note/add/",               payments.note_add,       name="sf_note_add"),

    # ── Customers ─────────────────────────────────────────────────────────────
    path("customers/",                              customers.customers,       name="sf_customers"),
    path("customers/search/",                       customers.customer_search, name="sf_customer_search"),
    path("customers/add/",                          customers.customer_add,    name="sf_customer_add"),
    path("customers/<int:cid>/edit/",               customers.customer_edit,   name="sf_customer_edit"),

    # ── Invoices ──────────────────────────────────────────────────────────────
    path("invoices/",                               invoices.invoices,         name="sf_invoices"),
    path("sales/<int:sale_id>/invoice/request/",   invoices.invoice_request,  name="sf_invoice_request"),
    path("invoices/<int:inv_id>/view/",             invoices.invoice_view,     name="sf_invoice_view"),
    path("invoices/<int:inv_id>/approve/",          invoices.invoice_approve,  name="sf_invoice_approve"),
    path("invoices/<int:inv_id>/reject/",           invoices.invoice_reject,   name="sf_invoice_reject"),
    path("invoices/<int:inv_id>/delete/",           invoices.invoice_delete,   name="sf_invoice_delete"),
    
    # ── Invoice Settings ──────────────────────────────────────────────────────
    path("invoice-settings/",                       admin_views.invoice_settings, name="sf_invoice_settings"),

    # ── Leaderboard ───────────────────────────────────────────────────────────
    path("leaderboard/",                            leaderboard.leaderboard,          name="sf_leaderboard"),
    path("leaderboard/members/add/",                leaderboard.leaderboard_member_add,    name="sf_lb_add"),
    path("leaderboard/members/<int:uid>/remove/",   leaderboard.leaderboard_member_remove, name="sf_lb_remove"),

    # ── Admin ─────────────────────────────────────────────────────────────────
    path("admin/banks/",                            admin_views.admin_banks,   name="sf_admin_banks"),
    path("admin/banks/add/",                        admin_views.bank_add,      name="sf_bank_add"),
    path("admin/banks/<int:bid>/toggle/",           admin_views.bank_toggle,   name="sf_bank_toggle"),
    path("admin/banks/<int:bid>/delete/",           admin_views.bank_delete,   name="sf_bank_delete"),
    path("admin/statuses/",                         admin_views.admin_statuses,name="sf_admin_statuses"),
    path("admin/statuses/add/",                     admin_views.status_add,    name="sf_status_add"),
    path("admin/statuses/<int:sid>/edit/",          admin_views.status_edit,   name="sf_status_edit"),
    path("admin/statuses/<int:sid>/move/",          admin_views.status_move,   name="sf_status_move"),
    path("admin/statuses/<int:sid>/delete/",        admin_views.status_delete, name="sf_status_delete"),
]
