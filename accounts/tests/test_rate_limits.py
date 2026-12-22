"""Limites de requisições fora do login/cadastro (#148)."""

import pytest
from django.urls import reverse
from rest_framework.throttling import SimpleRateThrottle

from accounts.throttling import RATE_LIMIT_MESSAGE
from films.tests.test_views import FAKE_FILM
from films.tests.test_views import FAKE_RANKING
from posts.models import Post

FILM = {"media_type": "movie", "tmdb_id": 603}


@pytest.fixture
def rates(monkeypatch):
    """Troca as taxas de todos os throttles (o DRF as lê uma vez, no import).

    Começa com tudo folgado; o teste aperta só o escopo que quer medir."""
    current = {
        "anon": "1000/min",
        "user": "1000/min",
        "login": "1000/min",
        "register": "1000/min",
        "tmdb": "1000/min",
        "content": "1000/min",
        "actions": "1000/min",
    }
    monkeypatch.setattr(SimpleRateThrottle, "THROTTLE_RATES", current)

    def tighten(**scopes):
        current.update({k: f"{v}/min" for k, v in scopes.items()})

    return tighten


def _statuses(send, n):
    return [send().status_code for _ in range(n)]


@pytest.fixture
def tmdb_mocks(mocker):
    mocker.patch("films.services.search", return_value=[])
    mocker.patch("films.services.get_detail", return_value=FAKE_FILM)
    mocker.patch(
        "films.services.get_streaming",
        return_value={"stream": [], "rent": [], "buy": []},
    )
    mocker.patch("films.services.get_ranking", return_value=FAKE_RANKING)


@pytest.mark.django_db
class TestAPITMDBScope:
    """Rotas anônimas que gastam a cota da chave da TMDB."""

    @pytest.mark.parametrize(
        "url",
        [
            pytest.param(lambda: reverse("api-film-search") + "?q=matrix", id="busca"),
            pytest.param(lambda: reverse("api-film-detail", kwargs=FILM), id="detalhe"),
            pytest.param(lambda: reverse("api-streaming", kwargs=FILM), id="streaming"),
            pytest.param(
                lambda: reverse("api-film-rankings", kwargs={"category": "movies"}),
                id="rankings",
            ),
        ],
    )
    def test_429_after_tmdb_limit(self, api_client, rates, tmdb_mocks, url):
        rates(tmdb=2)
        path = url()
        assert _statuses(lambda: api_client.get(path), 3) == [200, 200, 429]

    def test_scope_is_shared_between_tmdb_routes(self, api_client, rates, tmdb_mocks):
        """Variar a rota (ou o id) não renova a cota."""
        rates(tmdb=2)
        api_client.get(reverse("api-film-search") + "?q=matrix")
        api_client.get(reverse("api-film-detail", kwargs=FILM))
        response = api_client.get(
            reverse("api-film-detail", kwargs={"media_type": "movie", "tmdb_id": 604}),
        )
        assert response.status_code == 429


@pytest.mark.django_db
class TestAPIGlobalLimits:
    def test_anonymous_limit(self, api_client, rates, tmdb_mocks):
        rates(anon=2)
        url = reverse("api-film-rankings", kwargs={"category": "movies"})
        assert _statuses(lambda: api_client.get(url), 3) == [200, 200, 429]

    def test_authenticated_limit(self, api_auth_client, rates):
        rates(user=2)
        url = reverse("api-feed")
        assert _statuses(lambda: api_auth_client.get(url), 3) == [200, 200, 429]


@pytest.mark.django_db
class TestAPIWriteScopes:
    def test_reading_does_not_spend_the_content_quota(
        self,
        api_auth_client,
        rates,
        post,
    ):
        rates(content=1)
        url = reverse("api-post-comments", kwargs={"post_id": post.id})
        assert _statuses(lambda: api_auth_client.get(url), 3) == [200, 200, 200]
        assert api_auth_client.post(url, {"content": "1"}).status_code == 201
        assert api_auth_client.post(url, {"content": "2"}).status_code == 429

    def test_create_post_limit(self, api_auth_client, rates, mocker):
        rates(content=1)
        mocker.patch("films.services.get_detail", return_value=FAKE_FILM)
        url = reverse("api-posts")
        data = {"tmdb_id": 603, "media_type": "movie", "comment": "Bom"}
        assert api_auth_client.post(url, data).status_code == 201
        assert api_auth_client.post(url, data).status_code == 429

    @pytest.mark.parametrize("url_name", ["api-post-like", "api-post-recommend"])
    def test_actions_limit(self, api_auth_client, rates, other_user, url_name):
        target = Post.objects.create(user=other_user, tmdb_id=1, title="X")
        rates(actions=2)
        url = reverse(url_name, kwargs={"post_id": target.id})
        assert _statuses(lambda: api_auth_client.post(url), 3)[-1] == 429

    def test_follow_limit(self, api_auth_client, rates, other_user):
        rates(actions=2)
        url = reverse("api-follow-toggle", kwargs={"user_id": other_user.id})
        assert _statuses(lambda: api_auth_client.post(url), 3)[-1] == 429


@pytest.mark.django_db
class TestSiteLimits:
    def test_ajax_search_returns_json_429(self, auth_client, rates, tmdb_mocks):
        rates(tmdb=1)
        url = reverse("films:search_json") + "?q=matrix"
        assert auth_client.get(url).status_code == 200
        response = auth_client.get(url)
        assert response.status_code == 429
        assert response.json()["error"] == RATE_LIMIT_MESSAGE

    def test_like_returns_json_429(self, auth_client, rates, post):
        rates(actions=1)
        url = reverse("posts:toggle_like", kwargs={"post_id": post.id})
        assert _statuses(lambda: auth_client.post(url), 2) == [200, 429]

    def test_comment_returns_json_429(self, auth_client, rates, post):
        rates(content=1)
        url = reverse("posts:create_comment", kwargs={"post_id": post.id})
        statuses = [
            auth_client.post(url, {"content": "Oi"}).status_code for _ in range(2)
        ]
        assert statuses == [201, 429]

    def test_new_post_form_redirects_with_message(self, auth_client, rates):
        rates(content=0)
        url = reverse("posts:new_post")
        response = auth_client.post(url, {"tmdb_id": 603, "media_type": "movie"})
        assert response.status_code == 302
        assert response.url == url
        page = auth_client.get(url, follow=True).content.decode()
        assert RATE_LIMIT_MESSAGE in page

    def test_new_post_page_still_opens(self, auth_client, rates):
        """O limite de `content` só vale para o POST."""
        rates(content=0)
        assert auth_client.get(reverse("posts:new_post")).status_code == 200

    def test_forum_post_redirects(self, auth_client, rates, mocker):
        rates(content=0)
        mocker.patch("films.services.get_detail", return_value=FAKE_FILM)
        url = reverse("forum:film", kwargs=FILM)
        response = auth_client.post(url, {"content": "Oi"})
        assert response.status_code == 302
        assert response.url == url

    def test_follow_returns_json_429(self, auth_client, rates, other_user):
        rates(actions=1)
        url = reverse("accounts:toggle_follow", kwargs={"user_id": other_user.id})
        assert _statuses(lambda: auth_client.post(url), 2) == [200, 429]
