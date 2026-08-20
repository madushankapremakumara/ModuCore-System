from django.urls import path
from core.views.dashboard import index

urlpatterns = [
    path("", index, name="dashboard_index"),
]
