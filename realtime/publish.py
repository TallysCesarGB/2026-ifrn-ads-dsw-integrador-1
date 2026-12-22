"""Envio de eventos para os navegadores conectados por WebSocket.

Arquitetura: toda escrita (mensagem, curtida, follow...) passa pela API ou
pelas views, valida e grava no banco. Só depois do commit o evento é
publicado no channel layer (Redis), que entrega ao serviço WebSocket onde a
pessoa está conectada. Assim nenhum cliente recebe algo que não foi gravado,
e o WebSocket nunca é a única fonte da verdade: ao reconectar, o navegador
busca pela API o que perdeu.

Cada usuário tem um grupo (`user.<id>`), com todas as abas e aparelhos dele.
"""

import logging
from typing import TYPE_CHECKING
from typing import Any

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from observability.metrics import REALTIME_FAILURES

if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Iterable

logger = logging.getLogger(__name__)

EVENT_HANDLER = "realtime.event"

Payload = dict[str, Any]


def user_group(user_id: int) -> str:
    return f"user.{user_id}"


def send_to_users(
    user_ids: Iterable[int],
    payload: Payload | Callable[[int], Payload],
) -> None:
    """Publica `payload` para cada usuário depois do commit da transação.

    `payload` pode ser uma função de `user_id`, chamada já depois do commit,
    para eventos que dependem do destinatário (ex.: o total de não lidas).
    Falha no Redis não derruba a requisição: o dado já está gravado e o
    navegador sincroniza pela API quando reconectar.
    """
    ids = sorted(set(user_ids))
    if not ids:
        return

    def _send():
        layer = get_channel_layer()
        if layer is None:
            return
        for user_id in ids:
            data = payload(user_id) if callable(payload) else payload
            try:
                async_to_sync(layer.group_send)(
                    user_group(user_id),
                    {"type": EVENT_HANDLER, "payload": data},
                )
            except Exception:
                REALTIME_FAILURES.inc()
                logger.exception("Falha ao publicar evento em tempo real")

    transaction.on_commit(_send)
