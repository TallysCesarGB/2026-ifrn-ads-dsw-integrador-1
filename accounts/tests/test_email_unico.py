"""Regressão da issue #98: e-mail duplicado ou vazio no cadastro pela API."""

import importlib

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.db import connection
from django.db import transaction
from django.urls import reverse

User = get_user_model()

migration = importlib.import_module(
    "cineclub.users.migrations.0002_unique_email_username_ci",
)


@pytest.fixture
def without_ci_constraints(db):
    """Simula o banco de antes da migração, que aceitava duplicatas. O DDL
    roda dentro da transação do teste, então o rollback devolve as constraints.
    """
    with connection.schema_editor() as editor:
        for constraint in User._meta.constraints:  # noqa: SLF001
            editor.remove_constraint(User, constraint)


def _register(api_client, **data):
    payload = {
        "username": "nova",
        "email": "nova@example.com",
        "password": "SenhaForte123",
    }
    payload.update(data)
    return api_client.post(reverse("api-register"), payload)


@pytest.mark.django_db
class TestRegisterAPIEmail:
    @pytest.mark.parametrize("email", ["tallys@ifrn.edu.br", "TALLYS@IFRN.EDU.BR"])
    def test_rejects_existing_email(self, api_client, user, email):
        response = _register(api_client, email=email)
        assert response.status_code == 400
        assert "email" in response.data
        assert User.objects.filter(email__iexact=email).count() == 1

    @pytest.mark.parametrize("data", [{"email": ""}, {}])
    def test_rejects_missing_email(self, api_client, data):
        payload = {"username": "semmail", "password": "SenhaForte123", **data}
        response = api_client.post(reverse("api-register"), payload)
        assert response.status_code == 400
        assert "email" in response.data
        assert not User.objects.filter(username="semmail").exists()

    def test_rejects_username_with_other_case(self, api_client, user):
        response = _register(api_client, username="Tallys")
        assert response.status_code == 400
        assert "username" in response.data

    def test_saves_email_lowercase(self, api_client):
        response = _register(api_client, email="Nova@Example.COM")
        assert response.status_code == 201
        assert User.objects.get(username="nova").email == "nova@example.com"


@pytest.mark.django_db
class TestCaseInsensitiveConstraints:
    def test_email_unique_ignoring_case(self, user):
        with pytest.raises(IntegrityError), transaction.atomic():
            User.objects.create_user(username="outra", email="Tallys@IFRN.edu.br")

    def test_username_unique_ignoring_case(self, user):
        with pytest.raises(IntegrityError), transaction.atomic():
            User.objects.create_user(username="TALLYS", email="x@example.com")

    def test_many_accounts_without_email(self, db):
        User.objects.create_user(username="a")
        User.objects.create_user(username="b")
        assert User.objects.filter(email="").count() == 2


@pytest.mark.usefixtures("without_ci_constraints")
class TestLoginWithLegacyDuplicates:
    """Nenhum caminho de login pode dar 500 se sobrar e-mail duplicado."""

    @pytest.fixture
    def dupes(self):
        owner = User.objects.create_user("ana", "ana@ex.com", "senha-da-ana-1")
        User.objects.create_user("Ana", "ANA@ex.com", "senha-do-intruso-1")
        return owner

    def test_api_login_picks_account_with_password(self, api_client, dupes):
        response = api_client.post(
            reverse("api-token-obtain"),
            {"email": "ana@ex.com", "password": "senha-da-ana-1"},
        )
        assert response.status_code == 200
        assert response.data["user"]["username"] == "ana"

    def test_api_login_wrong_password_is_401(self, api_client, dupes):
        response = api_client.post(
            reverse("api-token-obtain"),
            {"email": "ana@ex.com", "password": "errada"},
        )
        assert response.status_code == 401

    def test_site_login_picks_account_with_password(self, client, dupes):
        response = client.post(
            reverse("accounts:login"),
            {"mode": "login", "username": "ana@ex.com", "password": "senha-da-ana-1"},
        )
        assert response.status_code == 302
        assert int(client.session["_auth_user_id"]) == dupes.pk

    def test_site_login_wrong_password_is_not_500(self, client, dupes):
        response = client.post(
            reverse("accounts:login"),
            {"mode": "login", "username": "ana@ex.com", "password": "errada"},
        )
        assert response.status_code == 200
        assert "_auth_user_id" not in client.session


@pytest.mark.usefixtures("without_ci_constraints")
class TestResolveDuplicatesMigration:
    def test_keeps_oldest_and_fixes_the_rest(self):
        old = User.objects.create_user("ana", "ana@ex.com")
        dup_email = User.objects.create_user("bia", "ANA@ex.com")
        dup_name = User.objects.create_user("Ana", "outra@ex.com")
        no_email = [User.objects.create_user(f"vazio{i}") for i in range(2)]

        migration.resolve_duplicates(apps, None)

        for u in (old, dup_email, dup_name, *no_email):
            u.refresh_from_db()
        assert (old.username, old.email) == ("ana", "ana@ex.com")
        assert dup_email.email == ""
        assert dup_name.username == f"Ana_{dup_name.pk}"
        assert dup_name.email == "outra@ex.com"
        assert [u.username for u in no_email] == ["vazio0", "vazio1"]

    def test_constraints_apply_after_resolving(self):
        User.objects.create_user("ana", "ana@ex.com")
        User.objects.create_user("ANA", "Ana@Ex.com")

        migration.resolve_duplicates(apps, None)

        with connection.schema_editor() as editor:
            for constraint in User._meta.constraints:  # noqa: SLF001
                editor.add_constraint(User, constraint)
