"""Configuração do Gunicorn em produção (#150).

Com 1 worker síncrono, uma requisição lenta (ex.: TMDB demorando) travava o
site inteiro. Os valores mudam por variável de ambiente.
"""

import multiprocessing
import os

bind = "0.0.0.0:5000"
# Padrão da documentação do Gunicorn: 2 x CPUs + 1.
workers = int(os.getenv("WEB_CONCURRENCY", str(multiprocessing.cpu_count() * 2 + 1)))
# Mata o worker preso depois desse tempo (a TMDB tem timeout de 8 s no total).
timeout = int(os.getenv("GUNICORN_TIMEOUT", "30"))
graceful_timeout = 30
keepalive = 5
# Recicla os workers de tempos em tempos (evita vazamento de memória).
max_requests = 1000
max_requests_jitter = 100
# O acesso é registrado pela aplicação (observability.middleware), com o padrão
# da rota: o caminho completo levaria o token de recuperação de senha ao log.
accesslog = None
errorlog = "-"


# Métricas: cada worker ocupa um "posto" (0, 1, 2...), que o substituto herda
# junto com os arquivos dele (observability/metrics.py).
_slots: dict[int, int] = {}


def pre_fork(server, worker):
    used = set(_slots.values())
    slot = next(n for n in range(len(used) + 1) if n not in used)
    _slots[worker.age] = slot
    worker.metrics_slot = slot


def post_fork(server, worker):
    os.environ["PROMETHEUS_WORKER_SLOT"] = str(worker.metrics_slot)


def child_exit(server, worker):
    from prometheus_client import multiprocess  # noqa: PLC0415

    slot = _slots.pop(worker.age, None)
    if slot is not None:
        multiprocess.mark_process_dead(slot)
