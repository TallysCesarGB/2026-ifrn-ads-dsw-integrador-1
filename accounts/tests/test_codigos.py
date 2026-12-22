"""Ativação da conta e recuperação de senha por código enviado por e-mail."""

import re
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from accounts import codes
from accounts.activation import ACTIVATION
from accounts.activation import PASSWORD_RESET
from accounts.models import EmailCode
from audit.models import Action
from audit.models import AuditEvent

User = get_user_model()
PASSWORD = "senha123456"  # noqa: S105
NEW_PASSWORD = "outra-senha-forte-42"  # noqa: S105
EMAIL = "nova@example.com"

pytestmark = pytest.mark.django_db


def last_code():
    match = re.search(r"^\s+(\d{6})$", str(mail.outbox[-1].body), re.MULTILINE)
    assert match, mail.outbox[-1].body
    return match.group(1)


def wrong(code):
    return f"{(int(code) + 1) % 1_000_000:06d}"


def age_codes(**delta):
    """Envelhece os códigos: passa do intervalo mínimo entre dois envios."""
    past = timezone.now() - timedelta(**delta)
    EmailCode.objects.update(created_at=past)


@pytest.fixture
def pending(db):
    return User.objects.create_user(
        "nova",
        EMAIL,
        PASSWORD,
        is_active=False,
        awaiting_activation=True,
    )


def register(client, **extra):
    data = {"mode": "register", "username": "nova", "email": EMAIL}
    return client.post(
        reverse("accounts:login"),
        {**data, "password": PASSWORD, **extra},
    )


def login(client, email=EMAIL, password=PASSWORD):
    data = {"mode": "login", "username": email, "password": password}
    return client.post(reverse("accounts:login"), data)


class TestSiteActivation:
    url = staticmethod(lambda: reverse("accounts:activate"))

    def test_register_waits_for_the_code(self, client):
        response = register(client, next="/lista/")
        assert response.url == self.url()
        user = User.objects.get(username="nova")
        assert not user.is_active
        assert "_auth_user_id" not in client.session
        assert mail.outbox[0].to == [EMAIL]
        code = last_code()
        # O banco não guarda o código, só o HMAC.
        assert code not in str(list(EmailCode.objects.values()))
        assert EMAIL in client.get(self.url()).content.decode()

        # Colado com espaço no meio também vale.
        response = client.post(self.url(), {"code": f" {code[:3]} {code[3:]}"})
        assert response.url == "/lista/"
        user.refresh_from_db()
        assert user.is_active
        assert not user.awaiting_activation
        assert client.session["_auth_user_id"] == str(user.pk)
        assert not EmailCode.objects.exists()
        assert AuditEvent.objects.filter(action=Action.ACCOUNT_ACTIVATED).exists()

    def test_login_before_activating_asks_for_the_code(self, client, pending):
        assert login(client, password="errada").status_code == 200
        assert mail.outbox == []
        assert login(client).url == self.url()
        client.post(self.url(), {"code": last_code()})
        pending.refresh_from_db()
        assert pending.is_active

    def test_needs_a_registration_in_the_session(self, client):
        assert client.get(self.url()).url == reverse("accounts:login")

    def test_resend_replaces_the_code(self, client):
        register(client)
        old = last_code()
        resend = reverse("accounts:activate_resend")
        client.post(resend)
        assert len(mail.outbox) == 1  # cedo demais: o primeiro continua valendo
        age_codes(seconds=61)
        client.post(resend)
        assert len(mail.outbox) == 2
        new = last_code()
        if old != new:
            assert client.post(self.url(), {"code": old}).status_code == 200
        assert client.post(self.url(), {"code": new}).status_code == 302

    def test_mail_failure_is_told_and_can_be_retried(self, client, mocker):
        send = mocker.patch(
            "accounts.emails.EmailMultiAlternatives.send",
            side_effect=OSError,
        )
        response = client.get(register(client).url)
        assert "Não conseguimos enviar" in response.content.decode()
        assert User.objects.filter(username="nova").exists()
        mocker.stop(send)
        client.post(reverse("accounts:activate_resend"))
        assert len(mail.outbox) == 1

    def test_unconfirmed_profile_is_hidden(self, auth_client, api_auth_client, pending):
        url = reverse("accounts:profile", args=["nova"])
        assert auth_client.get(url).status_code == 404
        found = auth_client.get(reverse("accounts:search_users"), {"q": "nova"})
        assert found.json() == []
        assert api_auth_client.get("/api/v1/users/nova/").status_code == 404

    def test_abandoned_registration_frees_the_email(self, client, pending):
        assert register(client).status_code == 200
        User.objects.filter(pk=pending.pk).update(
            date_joined=timezone.now() - timedelta(hours=49),
        )
        assert register(client).url == self.url()
        assert not User.objects.filter(pk=pending.pk).exists()


