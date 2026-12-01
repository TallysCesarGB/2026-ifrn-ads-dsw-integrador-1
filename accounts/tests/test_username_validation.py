"""Regressão da issue #97: username com HTML ou "/" no cadastro pelo site."""

import re
from io import StringIO
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse

User = get_user_model()

REGISTER_URL = "accounts:login"


def _register(client, username):
    return client.post(
        reverse(REGISTER_URL) + "?mode=register",
        {
            "mode": "register",
            "username": username,
            "email": "nova@example.com",
            "password": "senha-forte-123",
        },
    )


@pytest.mark.django_db
class TestRegisterUsernameValidation:
    @pytest.mark.parametrize(
        "username",
        [
            "<img src=x onerror=alert(1)>",
            "<b>negrito</b>",
            "a/b",
            "com espaco",
            "@",
            "x" * 151,
        ],
    )
    def test_rejects_invalid_username(self, client, username):
        response = _register(client, username)
        assert response.status_code == 200  # re-renderiza com erro
        assert not User.objects.filter(email="nova@example.com").exists()

    @pytest.mark.parametrize(
        ("typed", "saved"),
        [("joao.silva", "joao.silva"), ("@joao_99", "joao_99"), ("a+b-c", "a+b-c")],
    )
    def test_accepts_valid_username(self, client, typed, saved):
        response = _register(client, typed)
        assert response.status_code == 302
        assert User.objects.filter(username=saved).exists()


class TestFeedJsEscapesUsername:
    """O feed.js monta os comentários com innerHTML: o username precisa ir
    pelo escapeHtml, mesmo que já exista um inválido no banco."""

    def test_usernames_are_escaped(self):
        js = (Path(settings.APPS_DIR) / "static" / "js" / "feed.js").read_text(
            encoding="utf-8",
        )
        interpolations = re.findall(r"\$\{([^}]*username[^}]*)\}", js)
        assert interpolations, "feed.js deveria exibir o username dos comentários"
        for expr in interpolations:
            assert expr.startswith("escapeHtml("), expr


@pytest.mark.django_db
class TestFindInvalidUsernamesCommand:
    def test_lists_only_invalid(self, user):
        User.objects.create_user(username="a/b", password="senha123456")
        User.objects.create_user(username="<b>x</b>", password="senha123456")
        out = StringIO()
        call_command("find_invalid_usernames", stdout=out)
        output = out.getvalue()
        assert "2 username(s) inválido(s)" in output
        assert "'a/b'" in output
        assert "'<b>x</b>'" in output
        assert "'tallys'" not in output

    def test_reports_none(self, user):
        out = StringIO()
        call_command("find_invalid_usernames", stdout=out)
        assert "Nenhum username inválido" in out.getvalue()
