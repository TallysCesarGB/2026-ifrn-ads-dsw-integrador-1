"""Endpoints de monitoramento e medição de cada requisição."""

import hmac
import logging
import time

from django.conf import settings
from django.db import connection
from django.http import HttpResponse
from django.http import HttpResponseNotFound
from django.http import JsonResponse
from django.utils.functional import SimpleLazyObject

from audit.middleware import route_of

from . import metrics
from .health import run_checks

logger = logging.getLogger("cineclub.access")

READY_PATH = "/readyz/"
METRICS_PATH = "/metrics"
KNOWN_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}


class MonitoringEndpointsMiddleware:
    """`/readyz/` e `/metrics`. Um middleware, como o `/healthz/`: quem
    consulta usa o nome do container, que não está no `ALLOWED_HOSTS`.

    `/healthz/` diz se o container está vivo (o Docker reinicia se não);
    `/readyz/` diz se tudo de que o site depende responde. Separados porque
    reiniciar o Django não conserta um Redis fora do ar."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == READY_PATH:
            checks = run_checks()
            ready = all(check.ok for check in checks)
            return JsonResponse(
                {
                    "status": "ok" if ready else "unavailable",
                    "checks": {c.name: "ok" if c.ok else "fail" for c in checks},
                },
                status=200 if ready else 503,
            )
        if request.path == METRICS_PATH:
            return _metrics(request)
        return self.get_response(request)


def _metrics(request):
    """Sem token configurado, o endereço não existe (só abre com DEBUG)."""
    token = settings.METRICS_TOKEN
    sent = request.headers.get("Authorization", "")
    allowed = (
        hmac.compare_digest(sent.encode(), f"Bearer {token}".encode())
        if token
        else settings.DEBUG
    )
    if not allowed:
        return HttpResponseNotFound()
    body, content_type = metrics.render()
    return HttpResponse(body, content_type=content_type)


class _QueryStats:
    """Conta as consultas ao banco e o tempo gasto nelas."""

    def __init__(self):
        self.count = 0
        self.seconds = 0.0

    def __call__(self, execute, sql, params, many, context):
        started = time.perf_counter()
        try:
            return execute(sql, params, many, context)
        finally:
            self.count += 1
            self.seconds += time.perf_counter() - started


class RequestMetricsMiddleware:
    """Mede a requisição e escreve uma linha de acesso.

    Substitui o log de acesso do Gunicorn, que traz o caminho completo, com o
    token do link de recuperação de senha. Aqui vai só o padrão da rota."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.startswith(settings.STATIC_URL):
            return self.get_response(request)
        stats = _QueryStats()
        started = time.perf_counter()
        with (
            metrics.HTTP_IN_PROGRESS.track_inprogress(),
            connection.execute_wrapper(stats),
        ):
            try:
                response = self.get_response(request)
            except Exception:
                # Até a página de erro falhou: o Gunicorn responde 500, e essa
                # é a última requisição que poderia faltar nas métricas.
                _report(request, 500, time.perf_counter() - started, stats)
                raise
        elapsed = time.perf_counter() - started
        _report(request, response.status_code, elapsed, stats)
        return response


def _report(request, status, seconds, stats):
    # Método inventado ou rota inexistente não criam séries novas.
    method = request.method if request.method in KNOWN_METHODS else "OTHER"
    route = route_of(request) or "unmatched"
    metrics.HTTP_REQUESTS.labels(method, route, status).inc()
    metrics.HTTP_DURATION.labels(method, route).observe(seconds)
    metrics.HTTP_DB_QUERIES.labels(route).observe(stats.count)
    duration_ms = round(seconds * 1000)
    slow = duration_ms >= settings.SLOW_REQUEST_MS
    logger.log(
        logging.WARNING if slow else logging.INFO,
        "%s /%s %s %sms",
        method,
        route,
        status,
        duration_ms,
        extra={
            "method": method,
            "route": route,
            "status": status,
            "duration_ms": duration_ms,
            "db_queries": stats.count,
            "db_ms": round(stats.seconds * 1000),
            "user_id": _loaded_user_id(request),
            "slow": slow,
        },
    )


def _loaded_user_id(request):
    """Só se a view já carregou o usuário: o log não deve consultar o banco."""
    user = getattr(request, "_cached_user", None)
    if user is None:
        user = getattr(request, "user", None)
        if isinstance(user, SimpleLazyObject):
            return None
    return getattr(user, "pk", None)
