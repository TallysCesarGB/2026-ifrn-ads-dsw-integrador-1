"""Logs, métricas, prontidão e painel."""

import json
import logging
from datetime import timedelta

import pytest
import requests
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import connection
from django.urls import reverse
from django.utils import timezone
from prometheus_client import REGISTRY

from audit.chain import seal_pending
from audit.models import Action
from audit.models import AuditEvent
from audit.services import record
from films import services as tmdb
from observability import health
from observability import panel
from observability.logs import ContextFormatter
from observability.logs import JsonFormatter
from observability.middleware import RequestMetricsMiddleware
from posts.models import Post
from tests.test_production_settings import _load_production_settings

TOKEN = "segredo"  # noqa: S105


def _value(name, **labels):
    return REGISTRY.get_sample_value(name, labels) or 0


def _log_record(**extra):
    record = logging.makeLogRecord({"name": "x", "levelname": "INFO", "msg": "olá"})
    vars(record).update(extra)
    return record


class TestLogs:
    def test_json_line(self):
        data = json.loads(JsonFormatter().format(_log_record(status=200)))
        assert data["message"] == "olá"
        assert data["status"] == 200
        assert "request_id" not in data

    def test_request_object_is_left_out(self, rf):
        line = JsonFormatter().format(_log_record(request=rf.get("/?senha=1")))
        assert "senha" not in line

    def test_exception(self):
        exc = ValueError("ruim")
        info = (type(exc), exc, exc.__traceback__)
        line = JsonFormatter().format(_log_record(exc_info=info))
        assert "ValueError: ruim" in json.loads(line)["exception"]

    def test_text_format_outside_a_request(self):
        formatter = ContextFormatter("[%(request_id)s] %(message)s")
        assert formatter.format(_log_record()) == "[-] olá"

    @pytest.mark.django_db
    def test_access_line_has_the_response_request_id(self, auth_client, user):
        lines = []

        class _Handler(logging.Handler):
            def emit(self, record):
                lines.append(self.format(record))

        handler = _Handler()
        handler.setFormatter(JsonFormatter())
        logger = logging.getLogger("cineclub.access")
        logger.addHandler(handler)
        try:
            response = auth_client.get(reverse("posts:feed"))
        finally:
            logger.removeHandler(handler)
        [line] = map(json.loads, lines)
        assert line["request_id"] == response["X-Request-ID"]
        assert line["user_id"] == user.pk
        assert line["db_queries"] > 0

    @pytest.mark.django_db
    def test_reset_token_never_reaches_the_log(self, client, caplog):
        with caplog.at_level("INFO", logger="cineclub.access"):
            client.get("/accounts/conta/redefinir/MQ/token-secreto/")
        assert "redefinir/<uidb64>/<token>" in caplog.text
        assert "token-secreto" not in caplog.text

    @pytest.mark.django_db
    def test_slow_request_is_a_warning(self, client, settings, caplog):
        settings.SLOW_REQUEST_MS = 0
        client.get(reverse("accounts:login"))
        [line] = [r for r in caplog.records if r.name == "cineclub.access"]
        assert line.levelno == logging.WARNING

    def test_production_logs_json(self):
        assert _load_production_settings()["log_formatter"].endswith("JsonFormatter")


@pytest.mark.django_db
class TestMetrics:
    def test_hidden_without_a_token(self, client):
        assert client.get("/metrics").status_code == 404

    def test_requires_the_right_token(self, client, settings):
        settings.METRICS_TOKEN = TOKEN
        wrong = client.get("/metrics", headers={"authorization": "Bearer errado"})
        assert wrong.status_code == 404
        # Host do container, fora do ALLOWED_HOSTS.
        response = client.get(
            "/metrics",
            headers={"authorization": f"Bearer {TOKEN}", "host": "django:5000"},
        )
        assert response.status_code == 200
        assert b"cineclub_http_requests_total" in response.content

    def test_multiprocess_files(self, settings, client, monkeypatch, tmp_path):
        monkeypatch.setenv("PROMETHEUS_MULTIPROC_DIR", str(tmp_path))
        settings.DEBUG = True
        assert client.get("/metrics").status_code == 200

    def test_request_uses_the_route_pattern(self, auth_client, post):
        labels = {"method": "GET", "route": "posts/<int:post_id>/", "status": "200"}
        name = "cineclub_http_requests_total"
        before = _value(name, **labels)
        auth_client.get(reverse("posts:detail", args=[post.pk]))
        assert _value(name, **labels) == before + 1

    def test_unknown_paths_and_methods_share_one_series(self, client):
        labels = {"method": "OTHER", "route": "unmatched", "status": "404"}
        name = "cineclub_http_requests_total"
        before = _value(name, **labels)
        client.generic("INVENTADO", "/nada/1/")
        client.generic("OUTRO", "/nada/2/")
        assert _value(name, **labels) == before + 2

    def test_unhandled_exception_counts_as_500(self, rf):
        labels = {"method": "GET", "route": "unmatched", "status": "500"}
        name = "cineclub_http_requests_total"
        before = _value(name, **labels)

        def _broken(request):
            raise RuntimeError

        with pytest.raises(RuntimeError):
            RequestMetricsMiddleware(_broken)(rf.get("/"))
        assert _value(name, **labels) == before + 1

    def test_static_files_are_not_measured(self, client, caplog):
        with caplog.at_level("INFO", logger="cineclub.access"):
            client.get("/static/nada.css")
        assert not [r for r in caplog.records if r.name == "cineclub.access"]

    def test_audit_events_are_counted(self):
        labels = {"action": "auth.login", "outcome": "success"}
        name = "cineclub_audit_events_total"
        before = _value(name, **labels)
        record(Action.LOGIN)
        seal_pending()
        assert _value(name, **labels) == before + 1

    def test_tmdb_failure_is_measured_and_remembered(self, mocker):
        name = "cineclub_tmdb_request_duration_seconds_count"
        before = _value(name, outcome="error")
        mocker.patch.object(tmdb._session, "get", side_effect=requests.Timeout)  # noqa: SLF001
        with pytest.raises(tmdb.TMDBError):
            tmdb._tmdb_get("/movie/1")  # noqa: SLF001
        assert _value(name, outcome="error") == before + 1
        assert cache.get(tmdb.TMDB_FAILURE_KEY)["reason"] == "Timeout"


