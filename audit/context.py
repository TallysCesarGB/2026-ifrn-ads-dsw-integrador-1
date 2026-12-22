"""Contexto da requisição atual: o fio que liga log, auditoria e resposta.

Cada requisição ganha um `request_id` (32 dígitos hexadecimais, o formato do
trace-id do W3C Trace Context), devolvido em `X-Request-ID`. O valor é sempre
gerado aqui: aceitar o do cliente deixaria qualquer um forjar ou repetir ids
e embaralhar uma investigação.

Fica num `ContextVar`, e não numa variável de thread, para valer também no
serviço ASGI. Fora de uma requisição (comandos, shell) não há contexto.
"""

import ipaddress
import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from dataclasses import field
from typing import TYPE_CHECKING
from typing import Any

from django.conf import settings
from rest_framework.throttling import BaseThrottle

if TYPE_CHECKING:
    from django.http import HttpRequest


@dataclass
class RequestContext:
    request: HttpRequest
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    # Quem fez login ou logout nesta requisição. Depois do logout,
    # `request.user` já é anônimo, mas a ação continua sendo da pessoa.
    actor: Any = None
    # Eventos gravados só depois da resposta (ver audit.services.record).
    deferred: list = field(default_factory=list)


current: ContextVar[RequestContext | None] = ContextVar("audit_context", default=None)


def get_request_id() -> str:
    ctx = current.get()
    return ctx.request_id if ctx else ""


def client_ip(request) -> str | None:
    """IP do cliente, com a mesma regra de proxies do throttle (`NUM_PROXIES`).

    Sem proxy configurado, o `X-Forwarded-For` vem do próprio cliente: se não
    for um IP válido, vale o endereço da conexão."""
    for candidate in (BaseThrottle().get_ident(request), request.META["REMOTE_ADDR"]):
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return None


def is_admin_request(request) -> bool:
    return request.path_info.startswith(f"/{settings.ADMIN_URL.lstrip('/')}")
