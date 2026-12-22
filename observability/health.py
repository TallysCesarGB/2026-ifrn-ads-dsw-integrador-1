"""Estado de cada dependência, para o `/readyz/` e o painel."""

import logging
import time
import uuid
from dataclasses import dataclass

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.cache import cache
from django.db import connection

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool
    duration_ms: int


def _database():
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")


def _cache():
    # Vai e volta: em produção o cache engole as próprias exceções
    # (IGNORE_EXCEPTIONS) e um `set` sozinho pareceria ter funcionado.
    key, value = "readyz", uuid.uuid4().hex
    cache.set(f"{key}:{value}", value, timeout=10)
    if cache.get(f"{key}:{value}") != value:
        raise ConnectionError("o cache não devolveu o valor gravado")


def _realtime():
    layer = get_channel_layer()
    async_to_sync(layer.group_send)("readyz", {"type": "readyz.ping"})


CHECKS = {"database": _database, "cache": _cache, "realtime": _realtime}


def run_checks() -> list[Check]:
    results = []
    for name, check in CHECKS.items():
        started = time.perf_counter()
        ok = True
        try:
            check()
        except Exception:
            ok = False
            logger.exception("Dependência indisponível: %s", name)
        elapsed = round((time.perf_counter() - started) * 1000)
        results.append(Check(name, ok, elapsed))
    return results
