"""Limite de tentativas no login/cadastro e blacklist do refresh JWT (#99)."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.throttling import ScopedRateThrottle

from accounts.throttling import LOCKOUT_MESSAGE
from accounts.throttling import REGISTER_LIMIT_MESSAGE

User = get_user_model()

PASSWORD = "senha123456"  # noqa: S105 -- senha do fixture `user`


@pytest.fixture
def tight_rates(monkeypatch):
    """Taxas baixas para o teste não precisar de dezenas de requisições.

    O DRF lê DEFAULT_THROTTLE_RATES uma vez, no import, então `settings`
    não alcança; é preciso trocar o atributo da classe.
    """
    monkeypatch.setattr(
        ScopedRateThrottle,
        "THROTTLE_RATES",
        {"login": "3/min", "register": "2/hour"},
    )


def _api_login(api_client, email, password, **extra):
    return api_client.post(
        reverse("api-token-obtain"),
        {"email": email, "password": password},
        **extra,
    )


def _site_login(client, email, password):
    return client.post(
        reverse("accounts:login"),
        {"mode": "login", "username": email, "password": password},
    )


@pytest.mark.django_db
class TestApiLoginLockout:
    def test_locks_after_limit_of_wrong_passwords(self, api_client, user, settings):
        settings.LOGIN_FAILURE_LIMIT = 3
        for _ in range(3):
            assert _api_login(api_client, user.email, "errada").status_code == 401

        response = _api_login(api_client, user.email, PASSWORD)

        assert response.status_code == 429
        assert LOCKOUT_MESSAGE in str(response.data["detail"])
        assert "Retry-After" in response

    def test_successful_login_resets_counter(self, api_client, user, settings):
        settings.LOGIN_FAILURE_LIMIT = 3
        for _ in range(2):
            _api_login(api_client, user.email, "errada")
        assert _api_login(api_client, user.email, PASSWORD).status_code == 200

        for _ in range(2):
            _api_login(api_client, user.email, "errada")
        assert _api_login(api_client, user.email, PASSWORD).status_code == 200

    def test_lock_is_per_ip(self, api_client, user, settings):
        settings.LOGIN_FAILURE_LIMIT = 2
        for _ in range(2):
            _api_login(api_client, user.email, "errada")

        other_ip = _api_login(api_client, user.email, PASSWORD, REMOTE_ADDR="10.0.0.9")

        assert other_ip.status_code == 200

    def test_email_case_does_not_bypass_lock(self, api_client, user, settings):
        settings.LOGIN_FAILURE_LIMIT = 2
        for _ in range(2):
            _api_login(api_client, user.email.upper(), "errada")

        assert _api_login(api_client, user.email, PASSWORD).status_code == 429


@pytest.mark.django_db
class TestApiThrottle:
    def test_login_rate_limited_per_ip(self, api_client, user, tight_rates):
        for _ in range(3):
            _api_login(api_client, f"x{_}@example.com", "errada")

        assert _api_login(api_client, user.email, PASSWORD).status_code == 429

    def test_register_rate_limited_per_ip(self, api_client, tight_rates):
        url = reverse("api-register")
        for i in range(2):
            response = api_client.post(
                url,
                {
                    "username": f"novo{i}",
                    "email": f"novo{i}@example.com",
                    "password": "SenhaForte123",
                },
            )
            assert response.status_code == 201

        response = api_client.post(
            url,
            {
                "username": "novo9",
                "email": "novo9@example.com",
                "password": "SenhaForte123",
            },
        )
        assert response.status_code == 429
        assert not User.objects.filter(username="novo9").exists()

    def test_legacy_auth_token_route_is_rate_limited(
        self,
        api_client,
        user,
        tight_rates,
    ):
        url = reverse("obtain_auth_token")
        for _ in range(3):
            api_client.post(url, {"username": user.username, "password": "errada"})

        response = api_client.post(
            url,
            {"username": user.username, "password": PASSWORD},
        )
        assert response.status_code == 429


@pytest.mark.django_db
class TestSiteLoginLockout:
    def test_locks_after_limit_of_wrong_passwords(self, client, user, settings):
        settings.LOGIN_FAILURE_LIMIT = 3
        for _ in range(3):
            assert _site_login(client, user.email, "errada").status_code == 200

        response = _site_login(client, user.email, PASSWORD)

        assert response.status_code == 429
        assert LOCKOUT_MESSAGE in response.content.decode()
        assert "_auth_user_id" not in client.session

    def test_successful_login_resets_counter(self, client, user, settings):
        settings.LOGIN_FAILURE_LIMIT = 3
        for _ in range(2):
            _site_login(client, user.email, "errada")
        assert _site_login(client, user.email, PASSWORD).status_code == 302
        client.logout()

        for _ in range(2):
            _site_login(client, user.email, "errada")
        assert _site_login(client, user.email, PASSWORD).status_code == 302

    def test_site_and_api_share_the_lock(self, client, api_client, user, settings):
        settings.LOGIN_FAILURE_LIMIT = 2
        for _ in range(2):
            _site_login(client, user.email, "errada")

        assert _api_login(api_client, user.email, PASSWORD).status_code == 429

    def test_login_rate_limited_per_ip(self, client, user, tight_rates):
        for i in range(3):
            _site_login(client, f"x{i}@example.com", "errada")

        response = _site_login(client, user.email, PASSWORD)

        assert response.status_code == 429
        assert LOCKOUT_MESSAGE in response.content.decode()

    def test_register_rate_limited_per_ip(self, client, tight_rates):
        url = reverse("accounts:login")
        for i in range(2):
            client.post(
                url,
                {
                    "mode": "register",
                    "username": f"novo{i}",
                    "email": f"novo{i}@example.com",
                    "password": "senha123456",
                },
            )
            client.logout()

        response = client.post(
            url,
            {
                "mode": "register",
                "username": "novo9",
                "email": "novo9@example.com",
                "password": "senha123456",
            },
        )

        assert response.status_code == 429
        assert REGISTER_LIMIT_MESSAGE in response.content.decode()
        assert not User.objects.filter(username="novo9").exists()


@pytest.mark.django_db
class TestRefreshBlacklist:
    def _tokens(self, api_client, user):
        response = _api_login(api_client, user.email, PASSWORD)
        assert response.status_code == 200
        return response.data

    def test_rotated_refresh_token_stops_working(self, api_client, user):
        old_refresh = self._tokens(api_client, user)["refresh"]
        url = reverse("api-token-refresh")

        first = api_client.post(url, {"refresh": old_refresh})
        assert first.status_code == 200
        assert first.data["refresh"] != old_refresh

        reused = api_client.post(url, {"refresh": old_refresh})
        assert reused.status_code == 401

        # O novo, emitido na rotação, segue valendo.
        renewed = api_client.post(url, {"refresh": first.data["refresh"]})
        assert renewed.status_code == 200

    def test_logout_invalidates_refresh_token(self, api_client, user):
        refresh = self._tokens(api_client, user)["refresh"]

        response = api_client.post(reverse("api-logout"), {"refresh": refresh})
        assert response.status_code == 200

        reused = api_client.post(reverse("api-token-refresh"), {"refresh": refresh})
        assert reused.status_code == 401

    def test_logout_rejects_invalid_token(self, api_client):
        response = api_client.post(reverse("api-logout"), {"refresh": "lixo"})
        assert response.status_code == 401
