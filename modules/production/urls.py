"""
modules/production/urls.py
URL configuration for the Production module.
"""
from django.urls import path
from modules.production.views import (
    index, pending, confirm_order, view_order, edit_order,
    update_status, configure_form, add_form_field, toggle_form_field, get_progress
)

app_name = "production"

urlpatterns = [
    # Dashboard / List
    path("", index, name="index"),
    
    # Pending orders
    path("pending/", pending, name="pending"),
    path("confirm/<int:sale_id>/", confirm_order, name="confirm_order"),
    
    # View/Edit single order
    path("order/<int:prod_order_id>/", view_order, name="view_order"),
    path("order/<int:prod_order_id>/edit/", edit_order, name="edit_order"),
    path("order/<int:prod_order_id>/update-status/", update_status, name="update_status"),
    
    # Form field configuration (admin only)
    path("configure-form/", configure_form, name="configure_form"),
    path("configure-form/add/", add_form_field, name="add_form_field"),
    path("configure-form/<int:field_id>/toggle/", toggle_form_field, name="toggle_form_field"),
    
    # API endpoints
    path("api/order/<int:prod_order_id>/progress/", get_progress, name="get_progress"),
]
