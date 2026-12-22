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
accesslog = "-"
errorlog = "-"
