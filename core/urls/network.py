from django.urls import path
from core.views import network as v

urlpatterns = [
    path("",                            v.index,         name="network_index"),
    path("add/",                        v.add_node,      name="network_add"),
    path("<int:node_id>/edit/",         v.edit_node,     name="network_edit"),
    path("<int:node_id>/status/",       v.change_status, name="network_status"),
    path("<int:node_id>/delete/",       v.remove_node,   name="network_delete"),
    path("api/status/",                 v.api_status,    name="network_api_status"),
]
