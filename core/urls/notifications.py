from django.urls import path
from core.views import notifications as v

urlpatterns = [
    path("feed/",                    v.feed,          name="notifications_feed"),
    path("<int:notification_id>/read/",  v.mark_one_read, name="notifications_mark_read"),
    path("read-all/",                v.mark_all,      name="notifications_mark_all"),
    path("<int:notification_id>/go/",    v.go,            name="notifications_go"),
    path("",                         v.notifications_page, name="notifications_page"),
]
