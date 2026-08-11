from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="reports_index"),
    path("sales-force/", views.sales_force_report, name="reports_sales_force"),
    path("production/", views.production_report, name="reports_production"),
    path("social-leads/", views.social_leads_report, name="reports_social_leads"),
    path("inventory/", views.inventory_report, name="reports_inventory"),
]