class TestBannedAccount:
    """Uma conta desativada pela administração não volta por conta própria."""

    def test_no_code_reopens_it(self, client, api_client, user):
        user.is_active = False
        user.save()
        assert login(client, user.email).status_code == 200
        for name in ("api-activate-resend", "api-password-reset"):
            api_client.post(reverse(name), {"email": user.email})
        client.post(reverse("accounts:password_reset"), {"email": user.email})
        assert mail.outbox == []

    def test_activated_by_the_admin_is_no_longer_pending(self, pending):
        pending.is_active = True
        pending.save(update_fields=["is_active"])
        pending.refresh_from_db()
        assert not pending.awaiting_activation


class TestCodeRules:
    def test_five_attempts(self, user):
        codes.issue(user, ACTIVATION)
        code = last_code()
        for _ in range(codes.MAX_ATTEMPTS):
            assert codes.check(user, ACTIVATION, wrong(code)) is None
        assert codes.check(user, ACTIVATION, code) is None
        events = AuditEvent.objects.filter(action=Action.CODE_REJECTED)
        assert events.count() == codes.MAX_ATTEMPTS
        assert code not in str(list(events.values("details")))

    def test_expires(self, user):
        codes.issue(user, ACTIVATION)
        EmailCode.objects.update(expires_at=timezone.now())
        assert codes.check(user, ACTIVATION, last_code()) is None

    def test_works_only_for_its_purpose_and_owner(self, user, other_user):
        codes.issue(user, ACTIVATION)
        codes.issue(user, PASSWORD_RESET)
        codes.issue(other_user, ACTIVATION)
        reset_code = str(mail.outbox[1].body)
        code = re.search(r"\d{6}", reset_code)[0]  # type: ignore[index]
        assert codes.check(user, ACTIVATION, code) is None
        assert codes.check(other_user, ACTIVATION, code) is None
        assert codes.check(user, PASSWORD_RESET, code)

    def test_limit_per_account(self, user):
        """Sem o teto, pedir códigos sem parar daria tentativas sem fim."""
        for _ in range(codes.MAX_PER_HOUR):
            assert codes.issue(user, ACTIVATION) is codes.Issue.SENT
            age_codes(minutes=5)
        assert codes.issue(user, ACTIVATION) is codes.Issue.WAIT
        for _ in range(codes.MAX_PER_DAY - codes.MAX_PER_HOUR):
            age_codes(hours=2)
            assert codes.issue(user, ACTIVATION) is codes.Issue.SENT
        age_codes(hours=2)
        assert codes.issue(user, ACTIVATION) is codes.Issue.WAIT
        age_codes(hours=25)
        assert codes.issue(user, ACTIVATION) is codes.Issue.SENT


