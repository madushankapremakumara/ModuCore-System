from django.urls import path
from core.views.auth import login_view, logout_view, change_password

urlpatterns = [
    path("login/",           login_view,       name="auth_login"),
    path("logout/",          logout_view,      name="auth_logout"),
    path("change-password/", change_password,  name="auth_change_password"),
]
