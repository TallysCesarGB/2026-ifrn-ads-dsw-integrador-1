"""Um único fluxo de cadastro e login (#105).

As rotas de conta herdadas do cookiecutter (allauth, páginas /users/,
/api/users/ e /api/auth-token/) foram removidas: o site usa
/accounts/login/ e a API usa /api/v1/auth/.
"""

import pytest
from django.urls import reverse

pytestmark = pytest.mark.django_db

ROTAS_REMOVIDAS = [
    "/allauth/login/",
    "/allauth/signup/",
    "/allauth/password/reset/",
    "/allauth/2fa/",
    "/users/tallys/",
    "/users/~update/",
    "/users/~redirect/",
    "/api/users/",
    "/api/users/me/",
]


@pytest.mark.parametrize("url", ROTAS_REMOVIDAS)
def test_rotas_herdadas_nao_existem(auth_client, url):
    assert auth_client.get(url).status_code == 404


def test_auth_token_legado_nao_existe(api_client, user):
    response = api_client.post(
        "/api/auth-token/",
        {"username": user.username, "password": "senha123456"},
    )
    assert response.status_code == 404


def test_rotas_de_conta_continuam(client, api_client):
    assert client.get(reverse("accounts:login")).status_code == 200
    assert reverse("api-register") == "/api/v1/auth/register/"
    assert reverse("api-token-obtain") == "/api/v1/auth/token/"


def test_link_do_usuario_aponta_para_o_perfil_do_cineclub(user):
    assert user.get_absolute_url() == reverse(
        "accounts:profile",
        kwargs={"username": user.username},
    )
