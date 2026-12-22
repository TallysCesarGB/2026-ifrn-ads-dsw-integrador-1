"""Porta de entrada para gravar eventos: `record()`."""

import logging
import sys
from pathlib import Path
from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction

from . import chain
from .context import client_ip
from .context import current
from .context import is_admin_request
from .models import Action
from .models import AuditEvent
from .models import Channel
from .models import Outcome

logger = logging.getLogger(__name__)


def mask_email(email: str) -> str:
    """`tallys@ifrn.edu.br` -> `t***@ifrn.edu.br`.

    Quem erra o login às vezes digita a senha no campo do e-mail: sem um
    `@`, nada do que foi digitado é guardado."""
    local, at, domain = (email or "").strip().lower().rpartition("@")
    if not (local and at and domain):
        return ""
    return f"{local[0]}***@{domain}"[:150]


def channel_for(request) -> str:
    if request is None:
        return Channel.SYSTEM
    if is_admin_request(request):
        return Channel.ADMIN
    if request.path_info.startswith("/api/"):
        return Channel.API
    return Channel.SITE


def _current_actor(ctx):
    if ctx is None:
        return None
    user = ctx.actor or getattr(ctx.request, "user", None)
    return user if user is not None and user.is_authenticated else None


def _label(target) -> str:
    """Nome do alvo. Nunca `str(obj)`: o de comentários e mensagens traz o texto."""
    if isinstance(target, get_user_model()):
        return target.get_username()
    return str(getattr(target, "title", "") or getattr(target, "name", ""))[:255]


def record(  # noqa: PLR0913
    action: Action,
    *,
    outcome: Outcome = Outcome.SUCCESS,
    actor=None,
    target=None,
    subject_id: int | None = None,
    details: dict[str, Any] | None = None,
    after_response: bool = False,
) -> None:
    """Grava um evento com o contexto da requisição atual.

    Entra na transação em curso: se a ação for desfeita, o registro dela
    também é, e nenhuma ação é confirmada sem registro.

    `after_response=True` é para o que foi *recusado* (senha errada, 403,
    429). O DRF desfaz a transação ao responder com erro (`ATOMIC_REQUESTS`),
    e o registro iria junto; esses eventos esperam a resposta ficar pronta.
    """
    ctx = current.get()
    request = ctx.request if ctx else None
    actor = actor or _current_actor(ctx)
    details = dict(details or {})
    if request is None:
        details.setdefault("command", _command_name())
    event = AuditEvent(
        action=action,
        outcome=outcome,
        channel=channel_for(request),
        actor_id=actor.pk if actor else None,
        actor_label=actor.get_username() if actor else "",
        subject_id=subject_id,
        target_type=target._meta.label_lower if target is not None else "",  # noqa: SLF001
        target_id=str(target.pk) if target is not None else "",
        target_label=_label(target) if target is not None else "",
        request_id=ctx.request_id if ctx else "",
        ip=client_ip(request) if request else None,
        user_agent=request.headers.get("User-Agent", "")[:255] if request else "",
        details=details,
    )
    if after_response and ctx is not None:
        ctx.deferred.append(event)
        return
    _write(event)


def _write(event: AuditEvent) -> None:
    event.save(force_insert=True)
    chain.seal_on_commit()


def flush_deferred(ctx) -> None:
    """Grava os eventos adiados. A resposta já está decidida: uma falha aqui
    vai para o log de erros, e não para o usuário."""
    events, ctx.deferred = ctx.deferred, []
    if not events:
        return
    try:
        with transaction.atomic():
            for event in events:
                _write(event)
    except Exception:
        logger.exception("Falha ao gravar eventos de auditoria")


def _command_name() -> str:
    """`migrate`, `createsuperuser`... Só o nome: os argumentos podem ter senha."""
    program = Path(sys.argv[0]).name if sys.argv else ""
    if program == "manage.py" and len(sys.argv) > 1:
        return sys.argv[1][:60]
    return program[:60]
