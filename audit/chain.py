"""Encadeamento dos eventos (log inviolável no sentido de *tamper-evident*).

Cada evento guarda o HMAC-SHA256 do próprio conteúdo junto com o hash do
anterior, a construção de Schneier e Kelsey (1999): Cn = H(Cn-1 || Xn). Mudar,
apagar ou trocar a ordem de uma linha quebra todos os hashes seguintes. É HMAC,
e não um hash simples, para que o acesso ao banco sozinho não baste: sem a chave
não dá para recalcular a cadeia.

O evento é gravado na transação da ação e *selado* depois do commit, numa
transação curta. Selar dentro da transação da ação obrigaria toda requisição
que grava a esperar a anterior terminar (a trava duraria até o commit). Se o
processo morrer entre o commit e o selo, o próximo evento sela os pendentes.

Limite conhecido: apagar os *últimos* eventos não quebra a cadeia. Por isso
cada selo também sai no log (`cineclub.audit`): com o log guardado em outro
lugar, `audit_verify --expected-head` confere a ponta.
"""

import hashlib
import hmac
import json
import logging
from dataclasses import dataclass
from dataclasses import field
from datetime import UTC
from datetime import timedelta

from django.conf import settings
from django.db import connection
from django.db import transaction
from django.utils import timezone

from observability.metrics import AUDIT_EVENTS

from .models import Action
from .models import AuditEvent

logger = logging.getLogger("cineclub.audit")

GENESIS_HASH = "0" * 64
# Identifica a trava do selo entre as advisory locks do banco.
SEAL_LOCK_ID = 7_239_411
SEAL_BATCH = 500
# Pendente há mais tempo que isto é sinal de que o selo está falhando.
SEAL_GRACE = timedelta(minutes=5)

HASHED_FIELDS = (
    "id",
    "action",
    "outcome",
    "channel",
    "actor_id",
    "actor_label",
    "subject_id",
    "target_type",
    "target_id",
    "target_label",
    "request_id",
    "ip",
    "user_agent",
    "details",
)


def _key() -> bytes:
    return (settings.AUDIT_HMAC_KEY or settings.SECRET_KEY).encode()


def compute_hash(event: AuditEvent, sequence: int, previous_hash: str) -> str:
    payload = {name: getattr(event, name) for name in HASHED_FIELDS}
    payload["created_at"] = event.created_at.astimezone(UTC).isoformat()
    payload["sequence"] = sequence
    payload["previous_hash"] = previous_hash
    message = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hmac.new(_key(), message.encode(), hashlib.sha256).hexdigest()


def seal_pending() -> int:
    """Encadeia os eventos ainda sem selo, em ordem. Devolve quantos selou."""
    sealed: list[AuditEvent] = []
    with transaction.atomic():
        with connection.cursor() as cursor:
            # Um selo por vez, entre todos os processos; solta no commit.
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [SEAL_LOCK_ID])
        # Consultas separadas da trava: cada uma enxerga o que o selo
        # anterior acabou de gravar (READ COMMITTED).
        last = (
            AuditEvent.objects.filter(sequence__isnull=False)
            .order_by("-sequence")
            .first()
        )
        sequence = (last.sequence or 0) if last else 0
        previous_hash = last.hash if last else GENESIS_HASH
        pending = AuditEvent.objects.filter(sequence__isnull=True).order_by("id")
        for event in pending[:SEAL_BATCH]:
            sequence += 1
            event.sequence = sequence
            event.previous_hash = previous_hash
            event.hash = compute_hash(event, sequence, previous_hash)
            previous_hash = event.hash
            sealed.append(event)
        AuditEvent.objects.bulk_update(sealed, ["sequence", "previous_hash", "hash"])
    for event in sealed:
        AUDIT_EVENTS.labels(event.action, event.outcome).inc()
        # Só ids: dado pessoal fica na tabela, com prazo e acesso controlados.
        logger.info(
            "audit %s seq=%s hash=%s",
            event.action,
            event.sequence,
            event.hash,
            extra={
                "audit_action": event.action,
                "audit_outcome": event.outcome,
                "audit_sequence": event.sequence,
                "audit_hash": event.hash,
                "audit_actor_id": event.actor_id,
                "audit_target": f"{event.target_type}:{event.target_id}",
                "audit_request_id": event.request_id,
            },
        )
    return len(sealed)


def seal_on_commit() -> None:
    """Agenda um selo só por transação, por mais eventos que ela grave."""
    if any(entry[1] is seal_pending for entry in connection.run_on_commit):
        return
    # robust: uma falha ao selar não derruba a requisição já gravada.
    transaction.on_commit(seal_pending, robust=True)


@dataclass
class VerificationReport:
    checked: int = 0
    head_sequence: int = 0
    head_hash: str = GENESIS_HASH
    pending: int = 0
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def verify_chain(expected_head: str = "") -> VerificationReport:
    """Recalcula a cadeia inteira e lista o que não confere."""
    report = VerificationReport()
    first: AuditEvent | None = None
    purges: dict[int, str] = {}
    head_seen = not expected_head
    events = AuditEvent.objects.filter(sequence__isnull=False).order_by("sequence")
    for event in events.iterator(chunk_size=2000):
        # O filtro garante o número; o `or 0` é para o verificador de tipos.
        sequence = event.sequence or 0
        if first is None:
            first = event
        else:
            if sequence != report.head_sequence + 1:
                report.problems.append(
                    f"Faltam eventos entre {report.head_sequence} e {sequence}.",
                )
            if event.previous_hash != report.head_hash:
                report.problems.append(f"Elo quebrado no evento {sequence}.")
        expected = compute_hash(event, sequence, event.previous_hash)
        if not hmac.compare_digest(event.hash, expected):
            report.problems.append(f"Conteúdo alterado no evento {sequence}.")
        if event.action == Action.AUDIT_PURGED:
            purges[event.details.get("last_sequence", 0)] = event.details.get(
                "last_hash",
                "",
            )
        report.checked += 1
        report.head_sequence = sequence
        report.head_hash = event.hash
        head_seen = head_seen or event.hash == expected_head
    if first is not None:
        _check_start(first, purges, report)
    if not head_seen:
        report.problems.append("O hash esperado não está na cadeia: faltam eventos.")
    pending = AuditEvent.objects.filter(sequence__isnull=True)
    report.pending = pending.count()
    if pending.filter(created_at__lt=timezone.now() - SEAL_GRACE).exists():
        report.problems.append("Há eventos antigos sem selo.")
    return report


def _check_start(first, purges, report):
    """A cadeia começa no evento 1 ou logo depois de um descarte registrado."""
    if first.sequence == 1:
        expected = GENESIS_HASH
    else:
        expected = purges.get(first.sequence - 1, "")
    if first.previous_hash != expected:
        report.problems.append(
            f"A cadeia começa no evento {first.sequence} sem descarte registrado.",
        )
