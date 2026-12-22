"""Descarte dos eventos vencidos (LGPD, arts. 15 e 16: guardar só o necessário)."""

from django.db import connection
from django.db import transaction

from .chain import seal_on_commit
from .models import Action
from .models import AuditEvent
from .services import record


def purge(cutoff, *, dry_run=False) -> int:
    """Apaga o começo da cadeia, até o primeiro evento ainda no prazo.

    O descarte grava um evento com o número e o hash do último apagado: é o
    que permite à verificação distinguir um descarte legítimo de um sumiço."""
    with transaction.atomic():
        sealed = AuditEvent.objects.filter(sequence__isnull=False)
        kept = sealed.filter(created_at__gte=cutoff).order_by("sequence").first()
        expired = sealed.filter(sequence__lt=kept.sequence) if kept else sealed
        last = expired.order_by("-sequence").first()
        if last is None:
            return 0
        if dry_run:
            return expired.count()
        with connection.cursor() as cursor:
            # O trigger só aceita DELETE com esta variável, que vale até o fim
            # da transação (migration 0002).
            cursor.execute("SELECT set_config('cineclub.audit_purge', 'on', true)")
        total, _ = expired.delete()
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('cineclub.audit_purge', 'off', true)")
        record(
            Action.AUDIT_PURGED,
            details={
                "total": total,
                "last_sequence": last.sequence,
                "last_hash": last.hash,
                "cutoff": cutoff.isoformat(),
            },
        )
        seal_on_commit()
    return total
