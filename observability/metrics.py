"""Métricas no formato do Prometheus.

Seguem os quatro sinais do livro de SRE do Google: tráfego, erros, latência e
saturação, mais o que é próprio do CineClub (TMDB, tempo real e auditoria).

Rótulos têm poucos valores possíveis, nunca id, usuário ou caminho completo:
cada combinação vira uma série guardada na memória do Prometheus.
"""

import os

from prometheus_client import CONTENT_TYPE_LATEST
from prometheus_client import REGISTRY
from prometheus_client import CollectorRegistry
from prometheus_client import Counter
from prometheus_client import Gauge
from prometheus_client import Histogram
from prometheus_client import generate_latest
from prometheus_client import multiprocess
from prometheus_client import values

if "PROMETHEUS_WORKER_SLOT" in os.environ:  # pragma: no cover -- só no Gunicorn
    # Os arquivos de métricas levam o número do posto do worker, e não o pid
    # (config/gunicorn_conf.py): o Gunicorn recicla os workers, e cada pid novo
    # deixaria mais um arquivo para ler a cada coleta. Precisa vir antes da
    # primeira métrica.
    values.ValueClass = values.MultiProcessValue(
        lambda: os.environ["PROMETHEUS_WORKER_SLOT"],
    )

HTTP_REQUESTS = Counter(
    "cineclub_http_requests_total",
    "Requisições atendidas.",
    ["method", "route", "status"],
)
HTTP_DURATION = Histogram(
    "cineclub_http_request_duration_seconds",
    "Tempo de resposta.",
    ["method", "route"],
    buckets=(0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
HTTP_IN_PROGRESS = Gauge(
    "cineclub_http_requests_in_progress",
    "Requisições sendo atendidas agora.",
    multiprocess_mode="livesum",
)
HTTP_DB_QUERIES = Histogram(
    "cineclub_http_request_db_queries",
    "Consultas ao banco por requisição.",
    ["route"],
    buckets=(1, 5, 10, 20, 50, 100),
)
TMDB_DURATION = Histogram(
    "cineclub_tmdb_request_duration_seconds",
    "Tempo de resposta da TMDB, por resultado.",
    ["outcome"],
    buckets=(0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
TMDB_CACHE = Counter(
    "cineclub_tmdb_cache_total",
    "Consultas ao cache da TMDB.",
    ["result"],
)
WEBSOCKET_CONNECTIONS = Gauge(
    "cineclub_websocket_connections",
    "Conexões WebSocket abertas.",
    multiprocess_mode="livesum",
)
REALTIME_FAILURES = Counter(
    "cineclub_realtime_publish_failures_total",
    "Eventos em tempo real que o Redis não recebeu.",
)
AUDIT_EVENTS = Counter(
    "cineclub_audit_events_total",
    "Eventos de auditoria gravados.",
    ["action", "outcome"],
)
EMAILS = Counter(
    "cineclub_emails_total",
    "E-mails da conta (ativação e senha), por resultado do envio.",
    ["kind", "outcome"],
)


def render() -> tuple[bytes, str]:
    """Texto da coleta. Com vários processos (Gunicorn, Uvicorn), soma os de
    todos, não só os de quem respondeu."""
    registry = REGISTRY
    if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)
    return generate_latest(registry), CONTENT_TYPE_LATEST
