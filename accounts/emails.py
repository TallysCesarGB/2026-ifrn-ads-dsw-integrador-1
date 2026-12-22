"""E-mails da conta. Uma falha no envio não derruba a requisição."""

import logging

from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from observability.metrics import EMAILS

logger = logging.getLogger(__name__)

SUBJECTS = {
    "activation": "Ative sua conta no CineClub",
    "password_reset": "Código para criar uma senha nova no CineClub",
    "password_changed": "Sua senha do CineClub foi alterada",
}


def _send(user, kind, template, context) -> bool:
    context = {"user": user, "kind": kind, **context}
    message = EmailMultiAlternatives(
        subject=SUBJECTS[kind],
        body=render_to_string(f"accounts/emails/{template}.txt", context),
        to=[user.email],
    )
    message.attach_alternative(
        render_to_string(f"accounts/emails/{template}.html", context),
        "text/html",
    )
    try:
        message.send()
    except Exception:
        # Sem o endereço: o log não guarda dado pessoal.
        logger.exception("Falha ao enviar e-mail (%s) da conta %s", kind, user.pk)
        EMAILS.labels(kind, "error").inc()
        return False
    EMAILS.labels(kind, "ok").inc()
    return True


def send_code(user, purpose, code, minutes) -> bool:
    return _send(user, str(purpose), "code", {"code": code, "minutes": minutes})


def send_password_changed(user) -> bool:
    return _send(user, "password_changed", "password_changed", {})
