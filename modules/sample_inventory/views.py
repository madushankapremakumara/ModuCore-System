from django.shortcuts import render
from core.decorators import require_permission


@require_permission("sample_inventory", "view")
def index(request):
    return render(request, "modules/sample_inventory/index.html")