class TestSitePasswordReset:
    ask = staticmethod(lambda: reverse("accounts:password_reset"))
    code = staticmethod(lambda: reverse("accounts:password_reset_code"))
    new = staticmethod(lambda: reverse("accounts:password_reset_new"))
    passwords = {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD}

    def test_full_flow(self, client, user):
        other_device = type(client)()
        other_device.force_login(user)
        assert client.post(self.ask(), {"email": user.email}).url == self.code()
        code = last_code()
        response = client.post(self.code(), {"code": wrong(code)})
        assert "incorreto ou vencido" in response.content.decode()
        assert client.post(self.code(), {"code": code}).url == self.new()
        # O código já foi usado.
        assert codes.check(user, PASSWORD_RESET, code) is None

        response = client.post(self.new(), self.passwords)
        assert response.url == reverse("accounts:password_reset_complete")
        assert client.get(response.url).status_code == 200
        user.refresh_from_db()
        assert user.check_password(NEW_PASSWORD)
        assert mail.outbox[-1].subject == "Sua senha do CineClub foi alterada"
        assert other_device.get(reverse("posts:feed")).status_code == 302
        # A tela da senha nova não abre de novo.
        assert client.get(self.new()).url == self.ask()

    def test_unknown_email_looks_the_same(self, client, user):
        pages = []
        for email in (user.email, "ninguem@example.com"):
            assert client.post(self.ask(), {"email": email}).url == self.code()
            html = client.post(self.code(), {"code": "abc"}).content.decode()
            html = re.sub(r'(value|content)="[\w-]{64}"', "", html)
            pages.append(html.replace(email, "").split('class="auth-card"')[1])
        assert pages[0] == pages[1]
        assert len(mail.outbox) == 1

    def test_steps_cannot_be_skipped(self, client, user):
        assert client.get(self.code()).url == self.ask()
        assert client.get(self.new()).url == self.ask()
        client.post(self.ask(), {"email": user.email})
        assert client.post(self.new(), self.passwords).url == self.ask()
        user.refresh_from_db()
        assert user.check_password(PASSWORD)

    def test_confirmed_code_also_expires(self, client, user):
        client.post(self.ask(), {"email": user.email})
        client.post(self.code(), {"code": last_code()})
        EmailCode.objects.update(confirmed_at=timezone.now() - timedelta(minutes=16))
        assert client.post(self.new(), self.passwords).url == self.ask()

    def test_reset_also_activates(self, client, pending):
        """Quem recebeu o código provou que o e-mail é seu: recupera a conta
        mesmo que outra pessoa a tenha cadastrado com outra senha."""
        client.post(self.ask(), {"email": EMAIL})
        client.post(self.code(), {"code": last_code()})
        client.post(self.new(), self.passwords)
        pending.refresh_from_db()
        assert pending.is_active


class TestAPI:
    def test_register_activate_and_login(self, api_client):
        data = {"username": "nova", "email": EMAIL, "password": PASSWORD}
        assert api_client.post(reverse("api-register"), data).status_code == 201
        credentials = {"email": EMAIL, "password": PASSWORD}
        token = reverse("api-token-obtain")
        response = api_client.post(token, credentials)
        assert response.status_code == 403
        assert response.data["code"] == "account_not_activated"
        response = api_client.post(token, {**credentials, "password": "errada"})
        assert response.status_code == 401

        url = reverse("api-activate")
        code = last_code()
        response = api_client.post(url, {"email": EMAIL, "code": wrong(code)})
        assert response.status_code == 400
        response = api_client.post(url, {"email": EMAIL, "code": code})
        assert response.data["username"] == "nova"
        assert api_client.post(token, credentials).status_code == 200

    def test_password_reset(self, api_client, user):
        answers = [
            api_client.post(reverse("api-password-reset"), {"email": email}).data
            for email in (user.email, "ninguem@example.com")
        ]
        assert answers[0] == answers[1]
        assert len(mail.outbox) == 1
        url = reverse("api-password-reset-confirm")
        data = {"email": user.email, "code": last_code()}
        response = api_client.post(url, {**data, "new_password": "123"})
        assert "new_password" in response.data
        response = api_client.post(url, {**data, "new_password": NEW_PASSWORD})
        assert response.status_code == 204
        response = api_client.post(url, {**data, "new_password": "mais-uma-senha-7"})
        assert response.status_code == 400
        user.refresh_from_db()
        assert user.check_password(NEW_PASSWORD)

    def test_resend(self, api_client, pending):
        url = reverse("api-activate-resend")
        for email in (EMAIL, "ninguem@example.com"):
            assert api_client.post(url, {"email": email}).status_code == 200
        assert len(mail.outbox) == 1


@pytest.mark.django_db(transaction=True)
def test_wrong_attempts_survive_the_request(api_client, user):
    """Com transação real: a resposta 400 não pode desfazer a contagem."""
    api_client.post(reverse("api-password-reset"), {"email": user.email})
    code = last_code()
    url = reverse("api-password-reset-confirm")
    data = {"email": user.email, "new_password": NEW_PASSWORD}
    for _ in range(codes.MAX_ATTEMPTS):
        api_client.post(url, {**data, "code": wrong(code)})
    assert EmailCode.objects.get().attempts == codes.MAX_ATTEMPTS
    assert api_client.post(url, {**data, "code": code}).status_code == 400
