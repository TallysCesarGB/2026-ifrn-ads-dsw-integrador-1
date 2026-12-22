"""Conexão WebSocket de cada usuário logado (`/ws/`).

Uma conexão só por aba, multiplexada: recebe mensagens, notificações,
"digitando…" e leituras de todas as conversas. O cliente só *envia* sinais
efêmeros (digitando, ping); mensagens são gravadas pela API REST, que valida,
limita a taxa e garante que nada se perde (ver realtime.publish).
"""

import time

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from observability.metrics import WEBSOCKET_CONNECTIONS

from .counts import unread_counts
from .publish import EVENT_HANDLER
from .publish import user_group

# Código de fechamento para "não autenticado" (faixa 4000-4999 é da aplicação).
CLOSE_UNAUTHENTICATED = 4401
TYPING_INTERVAL_SECONDS = 3


class UserConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        user = self.scope.get("user")
        if user is None or not user.is_authenticated:
            # Aceita e fecha com 4401: recusar o handshake chegaria ao
            # navegador como 1006 (genérico), e o realtime.js ficaria
            # reconectando para sempre depois de a sessão expirar.
            await self.accept()
            await self.close(code=CLOSE_UNAUTHENTICATED)
            return
        self.user_id = user.pk
        self.username = user.username
        self.group = user_group(self.user_id)
        self.last_typing: dict[int, float] = {}
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        # Só depois do accept: o disconnect desconta quem foi contado.
        self.counted = True
        WEBSOCKET_CONNECTIONS.inc()
        counts = await database_sync_to_async(unread_counts)(self.user_id)
        await self.send_json({"type": "hello", "unread": counts})

    async def disconnect(self, code):
        if getattr(self, "counted", False):
            WEBSOCKET_CONNECTIONS.dec()
        group = getattr(self, "group", None)
        if group:
            await self.channel_layer.group_discard(group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if not isinstance(content, dict):
            return
        kind = content.get("type")
        if kind == "ping":
            await self.send_json({"type": "pong"})
        elif kind == "typing":
            await self._typing(content.get("conversation"))

    async def _typing(self, conversation_id):
        if not isinstance(conversation_id, int):
            return
        now = time.monotonic()
        if now - self.last_typing.get(conversation_id, 0) < TYPING_INTERVAL_SECONDS:
            return
        self.last_typing[conversation_id] = now
        from chat.services import typing_recipients  # noqa: PLC0415

        recipients = await database_sync_to_async(typing_recipients)(
            self.user_id,
            conversation_id,
        )
        payload = {
            "type": "typing",
            "conversation": conversation_id,
            "user": self.username,
        }
        for recipient_id in recipients:
            await self.channel_layer.group_send(
                user_group(recipient_id),
                {"type": EVENT_HANDLER, "payload": payload},
            )

    async def realtime_event(self, event):
        """Handler de `realtime.event` (ver realtime.publish)."""
        await self.send_json(event["payload"])
