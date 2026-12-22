"""Códigos de uso único enviados por e-mail: ativar a conta e recuperar a senha.

Seis dígitos se adivinham por força bruta, então o que protege são os limites:
15 minutos de validade, 5 tentativas por código e um teto de envios por conta,
que não depende do IP de quem pede. No banco fica só o HMAC do código.
"""

import hmac
import secrets
from datetime import timedelta
from enum import Enum

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from audit.models import Action
from audit.models import Outcome
from audit.services import record

from .emails import send_code
from .models import EmailCode

CODE_DIGITS = 6
CODE_MINUTES = 15
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60
MAX_PER_HOUR = 5
MAX_PER_DAY = 10


class Issue(Enum):
    SENT = "sent"
    # Pedido cedo demais ou acima do teto: o último código continua valendo.
    WAIT = "wait"
    # O servidor de e-mail recusou; dá para pedir de novo na hora.
    FAILED = "failed"


def _digest(user, purpose, code) -> str:
    value = f"{user.pk}:{purpose}:{code}"
    return salted_hmac("accounts.EmailCode", value, algorithm="sha256").hexdigest()


def issue(user, purpose) -> Issue:
    """Cria um código e manda por e-mail. O anterior deixa de valer."""
    now = timezone.now()
    with transaction.atomic():
        # Trava a conta: dois pedidos juntos não furam o teto.
        get_user_model().objects.select_for_update().get(pk=user.pk)
        codes = EmailCode.objects.filter(user=user, purpose=purpose)
        codes.filter(created_at__lt=now - timedelta(days=1)).delete()
        if (
            codes.filter(
                created_at__gt=now - timedelta(seconds=RESEND_SECONDS),
            ).exists()
            or codes.filter(created_at__gt=now - timedelta(hours=1)).count()
            >= MAX_PER_HOUR
            or codes.count() >= MAX_PER_DAY
        ):
            return Issue.WAIT
        code = f"{secrets.randbelow(10**CODE_DIGITS):0{CODE_DIGITS}d}"
        row = EmailCode.objects.create(
            user=user,
            purpose=purpose,
            code_hash=_digest(user, purpose, code),
            created_at=now,
            expires_at=now + timedelta(minutes=CODE_MINUTES),
        )
    if send_code(user, purpose, code, CODE_MINUTES):
        return Issue.SENT
    row.delete()
    return Issue.FAILED


def check(user, purpose, code) -> EmailCode | None:
    """O código, se for o último enviado e ainda valer. Não o consome.

    Um erro conta como tentativa e precisa ficar gravado: na API, responda com
    `Response(status=400)`. Uma exceção do DRF desfaria a transação, e a
    contagem junto."""
    if user is None:
        return None
    with transaction.atomic():
        row = (
            EmailCode.objects.select_for_update()
            .filter(user=user, purpose=purpose)
            .order_by("-id")
            .first()
        )
        if (
            row is None
            or row.confirmed_at is not None
            or row.attempts >= MAX_ATTEMPTS
            or row.expires_at <= timezone.now()
        ):
            return None
        if hmac.compare_digest(row.code_hash, _digest(user, purpose, code)):
            return row
        row.attempts += 1
        row.save(update_fields=["attempts"])
        record(
            Action.CODE_REJECTED,
            outcome=Outcome.FAILURE,
            target=user,
            subject_id=user.pk,
            details={"purpose": purpose, "attempt": row.attempts},
        )
        return None


def confirm(row) -> None:
    """Marca o código como usado. No site, a senha nova vem na tela seguinte."""
    row.confirmed_at = timezone.now()
    row.save(update_fields=["confirmed_at"])


def confirmed(code_id, purpose) -> EmailCode | None:
    """Um código já confirmado, enquanto a pessoa ainda pode concluir."""
    limit = timezone.now() - timedelta(minutes=CODE_MINUTES)
    return (
        EmailCode.objects.select_related("user")
        .filter(pk=code_id, purpose=purpose, confirmed_at__gt=limit)
        .first()
    )
