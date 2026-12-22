"""Tickets de uso único para abrir o WebSocket fora do navegador (#chat).

O site autentica o WebSocket pelo cookie de sessão. Clientes da API (app,
scripts) usam JWT, que não deve ir na URL do WebSocket: URLs aparecem em
logs de proxy. Em vez disso, o cliente troca o JWT por um ticket aleatório
que vale por poucos segundos e só uma vez.
"""

import secrets

from django.core.cache import cache

TICKET_TTL_SECONDS = 30
_PREFIX = "ws-ticket:"


def issue_ticket(user_id: int) -> str:
    ticket = secrets.token_urlsafe(32)
    cache.set(f"{_PREFIX}{ticket}", user_id, TICKET_TTL_SECONDS)
    return ticket


def consume_ticket(ticket: str) -> int | None:
    """Devolve o id do dono e invalida o ticket. Se duas conexões usarem o
    mesmo ticket ao mesmo tempo, só a que conseguir apagar a chave entra."""
    if not ticket or len(ticket) > 100:  # noqa: PLR2004 -- token_urlsafe(32) tem 43
        return None
    key = f"{_PREFIX}{ticket}"
    user_id = cache.get(key)
    if user_id is None or not cache.delete(key):
        return None
    return user_id
