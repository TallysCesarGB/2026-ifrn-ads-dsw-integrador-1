"""Ativação da conta e recuperação de senha por código, para o site e a API."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from audit.models import Action
from audit.services import mask_email
from audit.services import record

from . import codes
from .emails import send_password_changed
from .models import EmailCode
from .tokens import revoke_refresh_tokens

# Uma conta não ativada segura o e-mail e o username por este tempo.
PENDING_HOURS = 48

ACTIVATION = EmailCode.Purpose.ACTIVATION
PASSWORD_RESET = EmailCode.Purpose.PASSWORD_RESET


def pending_account(email):
    """Conta que ainda não confirmou o e-mail. Uma conta desativada pela
    administração não entra aqui: o código não pode reabri-la."""
    return (
        get_user_model()
        .objects.filter(
            email__iexact=str(email or "").strip(),
            awaiting_activation=True,
            is_active=False,
        )
        .first()
    )


def discard_expired_accounts() -> None:
    """Libera o e-mail e o username de cadastros abandonados. Sem isto, bastava
    cadastrar o e-mail de outra pessoa para impedir que ela criasse a conta."""
    get_user_model().objects.filter(
        awaiting_activation=True,
        is_active=False,
        date_joined__lt=timezone.now() - timedelta(hours=PENDING_HOURS),
    ).delete()


def _mark_active(user) -> None:
    user.is_active = True
    user.save(update_fields=["is_active", "awaiting_activation"])
    EmailCode.objects.filter(user=user, purpose=ACTIVATION).delete()
    record(Action.ACCOUNT_ACTIVATED, actor=user, target=user, subject_id=user.pk)


def activate(email, code):
    """A conta ativada, ou None se o código não servir."""
    user = pending_account(email)
    if codes.check(user, ACTIVATION, code) is None:
        return None
    with transaction.atomic():
        _mark_active(user)
    return user


def account_for_reset(email):
    user = get_user_model().objects.filter(email__iexact=str(email).strip()).first()
    if user is None or not user.email or not user.has_usable_password():
        return None
    # A pendente também pode: receber o código prova que o e-mail é dela.
    return user if user.is_active or user.awaiting_activation else None


def request_password_reset(email) -> None:
    """Não devolve nada: quem pede não pode saber se a conta existe."""
    user = account_for_reset(email)
    record(
        Action.PASSWORD_RESET_REQUESTED,
        target=user,
        subject_id=user.pk if user else None,
        details={"email": mask_email(email)},
    )
    if user is not None:
        codes.issue(user, PASSWORD_RESET)


def finish_password_reset(user, password) -> None:
    """Grava a senha nova. As sessões abertas caem (o Django as liga à senha) e
    os refresh tokens da API também."""
    with transaction.atomic():
        user.set_password(password)
        user.save(update_fields=["password"])
        EmailCode.objects.filter(user=user, purpose=PASSWORD_RESET).delete()
        if user.awaiting_activation:
            _mark_active(user)
        revoke_refresh_tokens(user)
    send_password_changed(user)