@pytest.mark.django_db
class TestReadiness:
    def test_ready(self, client):
        response = client.get("/readyz/", headers={"host": "django:5000"})
        assert response.status_code == 200
        assert response.json() == {
            "status": "ok",
            "checks": {"database": "ok", "cache": "ok", "realtime": "ok"},
        }

    def test_cache_that_swallows_errors_is_not_ready(self, client, mocker):
        mocker.patch.object(health.cache, "get", return_value=None)
        response = client.get("/readyz/")
        assert response.status_code == 503
        assert response.json()["checks"]["cache"] == "fail"


@pytest.mark.django_db
class TestPanel:
    @pytest.fixture
    def staff_client(self, client, user):
        user.is_staff = True
        user.save()
        user.user_permissions.add(Permission.objects.get(codename="view_auditevent"))
        client.force_login(user)
        return client

    def test_requires_the_permission(self, client, user):
        url = reverse("monitoring")
        assert client.get(url).status_code == 302
        user.is_staff = True
        user.save()
        client.force_login(user)
        assert client.get(url).status_code == 403

    def test_shows_the_numbers(self, staff_client, user):
        Post.objects.create(user=user, tmdb_id=1, title="X")
        AuditEvent.objects.create(action=Action.LOGIN_FAILED, ip="203.0.113.9")
        AuditEvent.objects.create(
            action=Action.ACCESS_DENIED,
            details={"route": "posts/<int:post_id>/"},
        )
        cache.set(tmdb.TMDB_FAILURE_KEY, {"at": timezone.now(), "reason": "503"})
        response = staff_client.get(reverse("monitoring"), {"dias": "30"})
        html = response.content.decode()
        assert "203.0.113.9" in html
        assert "posts/&lt;int:post_id&gt;/" in html
        totals = {c.title: c.total for c in response.context["activity"]["charts"]}
        assert totals["Falhas de login"] == 1
        assert totals["Publicações"] == 1
        assert response.context["system"]["pending_migrations"] == 0
        # A CSP proíbe estilo embutido.
        assert "style=" not in html.split('class="col-12 monitoring"')[1]

    def test_ignores_an_invalid_period(self):
        assert panel.parse_period("9999") == 7
        assert panel.parse_period(None) == 7

    def test_integrity_check(self, staff_client):
        record(Action.LOGIN)
        seal_pending()
        url = reverse("monitoring")
        response = staff_client.post(url, follow=True)
        assert "Trilha íntegra" in response.content.decode()
        with connection.cursor() as cursor:
            cursor.execute(
                "ALTER TABLE audit_auditevent DISABLE TRIGGER audit_event_append_only",
            )
        AuditEvent.objects.filter(sequence=1).update(actor_label="x")
        response = staff_client.post(url, follow=True)
        assert "Conteúdo alterado no evento 1" in response.content.decode()

    @pytest.mark.parametrize("period", panel.PERIODS)
    def test_bars_fit_the_chart(self, period):
        today = timezone.localdate()
        days = [today - timedelta(days=n) for n in range(period)]
        chart = panel.build_chart("x", {days[0]: 1000, days[1]: 1}, days)
        assert chart.bars[0].height == panel.CHART_HEIGHT
        assert chart.bars[1].height == 2
        assert chart.bars[2].height == 0
        last = chart.bars[-1]
        assert last.x + last.width <= panel.CHART_WIDTH
