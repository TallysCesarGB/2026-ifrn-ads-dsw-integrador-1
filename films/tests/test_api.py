import pytest
import requests
from django.core.cache import cache
from django.urls import reverse

from films import services
from films.tests.test_views import FAKE_FILM
from films.tests.test_views import FAKE_RANKING


@pytest.mark.django_db
class TestFilmSearchAPI:
    def test_search_is_public(self, api_client, mocker):
        mocker.patch(
            "films.services.search",
            return_value=[
                {
                    "tmdb_id": 603,
                    "media_type": "movie",
                    "title": "Matrix",
                    "year": "1999",
                    "poster_url": None,
                    "rating": 8.7,
                    "overview": "...",
                },
            ],
        )
        response = api_client.get(reverse("api-film-search") + "?q=matrix")
        assert response.status_code == 200
        assert response.data[0]["title"] == "Matrix"

    def test_search_requires_min_length(self, api_client):
        response = api_client.get(reverse("api-film-search") + "?q=m")
        assert response.status_code == 400

    def test_search_502_on_tmdb_error(self, api_client, mocker):
        mocker.patch(
            "films.services.search",
            side_effect=services.TMDBError("TMDB 500: /search/multi"),
        )
        response = api_client.get(reverse("api-film-search") + "?q=matrix")
        assert response.status_code == 502
        assert response.data == {"detail": "Erro ao buscar na TMDB."}

    def test_search_does_not_leak_api_key_when_tmdb_is_down(
        self,
        api_client,
        mocker,
        settings,
    ):
        """Com a TMDB fora do ar, a chave não aparece na resposta (#96)."""
        cache.clear()
        settings.TMDB_READ_ACCESS_TOKEN = ""
        settings.TMDB_API_KEY = "SEGREDO123"
        mocker.patch(
            "films.services._session.get",
            side_effect=requests.ConnectionError(
                "HTTPSConnectionPool(host='api.themoviedb.org', port=443): "
                "Max retries exceeded with url: "
                "/3/search/multi?api_key=SEGREDO123&query=matrix",
            ),
        )
        response = api_client.get(reverse("api-film-search") + "?q=matrix")
        assert response.status_code == 502
        assert "SEGREDO123" not in response.content.decode()


@pytest.mark.django_db
class TestFilmDetailAPI:
    def test_detail_is_public(self, api_client, mocker):
        mocker.patch("films.services.get_detail", return_value=FAKE_FILM)
        response = api_client.get(
            reverse("api-film-detail", kwargs={"media_type": "movie", "tmdb_id": 603}),
        )
        assert response.status_code == 200
        assert response.data["title"] == "Matrix"

    def test_detail_404_when_tmdb_says_not_found(self, api_client, mocker):
        mocker.patch(
            "films.services.get_detail",
            side_effect=services.TMDBNotFoundError("TMDB 404: /movie/999999"),
        )
        response = api_client.get(
            reverse(
                "api-film-detail",
                kwargs={"media_type": "movie", "tmdb_id": 999999},
            ),
        )
        assert response.status_code == 404


@pytest.mark.django_db
class TestRankingAPI:
    def test_valid_category(self, api_client, mocker):
        mocker.patch("films.services.get_ranking", return_value=FAKE_RANKING)
        response = api_client.get(
            reverse("api-film-rankings", kwargs={"category": "movies"}),
        )
        assert response.status_code == 200
        assert response.data["category"] == "movies"

    def test_invalid_category(self, api_client, mocker):
        mocker.patch("films.services.get_ranking", side_effect=ValueError())
        response = api_client.get(
            reverse("api-film-rankings", kwargs={"category": "x"}),
        )
        assert response.status_code == 404


@pytest.mark.django_db
class TestStreamingAPI:
    def test_streaming_is_public(self, api_client, mocker):
        mocker.patch(
            "films.services.get_streaming",
            return_value={"stream": [], "rent": [], "buy": []},
        )
        response = api_client.get(
            reverse("api-streaming", kwargs={"media_type": "movie", "tmdb_id": 603}),
        )
        assert response.status_code == 200

    def test_streaming_404_when_tmdb_says_not_found(self, api_client, mocker):
        mocker.patch(
            "films.services.get_streaming",
            side_effect=services.TMDBNotFoundError("TMDB 404: /movie/603"),
        )
        response = api_client.get(
            reverse("api-streaming", kwargs={"media_type": "movie", "tmdb_id": 603}),
        )
        assert response.status_code == 404


def _tmdb_response(status_code):
    res = requests.Response()
    res.status_code = status_code
    return res


TMDB_FAILURES = [
    pytest.param(requests.Timeout("timeout"), id="timeout"),
    pytest.param(requests.ConnectionError("conexão"), id="conexao"),
    pytest.param(_tmdb_response(500), id="http-500"),
    pytest.param(_tmdb_response(503), id="http-503"),
]


@pytest.fixture
def tmdb_failure(mocker):
    """Faz `requests.get` falhar do jeito pedido, sem cache entre os testes."""
    cache.clear()

    def apply(failure):
        if isinstance(failure, Exception):
            return mocker.patch("films.services._session.get", side_effect=failure)
        return mocker.patch("films.services._session.get", return_value=failure)

    yield apply
    cache.clear()


@pytest.mark.django_db
class TestTMDBUnavailableAPI:
    """#147: TMDB fora do ar não é "não encontrado"."""

    @pytest.mark.parametrize("failure", TMDB_FAILURES)
    def test_detail_502(self, api_client, tmdb_failure, failure):
        tmdb_failure(failure)
        response = api_client.get(
            reverse("api-film-detail", kwargs={"media_type": "movie", "tmdb_id": 603}),
        )
        assert response.status_code == 502
        assert response.data["detail"].code == "tmdb_unavailable"

    @pytest.mark.parametrize("failure", TMDB_FAILURES)
    def test_streaming_502(self, api_client, tmdb_failure, failure):
        tmdb_failure(failure)
        response = api_client.get(
            reverse("api-streaming", kwargs={"media_type": "movie", "tmdb_id": 603}),
        )
        assert response.status_code == 502

    def test_detail_404_from_real_tmdb_404(self, api_client, tmdb_failure):
        tmdb_failure(_tmdb_response(404))
        response = api_client.get(
            reverse("api-film-detail", kwargs={"media_type": "movie", "tmdb_id": 1}),
        )
        assert response.status_code == 404
