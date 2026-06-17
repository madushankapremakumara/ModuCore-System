# Production module views
from .main import (
    index, pending, confirm_order, view_order, edit_order,
    update_status, configure_form, add_form_field, toggle_form_field, get_progress
)

__all__ = [
    'index',
    'pending',
    'confirm_order',
    'view_order',
    'edit_order',
    'update_status',
    'configure_form',
    'add_form_field',
    'toggle_form_field',
    'get_progress',
]

