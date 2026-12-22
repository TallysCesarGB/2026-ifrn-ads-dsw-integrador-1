"""Números do painel, tirados do banco e da trilha de auditoria."""

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.models import Count
from django.db.models import Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from audit.models import Action
from audit.models import AuditEvent
from films.services import TMDB_FAILURE_KEY
from forum.models import ForumMessage
from posts.models import Comment
from posts.models import Post

from .health import run_checks

PERIODS = (7, 30, 90)
TOP = 5
SENSITIVE_ACTIONS = (
    Action.PERMISSION_CHANGED,
    Action.ACCOUNT_DELETED,
    Action.AUDIT_EXPORTED,
    Action.AUDIT_PURGED,
)
REFUSALS = (Action.ACCESS_DENIED, Action.LIMIT_EXCEEDED)

# Área de desenho de cada gráfico, em unidades do SVG.
CHART_WIDTH = 360
CHART_HEIGHT = 80
MAX_BAR_WIDTH = 24
BAR_GAP = 2


@dataclass(frozen=True)
class Bar:
    day: object
    value: int
    x: int
    width: int
    height: int

    @property
    def y(self):
        return CHART_HEIGHT - self.height


@dataclass(frozen=True)
class Chart:
    title: str
    total: int
    peak: int
    bars: list[Bar]


def parse_period(value) -> int:
    return int(value) if value in {str(p) for p in PERIODS} else PERIODS[0]


def _per_day(queryset, field="created_at") -> dict:
    rows = (
        queryset.annotate(day=TruncDate(field))
        .order_by()
        .values("day")
        .annotate(total=Count("pk"))
    )
    return {row["day"]: row["total"] for row in rows}


def build_chart(title, totals, days) -> Chart:
    """Um gráfico por medida, cada um com a própria escala: falhas de login
    sumiriam ao lado dos logins se dividissem o mesmo eixo."""
    values = [totals.get(day, 0) for day in days]
    peak = max(values, default=0)
    slot = CHART_WIDTH / len(days)
    width = max(1, min(MAX_BAR_WIDTH, int(slot) - BAR_GAP))
    bars = [
        Bar(
            day=day,
            value=value,
            x=int(i * slot + (slot - width) / 2),
            width=width,
            # Um valor pequeno ainda aparece; zero não desenha nada.
            height=max(2, round(CHART_HEIGHT * value / peak)) if value else 0,
        )
        for i, (day, value) in enumerate(zip(days, values, strict=True))
    ]
    return Chart(title=title, total=sum(values), peak=peak, bars=bars)


def activity(period: int) -> dict:
    today = timezone.localdate()
    days = [today - timedelta(days=n) for n in range(period - 1, -1, -1)]
    since = timezone.localtime().replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    ) - timedelta(days=period - 1)
    events = AuditEvent.objects.filter(created_at__gte=since)
    failures = events.filter(action=Action.LOGIN_FAILED)
    content: dict = {}
    for model in (Post, Comment, ForumMessage):
        per_day = _per_day(model._default_manager.filter(created_at__gte=since))  # noqa: SLF001
        for day, total in per_day.items():
            content[day] = content.get(day, 0) + total
    users = get_user_model().objects
    return {
        "days": days,
        "active_users": users.filter(last_login__gte=since).count(),
        "charts": [
            build_chart(title, totals, days)
            for title, totals in (
                ("Logins", _per_day(events.filter(action=Action.LOGIN))),
                ("Falhas de login", _per_day(failures)),
                (
                    "Acessos recusados",
                    _per_day(events.filter(action__in=REFUSALS)),
                ),
                (
                    "Contas novas",
                    _per_day(users.filter(date_joined__gte=since), "date_joined"),
                ),
                ("Publicações", content),
            )
        ],
        "failure_sources": failures.exclude(ip=None)
        .order_by()
        .values("ip")
        .annotate(
            total=Count("pk"),
            accounts=Count("subject_id", distinct=True),
            unknown=Count("pk", filter=Q(subject_id=None)),
        )
        .order_by("-total")[:TOP],
        "refused_routes": events.filter(action__in=REFUSALS)
        .order_by()
        .values("details__route", "action")
        .annotate(total=Count("pk"))
        .order_by("-total")[:TOP],
        "sensitive": events.filter(action__in=SENSITIVE_ACTIONS)[:TOP],
    }


def system() -> dict:
    executor = MigrationExecutor(connection)
    targets = executor.loader.graph.leaf_nodes()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_database_size(current_database())")
        [database_size] = cursor.fetchone()
    sealed = AuditEvent.objects.filter(sequence__isnull=False)
    return {
        "checks": run_checks(),
        "tmdb_configured": bool(
            settings.TMDB_READ_ACCESS_TOKEN or settings.TMDB_API_KEY,
        ),
        "tmdb_failure": cache.get(TMDB_FAILURE_KEY),
        # Sem SMTP o código de ativação só aparece no log: ninguém se cadastra.
        "email_host": settings.EMAIL_HOST
        if settings.EMAIL_BACKEND.endswith("smtp.EmailBackend")
        else "",
        "pending_migrations": len(executor.migration_plan(targets)),
        "database_size": database_size,
        "audit_head": sealed.order_by("-sequence").first(),
        "audit_pending": AuditEvent.objects.filter(sequence__isnull=True).count(),
        "audit_oldest": AuditEvent.objects.order_by("created_at").first(),
    }
