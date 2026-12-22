"""Autenticação do WebSocket: sessão do site ou ticket de uso único."""

from urllib.parse import parse_qs

from channels.auth import AuthMiddlewareStack
from channels.db import database_sync_to_async
from channels.middleware import BaseMiddleware
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser

from .tickets import consume_ticket


@database_sync_to_async
def _user_from_ticket(ticket):
    user_id = consume_ticket(ticket)
    if user_id is None:
        return AnonymousUser()
    user = get_user_model().objects.filter(pk=user_id, is_active=True).first()
    return user or AnonymousUser()


class TicketAuthMiddleware(BaseMiddleware):
    """Com `?ticket=` na URL, o ticket decide quem é o usuário (e um ticket
    inválido deixa a conexão anônima, mesmo com sessão). Sem ticket, vale a
    sessão que o AuthMiddleware já colocou no scope."""

    async def __call__(self, scope, receive, send):
        query = parse_qs(scope.get("query_string", b"").decode())
        tickets = query.get("ticket")
        if tickets:
            scope = dict(scope, user=await _user_from_ticket(tickets[0]))
        return await super().__call__(scope, receive, send)


def RealtimeAuthMiddlewareStack(inner):  # noqa: N802 -- mesmo estilo do Channels
    return AuthMiddlewareStack(TicketAuthMiddleware(inner))
