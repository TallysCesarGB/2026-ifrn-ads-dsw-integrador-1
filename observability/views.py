from django.contrib import admin
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from audit.chain import verify_chain

from . import panel

PERMISSION = "audit.view_auditevent"


@admin.site.admin_view
@require_http_methods(["GET", "POST"])
def monitoring(request):
    """Painel de monitoramento, dentro do admin. O POST confere a cadeia da
    auditoria: lê a trilha inteira, então não roda a cada visita."""
    if not request.user.has_perm(PERMISSION):
        raise PermissionDenied
    if request.method == "POST":
        report = verify_chain()
        if report.ok:
            messages.success(
                request,
                f"Trilha íntegra: {report.checked} eventos conferidos.",
            )
        else:
            messages.error(
                request,
                f"A trilha tem {len(report.problems)} problema(s). "
                f"Primeiro: {report.problems[0]}",
            )
        return redirect("monitoring")
    period = panel.parse_period(request.GET.get("dias"))
    context = {
        **admin.site.each_context(request),
        "title": "Monitoramento",
        "period": period,
        "periods": panel.PERIODS,
        "chart_width": panel.CHART_WIDTH,
        "chart_height": panel.CHART_HEIGHT,
        "activity": panel.activity(period),
        "system": panel.system(),
    }
    return render(request, "observability/panel.html", context)
