from django.shortcuts import render
from core.decorators import require_permission

@require_permission("reports", "view")
def index(request):
    return render(request, "modules/reports/index.html")
