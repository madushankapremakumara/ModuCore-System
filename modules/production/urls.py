from django.urls import path
from modules.production.views import main

app_name = "production"

urlpatterns = [
    # Main views
    path("", main.index, name="index"),
    path("pending/", main.pending, name="pending"),
    path("confirm/<int:sale_id>/", main.confirm_order, name="confirm_order"),
    path("order/<int:prod_order_id>/", main.view_order, name="view_order"),
    path("order/<int:prod_order_id>/edit/", main.edit_order, name="edit_order"),
    path("order/<int:prod_order_id>/update-status/", main.update_status, name="update_status"),
    path("order/<int:prod_order_id>/delete/", main.delete_order, name="delete_order"),
    # Production images
    path("order/<int:prod_order_id>/production_images/<str:filename>", main.serve_production_image, name="serve_production_image"),
    
    # Form configuration (admin only)
    path("configure-form/", main.configure_form, name="configure_form"),
    path("configure-form/add/", main.add_form_field, name="add_form_field"),
    path("configure-form/<int:field_id>/toggle/", main.toggle_form_field, name="toggle_form_field"),
    path("configure-form/<int:field_id>/delete/", main.delete_form_field, name="delete_form_field"),
    
    # API endpoints
    path("api/order/<int:prod_order_id>/progress/", main.get_progress, name="get_progress"),
]
