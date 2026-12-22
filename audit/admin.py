import csv

from django.contrib import admin
from django.http import HttpResponse
from django.utils import timezone

from .access import is_superadmin
from .models import Action
from .models import AuditEvent
from .services import record

EXPORT_FIELDS = (
    "sequence",
    "created_at",
    "action",
    "outcome",
    "channel",
    "actor_id",
    "actor_label",
    "subject_id",
    "target_type",
    "target_id",
    "target_label",
    "request_id",
    "ip",
    "user_agent",
    "details",
    "hash",
)
# Uma célula que começa assim é executada como fórmula pelo Excel; o
# User-Agent, por exemplo, é texto livre de quem faz a requisição.
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_cell(value) -> str:
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith(FORMULA_PREFIXES) else text


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    """Consulta à trilha: só leitura e só para o superadmin."""

    list_display = (
        "created_at",
        "action",
        "outcome",
        "channel",
        "actor_label",
        "target_type",
        "target_label",
        "ip",
        "short_request_id",
    )
    list_filter = ("outcome", "channel", "action", "created_at", "target_type")
    search_fields = (
        "=request_id",
        "=ip",
        "actor_label",
        "target_label",
        "=target_id",
    )
    search_help_text = "Autor, alvo, IP ou id da requisição (X-Request-ID)."
    date_hierarchy = "created_at"
    list_per_page = 50
    show_full_result_count = False
    actions = ("export_csv",)

    @admin.display(description="requisição")
    def short_request_id(self, obj):
        return obj.request_id[:8]

    def has_module_permission(self, request):
        return is_superadmin(request.user)

    def has_view_permission(self, request, obj=None):
        return is_superadmin(request.user)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="Exportar selecionados (CSV)", permissions=["view"])
    def export_csv(self, request, queryset):
        rows = list(queryset.order_by("id").values_list(*EXPORT_FIELDS))
        # Exportar tira os dados do sistema: também precisa deixar rastro.
        record(Action.AUDIT_EXPORTED, details={"total": len(rows)})
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        stamp = timezone.localtime().strftime("%Y%m%d-%H%M")
        response["Content-Disposition"] = (
            f'attachment; filename="auditoria-{stamp}.csv"'
        )
        writer = csv.writer(response)
        writer.writerow(EXPORT_FIELDS)
        writer.writerows([csv_cell(value) for value in row] for row in rows)
        return response
