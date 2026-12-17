import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

User = get_user_model()

pytestmark = pytest.mark.django_db

NEXT_URL = "/filmes/movie/603/"
LOGIN_URL = "/accounts/login/"
EXTERNAL_URLS = [
    "https://outro-site.com",
    "//outro-site.com",
    "javascript:alert(1)",
]


def login_data(user, **extra):
    return {
        "mode": "login",
        "username": user.email,
        "password": "senha123456",
        **extra,
    }


def register_data(**extra):
    return {
        "mode": "register",
        "display_name": "Novo",
        "username": "novo",
        "email": "novo@example.com",
        "password": "senha123456",
        **extra,
    }


def test_protected_page_to_login_and_back(client, user):
    """Fluxo completo: página protegida -> login -> página pedida."""
    response = client.get(NEXT_URL)
    assert response.url == f"{LOGIN_URL}?next={NEXT_URL}"

    page = client.get(response.url)
    assert page.context["next_url"] == NEXT_URL
    assert f'name="next" value="{NEXT_URL}"' in page.content.decode()

    # O action do formulário não tem ?next=: o destino vai no campo oculto.
    response = client.post(f"{LOGIN_URL}?mode=login", login_data(user, next=NEXT_URL))
    assert response.status_code == 302
    assert response.url == NEXT_URL


def test_register_redirects_to_next(client):
    response = client.post(
        f"{LOGIN_URL}?mode=register",
        register_data(next=NEXT_URL),
    )
    assert response.status_code == 302
    assert response.url == NEXT_URL
    assert User.objects.filter(username="novo").exists()


@pytest.mark.parametrize("next_url", EXTERNAL_URLS)
def test_external_next_is_ignored(client, user, next_url):
    page = client.get(LOGIN_URL, {"next": next_url})
    assert 'name="next"' not in page.content.decode()

    response = client.post(LOGIN_URL, login_data(user, next=next_url))
    assert response.url == reverse("posts:feed")


def test_external_next_is_ignored_on_register(client):
    response = client.post(LOGIN_URL, register_data(next="https://outro-site.com"))
    assert response.url == reverse("posts:feed")


def test_login_without_next_goes_to_feed(client, user):
    response = client.post(LOGIN_URL, login_data(user))
    assert response.url == reverse("posts:feed")


def test_next_survives_wrong_password(client, user):
    data = login_data(user, next=NEXT_URL) | {"password": "errada"}
    response = client.post(LOGIN_URL, data)
    assert f'name="next" value="{NEXT_URL}"' in response.content.decode()


def test_tabs_keep_next_with_query_string(client):
    page = client.get(LOGIN_URL, {"next": "/accounts/ana/?tipo=filmes&x=1"})
    html = page.content.decode()
    encoded = "/accounts/ana/%3Ftipo%3Dfilmes%26x%3D1"
    for mode in ("login", "register"):
        assert f'href="?mode={mode}&amp;next={encoded}"' in html


def test_next_that_is_not_a_route_does_not_break_login(client, user):
    """redirect("foo") levantaria NoReverseMatch (500)."""
    response = client.post(LOGIN_URL, login_data(user, next="foo"))
    assert response.status_code == 302
    assert response.url == "foo"
